import queue
import unittest

from modules.event_view import (DEFAULT_CHOICES, PAGE_SIZE, collect_events,
                                event_details, event_page, event_status,
                                event_timestamp, matches_privacy, query_options)


class EventViewTests(unittest.TestCase):
    def setUp(self):
        self.options = query_options(DEFAULT_CHOICES, True)
        self.entry = {'timestamp_utc': '2026-12-18T01:03:30.215224Z', 'severity': 'Error',
                      'log': 'System', 'event_id': 10029, 'source': 'Provider',
                      'message': 'Private example', 'message_status': 'available',
                      'message_truncated': False}

    def test_default_options(self):
        self.assertEqual(self.options, {'logs': ('System', 'Application'),
                         'severity': 'problems', 'hours': 24, 'limit': 100,
                         'privacy_mode': True})

    def test_custom_options(self):
        self.assertEqual(query_options(('Application', 'Warning', 'Last 30 days',
                         '500 events'), False),
                         {'logs': ('Application',), 'severity': 'warning',
                          'hours': 720, 'limit': 500, 'privacy_mode': False})

    def test_worker_success(self):
        events = queue.Queue()
        expected = {'status': 'ok', 'events': []}
        def collector(**options):
            self.assertEqual(options, self.options)
            return expected
        collect_events(events, self.options, collector)
        self.assertEqual(events.get_nowait(), ('event_view_result', self.options, expected))

    def test_worker_exception(self):
        events = queue.Queue()
        def collector(**options):
            raise RuntimeError('private exception')
        collect_events(events, self.options, collector)
        result = events.get_nowait()[2]
        self.assertEqual(result['status'], 'unavailable')
        self.assertEqual(result['events'], [])
        self.assertNotIn('private exception', str(result))

    def test_worker_invalid_response(self):
        events = queue.Queue()
        collect_events(events, self.options, lambda **kwargs: None)
        self.assertEqual(events.get_nowait()[2]['status'], 'unavailable')

    def test_privacy_match(self):
        self.assertTrue(matches_privacy(self.options, True))
        self.assertFalse(matches_privacy(self.options, False))
        self.assertFalse(matches_privacy({}, True))

    def test_privacy_never_displays_message(self):
        text = event_details(self.entry, True)
        self.assertIn('hidden by Privacy Mode', text)
        self.assertNotIn('Private example', text)

    def test_hidden_message_stays_hidden(self):
        self.entry['message_status'] = 'hidden'
        self.assertNotIn('Private example', event_details(self.entry, False))

    def test_visible_message(self):
        self.assertIn('Private example', event_details(self.entry, False))

    def test_message_unavailable(self):
        self.entry['message_status'] = 'unavailable'
        self.assertIn('message unavailable', event_details(self.entry, False))

    def test_message_truncated(self):
        self.entry['message_truncated'] = True
        self.assertIn('[Message truncated]', event_details(self.entry, False))
        self.assertNotIn('[Message truncated]', event_details(self.entry, True))

    def test_timestamp(self):
        self.assertEqual(event_timestamp(self.entry), '2026-12-18 01:03:30 UTC')

    def test_empty_status(self):
        self.assertIn('No matching events', event_status({'status': 'ok', 'events': []})[0])

    def test_partial_status(self):
        status, _ = event_status({'status': 'partial', 'events': [self.entry],
                                  'log_status': {'System': 'ok', 'Application': 'permission_denied'}})
        self.assertIn('Application: access denied', status)
        self.assertIn('1 event', status)

    def test_truncated_status(self):
        status, _ = event_status({'status': 'ok', 'events': [self.entry], 'truncated': True})
        self.assertIn('Limit reached', status)

    def test_page_boundaries(self):
        entries = list(range(PAGE_SIZE + 1))
        self.assertEqual(event_page(entries, -1), (entries[:PAGE_SIZE], 0, 2))
        self.assertEqual(event_page(entries, 50), (entries[PAGE_SIZE:], 1, 2))
        self.assertEqual(event_page([], 2), ([], 0, 1))
