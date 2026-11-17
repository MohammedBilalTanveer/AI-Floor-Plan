"""A narrow independent house with a separate home on each floor that cannot be planned is offered the stilt
arrangement: an open parking floor below, the homes one storey up. The failure page says so too. Nothing changes for a
brief that plans, a wide plot, a basement or lift, or a house that is stilt or duplex already."""
from __future__ import annotations

import time
from types import SimpleNamespace

import pytest

from app.persistence.store import Store
from app.planning.generator import STILT_HOMES_SUGGESTION, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services import alternatives as alt
from app.services import jobs as jobs_mod
from app.services.jobs import JobManager
from app.services.requirements import validate_requirements
from app.tests.conftest import make_input, settings


def home(open_kitchen: bool, level: int) -> dict:
    """The owner's home on a floor: living, kitchen, one bedroom (the master, with its bath, on the top floor)."""
    bed = {"type": "bedroom", "attached_bathroom": level != 1, "is_master": level == 2}
    return {"level": level, "use": "home", "rooms": [{"type": "living"}, {"type": "kitchen", "open_kitchen": open_kitchen}, bed]}


def owner_brief(open_kitchen: bool = True, width: float = 15, **building) -> RequirementsInput:
    """The owner's failing job: independent G+2 on a 15 x 30 ft plot facing north, a separate 1BHK on every floor,
    parking on, Vastu high."""
    return make_input(
        plot={"width": width, "length": 30, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": 3, "house_type": "independent", "parking": True, "parking_required": False, **building},
        floors=[home(open_kitchen, lv) for lv in range(3)],
        preferences={"vastu_enabled": True, "vastu_strength": "high", "ventilation_priority": "high",
                     "circulation_priority": "high", "privacy_priority": "high"})


def keys(inp: RequirementsInput) -> list[str]:
    return [a.key for a in alt.proposals(inp)]


def test_the_owner_brief_is_offered_the_stilt_homes_first_with_the_homes_moved_up():
    inp = owner_brief()
    first = alt.proposals(inp)[0]
    assert first.key == "stilt_homes" and "stilt" in first.title.lower()
    b = first.data["building"]
    assert (b["house_type"], b["floors"], b["parking"], bool(b["lift"]), b["basement"]) == ("stilt", 4, True, False, False)
    assert [f["level"] for f in first.data["floors"]] == [0, 1, 2, 3]
    assert first.data["floors"][0]["rooms"] == []
    base = inp.model_dump(mode="json")["floors"]
    assert [f["rooms"] for f in first.data["floors"][1:]] == [f["rooms"] for f in base]  # every room, every kitchen
    assert validate_requirements(RequirementsInput.model_validate(first.data)).status == "ok"
    assert inp.building.house_type == "independent" and inp.building.floors == 3  # the request itself is left alone


def test_same_as_references_follow_the_floors_up():
    inp = make_input(
        plot={"width": 15, "length": 30, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": 3, "parking": True},
        floors=[home(False, 0), {"level": 1, "rooms": [], "same_as": 0}, {"level": 2, "rooms": [], "same_as": 0}])
    first = alt.proposals(inp)[0]
    assert first.key == "stilt_homes"
    assert [(f["level"], f.get("same_as")) for f in first.data["floors"]] == [(0, None), (1, None), (2, 1), (3, 1)]
    assert validate_requirements(RequirementsInput.model_validate(first.data)).status == "ok"


@pytest.mark.parametrize("open_kitchen", [True, False], ids=["open_kitchen", "closed_kitchen"])
def test_find_working_ends_in_a_stilt_plan_for_the_owner_brief(monkeypatch, open_kitchen):
    """The stilt alternative is tried first and plans (the open kitchen falls back to a kitchen room if it must)."""
    runs = []

    class Spy(LayoutGenerator):
        def run(self):
            out = super().run()
            runs.append(out)
            return out

    monkeypatch.setattr(alt, "LayoutGenerator", Spy)
    monkeypatch.setattr(alt, "MAX_TRIED", 1)  # the stilt option is the first one tried; the others have their own tests
    found = alt.find_working(owner_brief(open_kitchen), settings(generation_timeout_seconds=120))
    assert [f["key"] for f in found] == ["stilt_homes"] and found[0]["options"] >= 1
    assert found[0]["requirements"]["building"]["house_type"] == "stilt"
    cands = runs[0].candidates
    assert cands and all(c.validation.valid for c in cands)
    assert all(c.plan.house_type == "stilt" and len(c.plan.floors) == 4 for c in cands)
    ground = cands[0].plan.floor(0)
    assert any(r.type == "parking" for r in ground.rooms) and not any(r.type in ("living", "bedroom") for r in ground.rooms)


def test_the_failure_says_what_does_not_fit_and_points_to_the_stilt_option():
    out = LayoutGenerator(validate_requirements(owner_brief()).normalized, settings(generation_workers=2)).run()
    assert not out.candidates
    msg, tips = out.infeasibility["message"], out.infeasibility["suggestions"]
    assert "stilt" in msg and "between the outer walls" in msg  # the narrow-plot message, in numbers
    assert tips[0] == STILT_HOMES_SUGGESTION and "stilt" in tips[0]
    assert not any(t.startswith("Try without") or "minimum room areas" in t for t in tips)
    assert any("frontage" in t or "Upper floors" in t for t in tips)  # the hints that still help stay


def test_the_other_hints_stay_where_the_stilt_option_does_not_apply():
    """With a lift the stilt option is not proposed: the usual hints (a room to leave out, the areas) are kept."""
    norm = validate_requirements(owner_brief(lift=True)).normalized
    rooms = {f.level: list(f.rooms) for f in norm.floors}
    tips = LayoutGenerator(norm, settings())._infeasibility(rooms)["suggestions"]
    assert STILT_HOMES_SUGGESTION not in tips
    assert any(t.startswith("Try without") for t in tips)


def test_no_stilt_alternative_for_a_wide_plot():
    assert "stilt_homes" not in keys(owner_brief(width=30))
    assert "stilt_homes" not in keys(owner_brief(width=24))


def test_no_stilt_alternative_with_a_basement_or_a_lift():
    assert "stilt_homes" not in keys(owner_brief(lift=True))
    assert "stilt_homes" not in keys(owner_brief(basement=True, basement_level="below", basement_use="storage"))
    assert "stilt_homes" not in keys(owner_brief(basement=True, basement_level="below", basement_use="parking"))
    assert "stilt_homes" not in keys(owner_brief(basement=True, basement_level="ground", basement_use="parking"))


@pytest.mark.parametrize("house_type", ["stilt", "duplex", "triplex", "twin", "flats_per_floor"])
def test_no_stilt_alternative_for_other_house_types(house_type):
    assert "stilt_homes" not in keys(owner_brief(house_type=house_type))


def test_an_already_stilt_house_with_the_homes_above_is_left_alone():
    again = RequirementsInput.model_validate(alt.proposals(owner_brief())[0].data)
    assert "stilt_homes" not in keys(again)


def test_one_home_over_all_floors_is_not_separate_homes():
    one_kitchen = owner_brief()
    for f in one_kitchen.floors[1:]:
        f.rooms = [r for r in f.rooms if r.type != "kitchen"]
    assert "stilt_homes" not in keys(one_kitchen)


def test_a_brief_that_plans_never_calls_the_alternative(monkeypatch):
    """The alternatives are the failure path only: a job that has plans never builds a proposal."""
    def boom(*a, **k):
        raise AssertionError("the alternatives search ran for a brief that plans")

    monkeypatch.setattr(jobs_mod, "find_working", boom)
    monkeypatch.setattr(alt, "proposals", boom)
    monkeypatch.setattr(alt, "_stilt_homes", boom)
    jobs = JobManager(Store(":memory:"), settings())
    try:
        j = jobs.submit(make_input(), None, None)  # 30 x 40 ft, one floor: plans
        end = time.monotonic() + 120
        while jobs.store.get_job(j["id"])["state"] not in ("failed", "completed") and time.monotonic() < end:
            time.sleep(0.05)
        job = jobs.store.get_job(j["id"])
        assert job["state"] == "completed", job.get("error")
    finally:
        jobs.pool.shutdown(wait=True)


def test_a_failed_owner_job_carries_the_stilt_option(monkeypatch):
    """The job path: no plan, then the working alternatives are stored with the failure (the engine is faked)."""
    class NoFit:
        def __init__(self, *a, **k):
            pass

        def run(self):
            return SimpleNamespace(candidates=[], infeasibility={"code": "NO_FEASIBLE_LAYOUT", "suggestions": []},
                                   stats={}, dropped_rooms=[])

    class StiltFits:
        def __init__(self, req, s, cancel=None):
            self.req = req

        def run(self):
            works = self.req.house_type == "stilt"
            return SimpleNamespace(candidates=[object()] if works else [], dropped_rooms=[])

    monkeypatch.setattr(jobs_mod, "LayoutGenerator", NoFit)
    monkeypatch.setattr(alt, "LayoutGenerator", StiltFits)
    jobs = JobManager(Store(":memory:"), settings(generation_timeout_seconds=120))
    try:
        j = jobs.submit(owner_brief(), None, None)
        end = time.monotonic() + 60
        while jobs.store.get_job(j["id"])["state"] not in ("failed", "completed") and time.monotonic() < end:
            time.sleep(0.02)
        job = jobs.store.get_job(j["id"])
        assert job["state"] == "failed"
        assert [a["key"] for a in job["error"]["alternatives"]] == ["stilt_homes"]
        assert any("checking_fix" in (s.get("info") or {}) for s in job["stages"])
    finally:
        jobs.pool.shutdown(wait=True)
