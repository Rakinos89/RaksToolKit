import copy
import queue
import unittest

from modules.health_view import collect_health, health_display, utc_label, unavailable_health, valid_snapshot


class HealthViewTests(unittest.TestCase):
    def setUp(self):
        self.snapshot = unavailable_health()
        self.checked = '2026-12-18T02:25:00+00:00'
        self.updates = [('Example', 'Example.App', '1.0', '2.0')]

    def test_valid_snapshot(self):
        self.assertTrue(valid_snapshot(self.snapshot))

    def test_invalid_snapshot(self):
        for value in (None, {}, {'checks': []}, {'checks': [None] * 8}):
            self.assertFalse(valid_snapshot(value))

    def test_duplicate_check_ids_rejected(self):
        self.snapshot['checks'][0] = self.snapshot['checks'][1].copy()
        self.assertFalse(valid_snapshot(self.snapshot))

    def test_invalid_status_rejected(self):
        self.snapshot['checks'][0]['status'] = 'perfect'
        self.assertFalse(valid_snapshot(self.snapshot))

    def test_worker_success(self):
        events = queue.Queue()
        collect_health(events, lambda: self.snapshot)
        self.assertEqual(events.get_nowait(), ('health_result', self.snapshot, False))

    def test_worker_invalid_response(self):
        events = queue.Queue()
        collect_health(events, lambda: {})
        _, snapshot, error = events.get_nowait()
        self.assertTrue(error)
        self.assertEqual(snapshot['counts']['unknown'], 8)

    def test_worker_exception_no_private_error(self):
        def collector():
            raise RuntimeError('private exception')
        events = queue.Queue()
        collect_health(events, collector)
        result = events.get_nowait()
        self.assertTrue(result[2])
        self.assertNotIn('private exception', str(result))

    def test_timestamp(self):
        self.assertEqual(utc_label(self.checked), '2026-12-18 02:25 UTC')
        self.assertEqual(utc_label('2026-12-18T03:25:00+01:00'), '2026-12-18 02:25 UTC')
        self.assertIsNone(utc_label('2026-12-18T02:25:00'))
        self.assertIsNone(utc_label(None))

    def test_cached_update_count(self):
        rows, counts = health_display(self.snapshot, self.updates, self.checked)
        row = next(r for r in rows if r['id'] == 'updates')
        self.assertEqual(row['status'], 'attention')
        self.assertIn('1 available update', row['detail'])
        self.assertIn('2026-12-18 02:25 UTC', row['detail'])
        self.assertEqual(counts['attention'], 1)
        self.assertEqual(counts['unknown'], 7)

    def test_zero_updates_not_unknown(self):
        rows, counts = health_display(self.snapshot, [], self.checked)
        self.assertEqual(counts['ok'], 1)
        self.assertIn('No updates found', next(r['detail'] for r in rows if r['id'] == 'updates'))

    def test_stale_count_not_used(self):
        for updates, checked in ((self.updates, None), (None, self.checked), ([], 'bad')):
            _, counts = health_display(self.snapshot, updates, checked)
            self.assertEqual(counts['unknown'], 8)

    def test_display_replaces_previous_worker_update_count(self):
        original = copy.deepcopy(self.snapshot)
        health_display(self.snapshot, self.updates, self.checked)
        self.assertEqual(self.snapshot, original)
        _, counts = health_display(self.snapshot, self.updates, None)
        self.assertEqual(counts['attention'], 0)

    def test_invalid_snapshot_falls_back(self):
        rows, counts = health_display(None)
        self.assertEqual(len(rows), 8)
        self.assertEqual(counts['unknown'], 8)
