"""Free placement of a narrow independent house of separate homes: homes off the stair landing, the exact-size proposer, the
fallback after the normal search (services/narrow_free.py) and its wiring in the job."""
import time
from types import SimpleNamespace

import pytest

from app.planning import free_place as FP
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services import jobs as jobs_mod
from app.services import narrow_free as NF
from app.services.jobs import JobManager
from app.services.requirements import validate_requirements
from app.persistence.store import Store
from app.validation.validator import validate_plan

from .conftest import make_input, settings


def home(level: int, open_kitchen: bool = False) -> dict:
    return {"level": level, "use": "home", "rooms": [
        {"type": "living"}, {"type": "kitchen", "open_kitchen": open_kitchen},
        {"type": "bedroom", "attached_bathroom": True}]}


def brief(width: float = 17, length: float = 30, floors: int = 3, open_kitchen: bool = False, house_type: str = "independent",
          parking: bool = True) -> RequirementsInput:
    return make_input(
        plot={"width": width, "length": length, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": floors, "house_type": house_type, "parking": parking, "parking_required": False},
        floors=[home(lv, open_kitchen) for lv in range(floors)],
        preferences={"vastu_enabled": True, "vastu_strength": "high", "vastu_profile": "vastu-common"})


def norm_of(inp):
    v = validate_requirements(inp)
    assert v.status == "ok", (v.questions, v.findings)
    return v.normalized


@pytest.fixture(scope="module")
def narrow17():
    """A 17 x 30 ft G+2 house of three separate 1BHK homes: the normal search has no plan, the narrow fallback has (~20 s)."""
    norm = norm_of(brief())
    return norm, NF.run(norm, settings(), seconds=45.0)


# ---------------------------------------------------------------- acceptance of homes off the stair landing
def test_free_placement_accepts_homes_that_open_off_the_stair_landing():
    v = NF.variant(norm_of(brief()))
    assert v is not None
    ground = [f for f in v.floors if f.level == 0][0]
    upper = [f for f in v.floors if f.level == 1][0]
    assert any(r.type == "lobby" for r in ground.rooms)  # the way in from the road is still a passage into the stair
    assert not any(r.type == "lobby" for r in upper.rooms)  # ... and the upper homes open off the landing
    gen = LayoutGenerator(v, settings(), fallbacks=False, free_place=True)
    assert FP.free_place_unsupported(gen) is None
    assert FP.exact_mode(gen)


def test_a_ground_floor_whose_stair_has_no_entrance_lobby_is_still_refused():
    v = NF.variant(norm_of(brief()))
    floors = [f.model_copy(update={"rooms": [r for r in f.rooms if r.type != "lobby"]}) for f in v.floors]
    gen = LayoutGenerator(v.model_copy(update={"floors": floors}), settings(), fallbacks=False, free_place=True)
    assert "entrance lobby" in FP.free_place_unsupported(gen)


def test_the_stair_may_open_into_a_passage_on_a_landing_floor():
    """Upstairs the stair is the root; a home's hall (and the optional passage) may be entered from it."""
    v = NF.variant(norm_of(brief()))
    upper = [f for f in v.floors if f.level == 1][0]
    rooms = list(upper.rooms)
    living = next(r for r in rooms if r.type == "living")
    stair = next(r for r in rooms if r.type == "staircase")
    assert stair.id in FP._allowed(living, rooms, 1)
    assert stair.id not in FP._allowed(living, rooms, 0)


# ---------------------------------------------------------------- the plans
def test_a_17_ft_house_of_separate_homes_plans_and_passes_the_validator(narrow17):
    norm, res = narrow17
    assert res is not None and res.candidates
    for c in res.candidates:
        assert c.validation.valid
        assert validate_plan(c.plan, c.plan.required_rooms).valid  # the real validator, again
        assert c.plan.generator.family == FP.FAMILY
        assert c.plan.requirements_fingerprint == norm.fingerprint()  # the plan answers the brief as asked
        stairs = {f.stair.rect.model_dump_json() for f in c.plan.floors if f.stair is not None}
        assert len(stairs) == 1  # the staircase stands in the same cells on every floor
        assert {f.level for f in c.plan.floors} == {0, 1, 2}


def test_every_option_says_what_was_relaxed(narrow17):
    _, res = narrow17
    assert NF.SHORT_LABEL.startswith("Placed freely")
    for c in res.candidates:
        assert c.compromises[0] == NF.SHORT_LABEL
        assert any("narrow entrance passage" in a and "code minimum" in a for a in c.plan.assumptions)
        assert any("Car parking is left out" in a for a in c.plan.assumptions)  # the brief had optional parking
    assert "175 mm risers" in res.note  # the staircase is not relaxed
    assert not res.kitchen_closed


def test_the_homes_keep_their_rooms_and_the_stair_is_the_standard_one(narrow17):
    _, res = narrow17
    c = res.candidates[0]
    for f in c.plan.floors:
        types = [r.type for r in f.rooms]
        assert {"living", "kitchen", "bedroom", "bathroom", "staircase"} <= set(types)
        st = f.stair
        assert st.riser_mm <= 175.0 and st.tread_mm >= 250.0 and st.flight_width >= 850.0


def test_a_15_ft_wide_house_plans_when_the_plot_is_35_ft_long():
    """Width is not the whole story: with 5 more feet of length the stair, its entrance passage and the living room stand one
    behind the other, and a 15 ft wide G+1 of two homes has a valid plan (the stair beside its passage runs front to back)."""
    norm = norm_of(brief(width=15, length=35, floors=2))
    res = NF.run(norm, settings(), seconds=45.0)
    assert res is not None and res.candidates
    for c in res.candidates:
        assert c.validation.valid and c.plan.generator.family == FP.FAMILY
        assert validate_plan(c.plan, c.plan.required_rooms).valid


# ---------------------------------------------------------------- eligibility and the untouched briefs
def test_wide_plots_other_house_types_and_single_floors_are_not_eligible():
    assert NF.eligible(norm_of(brief()))
    assert not NF.eligible(norm_of(brief(width=30, length=40)))  # wide: the usual search owns it
    assert not NF.eligible(norm_of(make_input()))  # one floor, one home
    duplex = make_input(plot={"width": 17, "length": 30, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                        building={"floors": 2, "house_type": "duplex", "parking": False},
                        floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}]},
                                {"level": 1, "rooms": [{"type": "bedroom", "attached_bathroom": True}]}])
    assert not NF.eligible(norm_of(duplex))  # one home over the floors
    assert NF.run(norm_of(make_input()), settings()) is None


