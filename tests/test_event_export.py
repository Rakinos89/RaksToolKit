import copy
from datetime import datetime, timezone
import json
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch

from modules.event_export import (build_event_report, can_export_events, effective_event_privacy,
                                  event_export_filename, event_export_message, event_export_path,
                                  export_event_worker, format_event_report, write_event_report)


class EventExportTests(unittest.TestCase):
    def setUp(self):
        self.filters = {'logs': ['System', 'Application'], 'severity': 'problems',
                        'hours': 24, 'limit': 100, 'privacy_mode': False}
        self.event = {'timestamp_utc': '2026-12-18T01:03:30.215224Z', 'log': 'System',
                      'event_id': 10029, 'level': 2, 'severity': 'Error',
                      'source': 'Provider 192.168.10.1', 'message': 'private data äöü',
                      'message_status': 'available', 'message_truncated': False,
                      'computer': 'secret-computer', 'raw_xml': '<secret />'}
        self.snapshot = {'status': 'ok', 'events': [self.event], 'filters': self.filters,
                         'log_status': {'System': 'ok', 'Application': 'ok'},
                         'truncated': False, 'loaded_at_utc': '2026-12-18T02:00:00Z',
                         'raw_output': 'secret output'}
        self.now = datetime(2026, 12, 18, 3, 0, tzinfo=timezone.utc)

    def report(self, privacy=True):
        return build_event_report(self.snapshot, '1.3.0-dev',
                                  privacy_mode=privacy, generated_at=self.now)

    def test_default_private_allowlist(self):
        report = self.report()
        event = report['events'][0]
        self.assertTrue(report['privacy_mode'])
        self.assertIsNone(event['message'])
        self.assertEqual(event['message_status'], 'hidden')
        self.assertNotIn('192.168.10.1', event['source'])
        self.assertNotIn('computer', event)
        self.assertNotIn('raw_xml', event)
        self.assertNotIn('raw_output', report)
        self.assertNotIn('private data', json.dumps(report))

    def test_opt_in_messages(self):
        report = self.report(False)
        self.assertFalse(report['privacy_mode'])
        self.assertEqual(report['events'][0]['message'], 'private data äöü')
        self.assertEqual(report['events'][0]['source'], self.event['source'])

    def test_already_private_snapshot_cannot_be_unmasked(self):
        self.filters['privacy_mode'] = True
        report = self.report(False)
        self.assertTrue(report['privacy_mode'])
        self.assertIsNone(report['events'][0]['message'])

    def test_effective_privacy(self):
        self.assertTrue(effective_event_privacy(True, True, self.snapshot))
        self.assertTrue(effective_event_privacy(False, False, self.snapshot))
        self.assertFalse(effective_event_privacy(False, True, self.snapshot))
        self.filters['privacy_mode'] = True
        self.assertTrue(effective_event_privacy(False, True, self.snapshot))

    def test_does_not_mutate_snapshot(self):
        original = copy.deepcopy(self.snapshot)
        self.report()
        self.assertEqual(original, self.snapshot)

    def test_preserves_query_metadata(self):
        report = self.report()
        self.assertEqual(report['filters'], self.filters)
        self.assertEqual(report['event_count'], 1)
        self.assertEqual(report['generated_at_utc'], '2026-12-18T03:00:00.000000Z')
        self.assertEqual(report['snapshot_loaded_at_utc'], '2026-12-18T02:00:00.000000Z')
        self.assertEqual(report['events'][0]['timestamp_utc'], self.event['timestamp_utc'])

    def test_preserves_all_pages_in_order(self):
        self.snapshot['events'] = [dict(self.event, event_id=i) for i in range(35)]
        report = self.report()
        self.assertEqual(report['event_count'], 35)
        self.assertEqual([e['event_id'] for e in report['events']], list(range(35)))

    def test_empty_successful_query(self):
        self.snapshot['events'] = []
        report = self.report()
        self.assertEqual(report['event_count'], 0)
        self.assertIn('No matching events', format_event_report(report))

    def test_partial_and_truncated(self):
        self.snapshot.update(status='partial', truncated=True)
        self.snapshot['log_status']['Application'] = 'permission_denied'
        report = self.report()
        self.assertEqual(report['status'], 'partial')
        self.assertTrue(report['truncated'])
        self.assertIn('Application: permission_denied', format_event_report(report))

    def test_failed_query_not_exportable(self):
        self.snapshot['status'] = 'timeout'
        self.assertFalse(can_export_events(self.snapshot, self.filters))
        with self.assertRaises(ValueError):
            self.report()

    def test_filter_mismatch(self):
        self.assertTrue(can_export_events(self.snapshot, dict(self.filters, logs=tuple(self.filters['logs']))))
        self.assertFalse(can_export_events(self.snapshot, dict(self.filters, hours=168)))
        self.assertFalse(can_export_events(self.snapshot, dict(self.filters, privacy_mode=True)))
        self.assertFalse(can_export_events(None, self.filters))

    def test_invalid_result_limit(self):
        self.filters['limit'] = 1
        self.snapshot['events'] = [self.event, self.event]
        self.assertFalse(can_export_events(self.snapshot, self.filters))

    def test_invalid_record_rejected(self):
        self.event['event_id'] = '10029'
        with self.assertRaises(ValueError):
            self.report()

    def test_invalid_timestamp_rejected(self):
        self.event['timestamp_utc'] = '2026-12-18T01:03:30'
        with self.assertRaises(ValueError):
            self.report()

    def test_hidden_and_missing_messages(self):
        self.event['message_status'] = 'hidden'
        self.assertIsNone(self.report(False)['events'][0]['message'])
        self.event['message_status'] = 'unavailable'
        self.assertEqual(self.report(False)['events'][0]['message_status'], 'unavailable')

    def test_truncated_message(self):
        self.event['message'] = 'x' * 4100
        event = self.report(False)['events'][0]
        self.assertEqual(len(event['message']), 4000)
        self.assertTrue(event['message_truncated'])
        self.assertFalse(self.report()['events'][0]['message_truncated'])

    def test_text_formats_private_and_full(self):
        private = format_event_report(self.report())
        full = format_event_report(self.report(False))
        self.assertIn('Event ID 10029', private)
        self.assertIn(self.event['timestamp_utc'], private)
        self.assertNotIn('private data', private)
        self.assertIn('private data äöü', full)

    def test_filename_and_path(self):
        self.assertEqual(event_export_filename('txt', now=self.now),
                         'RaksToolKit-EventLog-20261218-030000.txt')
        self.assertEqual(event_export_path('report', 'json'), Path('report.json'))
        self.assertIsNone(event_export_path('', 'txt'))
        with self.assertRaises(ValueError):
            event_export_path('report.exe', 'txt')

    def test_write_txt_and_json(self):
        with tempfile.TemporaryDirectory() as directory:
            for suffix in ('txt', 'json'):
                path = Path(directory) / f'report.{suffix}'
                self.assertEqual(write_event_report(path, self.report(False)), path)
                content = path.read_text(encoding='utf-8')
                self.assertIn('private data äöü', content)
                if suffix == 'json':
                    self.assertEqual(json.loads(content), self.report(False))

    def test_never_overwrite_without_consent(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.txt'
            path.write_text('original')
            with self.assertRaises(FileExistsError):
                write_event_report(path, self.report())
            self.assertEqual(path.read_text(), 'original')
            write_event_report(path, self.report(), overwrite=True)
            self.assertIn('RaksToolKit', path.read_text())

    def test_failed_replacement_preserves_original(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'report.json'
            path.write_text('original')
            with patch('modules.event_export.os.replace', side_effect=PermissionError):
                with self.assertRaises(PermissionError):
                    write_event_report(path, self.report(), overwrite=True)
            self.assertEqual(path.read_text(), 'original')
            self.assertEqual(list(Path(directory).iterdir()), [path])

    def test_worker_success_and_limited(self):
        with tempfile.TemporaryDirectory() as directory:
            for limited, status in ((False, 'saved'), (True, 'saved_limited')):
                self.snapshot['truncated'] = limited
                output = Path(directory) / f'{limited}.json'
                events = queue.Queue()
                export_event_worker(events, output, self.snapshot, '1.3.0-dev', True)
                self.assertEqual(events.get_nowait(), ('event_export_result', status))
                self.assertTrue(output.exists())

    def test_worker_failure_is_generic(self):
        events = queue.Queue()
        with patch('modules.event_export.write_event_report', side_effect=RuntimeError('sensitive path')):
            export_event_worker(events, 'private.txt', self.snapshot, '1.3.0-dev', True)
        self.assertEqual(events.get_nowait(), ('event_export_result', 'failed'))
        self.assertNotIn('sensitive path', event_export_message('failed')[0])

    def test_worker_permission_and_exists(self):
        for error, status in ((PermissionError, 'permission_denied'), (FileExistsError, 'exists')):
            with patch('modules.event_export.write_event_report', side_effect=error):
                events = queue.Queue()
                export_event_worker(events, 'private.txt', self.snapshot, '1.3.0-dev', True)
                self.assertEqual(events.get_nowait(), ('event_export_result', status))
