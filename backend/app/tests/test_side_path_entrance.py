"""A north-east main entrance on a south or west plot, reached by a walkway along the east (south road) or north (west
road) side. The engine plans the house as if the walkway were the road, puts it back on the real road and grades the
door as reachable only because the plan records the walkway (``Entrance.via = "side_path"``)."""
from __future__ import annotations

import pytest

from app.drawing.primitives import build_drawing
from app.tests.conftest import generate, make_input

PRIORITY = "vastu-planwright-priority"
ROOMS = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
         {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _brief(road: str, side_setback: float | None, reserve: bool = False, parking: bool = False):
    plot = {"width": 35, "length": 45, "unit": "ft", "facing": road, "road_sides": [road]}
    if side_setback is not None:
        plot.update(setbacks={"front": 5, "rear": 3, "left": side_setback, "right": side_setback}, setbacks_known=True)
    return make_input(plot=plot, building={"floors": 1, "house_type": "independent", "parking": parking},
                      floors=[{"level": 0, "rooms": ROOMS}], confirmed_assumptions=["provisional_footprint"],
                      preferences={"vastu_enabled": True, "vastu_profile": PRIORITY, "side_path_entrance": reserve})


@pytest.mark.parametrize("road,side", [("south", "east"), ("west", "north")])
def test_a_side_setback_walkway_gives_a_north_east_main_door(road, side):
    out = generate(_brief(road, 3.5))
    assert out.stats["side_path"]["side"] == side
    best = out.candidates[0]
    assert best.validation.valid
    e = best.vastu.anchors.entrance
    # (graded by the walkway side's own padas under the facing-aware rule; its approved padas reach toward the north-east)
    assert (e.status, e.boundary_side) == ("exact", side) and e.pada in e.approved_padas
    assert "walkway" in e.reason
    plot = best.plan.plot
    assert plot.road_side == road and plot.road_sides == [road]  # (the real road, not the walkway)
    assert plot.context.entrances[0].via == "side_path" and plot.context.entrances[0].direction == side
    door = next(o for o in best.plan.floor(0).openings if o.kind == "main_door")
    assert door is not None
    texts = [p.text for p in build_drawing(best.plan, best.plan.floor(0)).prims if hasattr(p, "text")]
    assert "WALKWAY" in texts


def test_without_a_setback_the_walkway_is_only_kept_when_asked_for():
    plain = generate(_brief("south", None))
    assert "side_path" not in plain.stats
    # (the road door, graded by the road side's own padas: an approved one, so no longer marked down)
    road = plain.candidates[0].vastu.anchors.entrance
    assert road.boundary_side == "south" and road.status == "exact" and road.pada in road.approved_padas
    asked = generate(_brief("south", None, reserve=True))
    best = asked.candidates[0]
    assert best.vastu.anchors.entrance.status == "exact" and best.validation.valid
    assert best.plan.plot.setbacks_mm["right"] == pytest.approx(1000.0)  # (east, the walkway kept)


def test_a_ground_floor_with_parking_keeps_its_road_door():
    out = generate(_brief("south", 3.5, parking=True))
    assert "side_path" not in out.stats  # (a car cannot use the walkway)
