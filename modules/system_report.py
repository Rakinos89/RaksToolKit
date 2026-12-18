"""Generate local, read-only RaksToolKit system reports (TXT and JSON).

The report schema is deliberately allowlisted. No serial numbers, account
names, network addresses, raw command output or disk IDs are collected as
report fields. Privacy mode additionally applies the application's text
redaction to reported strings. Hardware models may still identify a system.
"""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unicodedata

from modules.diagnostics_view import diagnostics_cards
from modules.disk_health import disk_health_snapshot
from modules.privacy import redact
from modules.system_diagnostics import diagnostics_snapshot
from modules.system_health import build_health_overview, collect_health_inputs


# Explicit export schema, separate from the collectors. Future collector
# fields will not silently become part of shared reports.
_DIAGNOSTICS_FIELDS = {
    'os': ('name', 'version', 'build', 'architecture', 'last_boot_utc', 'visible_memory_bytes'),
    'system': ('manufacturer', 'model'),
    'motherboard': ('manufacturer', 'product', 'version'),
    'bios': ('manufacturer', 'version', 'release_date'),
    'firmware': ('boot_mode',),
    'cpu': ('name', 'manufacturer', 'cores', 'logical_processors', 'max_clock_mhz'),
    'memory': ('manufacturer', 'capacity_bytes', 'configured_speed', 'rated_speed',
               'smbios_memory_type', 'slot'),
    'gpu': ('name', 'driver_version'),
    'secure_boot': ('enabled',),
    'tpm': ('present', 'ready'),
}
_DIAGNOSTICS_NUMERIC = frozenset({
    'visible_memory_bytes', 'cores', 'logical_processors', 'max_clock_mhz',
    'capacity_bytes', 'configured_speed', 'rated_speed', 'smbios_memory_type',
})
_DIAGNOSTICS_BOOLEAN = frozenset({'enabled', 'present', 'ready'})
_DISK_FIELDS = (
    'model', 'media_type', 'bus_type', 'health_status', 'operational_status',
    'size_bytes', 'reliability_status', 'temperature_c', 'temperature_max_c',
    'wear_percent', 'power_on_hours', 'read_errors_total', 'write_errors_total',
    'read_errors_uncorrected', 'write_errors_uncorrected',
)
_DISK_NUMERIC = frozenset({
    'size_bytes', 'temperature_c', 'temperature_max_c', 'wear_percent',
    'power_on_hours', 'read_errors_total', 'write_errors_total',
    'read_errors_uncorrected', 'write_errors_uncorrected',
})
_STATUSES = frozenset({'ok', 'partial', 'unavailable', 'timeout', 'invalid_response',
                       'unsupported_platform', 'permission_denied'})
_RELIABILITY = frozenset({'available', 'unavailable', 'permission_denied'})


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _status(value):
    return value if isinstance(value, str) and value in _STATUSES else 'unavailable'


def _text(value, privacy_mode):
    if not isinstance(value, str):
        return None
    # Prevent control characters and embedded lines from corrupting TXT layout.
    value = ''.join(' ' if unicodedata.category(char).startswith('C') else char
                    for char in value)
    value = ' '.join(value.split())
    if not value:
        return None
    return redact(value, privacy_mode)


def _fields(row, keys, numeric, boolean, privacy_mode):
    result = {}
    for key in keys:
        value = row.get(key)
        if key in boolean:
            result[key] = value if type(value) is bool else None
        elif key in numeric:
            result[key] = value if type(value) is int and value >= 0 else None
        elif key == 'reliability_status':
            result[key] = value if isinstance(value, str) and value in _RELIABILITY else None
        else:
            result[key] = _text(value, privacy_mode)
    return result


def _records(value, keys, numeric, boolean, privacy_mode):
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        return None
    return [_fields(row, keys, numeric, boolean, privacy_mode) for row in value]


