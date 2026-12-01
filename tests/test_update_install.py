import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from modules.update_install import install_staged, RollbackError


class UpdateInstallTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        root = Path(self.temp.name).resolve()
        self.old = root / 'old' / 'RaksToolKit'
        self.new = root / 'new' / 'RaksToolKit'
        for path, data in ((self.old, b'old'), (self.new, b'new')):
            (path / '_internal').mkdir(parents=True)
            (path / 'RaksToolKit.exe').write_bytes(data)
            (path / '_internal' / 'runtime').write_bytes(data)

    def test_swap(self):
        backup = install_staged(self.new, self.old)
        self.assertEqual((self.old / 'RaksToolKit.exe').read_bytes(), b'new')
        self.assertEqual((backup / 'RaksToolKit.exe').read_bytes(), b'old')
        self.assertTrue(self.new.exists())

    def test_extra_files_rejected(self):
        (self.old / 'personal.txt').touch()
        with self.assertRaises(ValueError):
            install_staged(self.new, self.old)
        self.assertTrue((self.old / 'personal.txt').exists())

    def test_overlap(self):
        with self.assertRaises(ValueError):
            install_staged(self.old, self.old)

    def test_invalid_candidate(self):
        (self.new / 'RaksToolKit.exe').unlink()
        with self.assertRaises(ValueError):
            install_staged(self.new, self.old)
        self.assertTrue(self.old.exists())

    def test_copy_failure(self):
        with patch('modules.update_install.shutil.copytree', side_effect=OSError):
            with self.assertRaises(OSError):
                install_staged(self.new, self.old)
        self.assertEqual((self.old / 'RaksToolKit.exe').read_bytes(), b'old')

    def test_swap_failure_restores(self):
        rename = Path.rename
        def fail(path, target):
            if path.name == 'candidate':
                raise OSError('simulated lock')
            return rename(path, target)
        with patch.object(Path, 'rename', fail):
            with self.assertRaises(OSError):
                install_staged(self.new, self.old)
        self.assertEqual((self.old / 'RaksToolKit.exe').read_bytes(), b'old')

    def test_rollback_failure_retains_backup(self):
        rename = Path.rename
        def fail(path, target):
            if path.name in ('candidate', 'backup'):
                raise OSError('simulated lock')
            return rename(path, target)
        with patch.object(Path, 'rename', fail):
            with self.assertRaises(RollbackError):
                install_staged(self.new, self.old)
        backups = list(self.old.parent.glob('.RaksToolKit-swap-*/backup/RaksToolKit.exe'))
        self.assertEqual(len(backups), 1)
        self.assertEqual(backups[0].read_bytes(), b'old')