def test_a_brief_that_plans_today_never_reaches_the_fallback(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the narrow fallback must not run for a brief that plans")
    monkeypatch.setattr(jobs_mod.narrow_free, "run", boom)
    monkeypatch.setattr(jobs_mod.narrow_free, "threshold_hint", boom)
    jobs = JobManager(Store(":memory:"), settings())
    try:
        j = jobs.submit(make_input(), None, None)  # 30 x 40 ft, one floor: plans
        end = time.monotonic() + 120
        while jobs.store.get_job(j["id"])["state"] not in ("failed", "completed") and time.monotonic() < end:
            time.sleep(0.05)
        job = jobs.store.get_job(j["id"])
        assert job["state"] == "completed", job.get("error")
        assert "narrow_free" not in job["result"]
    finally:
        jobs.pool.shutdown(wait=True)


# ---------------------------------------------------------------- the job
class NoFit:
    """The normal search finds nothing (its answer is faked, so the test is about what the job does next)."""
    def __init__(self, *a, **k):
        pass

    def run(self):
        return SimpleNamespace(candidates=[], infeasibility={"code": "NO_FEASIBLE_LAYOUT", "message": "No layout.",
                                                              "suggestions": []}, stats={}, dropped_rooms=[])


def _wait(jobs, jid, seconds=180):
    end = time.monotonic() + seconds
    while jobs.store.get_job(jid)["state"] not in ("failed", "completed") and time.monotonic() < end:
        time.sleep(0.05)
    return jobs.store.get_job(jid)


def test_a_failed_narrow_job_completes_with_the_freely_placed_plans(monkeypatch):
    monkeypatch.setattr(jobs_mod, "LayoutGenerator", NoFit)
    monkeypatch.setattr(jobs_mod, "find_working", lambda *a, **k: (_ for _ in ()).throw(AssertionError("plans found: no fix search")))
    jobs = JobManager(Store(":memory:"), settings())
    try:
        j = jobs.submit(brief(), None, None)
        t0 = time.monotonic()
        job = _wait(jobs, j["id"])
        assert job["state"] == "completed", job.get("error")
        assert time.monotonic() - t0 < 90  # the fallback is time-boxed (45 s plus the plans' own rendering)
        res = job["result"]
        assert res["candidates"] and all(c["valid"] for c in res["candidates"])
        assert "narrow entrance passage" in res["narrow_free"]["note"]
        assert res["candidates"][0]["compromises"][0] == NF.SHORT_LABEL
        assert not res.get("vastu_alternatives_pending")
    finally:
        jobs.pool.shutdown(wait=True)


def test_a_15_ft_house_fails_with_the_width_it_needs(monkeypatch):
    """15 x 30 ft: no arrangement exists at the code-minimum sizes (the living room cannot stand beside the 1.83 m wide
    stair); the failure says from what width the ground floor does fit."""
    monkeypatch.setattr(jobs_mod, "LayoutGenerator", NoFit)
    monkeypatch.setattr(jobs_mod, "find_working", lambda *a, **k: [])
    norm = norm_of(brief(width=15))
    assert NF.run(norm, settings(), seconds=20.0) is None
    hint = NF.threshold_hint(norm, settings())
    assert hint is not None and "16'-0\"" in hint and "ground floor" in hint
    jobs = JobManager(Store(":memory:"), settings())
    try:
        j = jobs.submit(brief(width=15), None, None)
        job = _wait(jobs, j["id"])
        assert job["state"] == "failed"
        assert "16'-0\" wide" in job["error"]["infeasibility"]["message"]
        assert "narrow_free" not in (job.get("result") or {})
    finally:
        jobs.pool.shutdown(wait=True)


# ---------------------------------------------------------------- stilt houses
def stilt_brief(width=22, length=40, homes=1) -> RequirementsInput:
    return make_input(
        plot={"width": width, "length": length, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": homes + 1, "house_type": "stilt", "parking": True},
        floors=[{"level": 0, "rooms": [], "use": "home"}] + [home(k) for k in range(1, homes + 1)])


def test_free_placement_accepts_an_open_stilt_floor_with_the_stair_behind_the_parking():
    norm = norm_of(stilt_brief())
    gen = LayoutGenerator(norm, settings(generation_timeout_seconds=40.0), free_place=True)
    assert FP.free_place_unsupported(gen) is None
    out = gen.run()
    assert out.candidates
    for c in out.candidates:
        assert c.validation.valid and validate_plan(c.plan, c.plan.required_rooms).valid
        ground = c.plan.floors[0]
        assert {r.type for r in ground.rooms} == {"parking", "staircase"}  # an open stilt floor
        park = next(r for r in ground.rooms if r.type == "parking" and r.rect.y1 >= c.plan.plot.footprint.y1 - 1.0)  # (road: north)
        stair = next(r for r in ground.rooms if r.type == "staircase")
        assert stair.rect.y1 < park.rect.y1  # the stair stands behind the car, not on the road
        assert len({f.stair.rect.model_dump_json() for f in c.plan.floors}) == 1


def test_a_basement_is_still_refused_in_words():
    inp = make_input(plot={"width": 40, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 2, "house_type": "independent", "parking": True, "basement": True,
                               "basement_use": "parking", "basement_level": "below"},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}]},
                             {"level": 1, "rooms": [{"type": "bedroom", "attached_bathroom": True}]}])
    gen = LayoutGenerator(norm_of(inp), settings(), free_place=True)
    assert "basement" in FP.free_place_unsupported(gen)
