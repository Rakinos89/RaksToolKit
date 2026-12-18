"""Presentation and worker helpers for the read-only diagnostics page.

Kept independent of Tk so formatting and collection failures can be tested
without a GUI or native Windows hardware.
"""
from modules.system_diagnostics import diagnostics_snapshot


UNAVAILABLE = 'Unavailable'

# SMBIOS memory type identifiers (unknown codes are retained as reported).
_MEMORY_TYPES = {
    18: 'DDR', 19: 'DDR2', 20: 'DDR2 FB-DIMM', 24: 'DDR3',
    26: 'DDR4', 27: 'LPDDR', 28: 'LPDDR2', 29: 'LPDDR3',
    30: 'LPDDR4', 34: 'DDR5', 35: 'LPDDR5',
}

_SECTIONS = (
    ('os', 'Windows'),
    ('system', 'System'),
    ('motherboard', 'Motherboard'),
    ('bios', 'BIOS'),
    ('firmware', 'Firmware'),
    ('cpu', 'Processor'),
    ('memory', 'Memory'),
    ('gpu', 'Graphics'),
    ('secure_boot', 'Secure Boot'),
    ('tpm', 'Trusted Platform Module (TPM)'),
)


def _text(value):
    return UNAVAILABLE if value is None or value == '' else str(value)


def _capacity(value):
    if type(value) is not int or value <= 0:
        return UNAVAILABLE
    return f'{value / 1024**3:.2f}'.rstrip('0').rstrip('.') + ' GiB'


def _speed(value, suffix=''):
    if type(value) is not int or value <= 0:
        return UNAVAILABLE
    return f'{value}{suffix}'


def _boolean(value, yes, no):
    return yes if value is True else no if value is False else UNAVAILABLE


def _memory_type(value):
    if type(value) is not int or value in (0, 1, 2):
        return UNAVAILABLE
    return _MEMORY_TYPES.get(value, f'SMBIOS type {value}')


def _rows(key, row):
    field = lambda name: _text(row.get(name))
    if key == 'os':
        return (
            ('Edition', field('name')), ('Version', field('version')),
            ('Build', field('build')), ('Architecture', field('architecture')),
            ('Last boot (UTC)', field('last_boot_utc')),
            ('Windows-visible RAM', _capacity(row.get('visible_memory_bytes'))),
        )
    if key == 'system':
        return (('Manufacturer', field('manufacturer')), ('Model', field('model')))
    if key == 'motherboard':
        return (('Manufacturer', field('manufacturer')), ('Model', field('product')),
                ('Version', field('version')))
    if key == 'bios':
        return (('Manufacturer', field('manufacturer')), ('Version', field('version')),
                ('Release date', field('release_date')))
    if key == 'firmware':
        return (('Boot mode', field('boot_mode')),)
    if key == 'cpu':
        return (('Model', field('name')), ('Manufacturer', field('manufacturer')),
                ('Cores', field('cores')), ('Logical processors', field('logical_processors')),
                ('Reported max clock', _speed(row.get('max_clock_mhz'), ' MHz')))
    if key == 'memory':
        return (('Slot', field('slot')), ('Manufacturer (reported)', field('manufacturer')),
                ('Capacity', _capacity(row.get('capacity_bytes'))),
                ('Type', _memory_type(row.get('smbios_memory_type'))),
                ('Configured speed (reported)', _speed(row.get('configured_speed'))),
                ('Rated speed (reported)', _speed(row.get('rated_speed'))))
    if key == 'gpu':
        return (('Adapter', field('name')), ('Driver version', field('driver_version')))
    if key == 'secure_boot':
        return (('Status', _boolean(row.get('enabled'), 'Enabled', 'Disabled')),)
    if key == 'tpm':
        return (('Present', _boolean(row.get('present'), 'Yes', 'No')),
                ('Ready', _boolean(row.get('ready'), 'Yes', 'No')))
    return ()


def diagnostics_cards(snapshot):
    """Return display-ready sections, never treating absent security data as false."""
    sections = snapshot.get('sections', {})
    cards = []
    for key, title in _SECTIONS:
        section = sections.get(key, {})
        data = section.get('data', [])
        if section.get('status') != 'ok' or not data:
            reason = {
                'timeout': 'Query timed out.',
                'invalid_response': 'Windows returned invalid data.',
                'unsupported_platform': 'Supported on Windows only.',
            }.get(section.get('status'), 'Information unavailable.')
            cards.append((title, (), reason))
            continue
        groups = []
        if key == 'memory':
            capacities = [row.get('capacity_bytes') for row in data]
            if all(type(size) is int and size > 0 for size in capacities):
                groups.append(('Installed memory', (('Total reported capacity', _capacity(sum(capacities))),)))
        for index, row in enumerate(data, 1):
            heading = ''
            if key == 'memory':
                heading = f'Module {index}'
            elif len(data) > 1:
                heading = f'Device {index}'
            groups.append((heading, _rows(key, row)))
        cards.append((title, tuple(groups), None))
    return cards


def diagnostics_status(snapshot):
    status = snapshot.get('status')
    if status == 'ok':
        return 'Diagnostics updated.', '#70c080'
    if status == 'partial':
        return 'Diagnostics updated. Some information is unavailable.', '#e0b66a'
    if status == 'timeout':
        return 'The diagnostics query timed out. Try refreshing.', '#e0b66a'
    if status == 'unsupported_platform':
        return 'Diagnostics are supported on Windows only.', 'gray70'
    if status == 'invalid_response':
        return 'Windows returned an invalid diagnostics response.', '#e0b66a'
    return 'Diagnostics information unavailable. Try refreshing.', '#e0b66a'


def collect_diagnostics(events, collector=None):
    """Background worker: publish a result even when a collector fails."""
    try:
        snapshot = (collector or diagnostics_snapshot)()
        if not isinstance(snapshot, dict):
            raise ValueError('Invalid snapshot')
    except Exception:
        snapshot = {'status': 'unavailable', 'sections': {}}
    events.put(('diagnostics_result', snapshot))
