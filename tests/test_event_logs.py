"""Windows Event Log backend tests with mocked PowerShell results."""
import json
import subprocess
import unittest
from unittest.mock import patch

from modules import event_logs as logs


def entry(hour=12, level=2, event_id=1000, **extra):
    row = {'timestamp_utc': f'2026-12-18T{hour:02d}:00:00.0000000Z',
           'event_id': event_id, 'level': level, 'source': 'Test Provider',
           'message': 'Example diagnostic event', 'message_truncated': False}
    row.update(extra)
    return row


def section(*rows):
    return {'status': 'ok', 'events': list(rows)}


class EventLogTests(unittest.TestCase):
    def setUp(self):
        windows = patch.object(logs, '_is_windows', return_value=True)
        windows.start()
        self.addCleanup(windows.stop)
        run = patch.object(logs.subprocess, 'run')
        self.run = run.start()
        self.addCleanup(run.stop)
        self.payload = {'System': section(entry(12), entry(10, 3, 42)),
                        'Application': section(entry(13, 1, 41))}

    def snapshot(self, **kwargs):
        self.run.return_value.stdout = '\ufeff' + json.dumps(self.payload)
        return logs.event_log_snapshot(**kwargs)

    def test_merge_newest_first(self):
        data = self.snapshot()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual([x['event_id'] for x in data['events']], [41, 1000, 42])
        self.assertEqual([x['log'] for x in data['events']], ['Application', 'System', 'System'])
        self.assertEqual(data['events'][0]['severity'], 'Critical')
        self.assertFalse(data['truncated'])

    def test_global_limit(self):
        data = self.snapshot(limit=2)
        self.assertEqual(len(data['events']), 2)
        self.assertTrue(data['truncated'])
        self.assertIn('$maximum = 3', self.run.call_args.args[0][-1])

    def test_exact_limit_not_truncated(self):
        self.payload = {'System': section(entry()), 'Application': section()}
        self.assertFalse(self.snapshot(limit=1)['truncated'])

    def test_single_log(self):
        data = self.snapshot(logs=('System',))
        self.assertEqual(data['log_status'], {'System': 'ok'})
        self.assertEqual(len(data['events']), 2)
        self.assertIn("$logs = @('System')", self.run.call_args.args[0][-1])

    def test_filters_are_applied_in_powershell(self):
        self.payload = {'System': section(entry(level=3)), 'Application': section()}
        data = self.snapshot(severity='warning', hours=168, limit=50)
        script = self.run.call_args.args[0][-1]
        self.assertIn('$levels = @(3)', script)
        self.assertIn('$start = $end.AddHours(-168)', script)
        self.assertIn('$maximum = 51', script)
        self.assertIn('$includeMessages = $false', script)
        self.assertEqual(data['filters']['hours'], 168)
        self.assertEqual(self.run.call_args.kwargs['timeout'], logs.QUERY_TIMEOUT)

    def test_all_levels(self):
        self.payload = {'System': section(entry(level=4), entry(level=0), entry(level=5)),
                        'Application': section()}
        data = self.snapshot(severity='all')
        self.assertEqual([e['severity'] for e in data['events']],
                         ['Information', 'Log Always', 'Verbose'])

    def test_empty_success(self):
        self.payload = {'System': section(), 'Application': section()}
        data = self.snapshot()
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['events'], [])

    def test_one_log_permission_denied(self):
        self.payload['Application'] = {'status': 'permission_denied', 'events': []}
        data = self.snapshot()
        self.assertEqual(data['status'], 'partial')
        self.assertEqual(data['log_status']['Application'], 'permission_denied')
        self.assertEqual(len(data['events']), 2)

    def test_all_logs_permission_denied(self):
        self.payload = {log: {'status': 'permission_denied', 'events': []} for log in logs.LOGS}
        self.assertEqual(self.snapshot()['status'], 'permission_denied')

    def test_one_log_missing(self):
        del self.payload['Application']
        data = self.snapshot()
        self.assertEqual(data['status'], 'partial')
        self.assertEqual(data['log_status']['Application'], 'invalid_response')

    def test_bad_rows_do_not_remove_valid_events(self):
        self.payload['System']['events'].append(entry(event_id=True))
        data = self.snapshot()
        self.assertEqual(data['status'], 'partial')
        self.assertEqual(data['log_status']['System'], 'partial')
        self.assertEqual(len(data['events']), 3)

    def test_invalid_timestamp(self):
        self.payload = {'System': section(entry(timestamp_utc='not a date')),
                        'Application': section()}
        data = self.snapshot()
        self.assertEqual(data['log_status']['System'], 'invalid_response')

    def test_timestamp_offsets_normalized(self):
        self.payload = {'System': section(entry(timestamp_utc='2026-12-18T12:00:00+02:00')),
                        'Application': section(entry(11))}
        data = self.snapshot()
        self.assertEqual(data['events'][0]['log'], 'Application')
        self.assertEqual(data['events'][1]['timestamp_utc'], '2026-12-18T10:00:00.000000Z')

    def test_privacy_hides_message_even_if_returned(self):
        self.payload['System']['events'][0].update(
            message='SECRET-PASSWORD', username='SECRET-USER', computer_name='SECRET-PC')
        data = self.snapshot()
        event = next(e for e in data['events'] if e['event_id'] == 1000)
        self.assertIsNone(event['message'])
        self.assertEqual(event['message_status'], 'hidden')
        self.assertNotIn('SECRET', json.dumps(data))

    def test_messages_available_when_privacy_disabled(self):
        data = self.snapshot(privacy_mode=False)
        self.assertEqual(data['events'][0]['message'], 'Example diagnostic event')
        self.assertEqual(data['events'][0]['message_status'], 'available')
        self.assertIn('$includeMessages = $true', self.run.call_args.args[0][-1])

    def test_messages_truncated(self):
        self.payload['Application'] = section(entry(13, message='a' * 5000))
        data = self.snapshot(privacy_mode=False)
        self.assertEqual(len(data['events'][0]['message']), logs.MAX_MESSAGE_CHARS)
        self.assertTrue(data['events'][0]['message_truncated'])

    def test_missing_message_is_not_error(self):
        self.payload['Application'] = section(entry(13, message=None))
        data = self.snapshot(privacy_mode=False)
        self.assertEqual(data['status'], 'ok')
        self.assertEqual(data['events'][0]['message_status'], 'unavailable')
        self.assertIsNone(data['events'][0]['message'])

    def test_invalid_parameters_never_run_command(self):
        for kwargs in ({'logs': ('Security',)}, {'logs': ('System', 'System')},
                       {'logs': 'System'}, {'severity': 'error; malicious'},
                       {'hours': 0}, {'hours': True}, {'hours': 721},
                       {'limit': 501}, {'limit': False}, {'privacy_mode': 'false'}):
            with self.subTest(kwargs=kwargs), self.assertRaises(ValueError):
                logs.event_log_snapshot(**kwargs)
        self.run.assert_not_called()

    def test_non_windows(self):
        with patch.object(logs, '_is_windows', return_value=False):
            data = logs.event_log_snapshot()
        self.assertEqual(data['status'], 'unsupported_platform')
        self.run.assert_not_called()

    def test_timeout(self):
        self.run.side_effect = subprocess.TimeoutExpired('powershell', 45)
        self.assertEqual(logs.event_log_snapshot()['status'], 'timeout')

    def test_powershell_unavailable(self):
        self.run.side_effect = FileNotFoundError()
        self.assertEqual(logs.event_log_snapshot()['status'], 'unavailable')

    def test_process_access_denied(self):
        self.run.side_effect = PermissionError()
        self.assertEqual(logs.event_log_snapshot()['status'], 'permission_denied')

    def test_process_failure(self):
        self.run.side_effect = subprocess.CalledProcessError(1, 'powershell', stderr='secret')
        data = logs.event_log_snapshot()
        self.assertEqual(data['status'], 'unavailable')
        self.assertNotIn('secret', json.dumps(data))

    def test_invalid_json(self):
        self.run.return_value.stdout = 'not-json'
        self.assertEqual(logs.event_log_snapshot()['status'], 'invalid_response')

    def test_wrong_json_root(self):
        self.payload = []
        self.assertEqual(self.snapshot()['status'], 'invalid_response')


if __name__ == '__main__':
    unittest.main()
