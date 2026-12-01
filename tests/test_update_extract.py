import shutil
import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch
from modules.update_extract import stage_update


class UpdateExtractTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.base = Path(self.temp.name)
        self.archive = self.base / 'update.zip'

    def make(self, extra=(), valid=True):
        with zipfile.ZipFile(self.archive, 'w') as z:
            if valid:
                z.writestr('RaksToolKit/RaksToolKit.exe', b'test executable')
                z.writestr('RaksToolKit/_internal/runtime.dll', b'test runtime')
            for name, data in extra:
                z.writestr(name, data)

    def reject(self):
        folder = self.base / 'stage'
        folder.mkdir()
        with patch('modules.update_extract.tempfile.mkdtemp', return_value=str(folder)):
            with self.assertRaises((ValueError, zipfile.BadZipFile)):
                stage_update(self.archive)
        self.assertFalse(folder.exists())

    def test_valid(self):
        self.make([('RaksToolKit/', b''), ('RaksToolKit/_internal/', b'')])
        root = stage_update(self.archive)
        self.addCleanup(shutil.rmtree, root.parent)
        self.assertEqual((root / 'RaksToolKit.exe').read_bytes(), b'test executable')
        self.assertTrue((root / '_internal/runtime.dll').is_file())
        self.assertTrue(self.archive.exists())

    def test_traversal(self):
        self.make([('RaksToolKit/../escape.txt', b'x')]); self.reject()

    def test_backslash_traversal(self):
        self.make([('RaksToolKit\\..\\escape.txt', b'x')]); self.reject()

    def test_absolute(self):
        self.make([('C:/escape.txt', b'x')]); self.reject()

    def test_reserved_name(self):
        self.make([('RaksToolKit/CON.txt', b'x')]); self.reject()

    def test_alternate_stream(self):
        self.make([('RaksToolKit/file:stream', b'x')]); self.reject()

    def test_case_collision(self):
        self.make([('RaksToolKit/RAKSTOOLKIT.EXE', b'x')]); self.reject()

    def test_file_directory_conflict(self):
        self.make([('RaksToolKit/_internal/runtime.dll/child', b'x')]); self.reject()

    def test_missing_layout(self):
        self.make(valid=False); self.reject()

    def test_symlink(self):
        entry = zipfile.ZipInfo('RaksToolKit/link')
        entry.create_system = 3
        entry.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.make([(entry, b'../outside')]); self.reject()

    def test_size_limit(self):
        self.make()
        with patch('modules.update_extract.MAX_EXTRACTED_BYTES', 1):
            self.reject()

    def test_invalid_zip(self):
        self.archive.write_bytes(b'not a zip'); self.reject()
