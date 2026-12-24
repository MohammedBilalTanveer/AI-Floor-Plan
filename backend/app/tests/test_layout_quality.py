"""Layout-quality measurements, the staged explainable score, the passage pre-ranking, and the resource limits of
the generation jobs (queue, memory budget, cancellation, cleanup)."""
from __future__ import annotations

import threading
import time

import pytest

from app.core.errors import AppError, ErrorCode
from app.core.memory import MemorySampler, collect, over_budget, rss_mb
from app.domain.findings import ValidationReport
from app.domain.geometry import Rect
from app.domain.metrics import Deficiency
from app.domain.plan import (
    AccessEdge,
    BuildingPlan,
    FloorPlan,
    PlotGeometry,
    RoomGeometry,
    RoomSpecSnapshot,
)
from app.persistence.store import Store
from app.planning import scoring
from app.planning.metrics import allowed_area_m2, analyse
from app.planning.prerank import wasted_passages
from app.planning.topology import auto_room
from app.planning.tree import Leaf, split
from app.services.jobs import JobManager
from app.tests.conftest import generate, make_input, settings

SPEC = RoomSpecSnapshot(min_short_mm=1000, min_long_mm=1000, min_area_m2=1.0, target_area_m2=2.5, max_aspect=12.0, exterior="none")


def room(rid: str, typ: str, x: float, y: float, w: float, h: float) -> RoomGeometry:
    r = Rect(x=x, y=y, w=w, h=h)
    return RoomGeometry(id=rid, type=typ, name=rid, level=0, rect=r, clear=r, clear_area_m2=w * h / 1e6,
                        spec=SPEC.model_copy(update={"target_area_m2": 12.0 if typ in ("bedroom", "living") else 2.5}))


def plan_of(rooms: list[RoomGeometry], edges: list[tuple[str, str]], entrance: str = "L") -> BuildingPlan:
    fp = Rect(x=0, y=0, w=12000, h=9000)
    plot = PlotGeometry(width_x_mm=12000, depth_y_mm=9000, frontage_mm=12000, depth_mm=9000, road_side="south", facing="south",
                        road_sides=["south"], footprint=fp, original_unit="m")
    fl = FloorPlan(level=0, name="Ground Floor", rooms=rooms, entrance_room_id=entrance,
                   access=[AccessEdge(a=a, b=b, opening_id=f"o{i}") for i, (a, b) in enumerate(edges)])
    return BuildingPlan(id="p", plot=plot, floors=[fl], display_unit="m")


def passage(m, rid):
    return next(s for s in m.circulation.segments if s.room_id == rid)


# ---------------------------------------------------------------- circulation is judged by what it does
def test_passage_serving_several_rooms_earns_its_space():
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("P", "passage", 4000, 0, 1100, 5000),
             room("B1", "bedroom", 5100, 0, 3500, 3500), room("B2", "bedroom", 5100, 3500, 3500, 3500),
             room("B3", "bedroom", 8600, 0, 3400, 3500)]
    m = analyse(plan_of(rooms, [("L", "P"), ("P", "B1"), ("P", "B2"), ("P", "B3")]))
    p = passage(m, "P")
    assert (p.purpose, p.rooms_served, p.justified) == ("shared access", 3, 1.0)
    assert p.unjustified_m2 == 0  # 5.5 m2 is within what a passage serving three rooms may take
    assert not any(d.code in ("DEAD_END_PASSAGE", "PASSAGE_SERVES_ONE_ROOM") for d in m.deficiencies)


def test_dead_end_and_single_room_passages_are_unjustified():
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("D", "passage", 4000, 0, 1000, 3000), room("B1", "bedroom", 0, 4000, 4000, 3500),
             room("S", "passage", 4000, 4000, 1000, 3000), room("B2", "bedroom", 5000, 4000, 3500, 3500)]
    m = analyse(plan_of(rooms, [("L", "D"), ("L", "B1"), ("L", "S"), ("S", "B2")]))
    dead, single = passage(m, "D"), passage(m, "S")
    assert (dead.purpose, dead.unjustified_m2) == ("dead end", dead.area_m2)
    assert single.purpose == "single destination" and 0 < single.unjustified_m2 < single.area_m2
    assert any(d.code == "DEAD_END_PASSAGE" and d.severity == "major" for d in m.deficiencies)
    assert m.circulation.redundant_segments == 2 and m.circulation.dead_ends == 1


