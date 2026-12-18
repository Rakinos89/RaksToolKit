"""Headless tests for bounded UI dispatch and failure recovery."""
import queue
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, call, patch

import main


class EventQueueTests(unittest.TestCase):
    def setUp(self):
        clock = patch('main.time.monotonic', return_value=0)
        self.clock = clock.start()
        self.addCleanup(clock.stop)
        record = patch('main.record')
        self.record = record.start()
        self.addCleanup(record.stop)

    def app(self, *events):
        app = SimpleNamespace(
            events=queue.Queue(), running_task='SFC Scan', current_page='Dashboard',
            dashboard_busy=True, storage_busy=True, gaming_busy=True,
            power_plan_refresh_busy=True, selected_update_ids={'Test.App'},
            available_updates=[('Test', 'Test.App', '1', '2')],
            append_log=Mock(), set_maintenance_status=Mock(),
            set_power_plan_status=Mock(), update_task_buttons=Mock(),
            update_power_plan_buttons=Mock(), render_available_updates=Mock(),
            render_dashboard=Mock(), render_storage=Mock(),
            refresh_app_install_button=Mock(), after=Mock(),
            process_events=Mock(), start_power_plan_refresh=Mock(),
        )
        for event in events:
            app.events.put(event)
        return app

    def drain(self, app):
        main.RaksToolKit.process_events(app)

    def test_idle_uses_normal_interval(self):
        app = self.app()
        self.drain(app)
        app.after.assert_called_once_with(main.EVENT_IDLE_DELAY_MS, app.process_events)
        app.refresh_app_install_button.assert_called_once()

    def test_large_batch_is_bounded_and_fifo_preserved(self):
        count = main.EVENT_BATCH_LIMIT + 10
        app = self.app(*(('line', str(i)) for i in range(count)))
        self.drain(app)
        self.assertEqual(app.events.qsize(), 10)
        self.assertEqual(app.append_log.call_args_list,
                         [call(str(i)) for i in range(main.EVENT_BATCH_LIMIT)])
        app.after.assert_called_once_with(main.EVENT_BACKLOG_DELAY_MS, app.process_events)
        self.drain(app)
        self.assertTrue(app.events.empty())
        self.assertEqual(app.append_log.call_args_list, [call(str(i)) for i in range(count)])
        app.after.assert_called_with(main.EVENT_IDLE_DELAY_MS, app.process_events)

    def test_time_budget_yields_even_before_count_limit(self):
        app = self.app(('line', 'first'), ('line', 'second'))
        self.clock.side_effect = [0, main.EVENT_BATCH_SECONDS + 0.001]
        self.drain(app)
        app.append_log.assert_called_once_with('first')
        self.assertEqual(app.events.qsize(), 1)
        app.after.assert_called_once_with(main.EVENT_BACKLOG_DELAY_MS, app.process_events)

    def test_done_after_backlog_does_not_unlock_early(self):
        app = self.app(*(('line', 'progress') for _ in range(main.EVENT_BATCH_LIMIT)),
                       ('done', 'SFC Scan', 0))
        self.drain(app)
        self.assertEqual(app.running_task, 'SFC Scan')
        self.drain(app)
        self.assertIsNone(app.running_task)
        app.update_task_buttons.assert_called_once()

    def test_bad_event_does_not_block_following_event(self):
        app = self.app((), ('unexpected', 'private payload'), ('line', 'next'))
        self.drain(app)
        app.append_log.assert_called_once_with('next')
        self.assertEqual(self.record.call_count, 2)
        self.assertNotIn('private payload', str(self.record.call_args_list))
        self.assertEqual(app.running_task, 'SFC Scan')

    def test_render_exception_does_not_break_other_workers(self):
        app = self.app(('dashboard_result', {}, [], None),
                       ('storage_result', {'status': 'ok'}))
        app.render_dashboard.side_effect = RuntimeError('private path')
        self.drain(app)
        self.assertFalse(app.dashboard_busy)
        self.assertFalse(app.storage_busy)
        app.render_storage.assert_called_once()
        self.assertEqual(app.running_task, 'SFC Scan')
        self.record.assert_called_once_with('UI event dispatch failed (RuntimeError).')
        app.after.assert_called_once()

    def test_progress_exception_keeps_active_task(self):
        app = self.app(('line', 'progress'))
        app.append_log.side_effect = RuntimeError('widget destroyed')
        self.drain(app)
        self.assertEqual(app.running_task, 'SFC Scan')
        app.update_task_buttons.assert_not_called()
        app.after.assert_called_once()

    def test_terminal_log_failure_releases_task_and_recovers_controls(self):
        for event in (
                ('done', 'SFC Scan', 0),
                ('error', 'SFC Scan', 'failed'),
                ('cleanup_done', 'scan', {'temp'}, {'temp': (1, 10)}),
                ('selected_upgrades_done', 1, 0),
                ('power_applied',)):
            with self.subTest(event=event[0]):
                app = self.app(event)
                app.append_log.side_effect = RuntimeError('widget gone')
                self.drain(app)
                self.assertIsNone(app.running_task)
                app.update_task_buttons.assert_called_once()
                app.update_power_plan_buttons.assert_called_once()
                app.after.assert_called_once()
                if event[0] == 'selected_upgrades_done':
                    self.assertIsNone(app.available_updates)
                    self.assertEqual(app.selected_update_ids, set())

    def test_failed_control_recovery_does_not_stop_following_events(self):
        app = self.app(('done', 'SFC Scan', 0), ('storage_result', {}))
        app.append_log.side_effect = RuntimeError('log error')
        app.update_task_buttons.side_effect = RuntimeError('control error')
        self.drain(app)
        app.update_power_plan_buttons.assert_called_once()
        app.render_storage.assert_called_once()
        app.after.assert_called_once()

    def test_install_button_failure_still_rearms(self):
        app = self.app()
        app.refresh_app_install_button.side_effect = RuntimeError('widget error')
        self.drain(app)
        self.record.assert_called_once_with('UI install button refresh failed (RuntimeError).')
        app.after.assert_called_once()

    def test_activity_log_failure_still_processes_events(self):
        app = self.app((), ('line', 'next'))
        self.record.side_effect = OSError('disk error')
        self.drain(app)
        app.append_log.assert_called_once_with('next')
        app.after.assert_called_once()

    def test_handler_queue_empty_is_not_mistaken_for_empty_queue(self):
        app = self.app(('dashboard_result', {}, [], None), ('line', 'next'))
        app.render_dashboard.side_effect = queue.Empty
        self.drain(app)
        app.append_log.assert_called_once_with('next')
        self.record.assert_called_once()

    def test_navigation_does_not_render_inactive_gaming_widgets(self):
        app = self.app(('gaming_data', {}, []))
        app.current_page = 'Storage'
        self.drain(app)
        self.assertFalse(app.gaming_busy)
        self.assertEqual(app.running_task, 'SFC Scan')
        self.record.assert_not_called()

    def test_destroyed_window_does_not_crash_on_rearm(self):
        app = self.app()
        app.after.side_effect = main.TclError('window destroyed')
        self.drain(app)
        app.after.assert_called_once()


if __name__ == '__main__':
    unittest.main()
