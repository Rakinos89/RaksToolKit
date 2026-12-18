"""Small GUI-independent helpers for the System Report export workflow."""
from datetime import datetime
from pathlib import Path

from modules.system_report import collect_system_report, write_system_report


_FORMATS = frozenset({'txt', 'json'})


def _format(value):
    if not isinstance(value, str) or value.lower() not in _FORMATS:
        raise ValueError('Choose TXT or JSON.')
    return value.lower()


def report_filename(format_name, *, now=None):
    """Suggest a local timestamped filename without personal identifiers."""
    kind = _format(format_name)
    now = datetime.now() if now is None else now
    return f'RaksToolKit-SystemReport-{now:%Y%m%d-%H%M%S}.{kind}'


def report_path(selection, format_name):
    """Validate the save dialog result against the selected export format."""
    kind = _format(format_name)
    if not selection:
        return None
    path = Path(selection)
    if not path.suffix:
        path = path.with_suffix('.' + kind)
    if path.suffix.lower() != '.' + kind:
        raise ValueError(f'Choose a .{kind} filename.')
    return path


def effective_report_privacy(global_privacy, selected):
    """A per-report option cannot disable enabled application privacy mode."""
    return bool(global_privacy or selected)


def export_report_worker(events, path, version, privacy_mode, overwrite=False,
                         *, update_count=None, update_checked_at=None):
    """Collect and write a fresh system report; never touch Tk in this worker."""
    try:
        options = {'privacy_mode': privacy_mode}
        if update_count is not None and update_checked_at is not None:
            options.update(update_count=update_count, update_checked_at=update_checked_at)
        report = collect_system_report(version, **options)
        write_system_report(path, report, overwrite=overwrite)
        complete = (report['diagnostics']['status'] == 'ok' and
                    report['storage']['status'] == 'ok' and
                    report.get('health', {}).get('counts', {}).get('unknown', 0) == 0)
        status = 'saved' if complete else 'saved_partial'
    except FileExistsError:
        status = 'exists'
    except PermissionError:
        status = 'permission_denied'
    except Exception:
        # Do not publish raw exception strings or selected paths into the UI.
        status = 'failed'
    events.put(('report_export_result', status))


def report_export_message(status):
    return {
        'saved': ('System report saved successfully.', '#70c080'),
        'saved_partial': ('Report saved. Some information was unavailable.', '#e0b66a'),
        'exists': ('File already exists. Choose another filename or confirm replacement.', '#e0b66a'),
        'permission_denied': ('Unable to write the report. Choose a writable location.', '#f08080'),
        'failed': ('Unable to export the report. Please try again.', '#f08080'),
    }.get(status, ('Unable to export the report. Please try again.', '#f08080'))