def test_a_long_passage_beyond_its_allowance_counts_only_the_excess():
    long_ = room("P", "passage", 0, 0, 1000, 9000)
    allowed = allowed_area_m2(long_, 3)
    assert allowed == pytest.approx(1.0 * (1.2 + 1.6 * 3))
    assert long_.clear_area_m2 > allowed


def test_unreachable_room_is_reported_as_a_major_deficiency():
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("B1", "bedroom", 4000, 0, 3500, 3500)]
    m = analyse(plan_of(rooms, []))
    assert m.circulation.unreachable_rooms == ["B1"]
    assert any(d.code == "ROOM_NOT_REACHABLE" for d in m.major)


# ---------------------------------------------------------------- real plans
def test_every_option_carries_consistent_measurements(two_floor_outcome):
    for c in two_floor_outcome.candidates:
        m = c.metrics
        assert m is not None and len(m.floors) == len(c.plan.floors)
        for f in m.floors:
            assert f.habitable_m2 + f.service_m2 + f.circulation_m2 + f.core_m2 == pytest.approx(f.net_m2, abs=0.05)
            # the floor is its usable rooms, its open areas and its walls (a few m2 of rounding at most)
            assert f.net_m2 + f.open_m2 + f.walls_m2 == pytest.approx(f.gross_m2, rel=0.03)
            assert 0 < f.required_efficiency <= 1 and 0 <= f.circulation_ratio < 0.5
        assert m.total.net_m2 == pytest.approx(sum(f.net_m2 for f in m.floors), abs=0.05)
        assert not m.circulation.unreachable_rooms and m.stairs_aligned and m.stairs and m.entrance is not None
        assert c.score.functional is not None and c.score.total <= c.score.functional + 100


def test_metrics_do_not_change_the_plan(two_floor_outcome):
    plan = two_floor_outcome.candidates[0].plan
    before = plan.model_dump_json()
    analyse(plan)
    assert plan.model_dump_json() == before


# ---------------------------------------------------------------- staged, explainable score
def test_a_major_deficiency_costs_a_fixed_penalty(two_floor_outcome):
    c = two_floor_outcome.candidates[0]
    report = ValidationReport(valid=True, validator_version="t", findings=[])
    prefs = make_input().preferences
    base = scoring.score_candidate(c.plan, report, c.vastu, prefs, metrics=c.metrics.model_copy(deep=True))
    worse_m = c.metrics.model_copy(deep=True)
    worse_m.deficiencies.append(Deficiency(code="X", severity="major", message="a long dead end"))
    worse = scoring.score_candidate(c.plan, report, c.vastu, prefs, metrics=worse_m)
    assert worse.penalty == base.penalty + scoring.MAJOR_PENALTY
    assert worse.total == pytest.approx(base.total - scoring.MAJOR_PENALTY, abs=0.11)
    assert worse.deficiencies[-1] == "a long dead end"
    # more major flaws cost more, up to a cap that still leaves the plan scored
    many = c.metrics.model_copy(deep=True)
    many.deficiencies += [Deficiency(code="X", severity="major", message=str(i)) for i in range(10)]
    capped = scoring.score_candidate(c.plan, report, c.vastu, prefs, metrics=many)
    assert capped.penalty == scoring.MAX_PENALTY and capped.total >= 0


def test_preferences_are_a_separate_stage_with_a_fixed_share(two_floor_outcome):
    c = next(c for c in two_floor_outcome.candidates if c.vastu.enabled)
    sc = c.score
    assert sc.preference == pytest.approx(c.vastu.score, abs=0.1)
    wv = scoring.VASTU_WEIGHT[make_input().preferences.vastu_strength]
    p = wv / (wv + scoring.FUNCTIONAL_REF_WEIGHT)
    assert sc.total == pytest.approx((1 - p) * sc.functional + p * sc.preference - sc.penalty, abs=0.2)
    assert sum(1 for x in sc.components if x.key == "vastu") == 1


def test_a_vastu_score_gap_does_not_pay_for_a_major_functional_flaw():
    # Within the same strict-Vastu tier (the ranking puts fewer Vastu breaks first anyway), a 15-point better Vastu
    # score at balanced strength wins back less than one major functional flaw costs.
    wv = scoring.VASTU_WEIGHT["balanced"]
    p = wv / (wv + scoring.FUNCTIONAL_REF_WEIGHT)
    assert 15 * p < scoring.MAJOR_PENALTY
    assert 0 < p < 0.5  # the preference stage never outweighs how well the building works


