"""Integration tests for the unified health and hardware report."""
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch

from modules import system_health, system_report, report_export


class HealthReportTests(unittest.TestCase):
    def setUp(self):
        self.disks = {'status': 'ok', 'disks': [{'health_status': 'Healthy',
                      'operational_status': 'OK', 'model': 'Example SSD'}]}
        self.diagnostics = {'status': 'partial', 'sections': {
            'secure_boot': {'status': 'ok', 'data': [{'enabled': True}]},
            'tpm': {'status': 'ok', 'data': [{'present': True, 'ready': True}]},
            'firmware': {'status': 'ok', 'data': [{'boot_mode': 'UEFI'}]}}}
        self.space = {'total': 500 * system_health.GIB, 'free': 100 * system_health.GIB}
        self.critical = {'status': 'ok', 'events': [{'level': 1, 'log': 'System',
                          'message': 'PRIVATE EVENT MESSAGE', 'source': 'PRIVATE SOURCE'}],
                         'truncated': False, 'log_status': {'System': 'ok', 'Application': 'ok'},
                         'filters': {'logs': ['System', 'Application'], 'severity': 'critical',
                                     'hours': 24, 'limit': 100, 'privacy_mode': True}}
        self.now = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)
        self.checked = '2026-12-18T02:25:00Z'

    def build(self, privacy_mode=True, update_count=3, update_checked_at='2026-12-18T02:25:00Z'):
        return system_report.build_system_report(
            self.diagnostics, self.disks, '1.3.0-dev', privacy_mode=privacy_mode,
            generated_at=self.now, space=self.space, critical=self.critical, uptime_seconds=60,
            update_count=update_count, update_checked_at=update_checked_at)

    def test_all_eight_checks(self):
        report = self.build()
        self.assertEqual(len(report['health']['checks']), 8)
        self.assertEqual(report['health']['counts'],
                         {'ok': 4, 'attention': 2, 'unknown': 0, 'info': 2})

    def test_shared_timestamp_and_compatible_schema(self):
        report = self.build()
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['generated_at_utc'], report['health']['generated_at_utc'])
        self.assertEqual(report['storage']['disks'][0]['model'], 'Example SSD')
        self.assertIn('sections', report['diagnostics'])

    def test_update_count_has_timestamp(self):
        report = self.build()
        check = next(c for c in report['health']['checks'] if c['id'] == 'updates')
        self.assertEqual(check['data']['count'], 3)
        self.assertEqual(check['data']['checked_at_utc'], self.checked)

    def test_unverified_cached_update_is_unknown(self):
        for count, timestamp in ((3, None), (0, 'bad'), (True, self.checked),
                                 (2, '2026-12-18T02:25:00')):
            report = self.build(update_count=count, update_checked_at=timestamp)
            check = next(c for c in report['health']['checks'] if c['id'] == 'updates')
            self.assertEqual(check['status'], 'unknown')
            self.assertEqual(check['data'], {})

    def test_zero_updates_with_valid_timestamp(self):
        report = self.build(update_count=0)
        check = next(c for c in report['health']['checks'] if c['id'] == 'updates')
        self.assertEqual(check['status'], 'ok')
        self.assertEqual(check['data']['count'], 0)

    def test_events_are_never_exported_even_with_privacy_off(self):
        for privacy in (True, False):
            report = self.build(privacy)
            for output in (json.dumps(report), system_report.format_text_report(report)):
                self.assertNotIn('PRIVATE EVENT MESSAGE', output)
                self.assertNotIn('PRIVATE SOURCE', output)
                self.assertIn('critical event(s)', output)

    def test_text_overview_and_existing_content(self):
        text = system_report.format_text_report(self.build())
        self.assertIn('System Health Overview', text)
        self.assertIn('OK: 4 | Attention: 2 | Unknown: 0 | Info: 2', text)
        self.assertIn('[Attention] Recent critical Windows events', text)
        self.assertIn('Example SSD', text)
        self.assertIn(self.checked, text)

    def test_unavailable_inputs_do_not_remove_report(self):
        report = system_report.build_system_report(None, None, '1.3.0-dev')
        self.assertEqual(report['health']['counts']['unknown'], 8)
        self.assertEqual(report['storage']['status'], 'unavailable')

    def test_shared_hardware_queries_once_and_private_events(self):
        with patch.object(system_health.sys, 'platform', 'win32'), patch.object(
                system_report, 'disk_health_snapshot', return_value=self.disks) as disk, patch.object(
                system_report, 'diagnostics_snapshot', return_value=self.diagnostics) as diag, patch.object(
                system_health, '_system_space', return_value=self.space), patch.object(
                system_health, '_uptime', return_value=60), patch.object(
                system_health, 'event_log_snapshot', return_value=self.critical) as query:
            report = system_report.collect_system_report('1.3.0-dev', privacy_mode=False,
                        update_count=3, update_checked_at=self.checked)
        disk.assert_called_once_with()
        diag.assert_called_once_with()
        query.assert_called_once_with(logs=('System', 'Application'), severity='critical',
                                      hours=24, limit=100, privacy_mode=True)
        self.assertEqual(report['health']['counts']['attention'], 2)

    def test_auxiliary_failure_keeps_hardware(self):
        with patch.object(system_health.sys, 'platform', 'win32'), patch.object(
                system_report, 'disk_health_snapshot', return_value=self.disks), patch.object(
                system_report, 'diagnostics_snapshot', return_value=self.diagnostics), patch.object(
                system_health, '_system_space', side_effect=OSError('private path')), patch.object(
                system_health, '_uptime', return_value=60), patch.object(
                system_health, 'event_log_snapshot', side_effect=RuntimeError('private message')):
            report = system_report.collect_system_report('1.3.0-dev')
        self.assertEqual(report['storage']['status'], 'ok')
        self.assertEqual(report['health']['counts']['unknown'], 3)
        self.assertNotIn('private', json.dumps(report))

    def test_worker_passes_cached_context_and_partial_status(self):
        events = queue.Queue()
        report = self.build()
        # Isolate health partial status from the hardware statuses.
        report['diagnostics']['status'] = 'ok'
        report['health']['counts']['unknown'] = 1
        with patch.object(report_export, 'collect_system_report', return_value=report) as collect, patch.object(
                report_export, 'write_system_report') as write:
            report_export.export_report_worker(events, 'report.json', '1.3.0-dev', True,
                                                update_count=3, update_checked_at=self.checked)
        collect.assert_called_once_with('1.3.0-dev', privacy_mode=True, update_count=3,
                                        update_checked_at=self.checked)
        write.assert_called_once()
        self.assertEqual(events.get_nowait(), ('report_export_result', 'saved_partial'))

    def test_both_formats_save_health(self):
        report = self.build()
        with tempfile.TemporaryDirectory() as folder:
            txt, js = Path(folder) / 'report.txt', Path(folder) / 'report.json'
            system_report.write_system_report(txt, report)
            system_report.write_system_report(js, report)
            self.assertIn('System Health Overview', txt.read_text(encoding='utf-8'))
            self.assertEqual(json.loads(js.read_text(encoding='utf-8'))['health'], report['health'])
