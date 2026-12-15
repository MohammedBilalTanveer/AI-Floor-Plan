"""The opt-in free-placement proposer (planning/free_place.py), its generator mode and its job/API wiring."""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.planning import free_place as FP
from app.planning.generator import LayoutGenerator
from app.planning.tree import Leaf, Split, signature
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import app_settings, make_input, settings

P2 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
      {"type": "bedroom"}, {"type": "bathroom"}]


def two_bhk(facing="east", **over) -> RequirementsInput:
    return make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": facing, "road_sides": [facing]},
                      floors=[{"level": 0, "rooms": P2}], **over)


def norm_of(inp):
    v = validate_requirements(inp)
    assert v.status == "ok", (v.questions, v.findings)
    return v.normalized


@pytest.fixture(scope="module")
def free_outcome():
    """One free-placement run of the 30x40 east 2BHK (shared: it takes about 15 s)."""
    gen = LayoutGenerator(norm_of(two_bhk()), settings(generation_timeout_seconds=30.0), free_place=True)
    return gen, gen.run()


# ---------------------------------------------------------------- slicing trees
def test_slicing_tree_of_a_two_band_tiling():
    cells = {"a": (0, 0, 2, 2), "b": (2, 0, 2, 2), "c": (0, 2, 4, 2)}
    tree = FP.slicing_tree(cells, 4, 4)
    assert signature(tree) == "v(u(a,b),c)"


def test_slicing_tree_of_a_grid_takes_every_cut_at_once():
    cells = {"a": (0, 0, 1, 2), "b": (1, 0, 1, 2), "c": (2, 0, 1, 2)}
    tree = FP.slicing_tree(cells, 3, 2)
    assert isinstance(tree, Split) and tree.axis == "u" and [c.room for c in tree.children if isinstance(c, Leaf)] == ["a", "b", "c"]


def test_a_pinwheel_has_no_slicing_tree():
    pinwheel = {"a": (0, 0, 2, 1), "b": (2, 0, 1, 2), "c": (1, 2, 2, 1), "d": (0, 1, 1, 2), "e": (1, 1, 1, 1)}
    assert FP.slicing_tree(pinwheel, 3, 3) is None


# ---------------------------------------------------------------- the proposer
def test_proposer_tiles_the_footprint_exactly_and_its_trees_size_to_valid_floors():
    gen = LayoutGenerator(norm_of(two_bhk()), settings(generation_timeout_seconds=30.0), free_place=True)
    rooms = [f for f in gen.req.floors if f.level == 0][0].rooms
    variants, rep = FP.free_place_variants(gen, rooms, 0, None, solves=3)
    assert rep.solutions >= 1 and variants
    W, D, _c = rep.grid
    for p in rep.proposals:  # exact tiling: no overlap, no gap, inside the footprint
        grid = [[0] * W for _ in range(D)]
        for x, y, w, h in p.cells.values():
            assert x >= 0 and y >= 0 and x + w <= W and y + h <= D
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    grid[yy][xx] += 1
        assert all(v == 1 for row in grid for v in row)
    assert all(v.family == FP.FAMILY and v.alternative for v in variants)
    fcs = gen.solve_floor(0, rooms, 1, only=variants)
    assert fcs and all(fc.variant.family == FP.FAMILY for fc in fcs)  # sized and validated (solve_floor's own checks)


def test_the_entrance_room_is_on_the_road_in_every_solution():
    gen = LayoutGenerator(norm_of(two_bhk("north")), settings(), free_place=True)
    rooms = [f for f in gen.req.floors if f.level == 0][0].rooms
    _variants, rep = FP.free_place_variants(gen, rooms, 0, None, solves=2)
    living = next(r.id for r in rooms if r.type == "living")
    assert rep.proposals and all(p.cells[living][1] == 0 for p in rep.proposals)


def test_the_proposer_is_deterministic():
    def run():
        gen = LayoutGenerator(norm_of(two_bhk()), settings(), free_place=True)
        rooms = [f for f in gen.req.floors if f.level == 0][0].rooms
        # a generous wall-clock stop: the solver's deterministic budget decides the result on any machine (the default
        # 3 s stop cut every solve short, so a slower CI runner found nothing)
        variants, _ = FP.free_place_variants(gen, rooms, 0, None, solves=3, wall_time=60.0)
        return [signature(v.tree) for v in variants]
    assert run() == run()


# ---------------------------------------------------------------- generator mode
def test_free_placement_mode_gives_only_free_placement_plans_that_pass_the_validator(free_outcome):
    _gen, out = free_outcome
    assert out.candidates
    for c in out.candidates:
        assert c.plan.generator.family == FP.FAMILY
        assert c.validation.valid and not [f for f in c.validation.findings if f.severity == "fail"]
        assert c.vastu.score is not None  # the real graded number


def test_default_mode_never_uses_the_proposer():
    gen = LayoutGenerator(norm_of(two_bhk()), settings())
    assert gen.free_place is False
    out = gen.run()
    assert out.candidates and all(c.plan.generator.family != FP.FAMILY for c in out.candidates)
    assert gen.free_reports == []


