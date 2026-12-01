import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch
from main import RaksToolKit, VERSION
from modules.app_updater import ReleaseInfo


class AppDownloadUITests(unittest.TestCase):
    def setUp(self):
        self.app = SimpleNamespace(app_update_busy=False, app_download_busy=False,
                                   app_download_complete=False, app_update_release=None,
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
        RaksToolKit.finish_app_download(self.app, 1024, None)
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
