import io
import json
import unittest
from unittest.mock import patch
from urllib.error import URLError
from modules.app_updater import version_key, parse_release, fetch_latest_release


def release(**kwargs):
    return dict(tag_name='v1.2.0', draft=False, prerelease=False, assets=[], **kwargs) if not kwargs else {**release(), **kwargs}


class AppUpdaterTests(unittest.TestCase):
    def test_numeric_order(self):
        self.assertGreater(version_key('1.10.0'), version_key('1.2.0'))

    def test_dev_order(self):
        self.assertGreater(version_key('1.2.0'), version_key('1.2.0-dev'))

    def test_invalid_version(self):
        with self.assertRaises(ValueError):
            version_key('latest')

    def test_comparison(self):
        info = parse_release(release())
        self.assertTrue(info.is_newer_than('1.1.0'))
        self.assertFalse(info.is_newer_than('1.2.0'))
        self.assertFalse(info.is_newer_than('1.3.0-dev'))

    def test_nonstable(self):
        for data in (release(draft=True), release(prerelease=True), release(tag_name='v1.2.0-dev')):
            with self.assertRaises(ValueError):
                parse_release(data)

    def test_assets(self):
        name = 'RaksToolKit-v1.2.0-Windows-x64.zip'
        info = parse_release(release(assets=[{'name': name, 'browser_download_url': 'https://example.com/zip'}, {'name': name + '.sha256.txt', 'browser_download_url': 'https://example.com/hash'}]))
        self.assertEqual(info.archive_url, 'https://example.com/zip')
        self.assertEqual(info.checksum_url, 'https://example.com/hash')

    def test_missing_assets(self):
        info = parse_release(release())
        self.assertIsNone(info.archive_url)
        self.assertIsNone(info.checksum_url)

    @patch('modules.app_updater.urlopen')
    def test_fetch(self, mock_open):
        mock_open.return_value = io.BytesIO(json.dumps(release()).encode())
        self.assertEqual(fetch_latest_release().version, 'v1.2.0')
        self.assertEqual(mock_open.call_args.kwargs['timeout'], 10)

    @patch('modules.app_updater.urlopen', side_effect=URLError('offline'))
    def test_network_error(self, _):
        with self.assertRaises(URLError):
            fetch_latest_release()
