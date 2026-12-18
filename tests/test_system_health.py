import os
import unittest
from unittest.mock import patch, Mock

from modules import system_health as health


class SystemHealthTests(unittest.TestCase):
    def setUp(self):
        self.disks = {'status': 'ok', 'disks': [{'health_status': 'Healthy',
                                                'operational_status': 'OK'}]}
        self.space = {'total': 500 * health.GIB, 'free': 100 * health.GIB}
        self.critical = {'status': 'ok', 'events': [], 'truncated': False,
                         'log_status': {'System': 'ok', 'Application': 'ok'},
                         'filters': {'logs': ['System', 'Application'],
                                     'severity': 'critical', 'hours': 24,
                                     'limit': 100, 'privacy_mode': True}}
        self.diagnostics = {'status': 'ok', 'sections': {
            'secure_boot': {'status': 'ok', 'data': [{'enabled': True}]},
            'tpm': {'status': 'ok', 'data': [{'present': True, 'ready': True}]},
            'firmware': {'status': 'ok', 'data': [{'boot_mode': 'UEFI'}]}}}

    def overview(self, updates=0, uptime=90061):
        return health.build_health_overview(self.disks, self.space, self.critical,
                                            self.diagnostics, uptime, updates)

    def check(self, key, **kwargs):
        return next(c for c in self.overview(**kwargs)['checks'] if c['id'] == key)

    def test_complete_overview(self):
        result = self.overview()
        self.assertEqual(len(result['checks']), 8)
        self.assertEqual(result['counts'], {'ok': 6, 'attention': 0, 'unknown': 0, 'info': 2})
        self.assertIn('generated_at_utc', result)

    def test_missing_data_never_success(self):
        result = health.build_health_overview(None, None, None, None, None)
        self.assertEqual(result['counts']['unknown'], 8)
        self.assertEqual(result['counts']['ok'], 0)

    def test_disk_warning_takes_precedence(self):
        self.disks['disks'] += [{'health_status': 'Warning'}, {}]
        check = self.check('disks')
        self.assertEqual(check['status'], 'attention')
        self.assertEqual(check['data'], {'healthy': 1, 'attention': 1, 'unknown': 1, 'total': 3})

    def test_operational_failure(self):
        self.disks['disks'][0]['operational_status'] = 'OK, Degraded'
        self.assertEqual(self.check('disks')['status'], 'attention')

    def test_missing_operational_status(self):
        self.disks['disks'][0]['operational_status'] = None
        self.assertEqual(self.check('disks')['status'], 'unknown')

    def test_empty_disk_list(self):
        self.disks['disks'] = []
        self.assertEqual(self.check('disks')['status'], 'unknown')

    def test_disk_collection_failed(self):
        self.disks['status'] = 'timeout'
        self.assertEqual(self.check('disks')['status'], 'unknown')

    def test_space_threshold_bytes(self):
        self.space = {'total': 50 * health.GIB, 'free': 10 * health.GIB}
        self.assertEqual(self.check('space')['status'], 'attention')

    def test_space_threshold_percent(self):
        self.space = {'total': 1000 * health.GIB, 'free': 50 * health.GIB}
        self.assertEqual(self.check('space')['status'], 'attention')

    def test_space_zero_valid(self):
        self.space['free'] = 0
        self.assertEqual(self.check('space')['status'], 'attention')

    def test_invalid_space(self):
        for space in ({'total': 0, 'free': 0}, {'total': 10, 'free': 11},
                      {'total': True, 'free': 0}, {'total': 10, 'free': -1}):
            self.space = space
            self.assertEqual(self.check('space')['status'], 'unknown')

    def test_critical_found(self):
        self.critical['events'] = [{'level': 1, 'log': 'System', 'message': 'sensitive'}]
        self.assertEqual(self.check('critical')['status'], 'attention')
        self.assertNotIn('sensitive', str(self.overview()))

    def test_critical_partial_with_findings(self):
        self.critical.update(status='partial', events=[{'level': 1, 'log': 'System'}])
        self.critical['log_status']['Application'] = 'permission_denied'
        check = self.check('critical')
        self.assertEqual(check['status'], 'attention')
        self.assertFalse(check['data']['complete'])

    def test_critical_partial_no_findings(self):
        self.critical['status'] = 'partial'
        self.assertEqual(self.check('critical')['status'], 'unknown')

    def test_critical_missing_log(self):
        self.critical['log_status'].pop('Application')
        self.assertEqual(self.check('critical')['status'], 'unknown')

    def test_critical_limit(self):
        self.critical.update(events=[{'level': 1, 'log': 'System'}] * 100, truncated=True)
        self.assertIn('At least 100', self.check('critical')['detail'])

    def test_critical_filter_mismatch(self):
        self.critical['filters']['severity'] = 'error'
        self.assertEqual(self.check('critical')['status'], 'unknown')

    def test_critical_invalid_event(self):
        self.critical['events'] = [{'level': True, 'log': 'System'}]
        self.assertEqual(self.check('critical')['status'], 'unknown')

    def test_updates_not_checked(self):
        self.assertEqual(self.check('updates', updates=None)['status'], 'unknown')
        self.assertEqual(self.check('updates', updates=True)['status'], 'unknown')

    def test_updates_cached_count(self):
        self.assertEqual(self.check('updates', updates=3)['status'], 'attention')
        self.assertEqual(self.check('updates', updates=0)['status'], 'ok')
        self.assertIn('last successful', self.check('updates', updates=3)['detail'])

    def test_uptime_is_informational(self):
        self.assertEqual(self.check('uptime')['status'], 'info')
        self.assertIn('1d 1h 1m', self.check('uptime')['detail'])
        self.assertEqual(self.check('uptime', uptime=-1)['status'], 'unknown')

    def test_secure_boot_disabled_distinct_from_unknown(self):
        self.diagnostics['sections']['secure_boot']['data'][0]['enabled'] = False
        self.assertEqual(self.check('secure_boot')['status'], 'attention')
        self.diagnostics['sections']['secure_boot']['status'] = 'unavailable'
        self.assertEqual(self.check('secure_boot')['status'], 'unknown')

    def test_tpm_states(self):
        row = self.diagnostics['sections']['tpm']['data'][0]
        row['ready'] = False
        self.assertEqual(self.check('tpm')['status'], 'attention')
        row['present'] = False
        self.assertEqual(self.check('tpm')['status'], 'info')
        row['ready'] = True
        self.assertEqual(self.check('tpm')['status'], 'unknown')

    def test_firmware_legacy_informational(self):
        self.diagnostics['sections']['firmware']['data'][0]['boot_mode'] = 'Legacy BIOS'
        self.assertEqual(self.check('firmware')['status'], 'info')

    def test_system_drive_validation(self):
        with patch.dict(os.environ, {'SystemDrive': 'C:'}):
            with patch.object(health.psutil, 'disk_usage', return_value=Mock(total=100, free=50)) as usage:
                self.assertEqual(health._system_space(), {'total': 100, 'free': 50})
                usage.assert_called_once_with('C:\\')
        with patch.dict(os.environ, {'SystemDrive': '\\\\server\\share'}):
            with patch.object(health.psutil, 'disk_usage') as usage:
                self.assertIsNone(health._system_space())
                usage.assert_not_called()

    def test_uptime_clock_error(self):
        with patch.object(health.time, 'time', return_value=100), patch.object(
                health.psutil, 'boot_time', return_value=101):
            self.assertIsNone(health._uptime())

    def test_live_collection_isolated_and_private(self):
        with patch.object(health.sys, 'platform', 'win32'), patch.object(
                health, 'disk_health_snapshot', side_effect=RuntimeError('sensitive')), patch.object(
                health, '_system_space', return_value=self.space), patch.object(
                health, 'event_log_snapshot', return_value=self.critical) as query, patch.object(
                health, 'diagnostics_snapshot', return_value=self.diagnostics), patch.object(
                health, '_uptime', return_value=10):
            result = health.health_snapshot(update_count=2)
        query.assert_called_once_with(logs=('System', 'Application'), severity='critical',
                                      hours=24, limit=100, privacy_mode=True)
        self.assertEqual(result['counts'], {'ok': 4, 'attention': 1, 'unknown': 1, 'info': 2})
        self.assertNotIn('sensitive', str(result))

    def test_unsupported_platform(self):
        with patch.object(health.sys, 'platform', 'linux'), patch.object(
                health, 'disk_health_snapshot') as collector:
            result = health.health_snapshot()
        collector.assert_not_called()
        self.assertEqual(result['counts']['unknown'], 8)
