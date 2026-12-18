"""Read-only, bounded Windows Event Log queries for RaksToolKit.

Only local System and Application logs are supported. Privacy mode suppresses
free-form event messages altogether, rather than relying on incomplete
redaction of potentially sensitive message contents. No event XML, account
SIDs, computer names or raw command errors are returned.
"""
from datetime import datetime, timezone
import json
import subprocess
import sys
import unicodedata

from modules.privacy import redact


LOGS = ('System', 'Application')
SEVERITIES = {
    'problems': (1, 2, 3),
    'critical': (1,),
    'error': (2,),
    'warning': (3,),
    'information': (4,),
    'verbose': (5,),
    'all': (),
}
LEVEL_NAMES = {
    0: 'Log Always', 1: 'Critical', 2: 'Error', 3: 'Warning',
    4: 'Information', 5: 'Verbose',
}
MAX_HOURS = 30 * 24
MAX_EVENTS = 500
MAX_MESSAGE_CHARS = 4000
QUERY_TIMEOUT = 45

# Only values from validated allowlists, bounded integers and boolean
# literals are substituted into this static command.
_SCRIPT = r"""
$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

$logs = @(__LOGS__)
$levels = @(__LEVELS__)
$end = Get-Date
$start = $end.AddHours(-__HOURS__)
$maximum = __MAXIMUM__
$includeMessages = __INCLUDE_MESSAGES__
$result = [ordered]@{}
foreach ($log in $logs) {
    $filter = @{ LogName = $log; StartTime = $start; EndTime = $end }
    if ($levels.Count -gt 0) { $filter.Level = $levels }
    try {
        $records = @(Get-WinEvent -FilterHashtable $filter -MaxEvents $maximum -ErrorAction Stop)
        $rows = @($records | ForEach-Object {
            $entry = $_
            $message = $null
            $messageTruncated = $false
            if ($includeMessages) {
                try {
                    $message = $entry.Message
                    if ($null -ne $message -and $message.Length -gt __MESSAGE_LIMIT__) {
                        $message = $message.Substring(0, __MESSAGE_LIMIT__)
                        $messageTruncated = $true
                    }
                } catch { $message = $null }
            }
            [PSCustomObject]@{
                timestamp_utc = $(if ($entry.TimeCreated) { $entry.TimeCreated.ToUniversalTime().ToString('o') })
                event_id = $entry.Id
                level = $entry.Level
                source = $entry.ProviderName
                message = $message
                message_truncated = $messageTruncated
            }
        })
        $result[$log] = @{ status = 'ok'; events = $rows }
    } catch {
        $id = [string]$_.FullyQualifiedErrorId
        $category = [string]$_.CategoryInfo.Category
        if ($id -like 'NoMatchingEventsFound,*' -or $id -eq 'NoMatchingEventsFound') {
            $result[$log] = @{ status = 'ok'; events = @() }
        } elseif ($category -in @('PermissionDenied', 'SecurityError') -or
                  $_.Exception -is [System.UnauthorizedAccessException]) {
            $result[$log] = @{ status = 'permission_denied'; events = @() }
        } else {
            $result[$log] = @{ status = 'unavailable'; events = @() }
        }
    }
}
ConvertTo-Json -InputObject $result -Depth 5 -Compress
"""


def _is_windows():
    return sys.platform == 'win32'


def _validate(logs, severity, hours, limit, privacy_mode):
    if (not isinstance(logs, (tuple, list)) or not logs or
            any(not isinstance(log, str) or log not in LOGS for log in logs) or
            len(set(logs)) != len(logs)):
        raise ValueError('Select System, Application, or both logs.')
    if not isinstance(severity, str) or severity not in SEVERITIES:
        raise ValueError('Unsupported event severity.')
    if type(hours) is not int or not 1 <= hours <= MAX_HOURS:
        raise ValueError(f'Time range must be between 1 and {MAX_HOURS} hours.')
    if type(limit) is not int or not 1 <= limit <= MAX_EVENTS:
        raise ValueError(f'Result limit must be between 1 and {MAX_EVENTS}.')
    if type(privacy_mode) is not bool:
        raise ValueError('privacy_mode must be a boolean.')
    return tuple(logs)


def _command(logs, severity, hours, limit, privacy_mode):
    script = (_SCRIPT.replace('__LOGS__', ', '.join(f"'{log}'" for log in logs))
              .replace('__LEVELS__', ', '.join(map(str, SEVERITIES[severity])))
              .replace('__HOURS__', str(hours))
              .replace('__MAXIMUM__', str(limit + 1))
              .replace('__INCLUDE_MESSAGES__', '$false' if privacy_mode else '$true')
              .replace('__MESSAGE_LIMIT__', str(MAX_MESSAGE_CHARS)))
    return ['powershell.exe', '-NoProfile', '-NonInteractive', '-Command', script]


