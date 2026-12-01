"""External worker orchestration. Only call with trusted private paths.
The launcher must wait for the ready signal before closing the parent.
"""
import ctypes
import os
import subprocess
from pathlib import Path

from modules.update_install import install_staged


def wait_for_parent(pid, ready, timeout_ms=60000):
    """Acquire a Windows process handle before signalling readiness."""
    if os.name != 'nt':
        raise OSError('Windows required')
    if pid <= 0 or pid == os.getpid():
        raise ValueError('Invalid parent PID')
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.WaitForSingleObject.restype = wintypes.DWORD
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel.CloseHandle.restype = wintypes.BOOL
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        ready()
        result = kernel.WaitForSingleObject(handle, timeout_ms)
        if result == 258:
            raise TimeoutError('Application did not close in time')
        if result != 0:
            raise ctypes.WinError(ctypes.get_last_error())
    finally:
        kernel.CloseHandle(handle)


def restart(installed):
    exe = Path(installed).resolve() / 'RaksToolKit.exe'

    env = os.environ.copy()
    env['PYINSTALLER_RESET_ENVIRONMENT'] = '1'

    subprocess.Popen(
        [str(exe)],
        cwd=str(exe.parent),
        shell=False,
        env=env,
    )


def run_update(pid, staged, installed, ready, report, *, wait=wait_for_parent,
               install=install_staged, launch=restart):
    """Wait, install, restart. Keep backup for later recovery.

    No restart after failed swap: rollback may itself have failed.
    A successful process launch is not a health check.
    """
    try:
        wait(pid, ready)
    except Exception as exc:
        report(f'Wait failed: {exc}')
        return 1
    try:
        backup = install(staged, installed)
    except Exception as exc:
        report(f'Installation failed: {exc}')
        return 2
    report(f'Installed; backup retained at {backup}')
    try:
        launch(installed)
    except Exception as exc:
        report(f'Restart failed: {exc}; backup retained at {backup}')
        return 3
    report('Restart requested successfully')
    return 0
