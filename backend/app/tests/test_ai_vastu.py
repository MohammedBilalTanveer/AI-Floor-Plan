"""AI-Guided Vastu Placement: the model recommends a structured strategy, the user accepts it, the deterministic engine
plans it. The model never produces geometry; its output is validated; keys stay on the server; everything works with no
key (rules fallback)."""
import asyncio
import json
import time

import httpx
import pytest
from fastapi.testclient import TestClient

from app.ai.layout_strategy import OpenAIStrategyProvider
from app.main import create_app
from app.schemas.layout_strategy import LayoutStrategy
from app.services import vastu_recommendations as VR
from app.services.requirements import validate_requirements

from .conftest import app_settings, make_input, settings

SECRET = "sk-test-" + "z" * 40
GOOD = {
    "summary": "Anchors at their targets; study in the north-east.",
    "entrance": {"target_zone": "NE", "reason": "Road on the east reaches the north-east."},
    "zones": [{"room_type": "kitchen", "target_zone": "SE", "priority": "critical"},
              {"room_type": "master_bedroom", "target_zone": "SW", "priority": "critical"},
              {"room_type": "bedroom", "target_zone": "W", "secondary_zones": ["NW"]},
              {"room_type": "living", "target_zone": "N", "secondary_zones": ["E"]}],
    "areas": [{"room_type": "living", "target_m2": 18}],
    "adjacencies": [{"a": "kitchen", "b": "dining", "relation": "adjacent"}],
    "confidence": 0.8,
}


def brief(facing="east"):
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": facing, "road_sides": [facing]})
    return inp, VR.strategy_brief(inp)


# ------------------------------------------------------------------------------------------------ schema
@pytest.mark.parametrize("bad", [
    {**GOOD, "zones": [{"room_type": "kitchen", "target_zone": "SE", "x": 0, "y": 0}]},
    {**GOOD, "walls": [[0, 0, 100, 0]]},
    {**GOOD, "summary": "<svg><path d='M0 0'/></svg>"},
    {**GOOD, "summary": "Place the kitchen at coordinates 3000,2000"},
    {**GOOD, "zones": [{"room_type": "kitchen", "target_zone": "SOUTHEAST"}]},
    {**GOOD, "entrance": {"target_zone": "NE", "polygon": [[0, 0]]}},
])
def test_geometry_or_markup_is_refused(bad):
    _, b = brief()
    with pytest.raises(Exception) as e:
        VR.validate_strategy(bad, b)
    assert getattr(e.value, "code", None) == "LLM_OUTPUT_INVALID" or "LLM_OUTPUT_INVALID" in str(e.value.__dict__)


def test_validation_keeps_anchors_drops_unknown_rooms_and_clamps_areas():
    _, b = brief()
    raw = {**GOOD, "zones": [{"room_type": "kitchen", "target_zone": "NW"}, {"room_type": "gym", "target_zone": "E"},
                             *GOOD["zones"][1:]],
           "areas": [{"room_type": "living", "target_m2": 79}]}
    st, notes = VR.validate_strategy(raw, b)
    assert next(z for z in st.zones if z.room_type == "kitchen").target_zone == "SE"
    assert not any(z.room_type == "gym" for z in st.zones)
    assert st.areas[0].target_m2 < 79
    assert any("critical anchor" in n for n in notes) and any("gym" in n for n in notes)


def test_unreachable_entrance_is_a_conflict_not_a_claim():
    _, b = brief("west")
    st, notes = VR.validate_strategy(VR.rules_strategy(b), b)
    assert st.entrance.target_zone != "NE" and st.conflicts
    assert "north-east" in st.conflicts[0].description


# ------------------------------------------------------------------------------------------------ providers
def _openai(handler) -> OpenAIStrategyProvider:
    return OpenAIStrategyProvider(settings(openai_api_key=SECRET, llm_provider="openai"), httpx.MockTransport(handler))


def test_openai_strategy_is_validated_and_the_key_stays_in_the_header():
    seen = {}

    def handler(req: httpx.Request) -> httpx.Response:
        seen["auth"] = req.headers.get("authorization")
        seen["body"] = req.content.decode()
        return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps(GOOD)}}]})

    inp, _ = brief()
    s = settings(openai_api_key=SECRET, llm_provider="openai")
    rec = asyncio.run(VR.recommend(inp, s, "openai", transport=httpx.MockTransport(handler)))
    assert rec["provider"] == "openai" and rec["fallback"] is None
    assert seen["auth"] == f"Bearer {SECRET}" and SECRET not in seen["body"]
    assert SECRET not in json.dumps(rec)
    assert "project_name" not in seen["body"]


@pytest.mark.parametrize("response", [
    httpx.Response(200, json={"choices": [{"message": {"content": "not json"}}]}),
    httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({**GOOD, "x": 1})}}]}),
    httpx.Response(401, json={"error": "bad key"}),
    httpx.Response(500, text="boom"),
])
def test_any_provider_failure_falls_back_to_the_rules_strategy(response):
    inp, _ = brief()
    s = settings(openai_api_key=SECRET, llm_provider="openai")
    rec = asyncio.run(VR.recommend(inp, s, "openai", transport=httpx.MockTransport(lambda req: response)))
    assert rec["provider"] == "rules" and rec["fallback"]
    assert SECRET not in json.dumps(rec)
    LayoutStrategy.model_validate(rec["strategy"])


