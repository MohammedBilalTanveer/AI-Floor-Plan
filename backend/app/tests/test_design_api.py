"""The design document API: how a plan looks, saved apart from its geometry, versioned, checked against the trusted
catalogue, and refused when stale."""
import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.design.schema import CATALOG_FILE, DesignDocument
from app.main import create_app

from .conftest import app_settings

FRONTEND = Path(__file__).resolve().parents[3] / "frontend"


@pytest.fixture(scope="module")
def setup(single_floor_outcome):
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Meera", "email": "meera@example.com", "password": "Plan2026x"})
        assert r.status_code == 201, r.text
        user = r.json()["user"]
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        cand = single_floor_outcome.candidates[0]
        store = app.state.store
        store.save_plan_version(cand.plan.id, cand.model_dump(mode="json"), project_id=None, job_id=None, note="generated",
                                owner_id=user["id"])
        yield c, cand.plan.id, app


def design(**over) -> dict:
    d = {"schema_version": 1, "theme": "luxury-neutral", "building": {"slots": {"exteriorWall": "brick-red"}},
         "floors": {"L0": {"theme": "earthy-terracotta", "slots": {}}}, "rooms": {"L0:f0_bed1": {"slots": {"bedroomFloor": "wood-oak"}}},
         "objects": {"L0|wall:L0-W3": {"token": "paint:#a1b2c3:satin", "fp": "h|exterior|f0_bed1", "uv_scale": 2}},
         "furniture": {"L0|bed1@f0_bed1": {"dx": 300, "turns": 1}}, "added": [], "views": [], "environment": {"hour": 17.5}}
    d.update(over)
    return d


def test_a_plan_without_a_design_reads_as_version_zero(setup):
    c, pid, _ = setup
    r = c.get(f"/api/v1/plans/{pid}/design")
    assert r.status_code == 200
    assert r.json()["design_version"] == 0 and r.json()["design"] is None


def test_save_reload_and_stale_versions(setup):
    c, pid, app = setup
    versions_before = len(c.get(f"/api/v1/plans/{pid}").json()["versions"])
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": 0, "plan_version": 1, "design": design()})
    assert r.status_code == 200, r.text
    assert r.json()["design_version"] == 1
    got = c.get(f"/api/v1/plans/{pid}/design").json()
    assert got["design"]["rooms"]["L0:f0_bed1"]["slots"]["bedroomFloor"] == "wood-oak"
    assert got["design"]["objects"]["L0|wall:L0-W3"]["uv_scale"] == 2
    # a finish change is a design version, never a plan version
    assert len(c.get(f"/api/v1/plans/{pid}").json()["versions"]) == versions_before
    # a second save on top of version 1
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": 1, "plan_version": 1, "design": design(theme="modern")})
    assert r.status_code == 200 and r.json()["design_version"] == 2
    # a stale tab still on version 1 is refused, and the newer design stays
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": 1, "plan_version": 1, "design": design(theme="traditional")})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"
    assert c.get(f"/api/v1/plans/{pid}/design").json()["design"]["theme"] == "modern"


@pytest.mark.parametrize("bad", [
    {"theme": "no-such-theme"},
    {"building": {"slots": {"exteriorWall": "https://evil.example/x.png"}}},
    {"building": {"slots": {"notASlot": "brick-red"}}},
    {"objects": {"L0|wall:L0-W3": {"token": "../../etc/passwd"}}},
    {"objects": {"<script>": {"token": "brick-red"}}},
    {"furniture": {"L0|bed1@f0_bed1": {"model": "../../evil"}}},
    {"added": [{"id": "a1", "level": 0, "room_id": "f0_liv1", "model": "not_a_model", "x": 0, "y": 0}]},
    {"objects": {"L0|floor:f0_bed1": {"token": "wood-oak", "uv_scale": 50}}},
    {"surprise": True},
])
def test_anything_outside_the_catalogue_is_refused(setup, bad):
    c, pid, _ = setup
    cur = c.get(f"/api/v1/plans/{pid}/design").json()["design_version"]
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": cur, "plan_version": 1, "design": design(**bad)})
    assert r.status_code == 422, r.text
    assert c.get(f"/api/v1/plans/{pid}/design").json()["design_version"] == cur


def test_someone_elses_plan_design_is_not_found(setup):
    c, pid, app = setup
    # a second client on the running app (not a context manager: leaving one would shut the shared app down)
    other = TestClient(app)
    r = other.post("/api/v1/auth/signup", json={"name": "Ravi", "email": "ravi@example.com", "password": "Plan2026x"})
    other.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
    assert other.get(f"/api/v1/plans/{pid}/design").status_code == 404
    r = other.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": 0, "plan_version": 1, "design": design()})
    assert r.status_code == 404


def test_the_backend_catalogue_matches_the_frontend_one():
    cat_file = FRONTEND / "src/features/viewer3d/design/catalog.json"
    assets_file = FRONTEND / "src/features/viewer3d/assets.json"
    if not cat_file.exists():
        pytest.skip("frontend not checked out next to the backend")
    front = json.loads(cat_file.read_text(encoding="utf-8"))
    assets = json.loads(assets_file.read_text(encoding="utf-8"))
    back = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    assert back["tokens"] == sorted(t["id"] for t in front["tokens"]), "run: node frontend/scripts/sync_design_catalog.mjs"
    assert back["themes"] == sorted(t["id"] for t in front["themes"])
    assert back["slots"] == sorted(s["id"] for s in front["slots"])
    assert back["models"] == sorted(assets["models"])


def test_every_theme_in_the_catalogue_validates():
    cat_file = FRONTEND / "src/features/viewer3d/design/catalog.json"
    if not cat_file.exists():
        pytest.skip("frontend not checked out next to the backend")
    for t in json.loads(cat_file.read_text(encoding="utf-8"))["themes"]:
        DesignDocument.model_validate({"theme": t["id"], "building": {"slots": t["finishes"]}})


def test_added_furniture_and_its_edits_round_trip(setup):
    c, pid, _ = setup
    cur = c.get(f"/api/v1/plans/{pid}/design").json()["design_version"]
    doc = design(added=[{"id": "am3x9k2", "level": 0, "storey": None, "room_id": "f0_liv1", "model": "plant_large", "x": 1200, "y": 900, "turns": 1}],
                 furniture={"L0|am3x9k2@f0_liv1": {"dx": 100, "scale": 1.2}, "S1|bed1@f0_bed1": {"removed": True}})
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": cur, "plan_version": 1, "design": doc})
    assert r.status_code == 200, r.text
    got = c.get(f"/api/v1/plans/{pid}/design").json()["design"]
    assert got["added"][0]["id"] == "am3x9k2" and got["furniture"]["L0|am3x9k2@f0_liv1"]["scale"] == 1.2
    assert got["furniture"]["S1|bed1@f0_bed1"]["removed"] is True


@pytest.mark.parametrize("scale", [0.5, 1.6])
def test_furniture_scale_stays_in_safe_limits(setup, scale):
    c, pid, _ = setup
    cur = c.get(f"/api/v1/plans/{pid}/design").json()["design_version"]
    r = c.put(f"/api/v1/plans/{pid}/design", json={"base_design_version": cur, "plan_version": 1,
                                                  "design": design(furniture={"L0|bed1@f0_bed1": {"scale": scale}})})
    assert r.status_code == 422
