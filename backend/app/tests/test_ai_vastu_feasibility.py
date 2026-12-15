"""AI-guided Vastu, made measurable: the brief carries feasibility the application computed; a recommendation is checked
floor by floor against the brief; recommended-vs-actual is graded room by room in each home's own frame; and the AI is
credited only when the guided plan beats the normal generation of the same brief without a functional regression."""
import asyncio
import json

import httpx
import pytest

from app.schemas.layout_strategy import LayoutStrategy
from app.services import vastu_recommendations as VR

from .conftest import generate, make_input, settings
from .test_ai_vastu import GOOD, SECRET, brief, client, wait_job  # noqa: F401  (client: the shared API fixture)


# ------------------------------------------------------------------------------------------------ feasibility
def test_brief_carries_feasibility_computed_by_the_application():
    _, b = brief("east")
    f = b["feasibility"]
    assert b["profile_version"] and f["footprint_basis"] == "buildable"
    assert f["zone"]["area_m2"] == pytest.approx(f["footprint_m"]["width"] * f["footprint_m"]["depth"] / 9, rel=0.02)
    assert f["anchors"]["main_entrance"] == {"target": "NE", "feasible": True}
    assert {r["type"] for r in f["rooms"]} >= {"kitchen", "bedroom", "bathroom", "living"}
    assert all(r["min_area_m2"] > 0 and r["min_width_m"] > 0 for r in f["rooms"])
    assert any("true north" in u for u in f["unsupported"])
    assert "project_name" not in json.dumps(b)


def test_unreachable_entrance_and_small_zones_are_known_before_planning():
    inp = make_input(plot={"width": 15, "length": 30, "unit": "ft", "facing": "west", "road_sides": ["west"]})
    f = VR.strategy_brief(inp)["feasibility"]
    assert f["anchors"]["main_entrance"]["feasible"] is False
    codes = {c["code"] for c in f["conflicts"]}
    assert "ENTRANCE_TARGET_UNREACHABLE" in codes
    # a 15 x 30 ft plot's zones are about 1.5 x 3 m: smaller than a bedroom
    assert f["anchors"]["master_bedroom"]["fits_inside_zone"] is False and "ZONE_SMALLER_THAN_ROOM" in codes


def test_validation_carries_the_known_conflicts_with_codes():
    inp = make_input(plot={"width": 15, "length": 30, "unit": "ft", "facing": "west", "road_sides": ["west"]})
    b = VR.strategy_brief(inp)
    st, notes = VR.validate_strategy(GOOD, b)
    codes = [c.code for c in st.conflicts]
    assert "ENTRANCE_TARGET_UNREACHABLE" in codes and "ZONE_SMALLER_THAN_ROOM" in codes
    assert any("not reachable" in n for n in notes)


# ------------------------------------------------------------------------------------------------ validation, floor by floor
def test_a_recommendation_for_a_floor_the_brief_does_not_have_is_dropped_or_moved():
    """AI1: a one-floor brief used to accept a living-room recommendation for level 6."""
    _, b = brief()
    raw = {**GOOD, "zones": [{"room_type": "living", "level": 6, "target_zone": "N"},
                             {"room_type": "kitchen", "level": 3, "target_zone": "SE"}]}
    st, notes = VR.validate_strategy(raw, b)
    assert {(z.room_type, z.level) for z in st.zones} >= {("living", 0), ("kitchen", 0)}
    assert all(z.level == 0 for z in st.zones)
    assert any("only on floor 0" in n for n in notes)


def test_a_room_on_several_floors_keeps_its_floor_or_is_dropped():
    inp = make_input(building={"floors": 2},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"},
                                                    {"type": "bathroom"}]},
                             {"level": 1, "rooms": [{"type": "bedroom", "count": 2}, {"type": "bathroom"}]}])
    b = VR.strategy_brief(inp)
    raw = {**GOOD, "zones": [{"room_type": "bedroom", "level": 1, "target_zone": "W"},
                             {"room_type": "bedroom", "level": 4, "target_zone": "S"}]}
    st, notes = VR.validate_strategy(raw, b)
    beds = [z for z in st.zones if z.room_type == "bedroom"]
    assert [(z.level, z.target_zone) for z in beds] == [(1, "W")]
    assert any("on floor 4" in n for n in notes)


