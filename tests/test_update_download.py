import hashlib
import io
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from modules.app_updater import ReleaseInfo
from modules.update_download import download_update, parse_checksum

NAME = 'RaksToolKit-v1.2.0-Windows-x64.zip'
URL = 'https://github.com/Rakinos89/RaksToolKit/releases/download/v1.2.0/' + NAME
RELEASE = ReleaseInfo('v1.2.0', URL, URL + '.sha256.txt')
DATA = b'example archive bytes'
CHECKSUM = (hashlib.sha256(DATA).hexdigest() + '  ' + NAME + '\r\n').encode('ascii')


def response(data, length=None):
    result = io.BytesIO(data)
    result.headers = {} if length is None else {'Content-Length': str(length)}
    return result


class UpdateDownloadTests(unittest.TestCase):
    def test_checksum_format(self):
        self.assertEqual(parse_checksum(CHECKSUM, NAME), hashlib.sha256(DATA).hexdigest())

    def test_wrong_filename(self):
        with self.assertRaises(ValueError):
            parse_checksum(CHECKSUM, 'wrong.zip')

    def test_malformed_checksum(self):
        with self.assertRaises(ValueError):
            parse_checksum(b'bad', NAME)

    @patch('modules.update_download.urlopen')
    def test_no_downgrade(self, opened):
        with self.assertRaises(ValueError):
            download_update(RELEASE, '1.3.0')
        opened.assert_not_called()

    @patch('modules.update_download.urlopen')
    def test_missing_checksum(self, opened):
        with self.assertRaises(ValueError):
            download_update(ReleaseInfo('v1.2.0', URL, None), '1.1.0')
        opened.assert_not_called()

    @patch('modules.update_download.urlopen')
    def test_verified_download(self, opened):
        opened.side_effect = [response(CHECKSUM), response(DATA, len(DATA))]
        updates = []
        archive = download_update(RELEASE, '1.2.0-dev', lambda *args: updates.append(args))
        self.addCleanup(shutil.rmtree, archive.parent)
        self.assertEqual(archive.read_bytes(), DATA)
        self.assertEqual(updates[-1], (len(DATA), len(DATA)))

    def test_failed_downloads_cleanup(self):
        for archive_response in (response(b'corrupt'), response(DATA, len(DATA)+1), OSError('offline')):
            with self.subTest(archive_response=archive_response), tempfile.TemporaryDirectory() as root:
                folder = Path(root) / 'update'
                folder.mkdir()
                with patch('modules.update_download.tempfile.mkdtemp', return_value=str(folder)), patch('modules.update_download.urlopen', side_effect=[response(CHECKSUM), archive_response]):
                    with self.assertRaises((ValueError, OSError)):
                        download_update(RELEASE, '1.1.0')
                self.assertFalse(folder.exists())
