"""When nothing fits, the likely fixes are tried and only the ones that really produce plans are offered."""
from __future__ import annotations

import time
from types import SimpleNamespace

from app.persistence.store import Store
from app.services import alternatives as alt
from app.services.jobs import JobManager
from app.tests.conftest import make_input, settings

ROOMS = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


def twin_with_lift():
    return make_input(plot={"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                      building={"floors": 3, "parking": True, "lift": True, "house_type": "twin"},
                      floors=[{"level": lv, "rooms": ROOMS} for lv in range(3)])


def test_the_fixes_proposed_follow_the_request():
    keys = [a.key for a in alt.proposals(twin_with_lift())]
    assert keys[:3] == ["one_kitchen", "no_lift", "one_house"]
    one_kitchen = alt.proposals(twin_with_lift())[0].data
    assert [any(r["type"] == "kitchen" for r in f["rooms"]) for f in one_kitchen["floors"]] == [True, False, False]
    # the request itself is left alone
    assert all(any(r.type == "kitchen" for r in f.rooms) for f in twin_with_lift().floors)


def test_flats_keep_a_kitchen_on_every_floor_and_a_plain_house_gets_no_twin_fix():
    flats = make_input(building={"floors": 2, "parking": False, "house_type": "flats_per_floor"},
                       floors=[{"level": 0, "rooms": ROOMS}, {"level": 1, "rooms": ROOMS}])
    keys = [a.key for a in alt.proposals(flats)]
    assert "one_kitchen" not in keys and "one_house" not in keys and "no_lift" not in keys


def test_only_fixes_that_produce_plans_are_offered(monkeypatch):
    runs = []

    class FakeGenerator:
        def __init__(self, req, s, cancel=None):
            self.req = req
            self.s = s

        def run(self):
            runs.append(self.req)
            works = not any(r.type == "lift" for f in self.req.floors for r in f.rooms)  # only "no lift" fits
            return SimpleNamespace(candidates=[object()] if works else [], dropped_rooms=[])

    monkeypatch.setattr(alt, "LayoutGenerator", FakeGenerator)
    found = alt.find_working(twin_with_lift(), settings(generation_timeout_seconds=120))
    assert [f["key"] for f in found] == ["no_lift"]
    assert found[0]["requirements"]["building"]["lift"] is False and found[0]["options"] == 1
    assert len(runs) <= alt.MAX_TRIED


def test_a_failed_job_carries_the_working_fixes(monkeypatch):
    from app.services import jobs as jobs_mod

    class NoFit:
        def __init__(self, *a, **k):
            pass

        def run(self):
            return SimpleNamespace(candidates=[], infeasibility={"code": "NO_FEASIBLE_LAYOUT", "suggestions": []},
                                   stats={}, dropped_rooms=[])

    monkeypatch.setattr(jobs_mod, "LayoutGenerator", NoFit)
    monkeypatch.setattr(jobs_mod, "find_working", lambda inp, s, cancel, progress: (
        progress("No lift"), [{"key": "no_lift", "title": "No lift", "detail": "", "options": 2, "dropped_rooms": [],
                               "requirements": {}}])[1])
    jobs = JobManager(Store(":memory:"), settings())
    try:
        j = jobs.submit(make_input(), None, None)
        end = time.monotonic() + 30
        while jobs.store.get_job(j["id"])["state"] not in ("failed", "completed") and time.monotonic() < end:
            time.sleep(0.02)
        job = jobs.store.get_job(j["id"])
        assert job["state"] == "failed"
        assert [a["key"] for a in job["error"]["alternatives"]] == ["no_lift"]
        assert any(s.get("info", {}).get("checking_fix") == "No lift" for s in job["stages"])
    finally:
        jobs.pool.shutdown(wait=True)
