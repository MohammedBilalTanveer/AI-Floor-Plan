"""Process memory helpers: resident set size now, a sampler that records the peak while something runs, and the
budget check the job manager uses to shed load before the server runs out of memory.

RSS (not Python's tracemalloc) is what the host's memory limit counts, and it includes what native libraries
(OR-Tools, Shapely) allocate outside Python's view, so it is the number to watch and to budget.
"""
from __future__ import annotations

import ctypes
import os
import sys
import threading

_MB = 1024 * 1024


def _rss_proc() -> float | None:
    try:  # Linux (Render, Docker): pages resident, second field of statm
        with open("/proc/self/statm", "rb") as f:
            return int(f.read().split()[1]) * os.sysconf("SC_PAGE_SIZE") / _MB
    except (OSError, ValueError, IndexError, AttributeError):
        return None


_WIN: tuple | None = None
_WIN_LOCK = threading.Lock()


def _win_api():
    """The Windows call and its structure, declared once (declaring them per call races between threads)."""
    global _WIN
    with _WIN_LOCK:
        if _WIN is None:
            from ctypes import wintypes

            class Counters(ctypes.Structure):
                _fields_ = [("cb", wintypes.DWORD), ("PageFaultCount", wintypes.DWORD)] + [(n, ctypes.c_size_t) for n in (
                    "PeakWorkingSetSize", "WorkingSetSize", "QuotaPeakPagedPoolUsage", "QuotaPagedPoolUsage",
                    "QuotaPeakNonPagedPoolUsage", "QuotaNonPagedPoolUsage", "PagefileUsage", "PeakPagefileUsage")]

            get_info = ctypes.windll.psapi.GetProcessMemoryInfo  # type: ignore[attr-defined]
            get_info.argtypes = [wintypes.HANDLE, ctypes.POINTER(Counters), wintypes.DWORD]
            get_info.restype = wintypes.BOOL
            cur = ctypes.windll.kernel32.GetCurrentProcess  # type: ignore[attr-defined]
            cur.restype = wintypes.HANDLE
            _WIN = (Counters, get_info, cur)
        return _WIN


def _rss_windows() -> float | None:
    if sys.platform != "win32":
        return None
    counters, get_info, cur = _win_api()
    c = counters()
    c.cb = ctypes.sizeof(c)
    return c.WorkingSetSize / _MB if get_info(cur(), ctypes.byref(c), c.cb) else None


def _rss_resource() -> float | None:
    try:  # macOS and other Unix: the peak is the best the stdlib offers
        import resource

        peak = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        return peak / _MB if sys.platform == "darwin" else peak / 1024
    except (ImportError, OSError, ValueError):
        return None


def rss_mb() -> float:
    """Resident memory of this process in MB (0.0 when the platform gives no way to read it)."""
    for read in (_rss_proc, _rss_windows, _rss_resource):
        v = read()
        if v is not None:
            return v
    return 0.0


class MemorySampler:
    """Records the peak RSS while a block runs::

        with MemorySampler() as m:
            do_work()
        m.start_mb, m.peak_mb, m.end_mb
    """

    def __init__(self, interval: float = 0.02) -> None:
        self.interval = interval
        self.start_mb = self.peak_mb = self.end_mb = 0.0
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def __enter__(self) -> MemorySampler:
        self.start_mb = self.peak_mb = rss_mb()
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="rss-sampler", daemon=True)
        self._thread.start()
        return self

    def _run(self) -> None:
        while not self._stop.wait(self.interval):
            self.peak_mb = max(self.peak_mb, rss_mb())

    def __exit__(self, *_exc) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join(timeout=1.0)
        self.end_mb = rss_mb()
        self.peak_mb = max(self.peak_mb, self.end_mb)

    @property
    def growth_mb(self) -> float:
        """How far the peak rose above where the block started."""
        return max(0.0, self.peak_mb - self.start_mb)


def over_budget(budget_mb: float, headroom_mb: float = 0.0) -> bool:
    """True when the process is using more than ``budget_mb`` (0 = no budget, never over) less ``headroom_mb``:
    the room a new job is expected to need on top of what is already resident."""
    if budget_mb <= 0:
        return False
    used = rss_mb()
    return used > 0 and used + headroom_mb > budget_mb


def collect() -> None:
    """Give memory back after a big job: a garbage collection, and on glibc a malloc trim (native allocators keep
    freed pages otherwise, so the resident size would stay at its peak)."""
    import gc

    gc.collect()
    try:
        ctypes.CDLL("libc.so.6").malloc_trim(0)
    except (OSError, AttributeError):
        pass


if __name__ == "__main__":  # python -m app.core.memory
    print(f"{rss_mb():.1f} MB resident")
