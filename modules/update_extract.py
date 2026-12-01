"""Stage a verified portable release without touching the installed application."""
import re
import shutil
import stat
import tempfile
import zipfile
from pathlib import Path

MAX_EXTRACTED_BYTES = 2 * 1024**3
MAX_ENTRIES = 20000
ROOT = 'RaksToolKit'
_RESERVED = re.compile(r'^(CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³])$', re.I)


def _parts(info):
    name = info.orig_filename.replace('\\', '/')
    parts = name.rstrip('/').split('/')
    if name.startswith('/') or any(not p or p in ('.', '..') or p.endswith((' ', '.'))
            or any(ord(c) < 32 or c in '<>:"|?*' for c in p)
            or _RESERVED.fullmatch(p.split('.')[0].rstrip(' ')) for p in parts):
        raise ValueError('Unsafe archive path')
    if parts[0] != ROOT:
        raise ValueError('Unexpected archive root')
    mode = stat.S_IFMT(info.external_attr >> 16)
    if mode not in (0, stat.S_IFREG, stat.S_IFDIR) or info.external_attr & 0x400:
        raise ValueError('Unsupported archive entry type')
    if mode == stat.S_IFDIR and not info.is_dir():
        raise ValueError('Invalid directory entry')
    if len(parts) == 1 and not info.is_dir():
        raise ValueError('Invalid archive root')
    return parts


def stage_update(archive):
    """Return staged RaksToolKit directory; caller owns its temporary parent.

    Input must already have passed download verification. Never installs files.
    """
    staging = Path(tempfile.mkdtemp(prefix='RaksToolKit-stage-'))
    try:
        with zipfile.ZipFile(archive) as source:
            entries = source.infolist()
            if len(entries) > MAX_ENTRIES or sum(i.file_size for i in entries) > MAX_EXTRACTED_BYTES:
                raise ValueError('Archive exceeds extraction limits')
            seen = {}
            explicit = set()
            plan = []
            for info in entries:
                parts = _parts(info)
                key = tuple(p.casefold() for p in parts)
                if key in explicit:
                    raise ValueError('Duplicate archive entry')
                explicit.add(key)
                for n in range(1, len(parts)+1):
                    prefix = key[:n]
                    value = (tuple(parts[:n]), n < len(parts) or info.is_dir())
                    if prefix in seen and seen[prefix] != value:
                        raise ValueError('Conflicting archive paths')
                    seen[prefix] = value
                plan.append((info, parts))
            if seen.get((ROOT.casefold(), 'rakstoolkit.exe')) != ((ROOT, 'RaksToolKit.exe'), False):
                raise ValueError('Missing application executable')
            if not any(len(k) > 2 and k[:2] == (ROOT.casefold(), '_internal') and not v[1] for k,v in seen.items()):
                raise ValueError('Missing bundled runtime')
            written = 0
            for info, parts in plan:
                target = staging.joinpath(*parts)
                if info.is_dir():
                    target.mkdir(parents=True, exist_ok=True)
                    continue
                target.parent.mkdir(parents=True, exist_ok=True)
                count = 0
                with source.open(info) as inp, target.open('xb') as out:
                    while chunk := inp.read(65536):
                        count += len(chunk)
                        written += len(chunk)
                        if count > info.file_size or written > MAX_EXTRACTED_BYTES:
                            raise ValueError('Extraction limit exceeded')
                        out.write(chunk)
                if count != info.file_size:
                    raise ValueError('Incomplete archive entry')
        return staging / ROOT
    except BaseException:
        shutil.rmtree(staging)
        raise
