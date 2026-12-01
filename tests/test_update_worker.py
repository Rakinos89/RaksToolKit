import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock, patch
from modules.update_worker import restart, run_update


class UpdateWorkerTests(unittest.TestCase):
    def setUp(self):
        self.ready = Mock()
        self.report = Mock()
        self.wait = Mock(side_effect=lambda pid, ready: ready())
        self.install = Mock(return_value='backup')
        self.launch = Mock()

    def run_worker(self):
        return run_update(123, 'staged', 'installed', self.ready, self.report,
                          wait=self.wait, install=self.install, launch=self.launch)

    def test_success(self):
        calls = Mock()
        for name in ('wait', 'install', 'launch'):
            calls.attach_mock(getattr(self, name), name)
        self.assertEqual(self.run_worker(), 0)
        self.assertEqual([c[0] for c in calls.mock_calls], ['wait', 'install', 'launch'])
        self.ready.assert_called_once()
        self.launch.assert_called_once_with('installed')

    def test_timeout(self):
        self.wait.side_effect = TimeoutError()
        self.assertEqual(self.run_worker(), 1)
        self.install.assert_not_called()
        self.launch.assert_not_called()

    def test_install_failure(self):
        self.install.side_effect = OSError('swap failed')
        self.assertEqual(self.run_worker(), 2)
        self.launch.assert_not_called()

    def test_restart_failure(self):
        self.launch.side_effect = OSError('launch failed')
        self.assertEqual(self.run_worker(), 3)
        self.assertIn('backup', self.report.call_args.args[0])

    def test_restart_independent_runtime_environment(self):
        with tempfile.TemporaryDirectory() as directory:
            installed = Path(directory).resolve()
            with patch.dict(os.environ, {'PYINSTALLER_RESET_ENVIRONMENT': '0',
                                         'RAKS_TEST_SENTINEL': 'preserved'}):
                with patch('modules.update_worker.subprocess.Popen') as popen:
                    restart(installed)
                    popen.assert_called_once()
                    args, kwargs = popen.call_args
                    self.assertEqual(args, ([str(installed / 'RaksToolKit.exe')],))
                    self.assertEqual(kwargs['cwd'], str(installed))
                    self.assertFalse(kwargs['shell'])
                    self.assertEqual(kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')
                    self.assertEqual(kwargs['env']['RAKS_TEST_SENTINEL'], 'preserved')
                    self.assertEqual(os.environ['PYINSTALLER_RESET_ENVIRONMENT'], '0')
