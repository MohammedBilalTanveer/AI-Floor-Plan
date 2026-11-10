"""The house sized to its rooms on a big plot (spare area shared by every room, the rest left open), compact room
sizes as the last fallback on a small plot, and a 15 ft stilt house with the car in front of the staircase."""
from __future__ import annotations

import pytest

from app.planning.generator import LayoutGenerator
from app.planning.sizing import COMPACT_NOTE_ID, SIZED_NOTE_ID, compact_rooms, sized_footprint
from app.services.requirements import validate_requirements
from app.tests.conftest import make_input, settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _norm(width, length, floors, facing="east", unit="ft", parking=True, house_type="independent", vastu=False):
    inp = make_input(plot={"width": width, "length": length, "unit": unit, "facing": facing, "road_sides": [facing]},
                     building={"floors": len(floors), "parking": parking, "parking_required": False,
                               "house_type": house_type},
                     floors=[{"level": i, "rooms": r} for i, r in enumerate(floors)],
                     preferences={"vastu_enabled": vastu}, confirmed_assumptions=["provisional_footprint"])
    v = validate_requirements(inp)
    assert v.status == "ok", (v.questions, [f.message for f in v.findings if f.severity == "fail"])
    return v.normalized


def test_an_ordinary_plot_keeps_its_whole_footprint():
    assert sized_footprint(_norm(30, 40, [TWO_BHK])) is None


def test_a_big_plot_gets_a_house_sized_to_its_rooms():
    n = _norm(50, 130, [TWO_BHK])
    sized = sized_footprint(n)
    assert sized is not None and any(a.id == SIZED_NOTE_ID for a in sized.assumptions)
    sb = sized.setbacks_mm
    w = sized.frontage_mm - sb["left"] - sb["right"]
    d = sized.depth_mm - sb["front"] - sb["rear"]
    need = sum(r.spec.target_area_m2 for r in n.floors[0].rooms)
    assert 1.6 * need <= w * d / 1e6 <= 2.1 * need
    assert sb["front"] == 0  # without Vastu the house stays on the road, the open space behind it
    assert sized_footprint(sized) is None  # sized once


def test_with_vastu_the_front_garden_is_kept_short():
    sized = sized_footprint(_norm(50, 130, [TWO_BHK], facing="north", vastu=True))
    assert 0 < sized.setbacks_mm["front"] <= 6100  # some open space on the north, never a long drive


@pytest.fixture(scope="module")
def big_plot():
    return LayoutGenerator(_norm(50, 130, [TWO_BHK]), settings(generation_workers=2)).run()


def test_spare_area_is_shared_instead_of_piling_into_one_room(big_plot):
    """A 2BHK on a 50 x 130 ft plot left a 390 m² 'family area' (the leftover corridor) before."""
    assert big_plot.candidates
    for c in big_plot.candidates:
        assert c.validation.valid
        for r in c.plan.floor(0).rooms:
            assert r.clear_area_m2 <= 40.0, (r.name, r.clear_area_m2)


def test_compact_rooms_only_ever_shrink():
    n = _norm(30, 40, [TWO_BHK])
    small = compact_rooms(n)
    assert small is not None and any(a.id == COMPACT_NOTE_ID for a in small.assumptions)
    for a, b in zip(n.floors[0].rooms, small.floors[0].rooms):
        assert b.spec.min_area_m2 <= a.spec.min_area_m2
        assert b.spec.target_area_m2 <= a.spec.target_area_m2
        assert b.spec.target_area_m2 >= b.spec.min_area_m2
    assert compact_rooms(small) is None


