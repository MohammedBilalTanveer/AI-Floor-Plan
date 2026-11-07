"""House types and building features: the contract describes them all, validation draws only what is built and
answers the rest plainly, and both parsers read them from a description."""
import pytest
from fastapi.testclient import TestClient

from app.ai.extraction import SCHEMA, SYSTEM_PROMPT
from app.ai.rules_parser import parse_rules
from app.domain.house_types import FEATURES_COMING, HOUSE_TYPES
from app.main import create_app
from app.schemas.requirements import RequirementsInput
from app.services.parsing import merge
from app.services.requirements import validate_requirements

from .conftest import app_settings

PLOT = {"width": 30, "length": 40, "unit": "ft", "facing": "east", "setbacks_known": True,
        "setbacks": {"front": 0, "rear": 0, "left": 0, "right": 0}}
GROUND = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2}, {"type": "bathroom"}]
UPPER = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


def check(building: dict, floors: list[dict], plot: dict = PLOT):
    return validate_requirements(RequirementsInput.model_validate({"plot": plot, "building": building, "floors": floors}))


def unsupported(v) -> list[str]:
    return [f.message for f in v.findings if f.code == "UNSUPPORTED_FEATURE"]


def test_old_requests_are_unchanged():
    v = check({"floors": 2}, [{"level": 0, "rooms": GROUND}, {"level": 1, "rooms": UPPER}])
    assert v.status == "ok" and v.normalized.house_type == "independent"
    assert v.normalized.project_name == "30×40 ft east-facing house"


@pytest.mark.parametrize("kind,floors", [("duplex", 2), ("triplex", 3)])
def test_duplex_and_triplex_are_planned_and_imply_their_floors(kind, floors):
    v = check({"house_type": kind}, [{"level": lvl, "rooms": GROUND if lvl == 0 else UPPER} for lvl in range(floors)])
    assert v.status == "ok"
    assert len(v.normalized.floors) == floors and v.normalized.project_name.endswith(kind)
    assert any(a.id == "floors_from_house_type" for a in v.assumptions)


def test_duplex_with_three_floors_asks_which_is_right():
    v = check({"house_type": "duplex", "floors": 3}, [{"level": 0, "rooms": GROUND}, {"level": 1, "rooms": UPPER}])
    assert v.status == "needs_clarification"
    assert [q.id for q in v.questions] == ["building.house_type"]  # no noise about missing rooms


def test_every_house_type_is_planned_and_several_flats_per_floor_are_an_apartment_building():
    assert all(v.available for v in HOUSE_TYPES.values())
    v = check({"floors": 2, "units_per_floor": 2}, [{"level": 0, "rooms": GROUND}, {"level": 1, "rooms": UPPER}])
    assert v.status == "invalid"
    f = next(f for f in v.findings if f.code == "INPUT_CONFLICT")
    assert "apartment building" in f.message and "Apartment building" in f.suggestion


@pytest.mark.parametrize("building,floors,plot,feature", [
    ({"floors": 2, "stair_type": "external"}, [{"level": 0, "rooms": GROUND}, {"level": 1, "rooms": UPPER}], PLOT,
     "outside staircase"),
    ({"floors": 2}, [{"level": 0, "rooms": GROUND}, {"level": 1, "rooms": UPPER, "use": "parking"}], PLOT, "stilt"),
    ({"floors": 7}, [{"level": 0, "rooms": GROUND}], PLOT, "G+6"),
])
def test_features_not_built_yet(building, floors, plot, feature):
    v = check(building, floors, plot)
    assert v.status == "invalid", v.questions
    assert any(feature in m for m in unsupported(v))


def test_same_as_repeats_the_rooms_of_another_floor():
    v = check({"floors": 3}, [{"level": 0, "rooms": GROUND + [{"type": "parking"}]}, {"level": 1, "rooms": UPPER},
                              {"level": 2, "same_as": 1}])
    assert v.status == "ok"
    second = [r.type for r in v.normalized.floors[2].rooms]
    assert second.count("bedroom") == 2 and "parking" not in second
    assert any(a.id == "same_as_f2" for a in v.assumptions)


def test_double_height_needs_a_floor_above():
    v = check({"floors": 1}, [{"level": 0, "rooms": [{"type": "living", "double_height": True}] + GROUND[1:]}])
    assert v.status == "ok"
    assert any(f.code == "DOUBLE_HEIGHT_NOT_POSSIBLE" and f.severity == "warning" for f in v.findings)
    two = check({"floors": 2}, [{"level": 0, "rooms": [{"type": "living", "double_height": True}] + GROUND[1:]},
                                {"level": 1, "rooms": UPPER}])
    void = next(r for r in two.normalized.floors[1].rooms if r.type == "void")
    assert void.above == next(r.id for r in two.normalized.floors[0].rooms if r.type == "living")