def test_options_explain_their_ranking(two_floor_outcome):
    cands = two_floor_outcome.candidates
    assert all(c.ranking for c in cands)
    assert cands[0].ranking[0].startswith("Highest overall score")
    for c in cands[1:]:
        gap = c.ranking[1] if c.group == "alternative" else c.ranking[0]  # an alternative says so first
        assert "behind" in gap or "ahead of" in gap
        assert cands[0].label in gap
    assert all(any("usable area" in line for line in c.ranking) for c in cands)


def test_new_components_are_added_without_removing_old_ones(two_floor_outcome):
    keys = {x.key for x in two_floor_outcome.candidates[0].score.components}
    assert {"area_fit", "daylight", "circulation", "privacy", "compactness", "plumbing", "stacking"} <= keys
    assert {"space_use", "usability", "entrance", "stairs"} <= keys


# ---------------------------------------------------------------- arrangements whose passage can only reach one room
def test_a_passage_that_can_only_reach_one_room_is_counted_as_wasted():
    def make(rid: str, typ: str):
        return auto_room(0, typ, rid).model_copy(update={"id": rid})

    rooms = {r.id: r for r in [make("p", "passage"), make("bed1", "bedroom"), make("bed2", "bedroom"), make("liv", "living")]}
    shared = split("u", [Leaf("bed1"), Leaf("p"), Leaf("bed2")])
    assert wasted_passages(shared, rooms) == 0  # both bedrooms can open onto it
    # whatever the sizes, this passage can only ever touch the one room beside it
    assert wasted_passages(split("u", [Leaf("liv"), Leaf("p")]), rooms) == 1
    # a passage between the living room and a bedroom can serve both: not wasted
    assert wasted_passages(split("v", [Leaf("liv"), split("u", [Leaf("p"), Leaf("bed1")]), Leaf("bed2")]), rooms) == 0


# ---------------------------------------------------------------- memory helpers
def test_memory_helpers_report_resident_memory():
    if rss_mb() == 0:
        pytest.skip("no way to read resident memory on this platform")
    with MemorySampler(interval=0.005) as m:
        block = bytearray(40 * 1024 * 1024)
        block[::4096] = b"x" * len(block[::4096])  # touch the pages so they are resident
        time.sleep(0.05)
        del block
    assert m.peak_mb >= m.start_mb and m.growth_mb >= 20
    assert not over_budget(0) and over_budget(1)  # 0 = no budget; 1 MB is always exceeded
    assert over_budget(int(rss_mb()) + 1000, headroom_mb=2000)  # headroom counts against the budget


def test_repeated_generation_does_not_keep_growing():
    if rss_mb() == 0:
        pytest.skip("no way to read resident memory on this platform")
    generate(make_input())  # warm up: imports, solver, caches
    collect()
    first = rss_mb()
    for _ in range(3):
        generate(make_input())
    collect()
    assert rss_mb() - first < 60  # a leak per generation would add up well beyond this


# ---------------------------------------------------------------- job limits
class _Held(JobManager):
    """A job manager whose first job holds its slot until released (the rest run normally)."""

    def __init__(self, store, s):
        super().__init__(store, s)
        self.gate = threading.Event()
        self.started = threading.Event()
        self.hold: str | None = None

    def _run(self, job_id, inp, project_id, owner_id=None):
        if self.hold is None:
            self.hold = job_id
        if job_id == self.hold:
            self.started.set()
            self.gate.wait(10)
            self.store.update_job(job_id, state="completed", stages=[])
            return
        super()._run(job_id, inp, project_id, owner_id)


def _wait(cond, secs=10.0):
    end = time.monotonic() + secs
    while time.monotonic() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def test_queue_is_bounded_and_turns_extra_jobs_away_politely():
    jobs = _Held(Store(":memory:"), settings(max_concurrent_jobs=1, max_queued_jobs=1))
    try:
        a = jobs.submit(make_input(), None, None)
        assert jobs.started.wait(5)
        b = jobs.submit(make_input(), None, None)
        assert jobs.stats()["running"] == 1 and jobs.stats()["queued"] == 1
        with pytest.raises(AppError) as e:
            jobs.submit(make_input(), None, None)
        assert e.value.code == ErrorCode.SERVER_BUSY and e.value.status_code == 429 and e.value.suggestion
        # a refused request leaves nothing behind: still one running, one waiting
        assert jobs.stats()["queued"] == 1
        jobs.cancel(b["id"])
        jobs.gate.set()
        assert _wait(lambda: jobs.store.get_job(a["id"])["state"] == "completed")
        assert _wait(lambda: jobs.store.get_job(b["id"])["state"] == "cancelled")
        assert _wait(lambda: jobs.stats()["running"] == 0 and jobs.stats()["queued"] == 0)
        jobs.submit(make_input(), None, None)  # room again once the queue has drained
    finally:
        jobs.gate.set()
        jobs.pool.shutdown(wait=True, cancel_futures=True)


