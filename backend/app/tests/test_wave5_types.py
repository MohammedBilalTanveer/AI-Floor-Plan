"""Builder floors (a separate flat on each floor, entered from a common lobby by the stairs) and double-height
rooms (a void on the floor above, exactly over the room)."""
import pytest

from app.domain.footprint import COMMON, unit_of
from app.drawing.primitives import TextP, build_drawing
from app.services.requirements import validate_requirements
from app.validation.validator import validate_plan

from .conftest import generate, make_input

P2 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
      {"type": "bedroom"}, {"type": "bathroom"}]
UP = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


# ---------------------------------------------------------------- builder floors
def flats(floors=3, rooms=P2, **building):
    return make_input(plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                      building={"house_type": "flats_per_floor", "floors": floors, **building},
                      floors=[{"level": lvl, "rooms": rooms} for lvl in range(floors)])


def test_each_floor_is_a_flat_behind_a_common_lobby():
    v = validate_requirements(flats())
    assert v.status == "ok" and all(f.use == "flat" for f in v.normalized.floors)
    for f in v.normalized.floors:
        common = {r.type for r in f.rooms if r.unit == COMMON}
        assert common == {"staircase", "lobby"}
        assert len({r.unit for r in f.rooms if r.unit != COMMON}) == 1  # one flat per floor
        assert sum(r.is_master for r in f.rooms) == 1  # each flat has its own master bedroom
    assert len({r.unit for f in v.normalized.floors for r in f.rooms if r.unit != COMMON}) == 3
    assert validate_requirements(flats(floors=1)).status == "invalid"
    no_kitchen = validate_requirements(flats(rooms=[{"type": "living"}, {"type": "bedroom"}, {"type": "bathroom"}]))
    assert any(f.code == "FLAT_NO_KITCHEN" for f in no_kitchen.findings)


def test_a_basement_is_shared_and_a_flat_cannot_open_into_the_one_above():
    rooms = [{"type": "living", "double_height": True}] + P2[1:]
    v = validate_requirements(make_input(
        plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
        building={"house_type": "flats_per_floor", "floors": 2, "basement": True},
        floors=[{"level": -1, "rooms": [{"type": "store"}]}, {"level": 0, "rooms": rooms}, {"level": 1, "rooms": P2}]))
    assert v.status == "ok", [f.message for f in v.findings if f.severity == "fail"]
    basement = next(f for f in v.normalized.floors if f.level == -1)
    assert {r.unit for r in basement.rooms} == {COMMON}
    assert not any(r.type == "void" for f in v.normalized.floors for r in f.rooms)
    assert any(f.code == "DOUBLE_HEIGHT_NOT_POSSIBLE" and "different flat" in f.message for f in v.findings)


@pytest.fixture(scope="module")
def flats_out():
    out = generate(flats())
    assert out.candidates, out.infeasibility
    return out


def test_one_front_door_per_flat_and_the_stairs_stay_common(flats_out):
    for c in flats_out.candidates:
        plan = c.plan
        assert c.validation.valid
        g = plan.floors[0]
        main = next(o for o in g.openings if o.kind == "main_door")
        assert unit_of(g.room(main.rooms[0]).unit) == COMMON
        for f in plan.floors:
            cross = [o for o in f.openings if len(o.rooms) == 2 and len({unit_of(f.room(x).unit) for x in o.rooms}) == 2]
            assert len(cross) == 1 and cross[0].kind == "door"  # the flat's front door
            types = {f.room(x).type for x in cross[0].rooms}
            assert "lobby" in types
            stair = next(r for r in f.rooms if r.type == "staircase")
            assert all(unit_of(f.room(x).unit) == COMMON for o in f.openings if stair.id in o.rooms for x in o.rooms)


def test_identical_flats_repeat_the_same_layout(flats_out):
    plan = flats_out.candidates[0].plan
    assert [plan.generator.solver[f.level]["status"] for f in plan.floors][1:] == ["REPEATED", "REPEATED"]


def test_a_door_from_a_flat_room_onto_the_common_stairs_is_rejected(flats_out):
    plan = flats_out.candidates[0].plan.model_copy(deep=True)
    f = plan.floors[1]
    stair = next(r for r in f.rooms if r.type == "staircase")
    bed = next(r for r in f.rooms if r.type == "bedroom")
    door = next(o for o in f.openings if o.kind == "door" and bed.id in o.rooms)
    edge = next(e for e in f.access if e.opening_id == door.id)
    edge.a, edge.b = stair.id, bed.id
    door.rooms = [stair.id, bed.id]
    codes = {x.code for x in validate_plan(plan, plan.required_rooms).findings if x.severity == "fail"}
    assert "FLAT_ENTRY_INVALID" in codes


# ---------------------------------------------------------------- double height
@pytest.fixture(scope="module")
def double_height():
    out = generate(make_input(plot={"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                              building={"floors": 2},
                              floors=[{"level": 0, "rooms": [{"type": "living", "double_height": True}] + P2[1:]},
                                      {"level": 1, "rooms": UP}]))
    assert out.candidates, out.infeasibility
    return out.candidates[0].plan


def test_the_void_is_exactly_over_the_double_height_room(double_height):
    living = next(r for r in double_height.floors[0].rooms if r.type == "living")
    void = next(r for r in double_height.floors[1].rooms if r.type == "void")
    assert void.rect == living.rect and void.above == living.id
    assert not [o for o in double_height.floors[1].openings if void.id in o.rooms and o.kind != "window"]


def test_double_height_is_labelled_on_both_floors(double_height):
    ground = [p.text for p in build_drawing(double_height, double_height.floors[0]).prims if isinstance(p, TextP)]
    upper = [p.text for p in build_drawing(double_height, double_height.floors[1]).prims if isinstance(p, TextP)]
    assert "double height" in ground and "open to the room below" in upper


def test_a_misplaced_void_is_rejected(double_height):
    plan = double_height.model_copy(deep=True)
    void = next(r for r in plan.floors[1].rooms if r.type == "void")
    void.rect = void.rect.model_copy(update={"x": void.rect.x + 300})
    codes = {x.code for x in validate_plan(plan, plan.required_rooms).findings if x.severity == "fail"}
    assert "VOID_MISALIGNED" in codes