def test_duplicates_contradictions_tampering_and_bad_endpoints_are_corrected_and_said():
    _, b = brief()
    raw = {**GOOD,
           "entrance": {"target_zone": "NE", "side": "west"},
           "zones": [{"room_type": "kitchen", "target_zone": "NW", "priority": "low"},
                     {"room_type": "living", "target_zone": "N", "secondary_zones": ["N", "E"], "avoid_zones": ["E", "SW"]},
                     {"room_type": "living", "target_zone": "E"}],
           "adjacencies": [{"a": "kitchen", "b": "garage", "relation": "near"},
                           {"a": "living", "b": "living", "relation": "adjacent"}]}
    st, notes = VR.validate_strategy(raw, b)
    kitchen = next(z for z in st.zones if z.room_type == "kitchen")
    assert kitchen.target_zone == "SE" and kitchen.priority == "critical"
    living = [z for z in st.zones if z.room_type == "living"]
    assert len(living) == 1 and living[0].secondary_zones == ["E"] and living[0].avoid_zones == ["SW"]
    assert st.adjacencies == [] and st.entrance.side is None
    text = " ".join(notes)
    for said in ("critical anchor", "second recommendation", "wanted and as avoided", "no road", "adjacency"):
        assert said in text, said


def test_provider_conflicts_without_a_code_are_kept_as_notes():
    _, b = brief()
    st, _ = VR.validate_strategy({**GOOD, "conflicts": [{"description": "Bedroom and kitchen compete for the south."}]}, b)
    assert [c.code for c in st.conflicts] == ["PROVIDER_NOTE"]


def test_a_timed_out_provider_falls_back_without_leaking_the_key():
    inp, _ = brief()

    def slow(request):
        raise httpx.ReadTimeout("slow", request=request)

    rec = asyncio.run(VR.recommend(inp, settings(openai_api_key=SECRET, llm_provider="openai"), "openai",
                                   transport=httpx.MockTransport(slow)))
    assert rec["provider"] == "rules" and "timed out" in rec["fallback"]
    assert SECRET not in json.dumps(rec)