def test_a_job_cancelled_while_waiting_never_generates():
    jobs = _Held(Store(":memory:"), settings(max_concurrent_jobs=1, max_queued_jobs=5))
    try:
        jobs.submit(make_input(), None, None)
        assert jobs.started.wait(5)
        b = jobs.submit(make_input(), None, None)
        assert jobs.cancel(b["id"])
        jobs.gate.set()
        assert _wait(lambda: jobs.store.get_job(b["id"])["state"] == "cancelled")
        assert not jobs.store.get_job(b["id"])["stages"]  # it never reached validating, let alone generating
        assert b["id"] not in jobs.cancel_flags
    finally:
        jobs.gate.set()
        jobs.pool.shutdown(wait=True, cancel_futures=True)


def test_memory_budget_turns_new_jobs_away():
    if rss_mb() == 0:
        pytest.skip("no way to read resident memory on this platform")
    jobs = JobManager(Store(":memory:"), settings(memory_budget_mb=1))
    try:
        with pytest.raises(AppError) as e:
            jobs.submit(make_input(), None, None)
        assert e.value.code == ErrorCode.SERVER_BUSY and e.value.status_code == 429
        assert jobs.stats()["queued"] == 0 and jobs.stats()["memory_budget_mb"] == 1
    finally:
        jobs.pool.shutdown(wait=False, cancel_futures=True)


def test_solver_threads_drop_to_one_when_memory_is_tight():
    if rss_mb() == 0:
        pytest.skip("no way to read resident memory on this platform")
    jobs = JobManager(Store(":memory:"), settings(generation_workers=4, memory_budget_mb=1))
    try:
        assert jobs._job_settings().generation_workers == 1
        roomy = JobManager(Store(":memory:"), settings(generation_workers=4, memory_budget_mb=100000))
        assert roomy._job_settings().generation_workers == 4
        roomy.pool.shutdown(wait=False)
    finally:
        jobs.pool.shutdown(wait=False)


def test_a_completed_job_releases_its_slot_and_flags():
    jobs = JobManager(Store(":memory:"), settings(max_concurrent_jobs=1))
    try:
        j = jobs.submit(make_input(), None, None)
        assert _wait(lambda: jobs.store.get_job(j["id"])["state"] in ("completed", "failed"), 120)
        assert jobs.store.get_job(j["id"])["state"] == "completed"
        assert _wait(lambda: jobs.stats()["running"] == 0 and jobs.stats()["queued"] == 0)
        assert j["id"] not in jobs.cancel_flags
    finally:
        jobs.pool.shutdown(wait=True, cancel_futures=True)


def test_health_reports_the_load():
    from starlette.testclient import TestClient

    from app.main import create_app
    from app.tests.conftest import app_settings

    with TestClient(create_app(app_settings())) as client:
        body = client.get("/api/v1/health").json()
    assert body["status"] == "ok" and {"running", "queued", "slots", "memory_mb"} <= set(body["load"])


# ---------------------------------------------------------------- strict Vastu
def test_strict_vastu_is_on_for_balanced_and_high_only(two_floor_outcome):
    from app.rules.vastu import evaluate_vastu, violations

    plan = two_floor_outcome.candidates[0].plan
    low = evaluate_vastu(plan, True, "vastu-common", "low")
    high = evaluate_vastu(plan, True, "vastu-common", "high")
    assert not low.strict and not low.violations  # "low" stays a gentle preference
    assert high.strict and high.violations == evaluate_vastu(plan, True, "vastu-common", "balanced").violations
    # every violation is a placement Vastu rules out, read off the graded zones
    for o in violations(high.outcomes):
        assert (o.actual_zone in o.avoid_zones) or o.outcome == "not_met"
    assert len(violations(high.outcomes)) == len(high.violations)


