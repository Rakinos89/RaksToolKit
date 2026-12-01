"""Prepare an external updater handover from a trusted portable installation."""
import os
import shutil
import subprocess
import tempfile
import time
from pathlib import Path
from dataclasses import dataclass


@dataclass(frozen=True)
class Handover:
    process: subprocess.Popen
    directory: Path
    control: Path


class UpdaterStopUnconfirmed(RuntimeError):
    """The worker may still be running; retain all update files."""


def launch_updater(staged, installed, *, timeout=20.0, popen=subprocess.Popen):
    """Return only after the worker signals readiness. Caller must exit promptly.

    Call with trusted private paths and exclusive application access. On success,
    retain both the staged tree and handover directory until the worker exits.
    On failure, do not shut down the application or retry until worker exit.
    """
    if not 0 < timeout <= 30:
        raise ValueError('Invalid readiness timeout')
    staged, installed = (Path(p).resolve(strict=True) for p in (staged, installed))
    if staged == installed or staged in installed.parents or installed in staged.parents:
        raise ValueError('Overlapping directories')
    for path in (staged, installed):
        if path.name != 'RaksToolKit' or not path.is_dir():
            raise ValueError('Expected portable application directory')
        if not (path / 'RaksToolKit.exe').is_file() or not (path / '_internal').is_dir():
            raise ValueError('Incomplete application directory')
    source = installed / '_internal' / 'RaksToolKitUpdater.exe'
    if not source.is_file():
        raise FileNotFoundError('Bundled updater not found')
    root = Path(tempfile.mkdtemp(prefix='RaksToolKit-handover-')).resolve()
    process = None
    try:
        for path in (installed, staged):
            if root == path or path in root.parents or root in path.parents:
                raise ValueError('Overlapping handover directory')
        control = root / 'control'
        control.mkdir()
        executable = root / 'RaksToolKitUpdater.exe'
        shutil.copy2(source, executable)
        args = [str(executable), '--pid', str(os.getpid()), '--staged', str(staged),
                '--installed', str(installed), '--control', str(control)]
        env = os.environ.copy()
        env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'
        with (root / 'launcher.log').open('wb') as log:
            process = popen(args, cwd=str(root), shell=False, stdin=subprocess.DEVNULL,
                            stdout=log, stderr=subprocess.STDOUT,
                            creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0),
                            env=env)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if process.poll() is not None:
                raise RuntimeError(f'Updater exited before handover: {process.returncode}')
            try:
                ready = (control / 'ready').read_text(encoding='ascii') == 'ready\n'
            except (FileNotFoundError, PermissionError):
                ready = False
            if ready and process.poll() is None:
                return Handover(process, root, control)
            time.sleep(0.05)
        raise TimeoutError('Updater readiness timed out')
    except BaseException as exc:
        if process is not None and process.poll() is None:
            try:
                process.kill()
                process.wait(timeout=5)
            except Exception as stop_error:
                raise UpdaterStopUnconfirmed(f'Cannot confirm updater stopped; keep application open. Logs: {root}') from stop_error
        # Preserve diagnostics, including worker.log, on failure.
        if isinstance(exc, Exception):
            raise RuntimeError(f'{exc}. Logs: {root}') from exc
        raise