def _diagnostics(source, privacy_mode):
    source = _mapping(source)
    raw_sections = _mapping(source.get('sections'))
    sections = {}
    for key, fields in _DIAGNOSTICS_FIELDS.items():
        raw = _mapping(raw_sections.get(key))
        status = _status(raw.get('status'))
        rows = []
        if status == 'ok':
            rows = _records(raw.get('data'), fields, _DIAGNOSTICS_NUMERIC,
                            _DIAGNOSTICS_BOOLEAN, privacy_mode)
            if rows is None:
                status, rows = 'invalid_response', []
            elif not rows or all(all(value is None for value in row.values()) for row in rows):
                status, rows = 'unavailable', []
        sections[key] = {'status': status, 'data': rows}
    status = _status(source.get('status'))
    if status in ('ok', 'partial'):
        good = sum(section['status'] == 'ok' for section in sections.values())
        status = 'ok' if good == len(sections) else 'partial' if good else 'unavailable'
    return {'status': status, 'sections': sections}


def _storage(source, privacy_mode):
    source = _mapping(source)
    status = _status(source.get('status'))
    rows = []
    if status == 'ok':
        rows = _records(source.get('disks'), _DISK_FIELDS, _DISK_NUMERIC,
                        (), privacy_mode)
        if rows is None:
            status, rows = 'invalid_response', []
    return {'status': status, 'disks': rows}


def _update_context(count, checked_at):
    """Only include a cached count accompanied by a valid, timezone-aware timestamp."""
    if type(count) is not int or count < 0 or not isinstance(checked_at, str):
        return None, None
    try:
        when = datetime.fromisoformat(checked_at.replace('Z', '+00:00'))
        if when.utcoffset() is None:
            return None, None
        return count, when.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    except (ValueError, OverflowError):
        return None, None


def build_system_report(diagnostics, storage, app_version, *, privacy_mode=True, generated_at=None,
                        space=None, critical=None, uptime_seconds=None,
                        update_count=None, update_checked_at=None):
    """Build a JSON-compatible report from the same raw observations as System Health."""
    if type(privacy_mode) is not bool:
        raise TypeError('privacy_mode must be a boolean')
    if generated_at is None:
        generated_at = datetime.now(timezone.utc)
    if not isinstance(generated_at, datetime) or generated_at.utcoffset() is None:
        raise ValueError('generated_at must be a timezone-aware datetime')
    timestamp = generated_at.astimezone(timezone.utc).isoformat(timespec='seconds').replace('+00:00', 'Z')
    count, checked_at = _update_context(update_count, update_checked_at)
    # Normalize the shared observations without redacting status words before classification.
    # This never performs another hardware query or exports raw collector output.
    health = build_health_overview(_storage(storage, False), space, critical,
                                   _diagnostics(diagnostics, False), uptime_seconds, count)
    health['generated_at_utc'] = timestamp
    if checked_at is not None:
        updates = next(check for check in health['checks'] if check['id'] == 'updates')
        updates['data']['checked_at_utc'] = checked_at
        updates['detail'] += f' Checked {checked_at}.'
    return {
        'schema_version': 1,  # Additive health section; existing report fields remain compatible.
        'app_version': _text(app_version, privacy_mode) or 'Unknown',
        'generated_at_utc': timestamp,
        'privacy_mode': privacy_mode,
        'health': health,
        'diagnostics': _diagnostics(diagnostics, privacy_mode),
        'storage': _storage(storage, privacy_mode),
    }


def _collect(collector):
    try:
        result = collector()
        return result if isinstance(result, dict) else {'status': 'invalid_response'}
    except Exception:
        # Keep the second collection working and do not export raw errors.
        return {'status': 'unavailable'}


def collect_system_report(app_version, *, privacy_mode=True, update_count=None, update_checked_at=None):
    """Collect one fresh set of observations in parallel; call outside Tk."""
    if type(privacy_mode) is not bool:
        raise TypeError('privacy_mode must be a boolean')
    storage, space, critical, diagnostics, uptime = collect_health_inputs(
        disk_collector=lambda: _collect(disk_health_snapshot),
        diagnostics_collector=lambda: _collect(diagnostics_snapshot))
    return build_system_report(diagnostics, storage, app_version, privacy_mode=privacy_mode,
                               space=space, critical=critical, uptime_seconds=uptime,
                               update_count=update_count, update_checked_at=update_checked_at)


