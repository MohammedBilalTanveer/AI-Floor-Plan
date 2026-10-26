"""Extract fills the form: prefer="prompt" replaces defaults and earlier extractions silently, replaces typed
values but reports them, and prefer="form" keeps the old conflict behaviour."""
import pytest
from fastapi.testclient import TestClient

from app.main import create_app
from app.schemas.requirements import RequirementsInput
from app.services.parsing import ParseRequest, merge

from .conftest import app_settings

ROOMS_2 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2}, {"type": "bathroom"}]
ROOMS_3 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 3}, {"type": "bathroom", "count": 2}]


def form(**over) -> RequirementsInput:
    base = {"plot": {"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
            "building": {"floors": 1}, "floors": [{"level": 0, "rooms": ROOMS_2}],
            "provenance": {"plot.width": "user_form", "plot.length": "user_form", "plot.facing": "user_form",
                           "plot.road_sides": "user_form", "building.floors": "default"}}
    base.update(over)
    return RequirementsInput.model_validate(base)


def test_extract_defaults_to_the_description_winning():
    assert ParseRequest(prompt="30x40 east").prefer == "prompt"


def test_prompt_wins_and_typed_values_are_reported():
    merged, conflicts, overridden = merge(form(), {"plot": {"length": 40, "facing": "east"}, "building": {"floors": 2}},
                                          prefer="prompt")
    assert not conflicts
    assert (merged.plot.width, merged.plot.length, merged.plot.facing) == (30, 40, "east")
    assert merged.building.floors == 2
    # typed values that changed are listed with the old value so the user can keep theirs; the default floor count is not
    assert {c.field: c.form_value for c in overridden} == {"plot.length": 50, "plot.facing": "north"}
    assert merged.provenance["plot.length"] == "parsed_prompt"


def test_new_facing_moves_the_road_when_roads_are_not_mentioned():
    merged, _, _ = merge(form(), {"plot": {"facing": "east"}}, prefer="prompt")
    assert merged.plot.road_sides == ["east"]
    merged, _, _ = merge(form(), {"plot": {"facing": "east", "road_sides": ["east", "south"]}}, prefer="prompt")
    assert merged.plot.road_sides == ["east", "south"]


def test_re_extracting_replaces_an_earlier_extraction_silently():
    first, _, _ = merge(None, {"plot": {"width": 30, "length": 40, "facing": "east"},
                               "floors": [{"level": 0, "rooms": ROOMS_2}]}, prefer="prompt")
    again, conflicts, overridden = merge(first, {"plot": {"width": 40, "length": 60},
                                                 "floors": [{"level": 0, "rooms": ROOMS_3}]}, prefer="prompt")
    assert not conflicts and not overridden
    assert (again.plot.width, again.plot.length, again.plot.facing) == (40, 60, "east")
    assert sum(r.count for r in again.floors[0].rooms if r.type == "bedroom") == 3
    # even in form mode an earlier extraction never blocks a new one
    again, conflicts, _ = merge(first, {"plot": {"width": 40}}, prefer="form")
    assert not conflicts and again.plot.width == 40


def test_typed_rooms_are_replaced_but_reported():
    merged, _, overridden = merge(form(provenance={"floors.0.rooms": "user_form"}),
                                  {"floors": [{"level": 0, "rooms": ROOMS_3}]}, prefer="prompt")
    assert sum(r.count for r in merged.floors[0].rooms if r.type == "bedroom") == 3
    assert [c.field for c in overridden] == ["floors.0.rooms"]
    assert sum(r["count"] for r in overridden[0].form_value if r["type"] == "bedroom") == 2


def test_same_value_is_not_reported():
    _, conflicts, overridden = merge(form(), {"plot": {"width": 30.0, "facing": "north"}}, prefer="prompt")
    assert not conflicts and not overridden


def test_form_mode_keeps_typed_values_as_conflicts():
    merged, conflicts, overridden = merge(form(), {"plot": {"length": 40, "facing": "east"}}, prefer="form")
    assert merged.plot.length == 50 and merged.plot.facing == "north" and not overridden
    assert sorted(c.field for c in conflicts) == ["plot.facing", "plot.length"]


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Ravi", "email": "ravi@example.com", "password": "Plan2026x"})
        assert r.status_code == 201, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def test_parse_endpoint_fills_the_form(client):
    ctx = form().model_dump()
    r = client.post("/api/v1/requirements/parse",
                    json={"prompt": "30 x 40 ft plot, east facing, two floors, 2BHK on ground", "context": ctx})
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["merged"]["plot"]["length"] == 40 and body["merged"]["plot"]["facing"] == "east"
    assert body["merged"]["building"]["floors"] == 2
    assert body["conflicts"] == []
    assert {c["field"] for c in body["overridden"]} >= {"plot.length", "plot.facing"}
    r = client.post("/api/v1/requirements/parse", json={"prompt": "30 x 40 ft plot east facing", "context": ctx, "prefer": "form"})
    assert r.json()["merged"]["plot"]["length"] == 50 and r.json()["conflicts"]
