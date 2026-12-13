"""Bounded memory helpers for the single-worker TIOM service."""
import logging
import threading
from functools import wraps
from pathlib import Path
from time import monotonic

logger = logging.getLogger("uvicorn.error").getChild("memory")
_heavy_lock = threading.RLock()


class TimedInspector:
    """Cache stable schema metadata for one engine, not transactional data."""
    def __init__(self, factory, ttl=300, clock=monotonic):
        self.factory = factory
        self.ttl = ttl
        self.clock = clock
        self.lock = threading.RLock()
        self.bind = None
        self.inspector = None
        self.expires = 0

    def read(self, bind, callback):
        with self.lock:
            now = self.clock()
            if self.inspector is None or self.bind is not bind or now >= self.expires:
                inspector = self.factory(bind)
                self.bind, self.inspector = bind, inspector
                self.expires = now + self.ttl
            return callback(self.inspector)


def memory_mib():
    """Use cgroup usage on Render; fall back to process RSS on Linux."""
    for path in ("/sys/fs/cgroup/memory.current",
                 "/sys/fs/cgroup/memory/memory.usage_in_bytes"):
        try:
            return int(Path(path).read_text().strip()) / 1048576
        except (OSError, ValueError):
            pass
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1]) / 1024
    except (OSError, ValueError, IndexError):
        pass
    return None


def log_memory(operation, phase):
    usage = memory_mib()
    if usage is not None:
        logger.log(logging.WARNING if usage >= 400 else logging.INFO,
                   "memory operation=%s phase=%s usage_mib=%.1f", operation, phase, usage)


def run_heavy(fn, *args, **kwargs):
    """Serialize known expensive work without skipping or changing results."""
    with _heavy_lock:
        log_memory(fn.__name__, "start")
        try:
            return fn(*args, **kwargs)
        finally:
            log_memory(fn.__name__, "end")


def heavy_operation(fn):
    @wraps(fn)
    def wrapped(*args, **kwargs):
        return run_heavy(fn, *args, **kwargs)
    return wrapped


def file_chunks(stream, chunk_size=256 * 1024):
    try:
        while chunk := stream.read(chunk_size):
            yield chunk
    finally:
        stream.close()
