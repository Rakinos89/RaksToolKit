"""Non-destructive GPU cache and Gaming worker regression tests."""
import queue
import subprocess
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from modules import gpu_monitor as gpu


class GPUSamplerTests(unittest.TestCase):
    def setUp(self):
        self.now = 0
        self.sampler = gpu.GPUSampler(clock=lambda: self.now)
        detect = patch.object(gpu, '_adapter_names', return_value=['NVIDIA Test'])
        self.detect = detect.start()
        self.addCleanup(detect.stop)
        backend = patch.object(gpu, '_fill_nvidia', side_effect=lambda info: info)
        self.nvidia = backend.start()
        self.addCleanup(backend.stop)

    def test_one_minute_of_polling_queries_identity_once(self):
        for self.now in range(0, 60, 2):
            self.sampler.snapshot()
        self.assertEqual(self.detect.call_count, 1)
        self.assertEqual(self.nvidia.call_count, 30)
        self.now = 60
        self.sampler.snapshot()
        self.assertEqual(self.detect.call_count, 2)
        self.assertEqual(self.nvidia.call_count, 31)

    def test_live_values_and_result_objects_are_not_cached(self):
        self.nvidia.side_effect = lambda info: dict(info, utilization=f'{self.now}%')
        first = self.sampler.snapshot()
        self.now = 2
        second = self.sampler.snapshot()
        self.assertEqual(first['utilization'], '0%')
        self.assertEqual(second['utilization'], '2%')
        self.assertIsNot(first, second)
        self.detect.assert_called_once()

    def test_empty_detection_retries_then_recovers(self):
        self.detect.side_effect = [[], ['NVIDIA Test']]
        self.assertEqual(self.sampler.snapshot()['vendor'], 'Unknown')
        self.now = 9
        self.assertEqual(self.sampler.snapshot()['name'], 'Unavailable')
        self.detect.assert_called_once()
        self.nvidia.assert_not_called()
        self.now = 10
        self.assertEqual(self.sampler.snapshot()['vendor'], 'NVIDIA')
        self.assertEqual(self.detect.call_count, 2)

    def test_unrecognized_adapter_retries(self):
        self.detect.side_effect = [['Microsoft Basic Display Adapter'], ['Intel Test']]
        self.assertEqual(self.sampler.snapshot()['vendor'], 'Unknown')
        self.now = 10
        self.assertEqual(self.sampler.snapshot()['vendor'], 'Intel')

    def test_failed_refresh_does_not_keep_stale_name(self):
        self.detect.side_effect = [['NVIDIA Test'], []]
        self.sampler.snapshot()
        self.now = 60
        result = self.sampler.snapshot()
        self.assertEqual(result['name'], 'Unavailable')
        self.assertEqual(result['utilization'], 'Unavailable')
        self.nvidia.assert_called_once()

    def test_manual_refresh_bypasses_cache(self):
        self.detect.side_effect = [['NVIDIA Test'], ['AMD Test']]
        self.sampler.snapshot()
        with patch.object(gpu, '_fill_amd', side_effect=lambda info: info) as amd:
            self.now = 2
            result = self.sampler.snapshot(force_identity=True)
            self.assertEqual(result['vendor'], 'AMD')
            self.now = 4
            self.sampler.snapshot()
            self.assertEqual(amd.call_count, 2)
        self.assertEqual(self.detect.call_count, 2)

    def test_amd_live_backend_is_called_for_each_sample(self):
        self.detect.return_value = ['AMD Test']
        with patch.object(gpu, '_fill_amd', side_effect=lambda info: info) as amd:
            for self.now in (0, 2, 4):
                self.assertEqual(self.sampler.snapshot()['vendor'], 'AMD')
            self.assertEqual(amd.call_count, 3)
        self.detect.assert_called_once()
        self.nvidia.assert_not_called()

    def test_expiry_is_measured_after_slow_detection(self):
        def slow_query():
            self.now += 12
            return ['NVIDIA Test']
        self.detect.side_effect = slow_query
        self.sampler.snapshot()
        self.now = 71
        self.sampler.snapshot()
        self.detect.assert_called_once()
        self.now = 72
        self.sampler.snapshot()
        self.assertEqual(self.detect.call_count, 2)

    def test_separate_instances_have_independent_caches(self):
        self.sampler.snapshot()
        gpu.GPUSampler(clock=lambda: self.now).snapshot()
        self.assertEqual(self.detect.call_count, 2)

    def test_standalone_gpu_info_remains_uncached(self):
        gpu.gpu_info()
        gpu.gpu_info()
        self.assertEqual(self.detect.call_count, 2)


class AdapterParsingTests(unittest.TestCase):
    @patch.object(gpu.subprocess, 'run')
    def test_malformed_identity_is_not_cached_as_a_name(self, run):
        for value in ('{}', '"  "', '[null, 42, {}]', 'null', '123', 'bad JSON'):
            with self.subTest(value=value):
                run.return_value = SimpleNamespace(returncode=0, stdout=value)
                self.assertEqual(gpu._adapter_names(), [])

    @patch.object(gpu.subprocess, 'run')
    def test_valid_string_and_list(self, run):
        for value, expected in (
                ('" NVIDIA Test "', ['NVIDIA Test']),
                ('["AMD Test", "Intel Test", null]', ['AMD Test', 'Intel Test'])):
            run.return_value = SimpleNamespace(returncode=0, stdout=value)
            self.assertEqual(gpu._adapter_names(), expected)

    @patch.object(gpu.subprocess, 'run', side_effect=subprocess.TimeoutExpired('powershell', 12))
    def test_timeout_returns_empty_detection(self, run):
        self.assertEqual(gpu._adapter_names(), [])


class GamingWorkerTests(unittest.TestCase):
    def make_app(self):
        return SimpleNamespace(
            gaming_busy=False, current_page='Gaming', gaming_status=Mock(),
            gaming_worker=Mock(), gpu_sampler=Mock(), events=queue.Queue())

    @patch('main.threading.Thread')
    def test_manual_and_automatic_refresh_flags(self, thread):
        for force in (False, True):
            app = self.make_app()
            main.RaksToolKit.start_gaming_refresh(app, force_identity=force)
            self.assertTrue(app.gaming_busy)
            thread.assert_called_with(target=app.gaming_worker,
                                      kwargs={'force_identity': force}, daemon=True)

    @patch('main.threading.Thread')
    def test_busy_worker_is_not_overlapped_even_on_manual_refresh(self, thread):
        app = self.make_app()
        app.gaming_busy = True
        main.RaksToolKit.start_gaming_refresh(app, force_identity=True)
        thread.assert_not_called()

    @patch('main.game_processes', return_value=[('game.exe', 42, 256)])
    def test_worker_samples_and_emits_existing_event_shape(self, games):
        app = self.make_app()
        main.RaksToolKit.gaming_worker(app, force_identity=True)
        app.gpu_sampler.snapshot.assert_called_once_with(force_identity=True)
        self.assertEqual(app.events.get_nowait(),
                         ('gaming_data', app.gpu_sampler.snapshot.return_value, games.return_value))

    def test_worker_failure_is_queued(self):
        app = self.make_app()
        app.gpu_sampler.snapshot.side_effect = RuntimeError('GPU error')
        main.RaksToolKit.gaming_worker(app)
        self.assertEqual(app.events.get_nowait(), ('gaming_error', 'GPU error'))


if __name__ == '__main__':
    unittest.main()