def test_no_key_still_recommends():
    inp, _ = brief()
    rec = asyncio.run(VR.recommend(inp, settings(), "auto"))
    assert rec["provider"] == "rules"
    zones = {z["room_type"]: z["target_zone"] for z in rec["strategy"]["zones"]}
    assert zones["kitchen"] == "SE" and zones["master_bedroom"] == "SW" and rec["strategy"]["entrance"]["target_zone"] == "NE"


def test_guided_requirements_use_the_priority_profile_and_zones_only():
    inp, b = brief()
    st, _ = VR.validate_strategy(GOOD, b)
    g = VR.guided_requirements(inp, st)
    assert g.preferences.vastu_profile == "vastu-planwright-priority" and g.preferences.vastu_strength == "high"
    assert {x.room_type: x.zones for x in g.preferences.vastu_guidance} == {"bedroom": ["W", "NW"], "living": ["N", "E"]}
    v = validate_requirements(g)
    assert v.status == "ok" and v.normalized.preferences.vastu_profile.startswith("vastu-planwright-priority~")


# ------------------------------------------------------------------------------------------------ API flow
def wait_job(client, job_id, timeout=240):
    t0 = time.time()
    while time.time() - t0 < timeout:
        job = client.get(f"/api/v1/jobs/{job_id}").json()
        if job["state"] in ("completed", "failed", "needs_clarification", "cancelled"):
            return job
        time.sleep(0.3)
    raise AssertionError("job timeout")


@pytest.fixture(scope="module")
def client():
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Ravi", "email": "ravi@example.com", "password": "Plan2026x"})
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def test_recommend_accept_generate_compare(client):
    inp = make_input(preferences={"vastu_enabled": True})
    job = client.post("/api/v1/plans/generate", json={"requirements": inp.model_dump()}).json()
    assert wait_job(client, job["job_id"])["state"] == "completed"

    r = client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={"provider": "auto"})
    assert r.status_code == 201, r.text
    rec = r.json()
    assert rec["status"] == "proposed" and rec["provider"] == "rules" and "owner_id" not in rec
    assert not any(k in json.dumps(rec["strategy"]) for k in ('"x"', '"y"', "svg", "polygon"))

    r = client.post(f"/api/v1/jobs/{job['job_id']}/ai-vastu-guided", json={"recommendation_id": rec["id"]})
    assert r.status_code == 202, r.text
    guided = r.json()
    again = client.post(f"/api/v1/jobs/{job['job_id']}/ai-vastu-guided", json={"recommendation_id": rec["id"]}).json()
    assert again["job_id"] == guided["job_id"]  # a repeated click never starts a second job
    assert wait_job(client, guided["job_id"])["state"] == "completed"

    got = client.get(f"/api/v1/vastu-recommendations/{rec['id']}").json()
    assert got["status"] == "accepted" and got["guided_job_state"] == "completed"
    cmp = got["comparison"]
    assert cmp and cmp["validation_valid"] is not None and cmp["anchors"]["ranking_active"]
    assert {r_["room_type"] for r_ in cmp["rooms"]} >= {"kitchen", "master_bedroom"}
    kitchen = next(r_ for r_ in cmp["rooms"] if r_["room_type"] == "kitchen")
    assert kitchen["recommended"] == "SE" and kitchen["status"] in ("followed", "secondary", "not_followed")

    assert client.post(f"/api/v1/vastu-recommendations/{rec['id']}/feedback",
                       json={"rating": 4, "comment": "good"}).json() == {"ok": True}
    assert client.get(f"/api/v1/vastu-recommendations/{rec['id']}").json()["feedback"]["rating"] == 4


def test_recommendations_are_private(client):
    inp = make_input(preferences={"vastu_enabled": True})
    job = client.post("/api/v1/plans/generate", json={"requirements": inp.model_dump()}).json()
    wait_job(client, job["job_id"])
    rec = client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={}).json()
    other = client.post("/api/v1/auth/signup", json={"name": "Meera", "email": "meera@example.com",
                                                     "password": "Plan2026x"}).json()["access_token"]
    h = {"Authorization": f"Bearer {other}"}
    assert client.get(f"/api/v1/vastu-recommendations/{rec['id']}", headers=h).status_code == 404
    assert client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={}, headers=h).status_code == 404
    assert client.post(f"/api/v1/jobs/{job['job_id']}/ai-vastu-guided", json={"recommendation_id": rec["id"]},
                       headers=h).status_code == 404


def test_rejected_recommendation_cannot_be_executed(client):
    inp = make_input(preferences={"vastu_enabled": True})
    job = client.post("/api/v1/plans/generate", json={"requirements": inp.model_dump()}).json()
    wait_job(client, job["job_id"])
    rec = client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={}).json()
    assert client.post(f"/api/v1/vastu-recommendations/{rec['id']}/reject").json()["status"] == "rejected"
    r = client.post(f"/api/v1/jobs/{job['job_id']}/ai-vastu-guided", json={"recommendation_id": rec["id"]})
    assert r.status_code == 409
