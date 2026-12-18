"""Export the loaded Event Viewer snapshot locally, with explicit privacy controls."""
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import tempfile
import unicodedata

from modules.event_logs import LOGS, SEVERITIES, LEVEL_NAMES, MAX_HOURS, MAX_EVENTS, MAX_MESSAGE_CHARS
from modules.event_view import STATUS_LABELS, event_details
from modules.privacy import redact
from modules.report_export import report_path


def event_export_filename(format_name, *, now=None):
    if format_name not in ('txt', 'json'):
        raise ValueError('Choose TXT or JSON.')
    now = datetime.now() if now is None else now
    return f'RaksToolKit-EventLog-{now:%Y%m%d-%H%M%S}.{format_name}'


def event_export_path(selection, format_name):
    return report_path(selection, format_name)


def _filters(snapshot):
    filters = snapshot.get('filters')
    if not isinstance(filters, dict):
        raise ValueError('Missing query filters.')
    logs = filters.get('logs')
    severity, hours, limit = (filters.get(key) for key in ('severity', 'hours', 'limit'))
    privacy = filters.get('privacy_mode')
    if (not isinstance(logs, (tuple, list)) or not logs or
            any(log not in LOGS for log in logs) or len(set(logs)) != len(logs)
            or not isinstance(severity, str) or severity not in SEVERITIES
            or type(hours) is not int or not 1 <= hours <= MAX_HOURS
            or type(limit) is not int or not 1 <= limit <= MAX_EVENTS
            or type(privacy) is not bool):
        raise ValueError('Invalid event filters.')
    return {'logs': list(logs), 'severity': severity, 'hours': hours,
            'limit': limit, 'privacy_mode': privacy}


def can_export_events(snapshot, options):
    """Only export completed results matching the current applied filters."""
    if not isinstance(snapshot, dict) or snapshot.get('status') not in ('ok', 'partial'):
        return False
    try:
        filters = _filters(snapshot)
        return (filters == _filters({'filters': options})
                and isinstance(snapshot.get('events'), list)
                and len(snapshot['events']) <= filters['limit'])
    except (ValueError, TypeError):
        return False


def effective_event_privacy(global_privacy, include_messages, snapshot):
    """An opt-in cannot bypass global privacy or a previously private query."""
    return bool(global_privacy or not include_messages or _filters(snapshot)['privacy_mode'])


def _text(value, limit, multiline=False):
    if not isinstance(value, str):
        return None
    value = value.replace('\r\n', '\n').replace('\r', '\n')
    value = ''.join(c if multiline and c in '\n\t' else
                    ' ' if unicodedata.category(c).startswith('C') else c
                    for c in value[:limit]).strip()
    return value or None


def _utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    if not isinstance(value, datetime) or value.utcoffset() is None:
        raise ValueError('Missing timezone-aware timestamp.')
    return value.astimezone(timezone.utc).isoformat(timespec='microseconds').replace('+00:00', 'Z')


def build_event_report(snapshot, app_version, *, privacy_mode=True, generated_at=None):
    """Create an allowlisted export from the existing result, without re-querying Windows."""
    if type(privacy_mode) is not bool:
        raise TypeError('privacy_mode must be a boolean')
    filters = _filters(snapshot)
    if not can_export_events(snapshot, filters):
        raise ValueError('No completed event query to export.')
    privacy = privacy_mode or filters['privacy_mode']
    statuses = snapshot.get('log_status')
    if not isinstance(statuses, dict):
        raise ValueError('Missing log status.')
    log_status = {}
    for log in filters['logs']:
        status = statuses.get(log)
        if status not in STATUS_LABELS:
            raise ValueError('Invalid log status.')
        log_status[log] = status
    events = []
    for entry in snapshot['events']:
        if not isinstance(entry, dict):
            raise ValueError('Invalid event.')
        event_id, level, log = (entry.get(key) for key in ('event_id', 'level', 'log'))
        if (type(event_id) is not int or not 0 <= event_id <= 65535
                or (level is not None and (type(level) is not int or not 0 <= level <= 255))
                or log not in filters['logs']
                or (SEVERITIES[filters['severity']] and level not in SEVERITIES[filters['severity']])):
            raise ValueError('Invalid event fields.')
        source = _text(entry.get('source'), 512)
        message = None
        message_status = 'hidden' if privacy or entry.get('message_status') == 'hidden' else 'unavailable'
        truncated = False
        if not privacy and entry.get('message_status') == 'available':
            raw = entry.get('message')
            message = _text(raw, MAX_MESSAGE_CHARS, multiline=True)
            if message:
                message_status = 'available'
                truncated = entry.get('message_truncated') is True or len(raw) > MAX_MESSAGE_CHARS
        events.append({'timestamp_utc': _utc(entry.get('timestamp_utc')), 'log': log,
                       'event_id': event_id, 'level': level,
                       'severity': LEVEL_NAMES.get(level, 'Unknown'),
                       'source': redact(source, privacy) if source else None,
                       'message': message, 'message_status': message_status,
                       'message_truncated': truncated})
    return {'schema_version': 1, 'app_version': _text(app_version, 80) or 'Unknown',
            'generated_at_utc': _utc(generated_at or datetime.now(timezone.utc)),
            'snapshot_loaded_at_utc': (_utc(snapshot['loaded_at_utc'])
                                       if snapshot.get('loaded_at_utc') else None),
            'privacy_mode': privacy, 'filters': filters,
            'status': snapshot['status'], 'log_status': log_status,
            'truncated': snapshot.get('truncated') is True,
            'event_count': len(events), 'events': events}


