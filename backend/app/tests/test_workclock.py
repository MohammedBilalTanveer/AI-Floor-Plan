"""The search's clock counts its own CPU time, not the wall clock (planning/workclock.py, BUG_REGISTER.md F-025).

The generator's budgets used to read the wall clock, so a busy or slower machine fit fewer layouts in each and could
return a weaker plan for the same input: a 45 x 58 ft west-road house lost its south-west master bedroom on CI and with
six runs at once (old code too), while it was exact on an idle machine.
"""
import threading
import time

import app.planning.solver as solver_mod
import app.planning.workclock as wc
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings


def _burn(seconds: float) -> None:
    end = time.thread_time() + seconds
    while time.thread_time() < end:
        pass


def test_waiting_does_not_spend_the_budget_but_the_wall_clock_still_bounds_it():
    """Time the search's threads spend waiting (another job holding the CPU) does not count; the clock still runs at
    least at 1/WALL_SLACK of the wall clock's pace, so a much slower machine still stops."""
    c = wc.WorkClock(1)
    if not c.cpu:
        return  # (no per-thread CPU clock here: it is the wall clock)
    time.sleep(0.3)
    e = c.elapsed()
    assert 0.3 / wc.WALL_SLACK - 0.02 <= e < 0.2


def test_cpu_work_counts_at_the_reference_pace():
    c = wc.WorkClock(1)
    if not c.cpu:
        return
    _burn(0.3)
    assert abs(c.elapsed() - 0.3 * c.scale) < 0.1 * c.scale + 0.05


def test_pool_workers_count_divided_by_their_overlap():
    c = wc.WorkClock(2)
    if not c.cpu:
        return
    work = c.pooled(_burn)
    for _ in range(2):  # (one after the other, so the wall clock (0.4 s) is no cap)
        t = threading.Thread(target=work, args=(0.2,))
        t.start()
        t.join()
    # two workers' 0.4 s of CPU, counted as the work of 1.4 workers
    assert abs(c.elapsed() - 0.4 / c.overlap * c.scale) < 0.08 * c.scale + 0.05


def test_workers_side_by_side_never_run_the_clock_ahead_of_the_wall_clock():
    """Two workers side by side: however much they overlap (the 1.4 assumed was measured on one machine; where the
    solver's threads overlap more, the uncapped clock ran ahead of the wall), the clock reads at most the wall time, so an idle machine never searches
    less than it did on the wall clock."""
    c = wc.WorkClock(2)
    if not c.cpu:
        return
    work = c.pooled(_burn)
    ts = [threading.Thread(target=work, args=(0.3,)) for _ in range(2)]
    for t in ts:
        t.start()
    for t in ts:
        t.join()
    assert c.elapsed() <= (time.monotonic() - c.wall0) * c.scale + 1e-6


def test_the_jobs_own_end_stops_every_budget():
    c = wc.WorkClock(1, hard_deadline=time.monotonic() - 1.0)
    assert c.now() == float("inf")


def test_the_measured_speed_comes_in_steps():
    """``generation_speed`` 0: the measured speed is rounded to steps of about 19%, so small noise does not move it."""
    assert wc.WorkClock(1).scale == 1.0  # (the default: CPU seconds as they are)
    s = wc.speed()
    k = wc.math.log2(s) * wc.SPEED_STEPS_PER_DOUBLING
    assert abs(k - round(k)) < 1e-9


def test_the_wall_clock_setting():
    c = wc.WorkClock(1, cpu=False)
    time.sleep(0.1)
    assert c.elapsed() >= 0.1


def _house_45x58_west():
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 45, "length": 58, "unit": "ft", "facing": "west", "road_sides": ["west"]},
        "building": {"floors": 2, "house_type": "independent", "parking": True, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
                                          {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                          {"type": "bedroom"}, {"type": "bathroom"}]},
                   {"level": 1, "rooms": [{"type": "family_lounge"},
                                          {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok"
    return v.normalized


def _signature(out):
    best = out.candidates[0]
    assert best.validation.valid
    return (best.vastu.score, tuple(sorted((r.anchor, r.status) for r in best.vastu.anchors.rooms)))


def test_a_busy_machine_gives_the_same_plan(monkeypatch):
    """Every solve made 5 ms slower in wall time only, as when other jobs share the CPU: the 45 x 58 ft west-road house
    gets the same best plan as without the slowdown, on the same machine. (On the wall clock its anchor budgets ran out
    first and the south-west master bedroom was lost; which plan the unslowed run reaches depends on the machine's own
    speed, so the two runs are compared, not a fixed result.)"""
    req = _house_45x58_west()
    usual = _signature(LayoutGenerator(req, settings()).run())
    real = solver_mod.solve_tree
    import app.planning.generator as gen

    def slow(*a, **k):
        r = real(*a, **k)
        time.sleep(0.005)
        return r
    monkeypatch.setattr(gen, "solve_tree", slow)
    assert _signature(LayoutGenerator(req, settings()).run()) == usual
    assert wc.CURRENT.get() is None  # (the clock is the run's own, not left behind for the next search)
