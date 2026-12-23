"""Explaining a brief that cannot be planned (solver assumption cores) and the Vastu ceiling note."""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.planning import ceiling as C
from app.planning import solver as S
from app.planning.generator import LayoutGenerator, ground_roots
from app.planning.topology import access_requirements, entrance_room
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from scripts import vastu_bench as VB

from .conftest import app_settings, make_input, settings

TIGHT = dict(plot={"width": 15, "length": 20, "unit": "ft", "facing": "north"},
             floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2},
                                            {"type": "bathroom", "count": 2}]}])


def bench_norm(name: str, facing: str):
    return validate_requirements(RequirementsInput.model_validate(VB.request(name, facing))).normalized


def test_core_names_the_conflict():
    v = validate_requirements(make_input(**TIGHT))
    assert v.status == "ok", v.questions
    out = LayoutGenerator(v.normalized, settings()).run()
    assert not out.candidates
    first = out.infeasibility["suggestions"][0]
    assert out.infeasibility["explained"] == [first]
    names = {r.name for f in v.normalized.floors for r in f.rooms}
    assert any(f"the {n} (" in first for n in names), first  # a room named with its limit
    assert "clear width" in first or "sq ft" in first or "times its width" in first, first
    assert "footprint" in first and "15'-0\"" in first, first
    # the older advice stays after it
    assert any("minimum room areas" in s for s in out.infeasibility["suggestions"][1:])


def test_a_search_without_fallbacks_does_not_explain_but_can():
    v = validate_requirements(make_input(**TIGHT))
    gen = LayoutGenerator(v.normalized, settings(), fallbacks=False)
    out = gen.run()
    assert not out.candidates and out.infeasibility["explained"] == []
    sentences = gen._explain({f.level: list(f.rooms) for f in v.normalized.floors})
    assert sentences and sentences[0].startswith("Ground Floor: on this")


def feasible_job():
    v = validate_requirements(make_input())
    gen = LayoutGenerator(v.normalized, settings())
    rooms = [f for f in v.normalized.floors if f.level == 0][0].rooms
    fc = gen.solve_floor(0, rooms, 1, enough=1)[0]
    access, why = access_requirements(fc.rooms, fc.variant.tree, 0, gen.wall, ground_roots(fc.rooms, entrance_room(fc.rooms)))
    assert why is None
    return gen, fc, access


def test_explain_mode_does_not_change_feasible_results():
    gen, fc, access = feasible_job()
    args = (fc.variant.tree, {r.id: r for r in fc.rooms}, access, gen.W, gen.D, gen.grid, gen.wall)
    kw = dict(snap_units=gen.snap, caps=gen._caps(0, True), sides=gen.local_sides, deterministic_time=2.0, max_time=5.0)
    plain = S.solve_tree(*args, **kw)
    explained = S.solve_tree(*args, explain=True, **kw)
    assert plain.status == explained.status == "OPTIMAL"
    # (the same optimum; among equally good cells the extra literals may lead the search to another)
    assert plain.objective == explained.objective and set(plain.rects) == set(explained.rects)
    assert explained.core == []
    assert S.solve_tree(*args, **kw).rects == plain.rects  # (the plain path is unchanged and deterministic)


def test_core_is_minimal_and_names_the_rooms():
    gen, fc, access = feasible_job()
    rooms = {r.id: r for r in fc.rooms}
    bed = next(r for r in fc.rooms if r.type == "bedroom")
    # a bedroom that must be wider than the whole footprint: that room's width limit alone is the clash
    rooms[bed.id] = bed.model_copy(update={"spec": bed.spec.model_copy(update={"min_short_mm": gen.wfp + 1000})})
    r = S.solve_tree(fc.variant.tree, rooms, access, gen.W, gen.D, gen.grid, gen.wall, caps=gen._caps(0, True),
                     sides=gen.local_sides, explain=True)
    assert r.status == "INFEASIBLE"
    assert ("min_short", bed.id) in r.core and len(r.core) <= 3, r.core


def test_ceiling_reports_limit():
    norm = bench_norm("30x40 G 2BHK", "west")
    shown = LayoutGenerator(norm, settings()).run().candidates[0]
    c = C.vastu_ceiling(norm, settings(), time_limit=60)
    assert c is not None
    assert c.best_vastu <= (shown.vastu.score or 0) + 0.5
    note = C.ceiling_note(norm, settings(), shown, 60)
    assert note is not None and not note["better"] and "best Vastu arrangement" in note["note"]


def test_ceiling_does_not_apply_to_other_house_kinds():
    twin = make_input(building={"floors": 1, "house_type": "twin"})
    v = validate_requirements(twin)
    if v.status == "ok":
        assert C.vastu_ceiling(v.normalized, settings()) is None


def test_job_gets_a_ceiling_note_and_the_same_plans():
    # (the note is only added when the plan shown breaks a strict rule. With the default profile a west plot now gets
    # its north-east door by a side walkway (F-016) and breaks none, so the legacy profile keeps the road door here.
    # On the 30x40 plot the long common bath that broke its one strict rule is now cut back with a store (F-022), so
    # a brief whose first option still breaks one is used)
    req = VB.request("30x45 G 2BHK+dining+park", "west", "vastu-common")
    results = {}
    for on in (False, True):
        app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000, ceiling_check=on))
        with TestClient(app) as c:
            r = c.post("/api/v1/auth/signup", json={"name": "Asha", "email": "asha@example.com", "password": "Plan2026x"})
            c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
            job_id = c.post("/api/v1/plans/generate", json={"requirements": req}).json()["job_id"]
            t0, job = time.time(), None
            while time.time() - t0 < 180:
                job = c.get(f"/api/v1/jobs/{job_id}").json()
                if job["state"] == "completed" and (not on or "vastu_ceiling" in job["result"]):
                    break
                time.sleep(0.5)
            results[on] = job
    off, on = results[False]["result"], results[True]["result"]
    assert "vastu_ceiling" not in off and "vastu_ceiling" in on
    assert on["vastu_ceiling"]["note"] and on["vastu_ceiling"]["better"] is False
    plans = lambda res: [(x["label"], x["score"]["total"], x["vastu"]["score"]) for x in res["candidates"]]  # noqa: E731
    assert plans(off) == plans(on)
