"""Presentation and worker helpers for the read-only Windows Event Viewer."""
from .event_logs import event_log_snapshot

LOG_CHOICES = {'Both logs': ('System', 'Application'),
               'System': ('System',), 'Application': ('Application',)}
SEVERITY_CHOICES = {'Problems': 'problems', 'Critical': 'critical', 'Error': 'error',
                    'Warning': 'warning', 'Information': 'information',
                    'Verbose': 'verbose', 'All levels': 'all'}
TIME_CHOICES = {'Last hour': 1, 'Last 24 hours': 24, 'Last 7 days': 168,
                'Last 30 days': 720}
LIMIT_CHOICES = {'50 events': 50, '100 events': 100, '250 events': 250, '500 events': 500}
DEFAULT_CHOICES = ('Both logs', 'Problems', 'Last 24 hours', '100 events')
PAGE_SIZE = 15
COLORS = {'Critical': '#ff8585', 'Error': '#f08080', 'Warning': '#e0b66a',
          'Information': '#8ab9e8', 'Verbose': 'gray70'}
STATUS_LABELS = {'ok': 'OK', 'partial': 'incomplete results',
                 'permission_denied': 'access denied', 'timeout': 'timed out',
                 'unavailable': 'unavailable', 'invalid_response': 'invalid response',
                 'unsupported_platform': 'Windows only'}


def query_options(choices, privacy_mode):
    log, severity, time_range, limit = choices
    return {'logs': LOG_CHOICES[log], 'severity': SEVERITY_CHOICES[severity],
            'hours': TIME_CHOICES[time_range], 'limit': LIMIT_CHOICES[limit],
            'privacy_mode': bool(privacy_mode)}


def failed_snapshot(options):
    return {'status': 'unavailable', 'events': [], 'truncated': False,
            'log_status': {log: 'unavailable' for log in options['logs']},
            'filters': options.copy()}


def collect_events(queue, options, collector=None):
    """Only publish a result; never touch Tk or write event messages to logs."""
    try:
        snapshot = (collector or event_log_snapshot)(**options)
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get('events'), list):
            snapshot = failed_snapshot(options)
    except Exception:
        snapshot = failed_snapshot(options)
    queue.put(('event_view_result', options, snapshot))


def matches_privacy(options, privacy_mode):
    return options.get('privacy_mode') is bool(privacy_mode)


def event_status(snapshot):
    count = len(snapshot.get('events', []))
    status = snapshot.get('status', 'unavailable')
    if status == 'ok':
        message = f'{count} matching event(s)' if count else 'No matching events.'
        color = 'gray70'
    else:
        message = f'{count} event(s) • {STATUS_LABELS.get(status, "unavailable")}'
        color = '#e0b66a' if status == 'partial' else '#f08080'
    if snapshot.get('truncated'):
        message += ' • Limit reached; narrow filters or increase limit.'
    failures = [f'{log}: {STATUS_LABELS.get(value, "unavailable")}'
                for log, value in snapshot.get('log_status', {}).items() if value != 'ok']
    if failures:
        message += '\n' + ' | '.join(failures)
    return message, color


def event_page(events, page):
    pages = max(1, (len(events) + PAGE_SIZE - 1) // PAGE_SIZE)
    page = max(0, min(page, pages - 1))
    return events[page * PAGE_SIZE:(page + 1) * PAGE_SIZE], page, pages


def event_timestamp(entry):
    value = entry.get('timestamp_utc') or 'Unknown time'
    if value.endswith('Z') and 'T' in value:
        return value.replace('T', ' ', 1).split('.')[0].removesuffix('Z') + ' UTC'
    return value


def event_details(entry, privacy_mode):
    message = entry.get('message')
    if privacy_mode or entry.get('message_status') == 'hidden':
        message = 'Event message hidden by Privacy Mode.'
    elif entry.get('message_status') != 'available' or not message:
        message = 'Event message unavailable.'
    elif entry.get('message_truncated'):
        message += '\n\n[Message truncated]'
    return (f"{entry.get('severity', 'Unknown')} • {entry.get('log', 'Unknown')} • "
            f"Event ID {entry.get('event_id', 'Unknown')}\n"
            f"{event_timestamp(entry)}\n"
            f"Source: {entry.get('source') or 'Unknown'}\n\n{message}")
