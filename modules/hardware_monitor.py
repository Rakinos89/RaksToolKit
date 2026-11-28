"""Read-only hardware snapshots. Missing readings are represented by None."""
import math
import psutil
from modules.hardware import cpu_name, windows_name


def _read(call):
    try:
        return call()
    except (OSError, RuntimeError, ValueError, AttributeError, psutil.Error):
        return None


def _number(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if math.isfinite(value) and value >= 0:
            return value
    return None


CPU_SAMPLE_INTERVAL = 0.25


def system_snapshot(identity=None):
    """Return numeric readings in bytes, MHz and percent, without UI formatting."""
    # Each dashboard refresh runs in a new worker thread. Use a self-contained
    # sampling window instead of relying on per-thread psutil history.
    memory = _read(psutil.virtual_memory)
    frequency = _read(psutil.cpu_freq)
    if identity is None:
        identity = identity_snapshot()
    return {
        **identity,
        'cpu_percent': _number(_read(lambda: psutil.cpu_percent(interval=CPU_SAMPLE_INTERVAL))),
        'cpu_frequency_mhz': _number(getattr(frequency, 'current', None)),
        'memory_total_bytes': _number(getattr(memory, 'total', None)),
        'memory_available_bytes': _number(getattr(memory, 'available', None)),
        'memory_percent': _number(getattr(memory, 'percent', None)),
    }


def volume_snapshot():
    """Enumerate mounted volumes, retaining entries with unavailable usage."""
    partitions = _read(lambda: psutil.disk_partitions(all=False)) or []
    volumes = []
    for partition in partitions:
        usage = _read(lambda: psutil.disk_usage(partition.mountpoint))
        volumes.append({
            'device': partition.device,
            'mountpoint': partition.mountpoint,
            'filesystem': partition.fstype,
            'total_bytes': _number(getattr(usage, 'total', None)),
            'free_bytes': _number(getattr(usage, 'free', None)),
            'used_bytes': _number(getattr(usage, 'used', None)),
            'percent': _number(getattr(usage, 'percent', None)),
        })
    return volumes


def identity_snapshot():
    return {
        'cpu_name': _read(cpu_name),
        'os_name': _read(windows_name),
        'physical_cores': _number(_read(lambda: psutil.cpu_count(logical=False))),
        'logical_cores': _number(_read(psutil.cpu_count)),
    }


class DashboardSampler:
    """Cache slow readings; used by one dashboard worker at a time."""

    def __init__(self, clock=None):
        import time
        self.clock = clock or time.monotonic
        self.identity = None
        self.volumes = None
        self.identity_at = 0
        self.volumes_at = 0

    def snapshot(self):
        now = self.clock()
        if self.identity is None or now - self.identity_at >= 60:
            self.identity = identity_snapshot()
            self.identity_at = self.clock()
        system = system_snapshot(self.identity)
        if self.volumes is None or self.clock() - self.volumes_at >= 5:
            self.volumes = volume_snapshot()
            self.volumes_at = self.clock()
        return system, self.volumes