def test_free_placement_is_not_offered_for_other_kinds_of_building():
    inp = make_input(plot={"width": 40, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                     building={"house_type": "twin", "floors": 1, "parking": False})
    out = LayoutGenerator(norm_of(inp), settings(), free_place=True).run()
    assert not out.candidates and "different kind of building" in out.infeasibility["message"]


# ---------------------------------------------------------------- jobs and API
@pytest.fixture(scope="module")
def client():
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000,
                                  free_place_time_limit_seconds=30.0))
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Asha", "email": "asha-fp@example.com", "password": "Plan2026x"})
        assert r.status_code == 201, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def wait_job(client, job_id, timeout=180):
    t0 = time.time()
    while time.time() - t0 < timeout:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["state"] in ("completed", "failed", "needs_clarification", "cancelled"):
            return job
        time.sleep(0.3)
    raise AssertionError("job timeout")


def test_free_place_flag_is_off_by_default_and_accepted(client):
    from app.api.routes import GenerateRequest
    assert GenerateRequest(requirements=two_bhk()).free_place is False
    assert GenerateRequest(requirements=two_bhk(), free_place=True).free_place is True
    job = wait_job(client, client.post("/api/v1/plans/generate", json={"requirements": two_bhk().model_dump()}).json()["job_id"])
    assert job["state"] == "completed" and "mode" not in job["result"]
    assert all(c["family"] != FP.FAMILY for c in job["result"]["candidates"])


def test_free_placement_job_result_carries_the_label_and_a_note(client):
    r = client.post("/api/v1/plans/generate", json={"requirements": two_bhk().model_dump(), "free_place": True})
    assert r.status_code == 202
    job = wait_job(client, r.json()["job_id"])
    assert job["state"] == "completed" and job["result"]["mode"] == "free_place"
    cands = job["result"]["candidates"]
    assert cands and all(c["family"] == "free-place" and c["valid"] for c in cands)
    assert job["result"]["free_place"]["found"] == len(cands) and "Experimental" in job["result"]["free_place"]["note"]
    assert job["result"]["free_place"]["seconds"] <= job["result"]["free_place"]["limit_seconds"] + 5


def test_free_placement_finding_nothing_completes_with_a_plain_message(client):
    tiny = make_input(plot={"width": 16, "length": 20, "unit": "ft", "facing": "east"},
                      floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                                     {"type": "bedroom", "count": 3}, {"type": "bathroom", "count": 3}]}])
    job = wait_job(client, client.post("/api/v1/plans/generate", json={"requirements": tiny.model_dump(),
                                                                       "free_place": True}).json()["job_id"])
    assert job["state"] == "completed" and job["error"] is None
    assert job["result"]["candidates"] == []
    assert job["result"]["message"].startswith("No valid free-placement layout found for this brief")


def test_follow_up_job_uses_the_same_requirements_and_leaves_the_project_alone(client):
    proj = client.post("/api/v1/projects", json={"name": "House"}).json()
    first = wait_job(client, client.post("/api/v1/plans/generate", json={
        "project_id": proj["id"], "requirements": two_bhk().model_dump()}).json()["job_id"])
    best = client.get(f"/api/v1/projects/{proj['id']}").json()["summary"]["best_plan_id"]
    r = client.post(f"/api/v1/jobs/{first['id']}/free-placement")
    assert r.status_code == 202
    follow = wait_job(client, r.json()["job_id"])
    assert follow["id"] != first["id"] and follow["project_id"] == proj["id"]
    assert follow["state"] == "completed" and follow["result"]["mode"] == "free_place" and follow["result"]["candidates"]
    assert client.get(f"/api/v1/projects/{proj['id']}").json()["summary"]["best_plan_id"] == best
    assert client.post("/api/v1/jobs/nope/free-placement").status_code == 404


def test_only_one_free_placement_job_per_user_at_a_time(client):
    body = {"requirements": two_bhk().model_dump(), "free_place": True}
    first = client.post("/api/v1/plans/generate", json=body)
    assert first.status_code == 202
    second = client.post("/api/v1/plans/generate", json=body)
    assert second.status_code == 429 and second.json()["error"]["code"] == "RATE_LIMITED"
    # an ordinary generation is not held back by it
    assert client.post("/api/v1/plans/generate", json={"requirements": two_bhk().model_dump()}).status_code == 202
    client.post(f"/api/v1/jobs/{first.json()['job_id']}/cancel")
    wait_job(client, first.json()["job_id"])
    deadline = time.time() + 30
    while time.time() < deadline:  # the slot is free again once the job has ended
        again = client.post("/api/v1/plans/generate", json=body)
        if again.status_code == 202:
            client.post(f"/api/v1/jobs/{again.json()['job_id']}/cancel")
            wait_job(client, again.json()["job_id"])
            break
        time.sleep(0.5)
    else:
        raise AssertionError("the free-placement slot was never released")