def _clean(value, multiline=False):
    if not isinstance(value, str):
        return None
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = ''.join(char if multiline and char in '\n\t' else
                    ' ' if unicodedata.category(char).startswith('C') else char
                    for char in value).strip()
    return value or None


def _event(row, log, severity, privacy_mode):
    if not isinstance(row, dict):
        return None
    event_id = row.get('event_id')
    if type(event_id) is not int or not 0 <= event_id <= 65535:
        return None
    timestamp = row.get('timestamp_utc')
    if not isinstance(timestamp, str) or len(timestamp) > 80:
        return None
    try:
        when = datetime.fromisoformat(timestamp.replace('Z', '+00:00'))
        if when.utcoffset() is None:
            return None
        when = when.astimezone(timezone.utc)
    except (ValueError, OverflowError):
        return None
    level = row.get('level')
    level = level if type(level) is int and 0 <= level <= 255 else None
    if SEVERITIES[severity] and level not in SEVERITIES[severity]:
        return None

    source = _clean(row.get('source'))
    source = redact(source[:512], privacy_mode) if source else None
    message = None
    message_status = 'hidden' if privacy_mode else 'unavailable'
    truncated = False
    if not privacy_mode:
        message = _clean(row.get('message'), multiline=True)
        if message is not None:
            truncated = row.get('message_truncated') is True or len(message) > MAX_MESSAGE_CHARS
            message = message[:MAX_MESSAGE_CHARS]
            message_status = 'available'
    return {
        'timestamp_utc': when.isoformat(timespec='microseconds').replace('+00:00', 'Z'),
        'log': log, 'event_id': event_id, 'level': level,
        'severity': LEVEL_NAMES.get(level, 'Unknown'),
        'source': source, 'message': message, 'message_status': message_status,
        'message_truncated': truncated,
    }


def _empty(status, logs, filters):
    return {'status': status, 'log_status': {log: status for log in logs},
            'events': [], 'truncated': False, 'filters': filters}


def event_log_snapshot(logs=LOGS, *, severity='problems', hours=24, limit=100,
                       privacy_mode=True):
    """Return newest matching events, with a global cap.

    A successful query with no matching events has status 'ok' and an empty
    list. One inaccessible log does not discard the other log's results.
    Each requested log has its own status. The query may take up to 45 seconds;
    callers should use a background worker.
    """
    logs = _validate(logs, severity, hours, limit, privacy_mode)
    filters = {'logs': list(logs), 'severity': severity, 'hours': hours,
               'limit': limit, 'privacy_mode': privacy_mode}
    if not _is_windows():
        return _empty('unsupported_platform', logs, filters)
    try:
        process = subprocess.run(
            _command(logs, severity, hours, limit, privacy_mode),
            capture_output=True, encoding='utf-8', errors='replace', timeout=QUERY_TIMEOUT,
            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0), check=True)
        raw = json.loads(process.stdout.lstrip('\ufeff'))
    except subprocess.TimeoutExpired:
        return _empty('timeout', logs, filters)
    except PermissionError:
        return _empty('permission_denied', logs, filters)
    except (OSError, subprocess.CalledProcessError):
        return _empty('unavailable', logs, filters)
    except ValueError:
        return _empty('invalid_response', logs, filters)

    if not isinstance(raw, dict):
        return _empty('invalid_response', logs, filters)

    events = []
    statuses = {}
    truncated = False
    for log in logs:
        section = raw.get(log)
        if not isinstance(section, dict):
            statuses[log] = 'invalid_response'
            continue
        status = section.get('status')
        if status in ('permission_denied', 'unavailable'):
            statuses[log] = status
            continue
        rows = section.get('events')
        if status != 'ok' or not isinstance(rows, list):
            statuses[log] = 'invalid_response'
            continue
        truncated = truncated or len(rows) > limit
        normalized = [_event(row, log, severity, privacy_mode) for row in rows[:limit + 1]]
        valid = [row for row in normalized if row is not None]
        if len(valid) != len(normalized):
            statuses[log] = 'partial' if valid else 'invalid_response'
        else:
            statuses[log] = 'ok'
        events.extend(valid)
    # Dates have the same normalized UTC representation, so lexical sorting
    # works across both logs. Get-WinEvent supplies newest first per log.
    events.sort(key=lambda event: event['timestamp_utc'], reverse=True)
    truncated = truncated or len(events) > limit
    if all(status == 'ok' for status in statuses.values()):
        overall = 'ok'
    elif any(status in ('ok', 'partial') for status in statuses.values()):
        overall = 'partial'
    elif len(set(statuses.values())) == 1:
        overall = next(iter(statuses.values()))
    else:
        overall = 'unavailable'
    return {'status': overall, 'log_status': statuses, 'events': events[:limit],
            'truncated': truncated, 'filters': filters}
