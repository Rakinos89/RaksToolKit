"""Tests for the read-only diagnostics snapshot; no hardware is accessed."""
import json
import subprocess
import unittest
from unittest.mock import patch

from modules import system_diagnostics as diag


def section(*rows):
    return {'status': 'ok', 'data': list(rows)}


class DiagnosticsTests(unittest.TestCase):
    def setUp(self):
        self.windows = patch.object(diag, '_is_windows', return_value=True)
        self.windows.start()
        self.addCleanup(self.windows.stop)
        firmware_patch = patch.object(diag, '_firmware_mode', return_value='UEFI')
        self.firmware = firmware_patch.start()
        self.addCleanup(firmware_patch.stop)
        self.run = patch.object(diag.subprocess, 'run')
        self.mock_run = self.run.start()
        self.addCleanup(self.run.stop)
        self.payload = {
            'os': section({'name': 'Windows 11 Pro', 'visible_memory_bytes': 32000000000}),
            'system': section({'manufacturer': 'Example', 'model': 'PC'}),
            'motherboard': section({'product': 'Z370'}),
            'bios': section({'version': '1.0'}),
            'cpu': section({'name': ' Example CPU ', 'cores': 8, 'logical_processors': 16}),
            'memory': section({'capacity_bytes': 17179869184, 'configured_speed': 3200},
                              {'capacity_bytes': 17179869184, 'configured_speed': 3200}),
            'gpu': section({'name': 'GPU A', 'driver_version': '1.2'},
                           {'name': 'GPU B'}),
            'secure_boot': section({'enabled': False}),
            'tpm': section({'present': True, 'ready': False}),
        }

    def snapshot(self):
        self.mock_run.return_value.stdout = '\ufeff' + json.dumps(self.payload)
        return diag.diagnostics_snapshot()

    def test_complete_snapshot(self):
        result = self.snapshot()
        self.assertEqual(result['status'], 'ok')
        self.assertEqual(set(result['sections']), set(diag._SCHEMA))
        self.assertEqual(result['sections']['cpu']['data'][0]['name'], 'Example CPU')
        self.assertEqual(len(result['sections']['gpu']['data']), 2)
        self.assertEqual(len(result['sections']['memory']['data']), 2)
        self.assertEqual(result['sections']['memory']['data'][0]['capacity_bytes'], 17179869184)
        self.assertIs(result['sections']['secure_boot']['data'][0]['enabled'], False)
        self.assertIs(result['sections']['tpm']['data'][0]['ready'], False)
        self.assertEqual(result['sections']['firmware']['data'][0]['boot_mode'], 'UEFI')
        self.mock_run.assert_called_once()
        self.assertEqual(self.mock_run.call_args.kwargs['timeout'], 30)
        self.assertTrue(self.mock_run.call_args.kwargs['check'])

    def test_partial_permissions(self):
        self.payload['secure_boot'] = {'status': 'unavailable', 'data': []}
        self.payload['tpm'] = {'status': 'unavailable', 'data': []}
        result = self.snapshot()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['sections']['secure_boot'], {'status': 'unavailable', 'data': []})
        self.assertEqual(result['sections']['gpu']['status'], 'ok')

    def test_missing_and_invalid_sections(self):
        del self.payload['bios']
        self.payload['gpu'] = section('invalid')
        self.payload['memory'] = section()
        result = self.snapshot()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['sections']['bios']['status'], 'invalid_response')
        self.assertEqual(result['sections']['gpu']['status'], 'invalid_response')
        self.assertEqual(result['sections']['memory']['status'], 'unavailable')

    def test_types_and_unknown_values(self):
        self.payload['cpu'] = section({'name': 'CPU', 'cores': True,
                                       'logical_processors': -1, 'max_clock_mhz': 0})
        self.payload['memory'] = section({'manufacturer': 'RAM', 'capacity_bytes': '1024'})
        self.payload['secure_boot'] = section({'enabled': 'False'})
        result = self.snapshot()['sections']
        row = result['cpu']['data'][0]
        self.assertIsNone(row['cores'])
        self.assertIsNone(row['logical_processors'])
        self.assertIsNone(row['max_clock_mhz'])
        self.assertIsNone(result['memory']['data'][0]['capacity_bytes'])
        self.assertEqual(result['secure_boot']['status'], 'unavailable')

    def test_privacy_allowlist(self):
        self.payload['system']['data'][0].update({'serial_number': 'SECRET',
                                                 'username': 'SECRET', 'ip': 'SECRET'})
        self.payload['tpm']['data'][0]['OwnerAuth'] = 'SECRET'
        self.payload['extra'] = 'SECRET'
        self.assertNotIn('SECRET', json.dumps(self.snapshot()))

    def test_unsupported_platform(self):
        with patch.object(diag, '_is_windows', return_value=False):
            result = diag.diagnostics_snapshot()
        self.assertEqual(result['status'], 'unsupported_platform')
        self.mock_run.assert_not_called()
        self.firmware.assert_not_called()

    def test_timeout_preserves_firmware(self):
        self.mock_run.side_effect = subprocess.TimeoutExpired('powershell', 30)
        result = diag.diagnostics_snapshot()
        self.assertEqual(result['status'], 'timeout')
        self.assertEqual(result['sections']['cpu']['status'], 'timeout')
        self.assertEqual(result['sections']['firmware']['status'], 'ok')

    def test_powershell_missing(self):
        self.mock_run.side_effect = FileNotFoundError()
        self.assertEqual(diag.diagnostics_snapshot()['status'], 'unavailable')

    def test_command_error(self):
        self.mock_run.side_effect = subprocess.CalledProcessError(1, 'powershell')
        self.assertEqual(diag.diagnostics_snapshot()['status'], 'unavailable')

    def test_invalid_json(self):
        self.mock_run.return_value.stdout = 'not json'
        self.assertEqual(diag.diagnostics_snapshot()['status'], 'invalid_response')

    def test_wrong_root_type(self):
        self.payload = []
        self.assertEqual(self.snapshot()['status'], 'invalid_response')

    def test_firmware_unavailable(self):
        self.firmware.return_value = None
        result = self.snapshot()
        self.assertEqual(result['status'], 'partial')
        self.assertEqual(result['sections']['firmware']['status'], 'unavailable')

    def test_all_unavailable(self):
        self.firmware.return_value = None
        self.payload = {key: {'status': 'unavailable', 'data': []}
                        for key in self.payload}
        self.assertEqual(self.snapshot()['status'], 'unavailable')


if __name__ == '__main__':
    unittest.main()
