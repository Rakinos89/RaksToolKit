"""Read-only GitHub release discovery for RaksToolKit."""
import json
import re
from dataclasses import dataclass
from urllib.request import Request, urlopen

RELEASE_URL = 'https://api.github.com/repos/Rakinos89/RaksToolKit/releases/latest'


def version_key(version):
    match = re.fullmatch(r'v?(\d+)\.(\d+)\.(\d+)(-dev)?', version)
    if not match:
        raise ValueError(f'Unsupported version: {version}')
    return (*map(int, match.groups()[:3]), 0 if match[4] else 1)


@dataclass(frozen=True)
class ReleaseInfo:
    version: str
    archive_url: str | None
    checksum_url: str | None

    def is_newer_than(self, installed):
        return version_key(self.version) > version_key(installed)


def parse_release(data):
    if data.get('draft') or data.get('prerelease'):
        raise ValueError('Expected a stable release')
    version = data['tag_name']
    if version_key(version)[-1] != 1:
        raise ValueError('Expected a stable version')
    name = f'RaksToolKit-v{version.lstrip("v")}-Windows-x64.zip'
    assets = {a['name']: a['browser_download_url'] for a in data.get('assets', [])}
    return ReleaseInfo(version, assets.get(name), assets.get(name + '.sha256.txt'))


def fetch_latest_release(timeout=10):
    """Fetch release metadata; network and parsing errors propagate to caller."""
    request = Request(RELEASE_URL, headers={
        'Accept': 'application/vnd.github+json',
        'User-Agent': 'RaksToolKit',
    })
    with urlopen(request, timeout=timeout) as response:
        return parse_release(json.load(response))