@pytest.mark.parametrize("text,building,shape", [
    ("30x40 east facing duplex, 2bhk ground, 2 bedrooms first floor", {"house_type": "duplex", "floors": 2}, None),
    ("30x50 north triplex house with lift", {"house_type": "triplex", "floors": 3, "lift": True}, None),
    ("30x40 east S+2 house, stilt parking", {"house_type": "stilt", "floors": 3}, None),
    ("G+2 with separate flats on each floor, outside staircase", {"house_type": "flats_per_floor", "stair_type": "external"},
     None),
    ("40x60 builder floors G+3, one flat per floor", {"house_type": "flats_per_floor", "units_per_floor": 1}, None),
    ("40x60 builder floors G+3, 2 flats per floor", {"house_type": "apartment", "units_per_floor": 2}, None),
    ("40x60 twin house, semi-detached", {"house_type": "twin"}, None),
    ("apartment building G+30 with 4 flats per floor", {"house_type": "apartment", "floors": 31, "units_per_floor": 4},
     None),
    ("G+4 house 30x40 east with basement", {"floors": 5, "basement": True}, None),
    ("L-shaped plot 40x60, 3bhk", {}, "irregular"),
    ("30x40 east G+1 no lift no basement 2bhk", {"floors": 2}, None),
])
def test_offline_parser_reads_house_types(text, building, shape):
    r = parse_rules(text)
    got = r.data.get("building", {})
    assert {k: got.get(k) for k in building} == building
    for k in ("lift", "basement", "house_type"):
        if k not in building:
            assert k not in got
    assert r.data.get("plot", {}).get("shape") == shape


def test_offline_parser_marks_double_height_and_reads_a_lone_flat_as_one_home():
    r = parse_rules("3bhk with a double height living room")
    assert any(x.get("double_height") for f in r.data["floors"] for x in f["rooms"] if x["type"] == "living")
    r = parse_rules("2bhk flat, 30x40 east")
    assert "house_type" not in r.data.get("building", {}) and any("single flat" in n for n in r.notes)


def test_offline_parser_says_a_shop_is_not_planned_instead_of_dropping_it():
    r = parse_rules("30x40 north G+2 with a basement shop and 2bhk on each floor")
    assert r.data["building"]["basement"] is True
    assert any("Shops are not planned yet" in n for n in r.notes)
    assert not any("Shops" in n for n in parse_rules("3bhk with a home office, 30x40 east").notes)


def test_ai_contract_offers_every_type_and_feature():
    b = SCHEMA["properties"]["building"]["properties"]
    assert set(b["house_type"]["enum"]) == set(HOUSE_TYPES)
    assert {"units_per_floor", "lift", "basement", "stair_type"} <= set(b)
    assert SCHEMA["properties"]["plot"]["properties"]["shape"]["enum"] == ["rectangle", "irregular"]
    for word in ("stilt", "twin", "apartment", "S+2"):
        assert word in SYSTEM_PROMPT


def test_extract_carries_house_type_and_floor_use():
    merged, _, _ = merge(None, {"building": {"house_type": "stilt", "floors": 3},
                                "floors": [{"level": 0, "use": "parking", "rooms": []}, {"level": 1, "rooms": GROUND}]},
                         prefer="prompt")
    assert merged.building.house_type == "stilt" and merged.floors[0].use == "parking"


@pytest.fixture(scope="module")
def client():
    with TestClient(create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Meera", "email": "meera@example.com", "password": "Plan2026x"})
        assert r.status_code == 201, r.text
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        yield c


def test_tall_and_new_types_extract_instead_of_erroring(client):
    # G+4 used to fail Extract outright because the contract stopped at 4 floors; G+6 is beyond today's G+5
    r = client.post("/api/v1/requirements/parse", json={"prompt": "30x40 ft east facing G+6 house with a lift"})
    assert r.status_code == 200, r.text
    assert r.json()["merged"]["building"]["floors"] == 7 and r.json()["merged"]["building"]["lift"] is True
    v = client.post("/api/v1/requirements/validate", json=r.json()["merged"]).json()
    assert v["status"] != "ok" and any(f["code"] == "UNSUPPORTED_FEATURE" for f in v["findings"])


def test_capabilities_list_house_types(client):
    cap = client.get("/api/v1/capabilities").json()
    types = {t["type"]: t["available"] for t in cap["house_types"]}
    assert types == {k: v.available for k, v in HOUSE_TYPES.items()}
    assert all(cap["features"][k] is False for k in FEATURES_COMING)