def test_a_plan_that_breaks_vastu_never_leads_a_plan_that_follows_it(two_floor_outcome):
    from app.planning.selection import select_final, vastu_tier

    good, bad = (c.model_copy(deep=True) for c in two_floor_outcome.candidates[:2])
    good.vastu.strict = bad.vastu.strict = True
    good.vastu.violations = []
    bad.vastu.violations = ["Vastu: Kitchen is mostly in the north-east (a zone Vastu advises against)"]
    bad.score.total = good.score.total + 30  # far better on everything else
    picked = select_final([bad, good], 4)
    assert picked[0] is good and [vastu_tier(c) for c in picked] == sorted(vastu_tier(c) for c in picked)
    assert any("Follows every key Vastu placement" in r for r in good.ranking)
    assert any(r.startswith("Breaks 1 Vastu placement") for r in bad.ranking)
    # the gentle setting keeps the old behaviour: the higher score leads
    for c in (good, bad):
        c.vastu.strict = False
    assert select_final([good, bad], 4)[0] is bad


# ---------------------------------------------------------------- the report names the real cause
def test_no_layout_report_names_a_lift_on_a_narrow_home_first():
    from app.planning.generator import LayoutGenerator
    from app.services.requirements import validate_requirements

    rooms = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]
    inp = make_input(plot={"width": 24, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 2, "parking": False, "lift": True},
                     floors=[{"level": 0, "rooms": rooms}, {"level": 1, "rooms": rooms}])
    v = validate_requirements(inp)
    assert v.status == "ok", v.questions
    gen = LayoutGenerator(v.normalized, settings())
    report = gen._infeasibility({f.level: list(f.rooms) for f in v.normalized.floors})
    assert report["suggestions"][0].startswith("The lift stands at the foot of the staircase")


def test_a_better_layout_that_breaks_vastu_is_shown_apart_as_an_alternative(two_floor_outcome):
    from app.planning.selection import ALT_MIN_GAIN, select_final

    good, better = (c.model_copy(deep=True) for c in two_floor_outcome.candidates[:2])
    for c in (good, better):
        c.vastu.strict = True
    good.vastu.violations = []
    better.vastu.violations = ["Vastu: Staircase is mostly in the north-east (a zone Vastu advises against)"]
    better.score.functional = (good.score.functional or good.score.total) + ALT_MIN_GAIN + 5
    shown = select_final([better, good], 4)
    assert [c.group for c in shown] == ["main", "alternative"]
    assert shown[0] is good and shown[0].label == "Option A"
    assert shown[1] is better and shown[1].label == "Alternative 1"
    assert shown[1].ranking[0].startswith("Alternative: a better layout")
    # without a real gain it is still shown (a second choice), but not called better
    better.score.functional = good.score.functional or good.score.total
    again = select_final([better, good], 4)
    assert again[1].group == "alternative" and again[1].ranking[0].startswith("Alternative: another layout")


def test_with_vastu_off_there_are_no_alternatives(two_floor_outcome):
    from app.planning.selection import select_final

    cands = [c.model_copy(deep=True) for c in two_floor_outcome.candidates]
    for c in cands:
        c.vastu.enabled = False
        c.vastu.strict = False
    assert all(c.group == "main" for c in select_final(cands, 4))


# ---------------------------------------------------------------- spare area piled into one room
def test_area_fit_prefers_spare_area_shared_out_to_one_room_swallowing_it():
    from types import SimpleNamespace as NS

    def room(typ: str, target: float, area: float):
        return NS(type=typ, spec=NS(target_area_m2=target, priority="must"), clear_area_m2=area, name=typ)

    def plan(rooms):
        return NS(floors=[NS(rooms=rooms)])

    # the same 60 m2 of spare area: piled into the dining room (the 40x60 ft case), or shared by the four rooms
    piled = plan([room("dining", 10, 70), room("living", 16, 16), room("bedroom", 11.5, 11.5), room("study", 9, 9)])
    shared = plan([room("dining", 10, 25), room("living", 16, 31), room("bedroom", 11.5, 26.5), room("study", 9, 24)])
    assert scoring.area_fit(shared)[0] > scoring.area_fit(piled)[0] + 5
    # below twice their targets the measure is unchanged (linear), and passages keep their linear measure
    a = plan([room("dining", 10, 18), room("living", 16, 16)])
    b = plan([room("dining", 10, 10), room("living", 16, 24)])
    assert abs(scoring.area_fit(a)[0] - scoring.area_fit(b)[0]) < 3
    hall = plan([room("passage", 2.5, 10), room("living", 16, 16)])
    assert scoring.area_fit(hall)[0] == pytest.approx(100 * (1 - 7.5 / 26), abs=0.1)
