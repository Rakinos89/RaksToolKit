import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.update_handover import launch_updater


class FakeProcess:
    returncode = None

    def poll(self):
        return self.returncode

    def kill(self):
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode


class HandoverTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name).resolve()
        self.installed = self.root / 'installed' / 'RaksToolKit'
        self.staged = self.root / 'staged' / 'RaksToolKit'
        for path in (self.installed, self.staged):
            (path / '_internal').mkdir(parents=True)
            (path / 'RaksToolKit.exe').write_bytes(b'dummy')
        self.source = self.installed / '_internal' / 'RaksToolKitUpdater.exe'
        self.source.write_bytes(b'updater')
        self.work = self.root / 'handover'
        self.work.mkdir()
        p = patch('modules.update_handover.tempfile.mkdtemp', return_value=str(self.work))
        p.start()
        self.addCleanup(p.stop)

    def test_ready(self):
        def spawn(args, **kwargs):
            self.assertEqual(Path(args[0]).parent, self.work)
            self.assertEqual(Path(args[0]).read_bytes(), b'updater')
            self.assertEqual(kwargs['cwd'], str(self.work))
            self.assertFalse(kwargs['shell'])
            self.assertEqual(Path(args[args.index('--installed') + 1]), self.installed)
            self.assertEqual(Path(args[args.index('--staged') + 1]), self.staged)
            control = Path(args[args.index('--control') + 1])
            self.assertEqual(list(control.iterdir()), [])
            (control / 'ready').write_text('ready\n', encoding='ascii')
            return FakeProcess()
        result = launch_updater(self.staged, self.installed, popen=spawn)
        self.assertEqual(result.directory, self.work)
        self.assertIsNone(result.process.poll())

    def test_independent_runtime_environment(self):
        def spawn(args, **kwargs):
            self.assertEqual(kwargs['env']['PYINSTALLER_RESET_ENVIRONMENT'], '1')
            self.assertEqual(kwargs['env']['RAKS_TEST_SENTINEL'], 'preserved')
            self.assertEqual(os.environ['PYINSTALLER_RESET_ENVIRONMENT'], '0')
            control = Path(args[args.index('--control') + 1])
            (control / 'ready').write_text('ready\n', encoding='ascii')
            return FakeProcess()

        with patch.dict(os.environ, {'PYINSTALLER_RESET_ENVIRONMENT': '0',
                                     'RAKS_TEST_SENTINEL': 'preserved'}):
            launch_updater(self.staged, self.installed, popen=spawn)
            self.assertEqual(os.environ['PYINSTALLER_RESET_ENVIRONMENT'], '0')

    def test_missing_updater(self):
        self.source.unlink()
        with self.assertRaises(FileNotFoundError):
            launch_updater(self.staged, self.installed)

    def test_overlap(self):
        with self.assertRaises(ValueError):
            launch_updater(self.installed, self.installed)

    def test_early_exit(self):
        process = FakeProcess()
        process.returncode = 4
        with self.assertRaisesRegex(RuntimeError, 'exited before handover'):
            launch_updater(self.staged, self.installed, popen=lambda *a, **k: process)

    def test_timeout_stops_worker(self):
        process = FakeProcess()
        with self.assertRaisesRegex(RuntimeError, 'timed out'):
            launch_updater(self.staged, self.installed, timeout=0.01,
                           popen=lambda *a, **k: process)
        self.assertIsNotNone(process.poll())


if __name__ == '__main__':
    unittest.main()
