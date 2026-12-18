"""Headless regression tests: no Windows maintenance commands are executed."""
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

from main import RaksToolKit


class CloseSafetyTests(unittest.TestCase):
    def make_app(self, task=None):
        return SimpleNamespace(
            running_task=task, health_busy=False, report_export_busy=False,
            event_export_busy=False, app_download_busy=False,
            discard_app_stage=Mock(return_value=True), destroy=Mock(),
        )

    @patch('main.messagebox.showwarning')
    def test_running_task_blocks_close(self, warning):
        for task in ('SFC Scan', 'DISM RestoreHealth', 'Flush DNS Cache',
                     'Update All', 'Update Selected', 'Cleanup: clean',
                     'Change power plan', 'Check for Updates'):
            with self.subTest(task=task):
                app = self.make_app(task)
                RaksToolKit.close_app(app)
                app.discard_app_stage.assert_not_called()
                app.destroy.assert_not_called()
        self.assertEqual(warning.call_count, 8)

    def test_idle_close(self):
        app = self.make_app()
        RaksToolKit.close_app(app)
        app.discard_app_stage.assert_called_once()
        app.destroy.assert_called_once()

    def test_discard_failure_blocks_close(self):
        app = self.make_app()
        app.discard_app_stage.return_value = False
        RaksToolKit.close_app(app)
        app.destroy.assert_not_called()

    @patch('main.messagebox.showinfo')
    def test_existing_background_guards_preserved(self, info):
        for flag in ('health_busy', 'report_export_busy', 'event_export_busy',
                     'app_download_busy'):
            with self.subTest(flag=flag):
                app = self.make_app()
                setattr(app, flag, True)
                RaksToolKit.close_app(app)
                app.discard_app_stage.assert_not_called()
                app.destroy.assert_not_called()
        self.assertEqual(info.call_count, 4)


class UpgradeStateTests(unittest.TestCase):
    PACKAGES = [('Test App', 'Test.App', '1.0', '2.0'),
                ('Other App', 'Other.App', '1.0', '2.0')]

    def make_app(self):
        app = SimpleNamespace(
            running_task=None, available_updates=list(self.PACKAGES),
            selected_update_ids={'Test.App'}, health_updates_at='cached',
            current_page='Maintenance',
            render_available_updates=Mock(), set_maintenance_status=Mock(),
            update_task_buttons=Mock(), append_log=Mock(),
            upgrade_all_worker=Mock(), upgrade_selected_worker=Mock(),
        )
        app.invalidate_health_updates = lambda: RaksToolKit.invalidate_health_updates(app)
        return app

    @patch('main.threading.Thread')
    @patch('main.messagebox.askyesno', return_value=True)
    def test_upgrade_all_invalidates_table_before_worker(self, confirm, thread):
        app = self.make_app()
        def verify_before_launch(*args, **kwargs):
            self.assertIsNone(app.available_updates)
            self.assertEqual(app.selected_update_ids, set())
            self.assertIsNone(app.health_updates_at)
            self.assertEqual(app.running_task, 'Update All')
            app.render_available_updates.assert_called_once()
            return Mock()
        thread.side_effect = verify_before_launch
        RaksToolKit.start_upgrade_all(app)
        thread.assert_called_once_with(target=app.upgrade_all_worker, daemon=True)

    @patch('main.threading.Thread')
    @patch('main.messagebox.askyesno', return_value=True)
    def test_selected_upgrade_preserves_worker_payload(self, confirm, thread):
        app = self.make_app()
        RaksToolKit.start_upgrade_selected(app)
        self.assertIsNone(app.available_updates)
        self.assertEqual(app.selected_update_ids, set())
        self.assertIsNone(app.health_updates_at)
        self.assertEqual(app.running_task, 'Update Selected')
        app.render_available_updates.assert_called_once()
        thread.assert_called_once_with(target=app.upgrade_selected_worker,
                                       args=([self.PACKAGES[0]],), daemon=True)
        thread.return_value.start.assert_called_once()

    @patch('main.threading.Thread')
    @patch('main.messagebox.askyesno', return_value=False)
    def test_cancel_preserves_cached_updates(self, confirm, thread):
        for method in (RaksToolKit.start_upgrade_all, RaksToolKit.start_upgrade_selected):
            with self.subTest(method=method.__name__):
                app = self.make_app()
                method(app)
                self.assertEqual(app.available_updates, self.PACKAGES)
                self.assertEqual(app.selected_update_ids, {'Test.App'})
                self.assertEqual(app.health_updates_at, 'cached')
                self.assertIsNone(app.running_task)
                app.render_available_updates.assert_not_called()
        thread.assert_not_called()

    @patch('main.threading.Thread')
    @patch('main.messagebox.askyesno')
    def test_running_task_prevents_upgrade(self, confirm, thread):
        for method in (RaksToolKit.start_upgrade_all, RaksToolKit.start_upgrade_selected):
            app = self.make_app()
            app.running_task = 'SFC Scan'
            method(app)
            self.assertEqual(app.available_updates, self.PACKAGES)
        confirm.assert_not_called()
        thread.assert_not_called()


if __name__ == '__main__':
    unittest.main()
