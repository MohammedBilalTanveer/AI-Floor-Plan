"""End-to-end API flow with the LLM disabled (deterministic pipeline)."""
import time

import pytest
from fastapi.testclient import TestClient

from app.main import create_app

from .conftest import app_settings, make_input


@pytest.fixture(scope="module")
def client():
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Asha", "email": "asha@example.com", "password": "Plan2026x"})
        assert r.status_code == 201, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def wait_job(client, job_id, timeout=120):
    t0 = time.time()
    while time.time() - t0 < timeout:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["state"] in ("completed", "failed", "needs_clarification", "cancelled"):
            return job
        time.sleep(0.2)
    raise AssertionError("job timeout")


def test_health_and_capabilities(client):
    assert client.get("/api/v1/health").json()["status"] == "ok"
    cap = client.get("/api/v1/capabilities").json()
    assert cap["llm"]["provider"] == "rules"
    assert {f["format"] for f in cap["export_formats"]} == {"svg", "pdf", "dxf", "json"}


def test_errors_are_stable_and_safe(client):
    r = client.get("/api/v1/plans/does-not-exist")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = client.post("/api/v1/requirements/validate", json={"plot": {"width": -3}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "INVALID_INPUT"
    assert "Traceback" not in r.text


def test_parse_offline(client):
    r = client.post("/api/v1/requirements/parse", json={"prompt": "30x40 ft east facing 2bhk with vastu"})
    body = r.json()
    assert r.status_code == 200 and body["provider"] == "rules"
    assert body["merged"]["plot"]["width"] == 30


def test_full_flow_generate_inspect_edit_export(client):
    proj = client.post("/api/v1/projects", json={"name": "Test house"}).json()
    req = make_input().model_dump()
    r = client.post("/api/v1/plans/generate", json={"project_id": proj["id"], "requirements": req},
                    headers={"Idempotency-Key": "abc-123"})
    assert r.status_code == 202
    job_id = r.json()["job_id"]
    # idempotent resubmission returns the same job
    r2 = client.post("/api/v1/plans/generate", json={"project_id": proj["id"], "requirements": req},
                     headers={"Idempotency-Key": "abc-123"})
    assert r2.json()["job_id"] == job_id
    job = wait_job(client, job_id)
    assert job["state"] == "completed", job.get("error")
    stage_names = [s["name"] for s in job["stages"]]
    assert stage_names[0] == "validating_requirements" and "rendering" in stage_names
    cands = job["result"]["candidates"]
    assert cands and all(c["valid"] for c in cands)
    pid = cands[0]["plan_id"]

    plan = client.get(f"/api/v1/plans/{pid}").json()
    assert plan["version"] == 1 and plan["candidate"]["validation"]["valid"]
    svg = client.get(f"/api/v1/plans/{pid}/svg?level=0")
    assert svg.status_code == 200 and svg.text.startswith("<svg")

    # rename edit -> new version
    room = plan["candidate"]["plan"]["floors"][0]["rooms"][0]
    e = client.post(f"/api/v1/plans/{pid}/edits", json={"base_version": 1, "command": {
        "type": "rename_room", "level": 0, "room_id": room["id"], "name": "Guest Room"}})
    assert e.status_code == 200 and e.json()["version"] == 2

    # moving an exterior wall is rejected with a stable code
    fp = plan["candidate"]["plan"]["plot"]["footprint"]
    edge_room = next(r for r in plan["candidate"]["plan"]["floors"][0]["rooms"] if abs(r["rect"]["x"] - fp["x"]) < 1)
    bad = client.post(f"/api/v1/plans/{pid}/edits", json={"base_version": 2, "command": {
        "type": "move_wall", "level": 0, "room_id": edge_room["id"], "side": "west", "delta_mm": 300}})
    assert bad.status_code == 422 and bad.json()["error"]["code"] == "EDIT_REJECTED"

    for fmt, ctype in (("svg", "image/svg+xml"), ("pdf", "application/pdf"), ("dxf", "application/dxf"),
                       ("json", "application/json")):
        x = client.get(f"/api/v1/plans/{pid}/exports/{fmt}?version=2")
        assert x.status_code == 200, fmt
        assert x.headers["content-type"].startswith(ctype)
        assert x.headers["x-plan-version"] == "2"
    assert client.get(f"/api/v1/plans/{pid}/exports/png").status_code == 404

    rep = client.get(f"/api/v1/plans/{pid}/report").json()
    assert rep["validation"]["valid"] and rep["version"] == 2
    projects = client.get("/api/v1/projects").json()
    assert projects[0]["status"] == "generated"


def test_clarification_job(client):
    req = make_input(plot={"width": 30, "length": 40, "facing": "east"}).model_dump()
    job_id = client.post("/api/v1/plans/generate", json={"requirements": req}).json()["job_id"]
    job = wait_job(client, job_id)
    assert job["state"] == "needs_clarification"
    assert job["result"]["validation"]["questions"]


def test_infeasible_job_is_failed_with_report(client):
    req = make_input(plot={"width": 16, "length": 20, "unit": "ft", "facing": "east"},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                                    {"type": "bedroom", "count": 3}, {"type": "bathroom", "count": 3}]}]
                     ).model_dump()
    job = wait_job(client, client.post("/api/v1/plans/generate", json={"requirements": req}).json()["job_id"])
    assert job["state"] == "failed" and job["error"]["code"] == "NO_FEASIBLE_LAYOUT"
    assert job["error"]["infeasibility"]["suggestions"]


def test_apartment_building_job_completes_with_its_typical_floor_and_area_statement(client):
    req = make_input(plot={"width": 60, "length": 80, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                     building={"house_type": "apartment", "floors": 5, "units_per_floor": 4},
                     floors=[{"level": 1, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                    {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                                    {"type": "bedroom"}, {"type": "bathroom"}]}]).model_dump()
    job = wait_job(client, client.post("/api/v1/plans/generate", json={"requirements": req}).json()["job_id"])
    assert job["state"] == "completed", job.get("error")
    pid = job["result"]["candidates"][0]["plan_id"]
    plan = client.get(f"/api/v1/plans/{pid}").json()["candidate"]["plan"]
    assert [(f["level"], f["repeats"]) for f in plan["floors"]] == [(0, 1), (1, 4)]
    assert plan["apartment"]["total_flats"] == 16
    assert client.get(f"/api/v1/plans/{pid}/svg?level=1").text.startswith("<svg")

    # an edit on the typical floor keeps it the typical floor
    room = next(r for r in plan["floors"][1]["rooms"] if r["type"] == "bedroom")
    e = client.post(f"/api/v1/plans/{pid}/edits", json={"base_version": 1, "command": {
        "type": "rename_room", "level": 1, "room_id": room["id"], "name": "Guest Room"}})
    assert e.status_code == 200
    assert e.json()["candidate"]["plan"]["floors"][1]["repeats"] == 4
