"""Upper floors that find no layout at the room-growth cap (BUG_REGISTER.md, F-017).

A house sized to its rooms on a big plot keeps each room within ROOM_GROWTH of its standard size. When a floor finds no
layout within that, it is planned again with the looser cap. Ground floors did; upper floors re-applied the same cap,
so their retry was the first try over, and the house was planned from what the free floors gave (on a 74 x 49 ft west
plot with a 2BHK below and a 1BHK above: 4 first-floor layouts, none with a south-east kitchen). Upper floors now take
the looser cap on their retry too, and a house whose upper floors only stacked that way also has its upper floor lead,
as it did when they found nothing, the better of both shown first.
"""
from app.planning.generator import (
    ROOM_GROWTH,
    ROOM_GROWTH_CAP,
    ROOM_GROWTH_LOOSE,
    LayoutGenerator,
)
from app.planning.sizing import sized_footprint
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
ONE_BHK = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]
LOUNGE = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]
PRIORITY = {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"}


def _req(width, length, facing, house_type, parking, upper):
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": {"floors": 2, "house_type": house_type, "parking": parking, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": upper}], "preferences": PRIORITY,
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok", [f.message for f in v.findings]
    return v.normalized


def _kitchens(cand):
    return [r.status for r in cand.vastu.anchors.rooms if r.anchor == "kitchen"]


def test_an_upper_floor_retry_lets_its_rooms_grow_further():
    """On a house sized to its rooms the upper floor's first try keeps the usual cap; its retry takes the looser one
    (before, the retry kept the usual cap and found the same nothing)."""
    sized = sized_footprint(_req(74, 49, "west", "flats_per_floor", False, ONE_BHK))
    assert sized is not None  # (the plot is far larger than the rooms: the house is sized to them)
    g = LayoutGenerator(sized, settings())
    assert g._caps(1, True)[ROOM_GROWTH_CAP] == ROOM_GROWTH
    assert g._caps(1, "loose")[ROOM_GROWTH_CAP] == ROOM_GROWTH_LOOSE
    assert g._caps(1, False)[ROOM_GROWTH_CAP] == ROOM_GROWTH_LOOSE  # (never without a cap upstairs)


def test_flats_per_floor_get_an_option_with_both_kitchens_in_the_south_east():
    """74 x 49 ft, west road, a 2BHK below a 1BHK: every option had both kitchens off the south-east (32.8 and 2.1).
    The same first option stays (master bedrooms exact, the better score); an option with both kitchens exact is now
    among the ones shown."""
    out = LayoutGenerator(_req(74, 49, "west", "flats_per_floor", False, ONE_BHK), settings()).run()
    assert out.candidates and all(c.validation.valid for c in out.candidates)
    assert out.candidates[0].vastu.score >= 32.8, out.candidates[0].vastu.score
    assert any(_kitchens(c) == ["exact", "exact"] for c in out.candidates), [_kitchens(c) for c in out.candidates]


def test_a_south_road_duplex_gets_its_kitchen_in_the_south_east():
    """70 x 32 ft duplex, south road, parking: the kitchen was off the south-east (31.7); with the upper floor's looser
    retry it is exact and the score rises (49.7 on this machine)."""
    out = LayoutGenerator(_req(70, 32, "south", "duplex", True, LOUNGE), settings()).run()
    best = out.candidates[0]
    assert best.validation.valid
    assert _kitchens(best) == ["exact"]
    assert best.vastu.score > 31.7, best.vastu.score