def test_a_15_ft_stilt_house_puts_the_car_in_front_of_the_staircase():
    """15 x 30 ft: the car (2.7 m) and the staircase (2 m) cannot stand side by side; the car takes the front, the
    entrance lobby and the stairs are behind it, entered from the open parking."""
    n = _norm(15, 30, [[], [{"type": "living"}, {"type": "kitchen"}, {"type": "bathroom"}],
                       [{"type": "bedroom", "attached_bathroom": True}],
                       [{"type": "bedroom", "attached_bathroom": True}]],
              facing="north", parking=None, house_type="stilt")
    out = LayoutGenerator(n, settings(generation_workers=2)).run()
    assert out.candidates
    for c in out.candidates:
        assert c.validation.valid
        ground = c.plan.floor(0)
        park = next(r for r in ground.rooms if r.id == "f0_park1")
        stair = next(r for r in ground.rooms if r.type == "staircase")
        assert park.rect.y > stair.rect.y  # (north road: the parking is nearer the road than the stairs)


def test_an_open_kitchen_is_a_counter_in_the_living_room_only_when_asked():
    """The brief asks for an open kitchen: the floor plans one 'Living Room & Kitchen' (no kitchen room, no wall or door
    between them), the counter drawn and graded for Vastu where it stands. Without the choice nothing changes."""
    from app.drawing.primitives import TextP, build_drawing

    rooms = [{"type": "living"}, {"type": "kitchen", "open_kitchen": True},
             {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                     building={"floors": 1, "parking": False}, floors=[{"level": 0, "rooms": rooms}],
                     preferences={"vastu_enabled": True, "vastu_strength": "high"},
                     confirmed_assumptions=["provisional_footprint"])
    n = validate_requirements(inp).normalized
    types = {r.type for r in n.floors[0].rooms}
    assert "kitchen" not in types
    hall = next(r for r in n.floors[0].rooms if r.open_kitchen)
    assert hall.type == "living" and hall.name == "Living Room & Kitchen"
    out = LayoutGenerator(n, settings(generation_workers=2)).run()
    assert out.candidates
    c = out.candidates[0]
    assert c.validation.valid
    assert any(o.room_name == "Kitchen counter" for o in c.vastu.outcomes)
    drawing = build_drawing(c.plan, c.plan.floor(0))
    assert any(isinstance(p, TextP) and p.text == "KITCHEN COUNTER" for p in drawing.prims)

    rooms[1] = {"type": "kitchen"}
    plain = validate_requirements(make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                                             building={"floors": 1, "parking": False}, floors=[{"level": 0, "rooms": rooms}],
                                             confirmed_assumptions=["provisional_footprint"])).normalized
    assert any(r.type == "kitchen" for r in plain.floors[0].rooms)
    assert not any(r.open_kitchen for r in plain.floors[0].rooms)


def test_an_open_kitchen_that_does_not_fit_falls_back_to_a_kitchen_room():
    """The open-kitchen hall keeps the hall and kitchen as asked: put back exactly when no open-kitchen layout fits
    (a 15 ft stilt house, where the kitchen is the room that fits beside the staircase), with a note saying so."""
    from app.planning.sizing import CLOSED_KITCHEN_NOTE_ID, OPEN_KITCHEN_NOTE_ID, closed_kitchen

    rooms = [{"type": "living"}, {"type": "kitchen", "open_kitchen": True}, {"type": "bedroom", "attached_bathroom": True}]
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                     building={"floors": 1, "parking": False}, floors=[{"level": 0, "rooms": rooms}],
                     confirmed_assumptions=["provisional_footprint"])
    n = validate_requirements(inp).normalized
    rooms[1] = {"type": "kitchen"}
    plain = validate_requirements(make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "east",
                                                   "road_sides": ["east"]},
                                             building={"floors": 1, "parking": False},
                                             floors=[{"level": 0, "rooms": rooms}],
                                             confirmed_assumptions=["provisional_footprint"])).normalized
    back = closed_kitchen(n)
    assert back is not None and closed_kitchen(plain) is None
    key = lambda r: (r.id, r.type, r.name, r.spec)
    assert sorted(map(key, back.floors[0].rooms)) == sorted(map(key, plain.floors[0].rooms))
    ids = {a.id for a in back.assumptions}
    assert CLOSED_KITCHEN_NOTE_ID in ids and OPEN_KITCHEN_NOTE_ID not in ids
