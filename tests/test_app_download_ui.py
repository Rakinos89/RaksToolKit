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


class AppInstallEligibilityTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.installed = root / 'installed' / 'RaksToolKit'
        self.staged = root / 'staged' / 'RaksToolKit'
        for folder in (self.installed, self.staged):
            (folder / '_internal').mkdir(parents=True)
            (folder / 'RaksToolKit.exe').touch()
            (folder / '_internal' / 'RaksToolKitUpdater.exe').touch()
        self.app = SimpleNamespace(app_update_busy=False, app_download_busy=False,
            app_download_complete=True, app_staged_path=self.staged, running_task=None,
            dashboard_busy=False, storage_busy=False, gaming_busy=False,
            power_plan_refresh_busy=False, network_refreshing=False)
        self.app.app_install_blocker = lambda: RaksToolKit.app_install_blocker(self.app)
        for name, value in [('platform', 'win32'), ('frozen', True),
                            ('executable', str(self.installed / 'RaksToolKit.exe'))]:
            patcher = patch('main.sys.' + name, value, create=True)
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_ready(self):
        self.assertIsNone(self.app.app_install_blocker())

    def test_busy(self):
        for name in ('app_update_busy', 'app_download_busy', 'running_task',
                     'dashboard_busy', 'storage_busy', 'gaming_busy',
                     'power_plan_refresh_busy', 'network_refreshing'):
            with self.subTest(name=name):
                old = getattr(self.app, name)
                setattr(self.app, name, True)
                self.assertIsNotNone(self.app.app_install_blocker())
                setattr(self.app, name, old)

    def test_no_stage(self):
        self.app.app_staged_path = None
        self.assertIsNotNone(self.app.app_install_blocker())

    def test_source_mode(self):
        with patch('main.sys.frozen', False):
            self.assertIsNotNone(self.app.app_install_blocker())

    def test_missing_updater(self):
        (self.staged / '_internal' / 'RaksToolKitUpdater.exe').unlink()
        self.assertIsNotNone(self.app.app_install_blocker())

    def test_extra_file(self):
        (self.installed / 'notes.txt').touch()
        self.assertIsNotNone(self.app.app_install_blocker())

    @patch('main.messagebox.askyesno', return_value=True)
    @patch('main.launch_updater')
    def test_install_ready(self, launch, confirm):
        self.app.destroy = Mock()
        RaksToolKit.start_app_install(self.app)
        launch.assert_called_once_with(self.staged, self.installed)
        self.app.destroy.assert_called_once()
        self.assertTrue(self.staged.exists())

    @patch('main.messagebox.askyesno', return_value=False)
    @patch('main.launch_updater')
    def test_install_declined(self, launch, confirm):
        self.app.destroy = Mock()
        RaksToolKit.start_app_install(self.app)
        launch.assert_not_called()
        self.app.destroy.assert_not_called()

    @patch('main.messagebox.askyesno', return_value=True)
    @patch('main.messagebox.showerror')
    @patch('main.launch_updater', side_effect=RuntimeError('timeout'))
    def test_install_failure(self, launch, error, confirm):
        self.app.destroy = Mock()
        self.app.render_app_update_status = Mock()
        self.app.display_text = str
        RaksToolKit.start_app_install(self.app)
        self.app.destroy.assert_not_called()
        error.assert_called_once()
        self.assertTrue(self.staged.exists())

    @patch('main.messagebox.showinfo')
    @patch('main.messagebox.askyesno')
    @patch('main.launch_updater')
    def test_install_rechecks_busy(self, launch, confirm, info):
        def accept(*args):
            self.app.running_task = 'SFC Scan'
            return True
        confirm.side_effect = accept
        RaksToolKit.start_app_install(self.app)
        launch.assert_not_called()
        info.assert_called_once()

    @patch('main.messagebox.showwarning')
    @patch('main.messagebox.showerror')
    @patch('main.messagebox.askyesno', return_value=True)
    def test_uncertain_worker_retains_stage(self, confirm, error, warning):
        from modules.update_handover import UpdaterStopUnconfirmed
        self.app.destroy = Mock()
        self.app.render_app_update_status = Mock()
        self.app.display_text = str
        with patch('main.launch_updater', side_effect=UpdaterStopUnconfirmed('unknown')):
            RaksToolKit.start_app_install(self.app)
        self.app.destroy.assert_not_called()
        self.assertIsNotNone(self.app.app_install_blocker())
        self.assertFalse(RaksToolKit.discard_app_stage(self.app))
        self.assertTrue(self.staged.exists())
