"""Download verified release archives without modifying the installation."""
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from urllib.request import Request, urlopen

from .app_updater import version_key

MAX_ARCHIVE_BYTES = 1024 * 1024 * 1024
CHUNK_SIZE = 64 * 1024


def parse_checksum(raw, filename):
    match = re.fullmatch(r'([0-9a-fA-F]{64})  ([^\r\n]+)', raw.decode('ascii').strip('\r\n'))
    if not match or match[2] != filename:
        raise ValueError('Invalid checksum or archive filename')
    return match[1].lower()


def download_update(release, installed_version, progress=None, timeout=30):
    """Return verified ZIP Path; caller owns its temporary parent directory.

    progress receives (bytes_received, total_bytes_or_None) on caller thread.
    Call from a worker thread. No extraction or installation is performed.
    """
    if version_key(release.version)[-1] != 1 or not release.is_newer_than(installed_version):
        raise ValueError('Expected a newer stable release')
    filename = f'RaksToolKit-v{release.version.lstrip("v")}-Windows-x64.zip'
    base = f'https://github.com/Rakinos89/RaksToolKit/releases/download/{release.version}/'
    if release.archive_url != base + filename or release.checksum_url != base + filename + '.sha256.txt':
        raise ValueError('Missing or unexpected official release assets')
    def request(url):
        return urlopen(Request(url, headers={'User-Agent': 'RaksToolKit'}), timeout=timeout)
    with request(release.checksum_url) as response:
        raw = response.read(4097)
        if len(raw) > 4096:
            raise ValueError('Checksum file too large')
        expected = parse_checksum(raw, filename)
    folder = Path(tempfile.mkdtemp(prefix='RaksToolKit-update-'))
    archive = folder / filename
    try:
        digest = hashlib.sha256()
        received = 0
        with request(release.archive_url) as response, archive.open('xb') as output:
            length = response.headers.get('Content-Length')
            total = int(length) if length is not None else None
            if total is not None and not 0 < total <= MAX_ARCHIVE_BYTES:
                raise ValueError('Invalid archive size')
            if progress:
                progress(0, total)
            while chunk := response.read(CHUNK_SIZE):
                received += len(chunk)
                if received > MAX_ARCHIVE_BYTES or (total is not None and received > total):
                    raise ValueError('Archive exceeds expected size')
                output.write(chunk)
                digest.update(chunk)
                if progress:
                    progress(received, total)
        if not received or (total is not None and received != total):
            raise ValueError('Incomplete archive download')
        if digest.hexdigest() != expected:
            raise ValueError('SHA-256 verification failed')
        return archive
    except BaseException:
        shutil.rmtree(folder)
        raise
