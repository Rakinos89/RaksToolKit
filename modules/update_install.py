"""Offline directory swap primitive. Caller must stop the app and own the paths.
Only dedicated portable folders are supported; no elevation or process launch.
"""
import os
import shutil
import stat
import tempfile
from pathlib import Path


class RollbackError(RuntimeError):
    """Manual recovery required; backup path is retained."""


def _plain(path):
    s = path.lstat()
    if path.is_symlink() or getattr(s, 'st_file_attributes', 0) & 0x400:
        raise ValueError(f'Linked path not supported: {path}')
    return s


def _validate(root):
    if not stat.S_ISDIR(_plain(root).st_mode):
        raise ValueError('Expected directory')
    if {p.name for p in root.iterdir()} != {'RaksToolKit.exe', '_internal'}:
        raise ValueError('Expected dedicated portable application directory')
    if not stat.S_ISREG(_plain(root / 'RaksToolKit.exe').st_mode):
        raise ValueError('Missing executable')
    if not stat.S_ISDIR(_plain(root / '_internal').st_mode):
        raise ValueError('Missing runtime')
    for folder, dirs, files in os.walk(root, followlinks=False):
        for name in dirs + files:
            mode = _plain(Path(folder) / name).st_mode
            if not (stat.S_ISDIR(mode) or stat.S_ISREG(mode)):
                raise ValueError('Unsupported file type')


def install_staged(staged, installed):
    """Copy staged tree beside installed tree, swap, retain old tree as backup.

    Return backup directory. On swap failure restore original directory.
    Caller must provide trusted, private paths and ensure exclusive access.
    Not crash-atomic; external launcher and recovery journal are future work.
    """
    staged, installed = map(lambda p: Path(os.path.abspath(p)), (staged, installed))
    for path in (staged, installed):
        for part in (path, *path.parents):
            _plain(part)
    if staged == installed or staged in installed.parents or installed in staged.parents:
        raise ValueError('Overlapping directories')
    if installed.name != 'RaksToolKit' or staged.name != 'RaksToolKit':
        raise ValueError('Unexpected directory name')
    _validate(staged)
    _validate(installed)
    work = Path(tempfile.mkdtemp(prefix='.RaksToolKit-swap-', dir=installed.parent))
    candidate, backup = work / 'candidate', work / 'backup'
    try:
        shutil.copytree(staged, candidate)
        _validate(candidate)
        installed.rename(backup)
    except Exception:
        shutil.rmtree(work)
        raise
    try:
        candidate.rename(installed)
    except Exception:
        try:
            backup.rename(installed)
        except Exception as exc:
            raise RollbackError(f'Restore manually from {backup}') from exc
        shutil.rmtree(work)
        raise
    return backup
