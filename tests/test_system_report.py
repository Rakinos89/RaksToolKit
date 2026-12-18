"""Report schema, privacy, formatting, collection and file writing tests."""
from datetime import datetime, timezone, timedelta
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from modules import system_report as reports


def section(*rows):
    return {'status': 'ok', 'data': list(rows)}


class SystemReportTests(unittest.TestCase):
    def setUp(self):
        self.diagnostics = {'status': 'partial', 'sections': {
            'os': section({'name': 'Windows 11 Pro', 'visible_memory_bytes': 32 * 1024**3}),
            'cpu': section({'name': 'Test CPU', 'cores': 8, 'logical_processors': 16}),
            'memory': section({'capacity_bytes': 16 * 1024**3, 'smbios_memory_type': 26},
                              {'capacity_bytes': 16 * 1024**3, 'smbios_memory_type': 26}),
            'secure_boot': section({'enabled': False}),
            'tpm': {'status': 'unavailable', 'data': []},
        }}
        self.storage = {'status': 'ok', 'disks': [
            {'model': 'Example SSD', 'size_bytes': 1024**4,
             'health_status': 'Healthy', 'wear_percent': 0,
             'read_errors_total': 0, 'temperature_c': None,
             'reliability_status': 'available', 'device_id': 'SECRET-ID'}
        ]}
        self.when = datetime(2026, 12, 18, 2, 0, tzinfo=timezone(timedelta(hours=1)))

    def build(self, privacy_mode=True):
        return reports.build_system_report(self.diagnostics, self.storage, '1.3.0-dev',
                                           privacy_mode=privacy_mode, generated_at=self.when)

    def test_metadata_and_timestamp(self):
        report = self.build()
        self.assertEqual(report['schema_version'], 1)
        self.assertEqual(report['app_version'], '1.3.0-dev')
        self.assertEqual(report['generated_at_utc'], '2026-12-18T01:00:00Z')
        self.assertIs(report['privacy_mode'], True)
        self.assertEqual(report['diagnostics']['status'], 'partial')

    def test_false_zero_and_none_remain_distinct(self):
        report = self.build()
        self.assertIs(report['diagnostics']['sections']['secure_boot']['data'][0]['enabled'], False)
        drive = report['storage']['disks'][0]
        self.assertEqual(drive['wear_percent'], 0)
        self.assertEqual(drive['read_errors_total'], 0)
        self.assertIsNone(drive['temperature_c'])
        self.assertEqual(report['diagnostics']['sections']['tpm']['status'], 'unavailable')

    def test_allowlist_even_with_privacy_off(self):
        self.diagnostics['sections']['cpu']['data'][0]['serial_number'] = 'SECRET'
        self.diagnostics['sections']['network'] = section({'ip': 'SECRET'})
        self.storage['disks'][0]['serial_number'] = 'SECRET'
        self.storage['error'] = 'SECRET'
        json_data = json.dumps(self.build(False))
        self.assertNotIn('SECRET', json_data)

    def test_privacy_redacts_known_names_and_ipv4(self):
        self.diagnostics['sections']['system'] = section({'model': 'PRIVATEHOST by TestUser 192.168.1.12'})
        self.storage['disks'][0]['model'] = 'PRIVATEHOST SSD'
        with patch('modules.privacy.platform.node', return_value='PRIVATEHOST'), \
             patch('modules.privacy.getpass.getuser', return_value='TestUser'):
            report = self.build(True)
            unmasked = self.build(False)
        for output in (json.dumps(report), reports.format_text_report(report)):
            for secret in ('PRIVATEHOST', 'TestUser', '192.168.1.12'):
                self.assertNotIn(secret, output)
        self.assertIn('PRIVATEHOST', json.dumps(unmasked))

    def test_control_whitespace_normalized(self):
        self.storage['disks'][0]['model'] = 'Example\r\nUnexpected\tHeading\x00\x1b'
        self.assertEqual(self.build()['storage']['disks'][0]['model'], 'Example Unexpected Heading')

    def test_format_text(self):
        text = reports.format_text_report(self.build())
        for part in ('32 GiB', 'DDR4', 'Disabled', 'Information unavailable.',
                     'Example SSD', '1024.00 GiB', 'Reported wear: 0%',
                     'Temperature: Unavailable'):
            self.assertIn(part, text)

    def test_failed_storage_does_not_remove_diagnostics(self):
        self.storage = {'status': 'timeout', 'disks': [{'model': 'ignored'}]}
        report = self.build()
        self.assertEqual(report['storage'], {'status': 'timeout', 'disks': []})
        self.assertIn('Test CPU', reports.format_text_report(report))

    def test_bad_rows_are_not_exported(self):
        self.storage['disks'].append('bad')
        self.diagnostics['sections']['cpu'] = section('bad')
        report = self.build()
        self.assertEqual(report['storage']['status'], 'invalid_response')
        self.assertEqual(report['diagnostics']['sections']['cpu']['status'], 'invalid_response')

    def test_collection_recovers_independently(self):
        with patch.object(reports, 'diagnostics_snapshot', side_effect=OSError('secret')), \
             patch.object(reports, 'disk_health_snapshot', return_value=self.storage) as disk:
            report = reports.collect_system_report('1.3.0-dev')
        disk.assert_called_once()
        self.assertEqual(report['diagnostics']['status'], 'unavailable')
        self.assertEqual(report['storage']['status'], 'ok')
        self.assertNotIn('secret', json.dumps(report))

    def test_write_txt_and_json(self):
        report = self.build()
        with tempfile.TemporaryDirectory() as folder:
            txt = Path(folder) / 'report.txt'
            js = Path(folder) / 'report.JSON'
            self.assertEqual(reports.write_system_report(txt, report), txt)
            self.assertEqual(reports.write_system_report(js, report), js)
            self.assertIn('RaksToolKit - System Report', txt.read_text(encoding='utf-8'))
            self.assertEqual(json.loads(js.read_text(encoding='utf-8')), report)

    def test_never_overwrite_unless_explicit(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.txt'
            path.write_text('existing', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                reports.write_system_report(path, self.build())
            self.assertEqual(path.read_text(encoding='utf-8'), 'existing')
            reports.write_system_report(path, self.build(), overwrite=True)
            self.assertIn('System Report', path.read_text(encoding='utf-8'))
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_replacement_failure_preserves_existing_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.txt'
            path.write_text('existing', encoding='utf-8')
            with patch.object(reports.os, 'replace', side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    reports.write_system_report(path, self.build(), overwrite=True)
            self.assertEqual(path.read_text(encoding='utf-8'), 'existing')
            self.assertEqual(list(Path(folder).iterdir()), [path])

    def test_bad_extension_does_not_create_file(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / 'report.exe'
            with self.assertRaises(ValueError):
                reports.write_system_report(path, self.build())
            self.assertFalse(path.exists())

    def test_invalid_privacy_setting_and_timestamp(self):
        with self.assertRaises(TypeError):
            self.build('false')
        with self.assertRaises(ValueError):
            reports.build_system_report({}, {}, '1.3.0-dev', generated_at=datetime(2026, 12, 18))


if __name__ == '__main__':
    unittest.main()
