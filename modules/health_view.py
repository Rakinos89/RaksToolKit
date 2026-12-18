"""Presentation and background-worker helpers for System Health."""
from datetime import datetime, timezone

from modules.system_health import build_health_overview, health_snapshot, software_update_check

STATUS = {'ok': ('OK', '#70c080'), 'attention': ('Attention', '#e0b66a'),
          'unknown': ('Unknown', 'gray70'), 'info': ('Info', '#8ab9e8')}
CHECK_IDS = ('disks', 'space', 'critical', 'updates', 'uptime', 'secure_boot', 'tpm', 'firmware')


def unavailable_health():
    return build_health_overview(None, None, None, None, None)


def valid_snapshot(snapshot):
    if not isinstance(snapshot, dict) or not isinstance(snapshot.get('checks'), list):
        return False
    rows = snapshot['checks']
    return (len(rows) == len(CHECK_IDS)
            and all(isinstance(row, dict) and isinstance(row.get('id'), str)
                    and isinstance(row.get('title'), str) and isinstance(row.get('detail'), str)
                    and isinstance(row.get('status'), str) and row['status'] in STATUS for row in rows)
            and {row['id'] for row in rows} == set(CHECK_IDS))


def collect_health(queue, collector=None):
    """Report one result via the UI queue; never manipulate Tk in a worker."""
    try:
        snapshot = (collector or health_snapshot)()
        if not valid_snapshot(snapshot):
            raise ValueError('Invalid health response.')
        error = False
    except Exception:
        snapshot, error = unavailable_health(), True
    queue.put(('health_result', snapshot, error))


def utc_label(value):
    try:
        parsed = datetime.fromisoformat(value.replace('Z', '+00:00'))
        if parsed.utcoffset() is None:
            return None
        return parsed.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M UTC')
    except (AttributeError, ValueError, OverflowError):
        return None


def health_display(snapshot, available_updates=None, checked_at=None):
    """Overlay only current valid cached WinGet results, never a stale worker count."""
    if not valid_snapshot(snapshot):
        snapshot = unavailable_health()
    timestamp = utc_label(checked_at)
    count = len(available_updates) if isinstance(available_updates, list) and timestamp else None
    update = software_update_check(count)
    if count is not None:
        update['detail'] += f' Checked {timestamp}.'
    rows = [update if row['id'] == 'updates' else row.copy() for row in snapshot['checks']]
    counts = {status: sum(row['status'] == status for row in rows) for status in STATUS}
    return rows, counts
