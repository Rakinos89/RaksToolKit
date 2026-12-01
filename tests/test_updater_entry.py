import tempfile
import unittest
from pathlib import Path
from updater_entry import main


class UpdaterEntryTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name)
        self.staged = root / 'stage' / 'RaksToolKit'
        self.installed = root / 'install' / 'RaksToolKit'
        self.control = root / 'control'
        for p in (self.staged, self.installed, self.control):
            p.mkdir(parents=True)

    def args(self):
        return ['--pid', '1', '--staged', str(self.staged), '--installed', str(self.installed), '--control', str(self.control)]

    def test_handover(self):
        def worker(pid, staged, installed, ready, report):
            self.assertEqual(pid, 1)
            self.assertEqual(staged, self.staged.absolute())
            ready()
            report('test success')
            return 0
        self.assertEqual(main(self.args(), worker=worker), 0)
        self.assertTrue((self.control / 'ready').exists())
        self.assertEqual((self.control / 'worker.log').read_text(), 'test success\n')

    def test_failure_code(self):
        self.assertEqual(main(self.args(), worker=lambda *a: 2), 2)

    def test_nonempty_control(self):
        (self.control / 'ready').touch()
        self.assertEqual(main(self.args(), worker=lambda *a: self.fail()), 4)

    def test_overlap(self):
        self.control = self.installed
        self.assertEqual(main(self.args(), worker=lambda *a: self.fail()), 4)