def _display(value, suffix=''):
    return 'Unavailable' if value is None else f'{value}{suffix}'


def format_text_report(report):
    """Render a human-readable report from build_system_report()."""
    lines = [
        'RaksToolKit - System Report',
        '=' * 50,
        f"Application version: {report['app_version']}",
        f"Generated (UTC): {report['generated_at_utc']}",
        f"Privacy mode: {'On' if report['privacy_mode'] else 'Off'}",
        f"Diagnostics status: {report['diagnostics']['status']}",
        'Read-only snapshot. Unavailable does not mean disabled or unhealthy.',
        'Hardware details may identify a system. Review before sharing.',
    ]
    health = report.get('health')
    if health is not None:
        counts = health['counts']
        lines.extend(('', 'System Health Overview', '-' * 22,
                      f"OK: {counts['ok']} | Attention: {counts['attention']} | "
                      f"Unknown: {counts['unknown']} | Info: {counts['info']}",
                      'Selected read-only indicators; not an overall health score.',
                      'Event messages are excluded; software updates use the last cached check.'))
        status_labels = {'ok': 'OK', 'attention': 'Attention', 'unknown': 'Unknown', 'info': 'Info'}
        for check in health['checks']:
            lines.append(f"  [{status_labels[check['status']]}] {check['title']}: {check['detail']}")
    for title, groups, reason in diagnostics_cards(report['diagnostics']):
        lines.extend(('', title, '-' * len(title)))
        if reason:
            lines.append(reason)
        for heading, rows in groups:
            if heading:
                lines.append(heading)
            lines.extend(f'  {label}: {value}' for label, value in rows)
    storage = report['storage']
    lines.extend(('', 'Physical drive health', '-' * 21, f"Status: {storage['status']}"))
    if storage['status'] == 'ok' and not storage['disks']:
        lines.append('No physical drives reported.')
    elif storage['status'] != 'ok':
        lines.append('Drive health information unavailable.')
    for index, disk in enumerate(storage['disks'], 1):
        size = disk.get('size_bytes')
        capacity = 'Unavailable' if size is None else f'{size / 1024**3:.2f} GiB'
        lines.extend(('', f'Drive {index}', f"  Model: {_display(disk.get('model'))}",
                      f'  Capacity: {capacity}'))
        for label, key, suffix in (
            ('Media type', 'media_type', ''), ('Bus type', 'bus_type', ''),
            ('Health', 'health_status', ''), ('Operational status', 'operational_status', ''),
            ('Reliability data', 'reliability_status', ''),
            ('Temperature', 'temperature_c', ' °C'), ('Max temperature', 'temperature_max_c', ' °C'),
            ('Reported wear', 'wear_percent', '%'), ('Power-on time', 'power_on_hours', ' h'),
            ('Total read errors', 'read_errors_total', ''), ('Total write errors', 'write_errors_total', ''),
            ('Uncorrected read errors', 'read_errors_uncorrected', ''),
            ('Uncorrected write errors', 'write_errors_uncorrected', ''),
        ):
            lines.append(f'  {label}: {_display(disk.get(key), suffix)}')
    return '\n'.join(lines) + '\n'


def write_system_report(path, report, *, overwrite=False):
    """Save a generated report locally; never overwrite unless explicitly requested.

    The caller chooses the file path. Existing-file replacement is staged in
    the same directory to avoid truncating an existing report on write failure.
    """
    if type(overwrite) is not bool:
        raise TypeError('overwrite must be a boolean')
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == '.txt':
        content = format_text_report(report)
    elif suffix == '.json':
        content = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    else:
        raise ValueError('Choose a .txt or .json report file')
    if not overwrite:
        # Exclusive creation protects existing files, including races after a save dialog.
        with path.open('x', encoding='utf-8', newline='\n') as stream:
            try:
                stream.write(content)
                stream.flush()
            except Exception:
                stream.close()
                path.unlink(missing_ok=True)
                raise
    else:
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', newline='\n',
                                             dir=path.parent, prefix='.rtk-report-',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return path
