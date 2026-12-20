"""Apartment buildings (a concept): several flats on every floor around a common corridor and core, over stilt
parking. One typical floor plan stands for every floor; each distinct flat is planned once by the house planner."""
from itertools import combinations

import pytest
from shapely.geometry import box
from shapely.ops import unary_union

from app.ai.rules_parser import parse_rules
from app.domain.footprint import COMMON, unit_of
from app.domain.house_types import apartment_core
from app.domain.plan import AccessEdge, Opening
from app.drawing.pdf import render_pdf
from app.drawing.primitives import TextP, build_drawing
from app.planning.apartment import core_columns, plate
from app.services.requirements import validate_requirements
from app.validation.validator import validate_plan

from .conftest import generate, make_input

P2 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
      {"type": "bedroom"}, {"type": "bathroom"}]


def apartment(width=100, length=80, facing="south", floors=10, flats=6, rooms=P2, **building):
    return make_input(plot={"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
                      building={"house_type": "apartment", "floors": floors, "units_per_floor": flats, **building},
                      floors=[{"level": 1, "rooms": rooms}])


# ---------------------------------------------------------------- requirements
def test_a_stilt_floor_and_one_flat_with_the_core_its_height_needs():
    v = validate_requirements(apartment())
    assert v.status == "ok", [f.message for f in v.findings if f.severity == "fail"]
    n = v.normalized
    assert [(f.level, f.use) for f in n.floors] == [(0, "parking"), (1, "flat")]
    assert not n.floors[0].rooms and not any(r.type in ("staircase", "lift", "parking") for r in n.floors[1].rooms)
    assert sum(r.is_master for r in n.floors[1].rooms) == 1
    assert n.apartment.model_dump() == {"storeys": 10, "flats_per_floor": 6, "lifts": 2, "stairs": 2}
    assert any("fire escape" in a.message for a in v.assumptions)
    assert any("Concept only" in a.message for a in v.assumptions)


@pytest.mark.parametrize("storeys,flats,lift,expect", [
    (4, 4, None, (0, 1)), (4, 4, True, (1, 1)), (5, 4, False, (1, 1)), (6, 4, None, (1, 2)),
    (10, 6, None, (2, 2)), (31, 4, None, (3, 2)), (40, 8, None, (4, 2)),
])
def test_core_rules_of_thumb(storeys, flats, lift, expect):
    lifts, stairs, _ = apartment_core(storeys, flats, lift)
    assert (lifts, stairs) == expect


@pytest.mark.parametrize("change,status,code", [
    ({"flats": None}, "needs_clarification", None),
    ({"flats": 1}, "invalid", "INPUT_CONFLICT"),
    ({"flats": 10}, "invalid", "UNSUPPORTED_FEATURE"),
    ({"floors": 41}, "invalid", "UNSUPPORTED_FEATURE"),
    ({"floors": 1}, "invalid", "INPUT_CONFLICT"),
    ({"basement": True}, "invalid", "UNSUPPORTED_FEATURE"),
    ({"width": 30, "length": 40, "flats": 4, "floors": 4}, "invalid", "FOOTPRINT_TOO_SMALL"),
])
def test_what_an_apartment_building_needs(change, status, code):
    v = validate_requirements(apartment(**change))
    assert v.status == status
    if code:
        assert any(f.code == code for f in v.findings if f.severity == "fail")
    else:
        assert [q.id for q in v.questions] == ["building.units_per_floor"]


def test_a_flat_has_one_living_and_dining_hall():
    rooms = [{"type": "living"}, {"type": "dining"}] + P2[1:]
    v = validate_requirements(apartment(rooms=rooms))
    halls = [r for r in v.normalized.floors[1].rooms if r.type in ("living", "dining")]
    assert [(r.type, r.name) for r in halls] == [("living", "Living & Dining")]
    assert halls[0].spec.target_area_m2 > 20 and any(a.id == "apartment_hall" for a in v.assumptions)


def test_flats_much_larger_than_their_rooms_are_pointed_out():
    v = validate_requirements(apartment(width=100, length=120, flats=4, floors=31))
    assert any(f.code == "FLATS_LARGER_THAN_ROOMS" for f in v.findings)


def test_the_offline_parser_reads_an_apartment_building():
    got = parse_rules("apartment building G+9 on a 100x80 south plot with 6 flats per floor, 2bhk each").data["building"]
    assert got["house_type"] == "apartment" and got["units_per_floor"] == 6 and got["floors"] == 10


# ---------------------------------------------------------------- the typical floor's layout
@pytest.mark.parametrize("n,lifts,stairs", [(2, 0, 1), (4, 1, 1), (6, 2, 2), (8, 3, 2)])
def test_the_plate_tiles_the_floor_and_every_flat_and_core_room_meets_the_corridor(n, lifts, stairs):
    pl = plate(4600, 3000, 10.0, n, lifts, stairs)  # 46 x 30 m on a 10 mm grid
    assert not isinstance(pl, str), pl
    cells = [s.cell for s in pl.slots] + [c[3] for c in pl.common]
    boxes = [box(x, y, x + w, y + h) for x, y, w, h in cells]
    assert abs(unary_union(boxes).area - 4600 * 3000) < 1 and all(a.intersection(b).area == 0 for a, b in combinations(boxes, 2))
    corridor = next(c[3] for c in pl.common if c[0] == "corr")
    lobby = next((c[3] for c in pl.common if c[0] == "llob"), None)

    def meets(a, b):
        ax, ay, aw, ah = a
        bx, by, bw, bh = b
        return (min(ax + aw, bx + bw) - max(ax, bx) >= 100 and (ay + ah == by or by + bh == ay)) or \
               (min(ay + ah, by + bh) - max(ay, by) >= 100 and (ax + aw == bx or bx + bw == ax))

    assert len(pl.slots) == n and all(meets(s.cell, corridor) for s in pl.slots)
    for cid, t, _, cell in pl.common:
        if t in ("staircase", "lift"):
            assert meets(cell, corridor) or (lobby and meets(cell, lobby)), cid
    assert sum(t == "lift" for _, t, _, _ in pl.common) == lifts
    assert sum(t == "staircase" for _, t, _, _ in pl.common) == stairs
    assert sum(len(c) for c in core_columns(lifts, stairs)) == lifts + stairs


def test_a_plate_that_does_not_fit_says_why():
    assert "rear flats would be only" in plate(1200, 2400, 10.0, 4, 1, 1)  # 12 m frontage: too narrow
    assert "too shallow" in plate(2400, 1200, 10.0, 4, 1, 1)  # 12 m deep: no room for the core


# ---------------------------------------------------------------- generated buildings
@pytest.fixture(scope="module")
def six():
    out = generate(apartment())
    assert out.candidates, out.infeasibility
    return out


def test_options_are_valid_with_a_stilt_floor_and_one_typical_floor(six):
    assert 2 <= len(six.candidates) <= 4
    for c in six.candidates:
        plan = c.plan
        assert c.validation.valid and plan.house_type == "apartment"
        assert [(f.level, f.repeats) for f in plan.floors] == [(0, 1), (1, 9)]
        assert plan.floors[1].name == "Typical Floor (floors 1–9)"
        a = plan.apartment
        assert (a.flats_per_floor, a.typical_floors, a.total_flats, a.lifts, a.stairs) == (6, 9, 54, 2, 2)
        assert 0.5 < a.efficiency < 0.9 and all(f.carpet_m2 > 40 for f in a.flats)
        assert abs(a.total_carpet_m2 - 9 * sum(f.carpet_m2 for f in a.flats)) < 0.1


def test_each_flat_has_one_front_door_off_the_common_parts_and_its_bedrooms_have_windows(six):
    plan = six.candidates[0].plan
    typical = plan.floors[1]
    flats = {r.unit for r in typical.rooms if unit_of(r.unit) != COMMON}
    assert len(flats) == 6
    doors = [o for o in typical.openings if len(o.rooms) == 2
             and len({unit_of(typical.room(x).unit) for x in o.rooms}) == 2]
    assert sorted(next(typical.room(x).unit for x in o.rooms if typical.room(x).unit != COMMON) for o in doors) == sorted(flats)
    assert all(COMMON in {typical.room(x).unit for x in o.rooms} and o.kind == "door" for o in doors)
    lit = {x for o in typical.openings if o.kind == "window" for x in o.rooms}
    assert all(r.id in lit for r in typical.rooms if r.type == "bedroom")


def test_the_core_stacks_and_the_ground_floor_is_entered_from_the_road(six):
    plan = six.candidates[0].plan
    ground, typical = plan.floors
    def cells(f, t):
        return sorted((r.rect.x, r.rect.y, r.rect.w, r.rect.h) for r in f.rooms if r.type == t)

    for t in ("staircase", "lift"):
        assert cells(ground, t) == cells(typical, t)
    main = next(o for o in ground.openings if o.kind == "main_door")
    assert ground.room(main.rooms[0]).name == "Entrance Lobby"
    assert any(r.type == "parking" for r in ground.rooms)
    lifts = [r.id for r in typical.rooms if r.type == "lift"]
    assert all(any(typical.room(x).type == "lobby" for o in typical.openings if lid in o.rooms for x in o.rooms if x != lid)
               for lid in lifts)


def test_a_door_between_two_flats_is_rejected(six):
    plan = six.candidates[0].plan.model_copy(deep=True)
    typical = plan.floors[1]
    walls = [w for w in typical.walls if len(w.rooms) == 2 and w.kind == "party"]
    w = walls[0]
    o = Opening(id="bad", kind="door", wall_id=w.id, rooms=list(w.rooms), center=w.rect.center, width=900.0,
                orientation=w.orientation)
    typical.openings.append(o)
    typical.access.append(AccessEdge(a=w.rooms[0], b=w.rooms[1], opening_id="bad"))
    codes = {f.code for f in validate_plan(plan, plan.required_rooms).findings if f.severity == "fail"}
    assert {"DOOR_THROUGH_PARTY_WALL", "HOMES_CONNECTED"} <= codes


def test_drawings_name_the_flats_and_the_sheet_carries_the_area_statement(six):
    plan = six.candidates[0].plan
    texts = [p.text for p in build_drawing(plan, plan.floors[1]).prims if isinstance(p, TextP)]
    assert all(f"FLAT {k}" in texts for k in range(1, 7))
    assert render_pdf(plan, [1])[:4] == b"%PDF"


def test_a_building_whose_flats_cannot_be_planned_says_which_flats_and_why():
    # (120 ft wide now fits: each flat keeps half of the wall it shares with its neighbour, not a whole one)
    out = generate(apartment(width=110, length=100, facing="west", floors=20, flats=8))
    assert not out.candidates
    msg = out.infeasibility["message"]
    assert "middle flats of the rear row" in msg and "outside wall" in msg


@pytest.mark.parametrize("lifts,stairs", [(0, 1), (1, 1)])
def test_two_flats_side_by_side_tile_the_floor_round_a_central_core(lifts, stairs):
    """F-011: two flats a floor on a wide plot whose rows were too shallow get a second plate: the flats side by side,
    each with the full depth and an outside wall on three sides, and the core between them behind its lobby."""
    from app.planning.apartment import side_plate

    pl = side_plate(2400, 1300, 10.0, lifts, stairs)  # 24 x 13 m
    assert not isinstance(pl, str), pl
    cells = [s.cell for s in pl.slots] + [c[3] for c in pl.common]
    boxes = [box(x, y, x + w, y + h) for x, y, w, h in cells]
    assert abs(unary_union(boxes).area - 2400 * 1300) < 1 and all(a.intersection(b).area == 0 for a, b in combinations(boxes, 2))
    assert [s.row for s in pl.slots] == ["side", "side"]
    assert all(s.cell[1] == 0 and s.cell[3] == 1300 for s in pl.slots)  # (both the full depth, on the road)
    lobby = next(c[3] for c in pl.common if c[0] == "corr")
    assert lobby[1] == 0  # the core's lobby is entered from the road side
    for s in pl.slots:  # each flat's front door opens off the lobby
        sx, sy, sw, sh = s.cell
        assert (sx + sw == lobby[0] or lobby[0] + lobby[2] == sx) and min(sy + sh, lobby[1] + lobby[3]) - max(sy, lobby[1]) >= 100
    assert sum(t == "lift" for _, t, _, _ in pl.common) == lifts
    assert sum(t == "staircase" for _, t, _, _ in pl.common) == stairs
    assert isinstance(side_plate(900, 1300, 10.0, lifts, stairs), str)  # 9 m: two flats and a core cannot fit


def test_a_wide_shallow_two_flat_building_is_planned_side_by_side():
    """F-011: 78 x 41 ft, two flats a floor: the front and rear rows were each too shallow, and the building had no plan."""
    out = generate(apartment(width=78, length=41, facing="west", floors=4, flats=2))
    assert out.candidates, out.infeasibility
    c = out.candidates[0]
    assert c.validation.valid
    assert c.plan.apartment is not None and {f.row for f in c.plan.apartment.flats} == {"side"}
