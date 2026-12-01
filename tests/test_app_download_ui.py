import unittest
import tempfile
from pathlib import Path
import queue
from types import SimpleNamespace
from unittest.mock import Mock, patch
from main import RaksToolKit, VERSION
from modules.app_updater import ReleaseInfo


class AppDownloadUITests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(app_update_busy=False, app_download_busy=False,
                                   app_download_complete=False, app_update_release=None, app_staged_path=None,
                                   render_app_update_status=Mock())
        self.app.can_download_update = lambda: RaksToolKit.can_download_update(self.app)

    def test_eligibility(self):
        for version, archive, checksum, expected in [
            ('v999.0.0', 'zip', 'sha', True), ('v0.0.1', 'zip', 'sha', False),
            ('v999.0.0-dev', 'zip', 'sha', False), ('v999.0.0', 'zip', None, False)]:
            with self.subTest(version=version, checksum=checksum):
                self.app.app_update_release = ReleaseInfo(version, archive, checksum)
                self.assertEqual(self.app.can_download_update(), expected)
        self.app.app_update_release = ReleaseInfo('v999.0.0', 'zip', 'sha')
        self.app.app_download_busy = True
        self.assertFalse(self.app.can_download_update())

    def test_success_and_failure(self):
        RaksToolKit.finish_app_download(self.app, 1024, None, Path("staged/RaksToolKit"))
        self.assertTrue(self.app.app_download_complete)
        self.assertEqual(self.app.app_download_progress, (1024, 1024))
        RaksToolKit.finish_app_download(self.app, None, 'checksum mismatch')
        self.assertFalse(self.app.app_download_complete)
        self.assertFalse(self.app.app_download_busy)
        self.assertEqual(self.app.app_download_progress, (0, None))

    @patch('main.messagebox.askyesno', return_value=False)
    def test_declined_download(self, confirm):
        self.app.app_update_release = ReleaseInfo('v999.0.0', 'zip', 'sha')
        RaksToolKit.start_app_download(self.app)
        confirm.assert_called_once()
        self.assertFalse(self.app.app_download_busy)

    def test_discard_stage(self):
        with tempfile.TemporaryDirectory() as root:
            parent = Path(root) / 'stage'
            staged = parent / 'RaksToolKit'
            staged.mkdir(parents=True)
            self.app.app_staged_path = staged
            self.app.app_download_complete = True
            self.assertTrue(RaksToolKit.discard_app_stage(self.app))
            self.assertFalse(parent.exists())
            self.assertIsNone(self.app.app_staged_path)
            self.assertFalse(self.app.app_download_complete)

    def test_worker_stages_verified_archive(self):
        with tempfile.TemporaryDirectory() as root:
            parent = Path(root) / 'download'
            parent.mkdir()
            archive = parent / 'release.zip'
            archive.write_bytes(b'zip')
            staged = Path(root) / 'stage' / 'RaksToolKit'
            staged.mkdir(parents=True)
            self.app.events = queue.Queue()
            with patch('main.download_update', return_value=archive), patch('main.stage_update', return_value=staged) as extract:
                RaksToolKit.app_download_worker(self.app, Mock())
            extract.assert_called_once_with(archive)
            self.assertFalse(parent.exists())
            self.assertTrue(staged.exists())
            self.assertEqual(self.app.events.get_nowait(), ('app_download_staging',))
            self.assertEqual(self.app.events.get_nowait(), ('app_download_result', 3, None, staged))
