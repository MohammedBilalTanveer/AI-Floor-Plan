from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import make_input


def codes(v):
    return {f.code for f in v.findings}


def test_valid_input_normalizes_to_mm():
    v = validate_requirements(make_input())
    assert v.status == "ok"
    n = v.normalized
    assert n.frontage_mm == 9144 and n.depth_mm == 12192 and n.road_side == "east"
    types = [r.type for r in n.floors[0].rooms]
    assert types.count("bedroom") == 2 and types.count("bathroom") == 2
    assert any(r.is_master for r in n.floors[0].rooms)


def test_missing_essentials_ask_questions():
    v = validate_requirements(RequirementsInput())
    assert v.status == "needs_clarification"
    q = {x.field for x in v.questions}
    assert {"plot.width", "plot.length", "plot.unit", "plot.facing", "building.floors"} <= q
    assert v.normalized is None


def test_unit_missing_is_ambiguous():
    inp = make_input(plot={"width": 30, "length": 40, "facing": "east"})
    v = validate_requirements(inp)
    assert "UNIT_AMBIGUOUS" in codes(v) and v.status == "needs_clarification"


def test_area_dimension_mismatch_flagged():
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "stated_area": 1500})
    v = validate_requirements(inp)
    assert "AREA_DIMENSION_MISMATCH" in codes(v)
    assert v.status != "ok"


def test_facing_road_conflict():
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["north"]})
    v = validate_requirements(inp)
    assert "INPUT_CONFLICT" in codes(v)
    assert v.status == "needs_clarification"


def test_provisional_footprint_requires_confirmation():
    inp = make_input(confirmed_assumptions=[])
    v = validate_requirements(inp)
    assert v.status == "needs_clarification"
    assert any(q.id == "confirm:provisional_footprint" for q in v.questions)


def test_upper_floor_rooms_required_and_stairs_added():
    inp = make_input(building={"floors": 2})
    v = validate_requirements(inp)
    assert any(q.field == "floors.1.rooms" for q in v.questions)
    inp = make_input(building={"floors": 2}, floors=[
        {"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}]},
        {"level": 1, "rooms": [{"type": "bedroom"}]}])
    v = validate_requirements(inp)
    assert v.status == "ok"
    for f in v.normalized.floors:
        assert any(r.type == "staircase" for r in f.rooms)
    upper = v.normalized.floors[1].rooms
    assert any(r.type == "lobby" and r.provenance == "inferred" for r in upper)


def test_parking_on_upper_floor_rejected():
    inp = make_input(building={"floors": 2}, floors=[
        {"level": 0, "rooms": [{"type": "living"}]},
        {"level": 1, "rooms": [{"type": "parking"}, {"type": "bedroom"}]}])
    assert "INPUT_CONFLICT" in codes(validate_requirements(inp))


def test_setbacks_too_large():
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "setbacks_known": True,
                           "setbacks": {"front": 20, "rear": 15, "left": 3, "right": 3}})
    v = validate_requirements(inp)
    assert "FOOTPRINT_TOO_SMALL" in codes(v)
    assert v.status == "invalid"
