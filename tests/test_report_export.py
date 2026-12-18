"""Tests for the export-dialog helpers and background report workflow."""
from datetime import datetime
from pathlib import Path
import queue
import tempfile
import unittest
from unittest.mock import patch

from modules import report_export as export


class ReportExportTests(unittest.TestCase):
    def setUp(self):
        self.events = queue.Queue()
        self.report = {'diagnostics': {'status': 'ok'}, 'storage': {'status': 'ok'}}

    def run_worker(self, *, write_error=None, collect_error=None, overwrite=False):
        with patch.object(export, 'collect_system_report', return_value=self.report,
                          side_effect=collect_error) as collector, \
             patch.object(export, 'write_system_report', side_effect=write_error) as writer:
            export.export_report_worker(self.events, Path('report.txt'), '1.3.0-dev', True, overwrite)
            collector.assert_called_once_with('1.3.0-dev', privacy_mode=True)
            if collect_error:
                writer.assert_not_called()
            else:
                writer.assert_called_once_with(Path('report.txt'), self.report, overwrite=overwrite)
        event = self.events.get_nowait()
        self.assertEqual(event[0], 'report_export_result')
        self.assertTrue(self.events.empty())
        return event[1]

    def test_timestamped_filename(self):
        self.assertEqual(export.report_filename('TXT', now=datetime(2026, 12, 18, 2, 1, 3)),
                         'RaksToolKit-SystemReport-20261218-020103.txt')

    def test_path_extension_added(self):
        self.assertEqual(export.report_path('report', 'JSON'), Path('report.json'))

    def test_path_case_insensitive(self):
        self.assertEqual(export.report_path('report.TXT', 'txt'), Path('report.TXT'))

    def test_path_rejects_mismatched_suffix(self):
        with self.assertRaises(ValueError):
            export.report_path('report.json', 'txt')

    def test_path_cancelled(self):
        self.assertIsNone(export.report_path('', 'txt'))

    def test_invalid_format(self):
        with self.assertRaises(ValueError):
            export.report_filename('exe')

    def test_global_privacy_cannot_be_disabled(self):
        self.assertTrue(export.effective_report_privacy(True, False))
        self.assertTrue(export.effective_report_privacy(False, True))
        self.assertFalse(export.effective_report_privacy(False, False))

    def test_worker_success(self):
        self.assertEqual(self.run_worker(), 'saved')

    def test_worker_partial(self):
        self.report['diagnostics']['status'] = 'partial'
        self.assertEqual(self.run_worker(), 'saved_partial')

    def test_worker_storage_failure(self):
        self.report['storage']['status'] = 'timeout'
        self.assertEqual(self.run_worker(), 'saved_partial')

    def test_worker_file_collision(self):
        self.assertEqual(self.run_worker(write_error=FileExistsError()), 'exists')

    def test_worker_permission_error(self):
        self.assertEqual(self.run_worker(write_error=PermissionError()), 'permission_denied')

    def test_worker_write_error(self):
        self.assertEqual(self.run_worker(write_error=OSError('private path')), 'failed')

    def test_worker_collect_error(self):
        self.assertEqual(self.run_worker(collect_error=RuntimeError('private detail')), 'failed')

    def test_worker_explicit_overwrite(self):
        self.assertEqual(self.run_worker(overwrite=True), 'saved')

    def test_status_saved_partial_is_clear(self):
        self.assertIn('Some information was unavailable',
                      export.report_export_message('saved_partial')[0])

    def test_worker_actual_write(self):
        from modules.system_report import build_system_report
        report = build_system_report({}, {}, '1.3.0-dev')
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / 'report.json'
            with patch.object(export, 'collect_system_report', return_value=report):
                export.export_report_worker(self.events, target, '1.3.0-dev', True)
            self.assertTrue(target.is_file())
            self.assertEqual(self.events.get_nowait(), ('report_export_result', 'saved_partial'))


if __name__ == '__main__':
    unittest.main()