# ------------------------------------------------------------------------------------------------ comparison
@pytest.fixture(scope="module")
def twin():
    inp = make_input(plot={"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"house_type": "twin", "floors": 1},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                    {"type": "bedroom"}, {"type": "bathroom"}]}],
                     preferences={"vastu_enabled": True, "vastu_profile": VR.PRIORITY_PROFILE})
    out = generate(inp)
    assert out.candidates
    return inp, out.candidates[0]


def test_each_home_is_compared_in_its_own_frame_room_by_room(twin):
    """AI2: the comparison used one building frame and the best room of a type for all of them."""
    inp, cand = twin
    st, _ = VR.validate_strategy(GOOD, VR.strategy_brief(inp))
    cmp = VR.compare(st, cand)
    kitchens = [r for r in cmp["rooms"] if r["room_type"] == "kitchen"]
    assert len(kitchens) == 2 and {r["unit"] for r in kitchens} == {"a", "b"}
    anchors = {(a.unit, a.anchor): a for a in cand.vastu.anchors.rooms}
    for r in kitchens:  # the same zone the plan's own anchor report gives the same room
        a = anchors[(r["unit"], "kitchen")]
        assert r["actual"] == a.dominant_zone
        assert r["status"] == "followed" if a.exact_target_met else r["status"] != "followed"
    assert {(g["level"], g["unit"]) for g in cmp["by_floor"]} >= {(0, "a"), (0, "b")}


def test_followed_needs_the_threshold_not_just_the_dominant_zone(twin):
    inp, cand = twin
    st, _ = VR.validate_strategy(GOOD, VR.strategy_brief(inp))
    for r in VR.compare(st, cand)["rooms"]:
        if r["status"] == "followed":
            assert r["actual"] == r["recommended"] and r["target_share_pct"] >= r["required_share_pct"] - 1


# ------------------------------------------------------------------------------------------------ uplift
def _variant(cand, vastu=None, met=None, functional=None, flaws=None, valid=None):
    c = cand.model_copy(deep=True)
    if vastu is not None:
        c.vastu.score = vastu
    if met is not None:
        c.vastu.anchors.met = met
    if functional is not None:
        c.score.functional = functional
    if flaws is not None:
        c.metrics.major = [c.metrics.major[0]] * flaws if c.metrics.major else []
    if valid is not None:
        c.validation.valid = valid
    return c


@pytest.mark.parametrize("guided,baseline,verdict", [
    (dict(met=3, vastu=90, functional=80), dict(met=2, vastu=80, functional=80), "improved"),
    (dict(met=2, vastu=85, functional=80), dict(met=2, vastu=80, functional=81), "improved"),
    (dict(met=2, vastu=80.4, functional=80), dict(met=2, vastu=80, functional=80), "tied"),
    (dict(met=3, vastu=90, functional=70), dict(met=2, vastu=80, functional=80), "mixed"),
    (dict(met=1, vastu=90, functional=80), dict(met=2, vastu=80, functional=80), "worsened"),
    (dict(met=2, vastu=80, functional=75), dict(met=2, vastu=80, functional=80), "worsened"),
    (dict(met=3, vastu=95, functional=80, valid=False), dict(met=2, vastu=80, functional=80), "mixed"),
])
def test_the_ai_is_credited_only_for_a_measured_gain_without_regression(twin, guided, baseline, verdict):
    _, cand = twin
    out = VR.uplift(_variant(cand, **guided), _variant(cand, **baseline))
    assert out["verdict"] == verdict
    assert out["credited"] is (verdict == "improved")


def test_the_baseline_differs_from_the_guided_brief_only_in_the_strategy():
    inp, b = brief()
    st, _ = VR.validate_strategy(GOOD, b)
    g, n = VR.guided_requirements(inp, st), VR.baseline_requirements(inp)
    assert (g.preferences.vastu_profile, g.preferences.vastu_strength) == (n.preferences.vastu_profile, n.preferences.vastu_strength)
    assert n.preferences.vastu_guidance == [] and g.preferences.vastu_guidance
    assert n.floors == inp.floors and n.plot == g.plot and n.building == g.building


# ------------------------------------------------------------------------------------------------ API: baseline and feedback
def test_compare_with_normal_generation_and_record_the_measured_outcome(client):  # noqa: F811
    inp = make_input(preferences={"vastu_enabled": True})
    job = client.post("/api/v1/plans/generate", json={"requirements": inp.model_dump()}).json()
    assert wait_job(client, job["job_id"])["state"] == "completed"
    rec = client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={"provider": "rules"}).json()
    assert rec["brief"]["feasibility"]["footprint_basis"] == "buildable"
    assert client.post(f"/api/v1/vastu-recommendations/{rec['id']}/baseline").status_code == 409  # not accepted yet
    guided = client.post(f"/api/v1/jobs/{job['job_id']}/ai-vastu-guided", json={"recommendation_id": rec["id"]}).json()
    base = client.post(f"/api/v1/vastu-recommendations/{rec['id']}/baseline")
    assert base.status_code == 202, base.text
    again = client.post(f"/api/v1/vastu-recommendations/{rec['id']}/baseline").json()
    assert again["job_id"] == base.json()["job_id"]  # asked twice, planned once
    assert wait_job(client, guided["job_id"])["state"] == "completed"
    assert wait_job(client, base.json()["job_id"])["state"] == "completed"
    got = client.get(f"/api/v1/vastu-recommendations/{rec['id']}").json()
    up = got["uplift"]
    assert up["verdict"] in ("improved", "tied", "mixed", "worsened") and up["credited"] is (up["verdict"] == "improved")
    assert up["guided"]["anchors_total"] == up["baseline"]["anchors_total"]
    assert all("level" in r for r in got["comparison"]["rooms"])

    assert client.post(f"/api/v1/vastu-recommendations/{rec['id']}/feedback",
                       json={"useful": True, "reason": "kitchen where I wanted"}).json() == {"ok": True}
    fb = client.get(f"/api/v1/vastu-recommendations/{rec['id']}").json()["feedback"]
    assert fb["accepted"] is True and fb["useful"] is True and fb["outcome"]["uplift"] == up["verdict"]
    assert fb["outcome"]["followed"] == got["comparison"]["followed"]
    assert "ravi" not in json.dumps(fb).lower()  # nothing about the account is kept with it


def test_rejecting_with_a_reason_keeps_it(client):  # noqa: F811
    inp = make_input(preferences={"vastu_enabled": True})
    job = client.post("/api/v1/plans/generate", json={"requirements": inp.model_dump()}).json()
    wait_job(client, job["job_id"])
    rec = client.post(f"/api/v1/jobs/{job['job_id']}/vastu-recommendations", json={}).json()
    out = client.post(f"/api/v1/vastu-recommendations/{rec['id']}/reject", json={"reason": "I want the kitchen NW"}).json()
    assert out["status"] == "rejected" and out["feedback"] == {"accepted": False, "reason": "I want the kitchen NW",
                                                                 "conflicts": []}
    LayoutStrategy.model_validate(out["strategy"])
