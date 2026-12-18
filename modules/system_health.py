"""Read-only, evidence-based overview of selected Windows health checks.

No overall health score or automatic repairs. The software update result is
supplied by the existing WinGet workflow; this module never runs WinGet.
"""
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import math
import os
import re
import sys
import time

import psutil

from modules.disk_health import disk_health_snapshot
from modules.event_logs import event_log_snapshot
from modules.system_diagnostics import diagnostics_snapshot

GIB = 1024 ** 3
LOW_FREE_BYTES = 10 * GIB
LOW_FREE_PERCENT = 5
CRITICAL_HOURS = 24
CRITICAL_LIMIT = 100


def _check(key, title, status, detail, **data):
    return {'id': key, 'title': title, 'status': status, 'detail': detail, 'data': data}


def _mapping(value):
    return value if isinstance(value, dict) else {}


def _integer(value):
    return type(value) is int and value >= 0


def _read_disk_health(snapshot):
    title = 'Physical drive health'
    snapshot = _mapping(snapshot)
    rows = snapshot.get('disks')
    if snapshot.get('status') != 'ok' or not isinstance(rows, list) or not rows:
        return _check('disks', title, 'unknown', 'Physical drive health unavailable.')
    healthy = attention = unknown = 0
    for row in rows:
        row = _mapping(row)
        health = str(row.get('health_status') or '').strip().casefold()
        operational = {part.strip().casefold() for part in
                       str(row.get('operational_status') or '').split(',')}
        if health in ('warning', 'unhealthy') or operational.intersection(
                {'degraded', 'error', 'failed', 'predictive failure', 'lost communication',
                 'non-recoverable error'}):
            attention += 1
        elif health == 'healthy' and operational <= {'ok', 'online'}:
            healthy += 1
        else:
            unknown += 1
    details = f'{healthy} reported healthy, {attention} need attention, {unknown} unknown.'
    status = 'attention' if attention else 'unknown' if unknown else 'ok'
    return _check('disks', title, status, details + ' Based on reported device status.',
                  healthy=healthy, attention=attention, unknown=unknown, total=len(rows))


def _read_space(space):
    space = _mapping(space)
    total, free = space.get('total'), space.get('free')
    title = 'Windows system drive space'
    if not _integer(total) or not _integer(free) or total == 0 or free > total:
        return _check('space', title, 'unknown', 'System drive free space unavailable.')
    free_percent = free / total * 100
    low = free <= LOW_FREE_BYTES or free_percent <= LOW_FREE_PERCENT
    detail = f'{free / GIB:.1f} GiB free of {total / GIB:.1f} GiB ({free_percent:.1f}%).'
    if low:
        detail += ' Low free space (10 GiB or 5% threshold).'
    return _check('space', title, 'attention' if low else 'ok', detail,
                  total_bytes=total, free_bytes=free, free_percent=round(free_percent, 2))


def _read_critical(snapshot):
    snapshot = _mapping(snapshot)
    title = 'Recent critical Windows events'
    statuses = _mapping(snapshot.get('log_status'))
    filters = _mapping(snapshot.get('filters'))
    rows = snapshot.get('events')
    if (snapshot.get('status') not in ('ok', 'partial') or not isinstance(rows, list)
            or len(rows) > CRITICAL_LIMIT or filters.get('severity') != 'critical'
            or filters.get('hours') != CRITICAL_HOURS or filters.get('limit') != CRITICAL_LIMIT
            or filters.get('privacy_mode') is not True
            or filters.get('logs') != ['System', 'Application']
            or any(not isinstance(row, dict) or type(row.get('level')) is not int
                   or row['level'] != 1 or row.get('log') not in ('System', 'Application')
                   for row in rows)):
        return _check('critical', title, 'unknown', 'Critical event query unavailable.')
    complete = (snapshot['status'] == 'ok' and
                all(statuses.get(log) == 'ok' for log in ('System', 'Application')))
    count = len(rows)
    truncated = snapshot.get('truncated') is True
    if count:
        detail = f'{"At least " if truncated else ""}{count} critical event(s) in the past 24 hours.'
        if not complete:
            detail += ' Some logs were unavailable or incomplete.'
        detail += ' Review in Event Viewer; historical events do not prove a current fault.'
        status = 'attention'
    elif complete and not truncated:
        detail, status = 'No critical events returned from System or Application in the past 24 hours.', 'ok'
    else:
        detail, status = 'No critical events returned, but results are incomplete.', 'unknown'
    return _check('critical', title, status, detail, count=count,
                  complete=complete, truncated=truncated, hours=CRITICAL_HOURS)


def software_update_check(count):
    title = 'Software updates (WinGet)'
    if not _integer(count):
        return _check('updates', title, 'unknown',
                      'Not checked. Run Check for Updates in Maintenance.')
    if count:
        detail = f'{count} available update(s) in the last successful WinGet check.'
    else:
        detail = 'No updates found in the last successful WinGet check.'
    return _check('updates', title, 'attention' if count else 'ok', detail,
                  count=count, source='last_successful_winget_check')


