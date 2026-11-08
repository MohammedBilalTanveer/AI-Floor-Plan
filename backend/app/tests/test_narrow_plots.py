"""Narrow plots (a 20 ft home): the car porch with the front door behind it, the narrow-house rows; the compass on
every drawing; the twin fix that drops both the lift and the required parking."""
from __future__ import annotations

import pytest

from app.drawing.primitives import TextP, build_drawing
from app.planning.generator import LayoutGenerator
from app.services import alternatives as alt
from app.services.requirements import validate_requirements
from app.tests.conftest import make_input, settings

TWO_BHK = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "attached_bathroom": True},
           {"type": "bedroom"}, {"type": "bathroom"}]


@pytest.fixture(scope="module")
def twenty_ft():
    inp = make_input(plot={"width": 20, "length": 52, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 1, "parking": True, "parking_required": True},
                     floors=[{"level": 0, "rooms": TWO_BHK}], confirmed_assumptions=["provisional_footprint"])
    v = validate_requirements(inp)
    assert v.status == "ok", [q.question for q in v.questions]
    return LayoutGenerator(v.normalized, settings(generation_workers=2)).run()


def test_a_20_ft_home_with_parking_and_two_bedrooms_is_planned(twenty_ft):
    """Its front (about 5.5 m inside the walls) cannot hold the car (2.7 m) beside a living room (3 m): no plan was found.
    The car porch takes a front corner, a room beside it, the living room behind them across the width."""
    assert twenty_ft.candidates
    for c in twenty_ft.candidates:
        assert c.validation.valid
        fl = c.plan.floor(0)
        assert {r.type for r in fl.rooms} >= {"parking", "living", "kitchen", "bedroom", "bathroom"}


def test_the_front_door_opens_from_the_car_porch(twenty_ft):
    for c in twenty_ft.candidates:
        fl = c.plan.floor(0)
        door = next(o for o in fl.openings if o.kind == "main_door")
        assert fl.room(door.rooms[0]).type != "parking"  # the room the door opens into comes first
        if len(door.rooms) == 2:  # in the wall behind the porch: graded where the porch meets the road
            assert fl.room(door.rooms[1]).type == "parking"
            ent = next(o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE")
            assert "car porch" in ent.explanation and ent.outcome in ("met", "partly_met", "not_met")
        assert any(f.code == "MAIN_ENTRANCE_OK" for f in c.validation.findings)


def test_every_drawing_carries_a_compass_with_the_four_directions(twenty_ft):
    plan = twenty_ft.candidates[0].plan
    texts = {p.text for p in build_drawing(plan, plan.floor(0)).prims if isinstance(p, TextP) and p.layer == "ANNOTATION"}
    assert {"N", "E", "S", "W"} <= texts


def test_a_twin_with_a_lift_and_parking_is_offered_both_dropped_together():
    inp = make_input(plot={"width": 40, "length": 52, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 2, "parking": True, "parking_required": True, "lift": True, "house_type": "twin"},
                     floors=[{"level": lv, "rooms": TWO_BHK} for lv in range(2)])
    props = {a.key: a for a in alt.proposals(inp)}
    assert "twin_light" in props
    b = props["twin_light"].data["building"]
    assert b["house_type"] == "twin" and not b["lift"] and not b["parking_required"]
    assert list(props).index("twin_light") < alt.MAX_TRIED  # it is among the fixes actually tried
