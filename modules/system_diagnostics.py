"""Read-only, privacy-conscious Windows system diagnostics.

Call from a background worker: a single PowerShell collection may take up
to 30 seconds. Unknown or inaccessible values are not interpreted as zero
or False. No device serial numbers, account names or network IDs are exported.
"""
import ctypes
import json
import subprocess
import sys


_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Read-Section([scriptblock]$Query) {
    try {
        $rows = @(& $Query)
        return @{ status = 'ok'; data = $rows }
    } catch {
        return @{ status = 'unavailable'; data = @() }
    }
}

$result = [ordered]@{}
$result.os = Read-Section {
    Get-CimInstance Win32_OperatingSystem -Property Caption,Version,BuildNumber,OSArchitecture,LastBootUpTime,TotalVisibleMemorySize | ForEach-Object {
        [PSCustomObject]@{
            name = $_.Caption
            version = $_.Version
            build = $_.BuildNumber
            architecture = $_.OSArchitecture
            last_boot_utc = $(if ($_.LastBootUpTime) { $_.LastBootUpTime.ToUniversalTime().ToString('o') })
            visible_memory_bytes = $(if ($_.TotalVisibleMemorySize) { [uint64]$_.TotalVisibleMemorySize * 1024 })
        }
    }
}
$result.system = Read-Section {
    Get-CimInstance Win32_ComputerSystem -Property Manufacturer,Model | ForEach-Object {
        [PSCustomObject]@{ manufacturer = $_.Manufacturer; model = $_.Model }
    }
}
$result.motherboard = Read-Section {
    Get-CimInstance Win32_BaseBoard -Property Manufacturer,Product,Version | ForEach-Object {
        [PSCustomObject]@{ manufacturer = $_.Manufacturer; product = $_.Product; version = $_.Version }
    }
}
$result.bios = Read-Section {
    Get-CimInstance Win32_BIOS -Property Manufacturer,SMBIOSBIOSVersion,ReleaseDate | ForEach-Object {
        [PSCustomObject]@{
            manufacturer = $_.Manufacturer
            version = $_.SMBIOSBIOSVersion
            release_date = $(if ($_.ReleaseDate) { $_.ReleaseDate.ToString('yyyy-MM-dd') })
        }
    }
}
$result.cpu = Read-Section {
    Get-CimInstance Win32_Processor -Property Name,Manufacturer,NumberOfCores,NumberOfLogicalProcessors,MaxClockSpeed | ForEach-Object {
        [PSCustomObject]@{
            name = $_.Name
            manufacturer = $_.Manufacturer
            cores = $_.NumberOfCores
            logical_processors = $_.NumberOfLogicalProcessors
            max_clock_mhz = $_.MaxClockSpeed
        }
    }
}
$result.memory = Read-Section {
    Get-CimInstance Win32_PhysicalMemory -Property Manufacturer,Capacity,ConfiguredClockSpeed,Speed,SMBIOSMemoryType,DeviceLocator | ForEach-Object {
        [PSCustomObject]@{
            manufacturer = $_.Manufacturer
            capacity_bytes = $_.Capacity
            configured_speed = $_.ConfiguredClockSpeed
            rated_speed = $_.Speed
            smbios_memory_type = $_.SMBIOSMemoryType
            slot = $_.DeviceLocator
        }
    }
}
$result.gpu = Read-Section {
    Get-CimInstance Win32_VideoController -Property Name,DriverVersion | ForEach-Object {
        [PSCustomObject]@{ name = $_.Name; driver_version = $_.DriverVersion }
    }
}
$result.secure_boot = Read-Section {
    $enabled = Confirm-SecureBootUEFI -ErrorAction Stop
    [PSCustomObject]@{ enabled = $enabled }
}
$result.tpm = Read-Section {
    $tpm = Get-Tpm -ErrorAction Stop
    if ($null -ne $tpm) {
        [PSCustomObject]@{ present = $tpm.TpmPresent; ready = $tpm.TpmReady }
    }
}
ConvertTo-Json -InputObject $result -Depth 6 -Compress
"""

# Explicit output schema: do not forward extra properties or raw errors.
_SCHEMA = {
    'os': {'name': str, 'version': str, 'build': str, 'architecture': str,
           'last_boot_utc': str, 'visible_memory_bytes': int},
    'system': {'manufacturer': str, 'model': str},
    'motherboard': {'manufacturer': str, 'product': str, 'version': str},
    'bios': {'manufacturer': str, 'version': str, 'release_date': str},
    'cpu': {'name': str, 'manufacturer': str, 'cores': int,
            'logical_processors': int, 'max_clock_mhz': int},
    'memory': {'manufacturer': str, 'capacity_bytes': int,
               'configured_speed': int, 'rated_speed': int,
               'smbios_memory_type': int, 'slot': str},
    'gpu': {'name': str, 'driver_version': str},
    'secure_boot': {'enabled': bool},
    'tpm': {'present': bool, 'ready': bool},
    'firmware': {'boot_mode': str},
}


def _is_windows():
    return sys.platform == 'win32'


def _firmware_mode():
    """GetFirmwareType: 1 = legacy BIOS, 2 = UEFI."""
    try:
        firmware_type = ctypes.c_uint()
        if ctypes.windll.kernel32.GetFirmwareType(ctypes.byref(firmware_type)):
            return {1: 'Legacy BIOS', 2: 'UEFI'}.get(firmware_type.value)
    except (AttributeError, OSError, ValueError):
        pass
    return None


def _empty(status):
    return {'status': status, 'data': []}


def _normalize_value(value, expected):
    if expected is str:
        return value.strip() or None if isinstance(value, str) else None
    if expected is bool:
        return value if type(value) is bool else None
    if expected is int:
        return value if type(value) is int and value > 0 else None
    return None


def _normalize_section(raw, schema):
    if not isinstance(raw, dict):
        return _empty('invalid_response')
    if raw.get('status') == 'unavailable':
        return _empty('unavailable')
    rows = raw.get('data')
    if raw.get('status') != 'ok' or not isinstance(rows, list):
        return _empty('invalid_response')
    if any(not isinstance(row, dict) for row in rows):
        return _empty('invalid_response')
    if not rows:
        return _empty('unavailable')
    data = [
        {key: _normalize_value(row.get(key), expected)
         for key, expected in schema.items()}
        for row in rows
    ]
    if all(all(value is None for value in row.values()) for row in data):
        return _empty('unavailable')
    return {'status': 'ok', 'data': data}


def diagnostics_snapshot():
    """Return {'status': ..., 'sections': {...}}; all sections always exist.

    Each section has a status and list of records, including singleton
    sections. 'partial' indicates at least one successful and one unavailable
    or malformed section. Missing individual fields are represented by None.
    """
    if not _is_windows():
        return {'status': 'unsupported_platform',
                'sections': {key: _empty('unsupported_platform') for key in _SCHEMA}}

    failure = None
    try:
        process = subprocess.run(
            ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', _SCRIPT],
            capture_output=True, encoding='utf-8', errors='replace', timeout=30,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        raw = json.loads(process.stdout.lstrip('\ufeff'))
        if not isinstance(raw, dict):
            failure = 'invalid_response'
    except subprocess.TimeoutExpired:
        failure = 'timeout'
    except (OSError, subprocess.CalledProcessError):
        failure = 'unavailable'
    except ValueError:
        failure = 'invalid_response'

    sections = {}
    for key, schema in _SCHEMA.items():
        if key == 'firmware':
            mode = _firmware_mode()
            sections[key] = ({'status': 'ok', 'data': [{'boot_mode': mode}]}
                             if mode else _empty('unavailable'))
        elif failure:
            sections[key] = _empty(failure)
        else:
            sections[key] = _normalize_section(raw.get(key), schema)

    good = sum(section['status'] == 'ok' for section in sections.values())
    if failure:
        status = failure
    elif good == len(sections):
        status = 'ok'
    elif good:
        status = 'partial'
    else:
        status = ('invalid_response' if any(section['status'] == 'invalid_response'
                                            for section in sections.values())
                  else 'unavailable')
    return {'status': status, 'sections': sections}