def _read_uptime(seconds):
    title = 'Windows uptime'
    if not _integer(seconds):
        return _check('uptime', title, 'unknown', 'Uptime unavailable.')
    days, remainder = divmod(seconds, 86400)
    hours, remainder = divmod(remainder, 3600)
    minutes = remainder // 60
    return _check('uptime', title, 'info', f'{days}d {hours}h {minutes}m since reported boot.',
                  seconds=seconds)


def _section(diagnostics, name):
    section = _mapping(_mapping(_mapping(diagnostics).get('sections')).get(name))
    rows = section.get('data')
    if section.get('status') == 'ok' and isinstance(rows, list) and len(rows) == 1:
        return _mapping(rows[0])
    return {}


def _read_security(diagnostics):
    secure = _section(diagnostics, 'secure_boot').get('enabled')
    if secure is True:
        secure_check = _check('secure_boot', 'Secure Boot', 'ok', 'Reported enabled.', enabled=True)
    elif secure is False:
        secure_check = _check('secure_boot', 'Secure Boot', 'attention', 'Reported disabled.', enabled=False)
    else:
        secure_check = _check('secure_boot', 'Secure Boot', 'unknown',
                              'Status unavailable; administrator access may be required.')
    tpm = _section(diagnostics, 'tpm')
    present, ready = tpm.get('present'), tpm.get('ready')
    if present is True and ready is True:
        tpm_check = _check('tpm', 'Trusted Platform Module (TPM)', 'ok', 'Reported present and ready.',
                           present=True, ready=True)
    elif present is True and ready is False:
        tpm_check = _check('tpm', 'Trusted Platform Module (TPM)', 'attention',
                           'Reported present but not ready.', present=True, ready=False)
    elif present is False and ready is not True:
        tpm_check = _check('tpm', 'Trusted Platform Module (TPM)', 'info',
                           'TPM not reported as present.', present=False)
    else:
        tpm_check = _check('tpm', 'Trusted Platform Module (TPM)', 'unknown',
                           'Status unavailable or incomplete; administrator access may be required.')
    mode = _section(diagnostics, 'firmware').get('boot_mode')
    if mode in ('UEFI', 'Legacy BIOS'):
        firmware = _check('firmware', 'Firmware boot mode', 'info', mode, mode=mode)
    else:
        firmware = _check('firmware', 'Firmware boot mode', 'unknown', 'Boot mode unavailable.')
    return [secure_check, tpm_check, firmware]


def build_health_overview(disks, space, critical, diagnostics, uptime_seconds, update_count=None):
    """Pure mapping of observations to independent checks. Unknown is never OK."""
    checks = [_read_disk_health(disks), _read_space(space), _read_critical(critical),
              software_update_check(update_count), _read_uptime(uptime_seconds),
              *_read_security(diagnostics)]
    counts = {status: sum(check['status'] == status for check in checks)
              for status in ('ok', 'attention', 'unknown', 'info')}
    return {'checks': checks, 'counts': counts,
            'generated_at_utc': datetime.now(timezone.utc).isoformat(timespec='seconds')}


def _system_space():
    drive = os.environ.get('SystemDrive', '')
    if not re.fullmatch(r'[A-Za-z]:', drive):
        return None
    usage = psutil.disk_usage(drive + '\\')
    return {'total': usage.total, 'free': usage.free}


def _uptime():
    elapsed = time.time() - psutil.boot_time()
    return int(elapsed) if math.isfinite(elapsed) and elapsed >= 0 else None


def _safe(collector):
    try:
        return collector()
    except Exception:
        return None


def collect_health_inputs(*, disk_collector=None, diagnostics_collector=None):
    """Collect each source once, sharing hardware results with report exports."""
    disk_collector = disk_collector or disk_health_snapshot
    diagnostics_collector = diagnostics_collector or diagnostics_snapshot
    windows = sys.platform == 'win32'
    collectors = (
        disk_collector,
        _system_space if windows else lambda: None,
        (lambda: event_log_snapshot(logs=('System', 'Application'),
                 severity='critical', hours=CRITICAL_HOURS,
                 limit=CRITICAL_LIMIT, privacy_mode=True)) if windows else lambda: None,
        diagnostics_collector,
        _uptime if windows else lambda: None,
    )
    with ThreadPoolExecutor(max_workers=5) as pool:
        futures = [pool.submit(_safe, collector) for collector in collectors]
        return tuple(future.result() for future in futures)


def health_snapshot(*, update_count=None):
    """Collect independently in parallel; call outside the GUI thread."""
    if sys.platform != 'win32':
        return build_health_overview(None, None, None, None, None, update_count)
    disks, space, critical, diagnostics, uptime = collect_health_inputs()
    return build_health_overview(disks, space, critical, diagnostics, uptime, update_count)