def format_event_report(report):
    filters = report['filters']
    lines = ['RaksToolKit - Windows Event Log Report', '=' * 50,
             f"Application version: {report['app_version']}",
             f"Generated (UTC): {report['generated_at_utc']}",
             f"Snapshot loaded (UTC): {report['snapshot_loaded_at_utc'] or 'Unknown'}",
             f"Privacy-filtered export: {'Yes' if report['privacy_mode'] else 'No'}",
             'Review before sharing: event sources and messages may identify a system.',
             f"Logs: {', '.join(filters['logs'])}",
             f"Severity filter: {filters['severity']}",
             f"Time range: {filters['hours']} hours",
             f"Result limit: {filters['limit']}",
             f"Query status: {report['status']}",
             f"Events exported: {report['event_count']}",
             f"More matching events than limit: {'Yes' if report['truncated'] else 'No'}"]
    lines.extend(f'{log}: {status}' for log, status in report['log_status'].items())
    if not report['events']:
        lines.extend(('', 'No matching events returned.'))
    for index, event in enumerate(report['events'], 1):
        lines.extend(('', f'Event {index}', '-' * 30,
                      f"Exact timestamp (UTC): {event['timestamp_utc']}",
                      event_details(event, report['privacy_mode'])))
    return '\n'.join(lines) + '\n'


def write_event_report(path, report, *, overwrite=False):
    """Exclusive creation by default; stage confirmed replacements alongside the target."""
    if type(overwrite) is not bool:
        raise TypeError('overwrite must be a boolean')
    path = Path(path)
    if path.suffix.lower() == '.txt':
        content = format_event_report(report)
    elif path.suffix.lower() == '.json':
        content = json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + '\n'
    else:
        raise ValueError('Choose a .txt or .json file.')
    if not overwrite:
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
                                             dir=path.parent, prefix='.rtk-events-',
                                             suffix='.tmp', delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(content)
            os.replace(temporary, path)
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)
    return path


def export_event_worker(queue, path, snapshot, version, privacy_mode, overwrite=False):
    try:
        report = build_event_report(snapshot, version, privacy_mode=privacy_mode)
        write_event_report(path, report, overwrite=overwrite)
        if report['status'] != 'ok' or report['truncated']:
            status = 'saved_limited'
        else:
            status = 'saved'
    except FileExistsError:
        status = 'exists'
    except PermissionError:
        status = 'permission_denied'
    except Exception:
        status = 'failed'
    queue.put(('event_export_result', status))


def event_export_message(status):
    return {
        'saved': ('Event report saved successfully.', '#70c080'),
        'saved_limited': ('Event report saved. Results are limited or incomplete.', '#e0b66a'),
        'exists': ('File already exists. Choose another filename or confirm replacement.', '#e0b66a'),
        'permission_denied': ('Unable to write the report. Choose a writable location.', '#f08080'),
        'failed': ('Unable to export events. Please try again.', '#f08080'),
    }.get(status, ('Unable to export events. Please try again.', '#f08080'))
