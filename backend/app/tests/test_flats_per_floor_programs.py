"""Separate flat on each floor with a different program per floor (Scenario D): each floor gets exactly the rooms
submitted for it, a copy only when asked for (``same_as``, chains included), a level given twice is never silently
replaced, a parking floor stays a parking floor, and each flat is its own dwelling with its own front door."""
from collections import Counter

import pytest

from app.domain.footprint import COMMON, unit_of
from app.services.requirements import validate_requirements

from .conftest import generate, make_input

BHK = {
    1: [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}],
    2: [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}],
    3: [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 3}, {"type": "bathroom", "count": 2}],
}
PLOT = {"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]}


def flats(floors, n=None, **building):
    return make_input(plot=PLOT, building={"house_type": "flats_per_floor", "floors": n or len(floors), **building},
                      floors=floors)


def beds(v):
    return {f.level: sum(r.type == "bedroom" for r in f.rooms) for f in v.normalized.floors}


def test_each_floor_gets_exactly_its_own_program():
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "rooms": BHK[1]},
                                     {"level": 2, "rooms": BHK[3]}]))
    assert v.status == "ok" and beds(v) == {0: 2, 1: 1, 2: 3}
    units = {f.level: {unit_of(r.unit) for r in f.rooms if r.type == "bedroom"} for f in v.normalized.floors}
    assert len({u for s in units.values() for u in s}) == 3  # three dwellings, never one shared HOME
    assert all(len(s) == 1 and COMMON not in s for s in units.values())


def test_a_level_given_twice_is_refused_not_silently_replaced():
    """F1: the last ground-floor entry used to replace the first without a word."""
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "rooms": BHK[1]},
                                     {"level": 2, "rooms": BHK[3]}, {"level": 0, "rooms": BHK[1]}], n=3))
    assert v.status == "invalid"
    assert any("Ground Floor is given twice" in f.message for f in v.findings)


def test_the_same_level_twice_with_the_same_rooms_is_harmless():
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 0, "rooms": BHK[2]},
                                     {"level": 1, "rooms": BHK[1]}], n=2))
    assert v.status == "ok" and beds(v) == {0: 2, 1: 1}


def test_a_chain_of_copies_follows_to_the_floor_that_has_rooms():
    """F2: 2 = 1 = 0 used to ask for the second floor's rooms (the copy read the unexpanded floor 1)."""
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "same_as": 0},
                                     {"level": 2, "same_as": 1}]))
    assert v.status == "ok", v.questions
    assert beds(v) == {0: 2, 1: 2, 2: 2}
    said = [a.message for a in v.assumptions if a.id.startswith("same_as_f")]
    assert len(said) == 2


def test_a_copy_never_leaks_into_a_floor_with_its_own_rooms():
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "rooms": BHK[3], "same_as": 0}]))
    assert v.status == "ok" and beds(v) == {0: 2, 1: 3}


def test_a_copy_loop_is_asked_about():
    v = validate_requirements(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "same_as": 2},
                                     {"level": 2, "same_as": 1}]))
    assert v.status == "needs_clarification" and {q.field for q in v.questions} >= {"floors.1.rooms", "floors.2.rooms"}


def test_a_parking_ground_floor_stays_parking():
    """F3: a builder-floor ground submitted as parking used to come back as a flat, with a second lobby."""
    v = validate_requirements(flats([{"level": 0, "use": "parking", "rooms": []}, {"level": 1, "rooms": BHK[1]},
                                     {"level": 2, "rooms": BHK[3]}]))
    assert v.status == "ok", (v.findings, v.questions)
    ground = next(f for f in v.normalized.floors if f.level == 0)
    assert ground.use == "parking"
    assert {unit_of(r.unit) for r in ground.rooms} == {COMMON}
    assert Counter(r.type for r in ground.rooms)["lobby"] == 1
    assert [f.use for f in v.normalized.floors if f.level > 0] == ["flat", "flat"]
    assert beds(v) == {0: 0, 1: 1, 2: 3}


@pytest.fixture(scope="module")
def planned():
    out = generate(flats([{"level": 0, "rooms": BHK[2]}, {"level": 1, "rooms": BHK[1]}, {"level": 2, "rooms": BHK[2]}],
                         lift=False))
    assert out.candidates, out.infeasibility
    return out


def test_planned_flats_keep_their_own_programs_doors_and_masters(planned):
    for c in planned.candidates:
        plan = c.plan
        for fl in plan.floors:
            unit = {r.id: unit_of(r.unit) for r in fl.rooms}
            homes = {u for u in unit.values() if u != COMMON}
            assert len(homes) == 1  # one flat per floor
            home = homes.pop()
            assert sum(r.type == "bedroom" for r in fl.rooms) == {0: 2, 1: 1, 2: 2}[fl.level]
            assert sum(r.is_master for r in fl.rooms) == 1
            # the flat's front door opens off the common lobby, and no door joins two private homes
            fronts = [o for o in fl.openings if o.kind in ("door", "main_door") and len(o.rooms) == 2
                      and {unit[o.rooms[0]], unit[o.rooms[1]]} == {home, COMMON}]
            assert fronts, fl.level
            assert not any(len({unit[r] for r in o.rooms if unit.get(r) not in (None, COMMON)}) > 1 for o in fl.openings)


def test_the_common_stair_stands_in_the_same_place_on_every_floor(planned):
    plan = planned.candidates[0].plan
    stairs = [next(r.rect for r in f.rooms if r.type == "staircase") for f in plan.floors]
    assert all(abs(s.x - stairs[0].x) < 1 and abs(s.y - stairs[0].y) < 1 for s in stairs)


def test_vastu_is_graded_per_flat(planned):
    c = planned.candidates[0]
    units = {a.unit for a in c.vastu.anchors.rooms if a.unit}
    assert len(units - {COMMON}) == 3


@pytest.mark.parametrize("prompt", [
    "30x50 north facing plot, separate flat on each floor: ground floor 2BHK, first floor 1BHK, second floor 3BHK",
    "G+2 builder floors on 30x50 east facing; ground floor 2bhk flat, first floor 1bhk flat and second floor 3bhk flat",
])
def test_a_description_keeps_each_floors_own_flat(prompt):
    from app.ai.rules_parser import parse_rules

    d = parse_rules(prompt).data
    assert d["building"]["house_type"] == "flats_per_floor" and d["building"]["floors"] == 3
    got = {f["level"]: sum(r.get("count", 1) for r in f["rooms"] if r["type"] == "bedroom") for f in d["floors"]}
    assert got == {0: 2, 1: 1, 2: 3}
