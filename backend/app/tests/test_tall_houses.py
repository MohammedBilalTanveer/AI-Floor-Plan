"""G+3..G+5 houses: a lift stacked with the staircase on every floor, floors with the same rooms reusing the
layout below, and the house type on the plan."""
import pytest

from app.drawing.primitives import LineP, build_drawing
from app.services.requirements import validate_requirements

from .conftest import generate, make_input

P2 = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
      {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
UP = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


def tall(floors: int, lift: bool | None, **over):
    return make_input(plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                      building={"floors": floors, "lift": lift},
                      floors=[{"level": 0, "rooms": P2}] + [{"level": lvl, "rooms": UP} for lvl in range(1, floors)],
                      **over)


@pytest.fixture(scope="module")
def g3_lift():
    out = generate(tall(4, True))
    assert out.candidates, out.infeasibility
    return out


def test_lift_and_stair_stack_on_every_floor(g3_lift):
    for c in g3_lift.candidates:
        assert c.validation.valid
        floors = c.plan.floors
        assert len(floors) == 4
        lifts = [next(r for r in f.rooms if r.type == "lift") for f in floors]
        stairs = [next(r for r in f.rooms if r.type == "staircase") for f in floors]
        assert len({lift.rect for lift in lifts}) == 1 and len({s.rect for s in stairs}) == 1
        assert lifts[0].clear.short_side >= 1500 - 1  # a usable home-lift shaft
        for f, lift in zip(floors, lifts):
            entry = [o for o in f.openings if lift.id in o.rooms]
            assert entry and all(o.kind == "opening" and o.swing_room is None for o in entry)  # sliding lift doors


def test_floors_with_the_same_rooms_repeat_the_layout_below(g3_lift):
    plan = g3_lift.candidates[0].plan
    statuses = [plan.generator.solver[f.level]["status"] for f in plan.floors]
    assert statuses[2:] == ["REPEATED", "REPEATED"]
    shape = [sorted((r.type, r.name, r.rect.x, r.rect.y, r.rect.w, r.rect.h) for r in f.rooms) for f in plan.floors[1:]]
    assert shape[0] == shape[1] == shape[2]
    assert [f.name for f in plan.floors] == ["Ground Floor", "First Floor", "Second Floor", "Third Floor"]


def test_lift_is_drawn_as_a_car_in_its_shaft_with_landing_doors(g3_lift):
    plan = g3_lift.candidates[0].plan
    fl = plan.floors[1]
    lift = next(r for r in fl.rooms if r.type == "lift")
    door = next(o for o in fl.openings if lift.id in o.rooms)
    lines = [p for p in build_drawing(plan, fl).prims if isinstance(p, LineP)]
    c = lift.clear

    def inside(pt):
        return c.x < pt[0] < c.x1 and c.y < pt[1] < c.y1

    # the car, crossed, with running clearance all round inside the shaft
    assert sum(1 for p in lines if inside(p.a) and inside(p.b) and p.a[0] != p.b[0] and p.a[1] != p.b[1]) >= 2
    # sliding landing doors in the doorway
    assert sum(1 for p in lines if p.obj_id == door.id) >= 2


def test_g5_is_planned_and_g6_is_not_yet():
    assert validate_requirements(tall(6, True)).status == "ok"
    v = validate_requirements(tall(7, True))
    assert v.status == "invalid" and any("G+6" in f.message for f in v.findings if f.code == "UNSUPPORTED_FEATURE")


def test_lift_advice():
    v = validate_requirements(tall(4, None))
    assert any(f.code == "LIFT_SUGGESTED" for f in v.findings)
    assert not any(f.code == "LIFT_SUGGESTED" for f in validate_requirements(tall(4, False)).findings)
    one = validate_requirements(make_input(building={"floors": 1, "lift": True}))
    assert any(f.code == "LIFT_SINGLE_FLOOR" for f in one.findings)
    assert not any(r.type == "lift" for f in one.normalized.floors for r in f.rooms)


def test_plans_carry_the_house_type():
    out = generate(make_input(building={"floors": 2, "house_type": "duplex"},
                              floors=[{"level": 0, "rooms": P2}, {"level": 1, "rooms": UP}]))
    assert out.candidates and all(c.plan.house_type == "duplex" for c in out.candidates)
    assert out.candidates[0].plan.title.endswith("duplex")
