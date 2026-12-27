"""The search's clock: how far a plan's search has got, in seconds of this reference machine's work.

The generator's budgets (the time limit, the ground floors' share, the anchor-first budget, the reserves kept for the
later steps) used to read the wall clock. On a busy or slower machine fewer layouts fit in each budget, so the same
input could give a weaker plan (BUG_REGISTER.md, F-025: a 45 x 58 ft house lost its south-west master bedroom on CI
and with six runs at once, on the old code too).

This clock counts the CPU time of the search's own threads instead: the generator's thread, plus the pool workers'
time divided by how much of it overlaps (``WORKER_OVERLAP``). A busy machine shares its cores out, but each thread
still spends about the same CPU time on the same work, so the budgets end after the same work. A machine much slower
or faster than the reference can be scaled to its pace (``Settings.generation_speed``: a factor, or 0 to time a short
fixed benchmark once per process, in CPU time too).

Two limits stay on the wall clock: the job's own end (``Settings.job_deadline_at``: past it the clock reads infinity, so
every budget is spent) and ``WALL_SLACK``: the clock never reads less than the wall time elapsed divided by it, so a
machine far slower than the reference still stops. Without per-thread CPU clocks (Windows) it is the wall clock.

Limit: runs sharing a physical core (hyperthreading) each run slower in CPU time as well (~10% here with three at once
on four vCPUs), so a plan that sits right at a budget's edge can still flip there. A CPU shared out in turns is fully
corrected.
"""
from __future__ import annotations

import contextvars
import math
import statistics
import threading
import time

WALL_SLACK = 3.0  # the clock runs at least at 1/WALL_SLACK of the wall clock's pace
# the benchmark's CPU seconds on the reference machine (the one the generator's budgets and the test campaigns were
# measured on): a machine taking twice that counts each CPU second as two of the reference's
REFERENCE_BENCH_S = 0.265
SPEED_MIN, SPEED_MAX = 0.25, 4.0  # (a benchmark outside this range is distrusted and clamped)
SPEED_STEPS_PER_DOUBLING = 4  # the speed is rounded to steps of 2**(1/4) (~19%): machines alike get exactly the same
# pool workers do not run fully side by side (the search's Python holds the interpreter lock): measured here, two workers
# do the work of about 1.4 and four of about 1.8, 1 + WORKER_OVERLAP * log2(workers). Their CPU time counts divided by it
WORKER_OVERLAP = 0.4

CURRENT: contextvars.ContextVar["WorkClock | None"] = contextvars.ContextVar("work_clock", default=None)

_speed: float | None = None
_speed_lock = threading.Lock()


def _thread_cpu_clock(ident: int):
    """A function giving thread ``ident``'s CPU seconds, readable from any thread; None where there is none."""
    try:
        cid = time.pthread_getcpuclockid(ident)  # type: ignore[attr-defined]
        time.clock_gettime(cid)  # type: ignore[attr-defined]
    except (AttributeError, OSError, OverflowError):
        return None
    return lambda: time.clock_gettime(cid)  # type: ignore[attr-defined]


def _benchmark() -> float:
    """A fixed piece of the search's kind of work (a small CP-SAT sizing model and a Python loop), in CPU seconds."""
    from ortools.sat.python import cp_model

    t0 = time.thread_time()
    for seed in range(3):
        m = cp_model.CpModel()
        xs = [m.NewIntVar(0, 400, f"x{i}") for i in range(24)]
        ws = [m.NewIntVar(20, 200, f"w{i}") for i in range(24)]
        for i in range(23):
            m.Add(xs[i] + ws[i] <= xs[i + 1])
        m.Add(xs[23] + ws[23] <= 4000)
        areas = []
        for i in range(24):
            a = m.NewIntVar(0, 40000, f"a{i}")
            m.AddMultiplicationEquality(a, [ws[i], ws[(i + 5) % 24]])
            areas.append(a)
        m.Minimize(sum(areas) - sum(ws))
        s = cp_model.CpSolver()
        s.parameters.num_workers = 1
        s.parameters.random_seed = seed
        s.parameters.max_deterministic_time = 0.5
        s.Solve(m)
    acc = 0
    for i in range(5_000_000):
        acc = (acc * 31 + i) % 1_000_003
    return max(1e-3, time.thread_time() - t0)


def speed() -> float:
    """Reference CPU seconds per CPU second of this machine (2.0: this machine is twice as fast). Timed once."""
    global _speed
    if _speed is None:
        with _speed_lock:
            if _speed is None:
                _benchmark()  # (a warm-up: imports, first-call costs)
                raw = REFERENCE_BENCH_S / statistics.median(_benchmark() for _ in range(3))
                step = round(SPEED_STEPS_PER_DOUBLING * math.log2(raw)) / SPEED_STEPS_PER_DOUBLING
                _speed = min(SPEED_MAX, max(SPEED_MIN, 2.0 ** step))
    return _speed


class WorkClock:
    """One plan's search clock (shared by the generator and the searches it starts, see ``CURRENT``)."""

    def __init__(self, workers: int = 1, hard_deadline: float | None = None, cpu: bool = True,
                 pace: float = 1.0) -> None:
        """``pace``: reference seconds per CPU second of this machine (``Settings.generation_speed``); 0 measures it
        with the benchmark (once per process, rounded to steps of ~19%; repeated measurements spread about ±15%, so
        an occasional process lands one step off). 1 counts CPU seconds as they are: the same plan whatever the load,
        exactly repeatable."""
        self.workers = max(1, workers)
        self.overlap = 1.0 + WORKER_OVERLAP * math.log2(self.workers)
        self.hard = hard_deadline  # wall clock (time.monotonic)
        self._lock = threading.Lock()
        self._pool_cpu = 0.0
        self._main = _thread_cpu_clock(threading.get_ident()) if cpu else None
        self.cpu = self._main is not None
        self.scale = (pace if pace > 0 else speed()) if self.cpu else 1.0  # (a benchmark run here is not counted)
        self.wall0 = time.monotonic()
        self._main0 = self._main() if self._main else 0.0

    def elapsed(self) -> float:
        """Reference seconds of search so far."""
        wall = time.monotonic() - self.wall0
        if not self.cpu:
            return wall
        with self._lock:
            pool = self._pool_cpu
        # (never ahead of the wall clock before the pace is applied: an idle machine searches exactly as long as on the
        # wall clock, whatever the workers' real overlap; only time the search did not get is given back)
        work = min(self._main() - self._main0 + pool / self.overlap, wall) * self.scale  # type: ignore[misc]
        return max(work, wall / WALL_SLACK)

    def now(self) -> float:
        """Comparable with ``now() + seconds`` deadlines; infinity once the job's own (wall-clock) end has passed."""
        if self.hard and time.monotonic() > self.hard:
            return float("inf")
        return self.wall0 + self.elapsed()

    def thread_cpu(self) -> float:
        """The calling thread's CPU seconds at the reference pace (for budgets of one kind of work)."""
        return time.thread_time() * self.scale if self.cpu else time.perf_counter()

    def pooled(self, fn):
        """``fn`` run on a pool worker: its CPU time counts towards the clock (divided by the number of workers)."""
        if not self.cpu:
            return fn

        def run(*a, **k):
            t = time.thread_time()
            try:
                return fn(*a, **k)
            finally:
                with self._lock:
                    self._pool_cpu += time.thread_time() - t
        return run
