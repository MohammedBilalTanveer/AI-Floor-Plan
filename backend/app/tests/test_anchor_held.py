"""Anchor-first houses come on top of the usual ones, never in their place (docs/full-test-campaign-v2, F-018).

The rerun of the full campaign found plans that scored lower than in the first campaign:
- a narrow plot where only the anchor-first family planned at the usual sizes: its houses ended the search, so the
  retries (compact room sizes) that used to find every anchor exact never ran;
- an apartment whose flats, solved once and mirrored for the other end of the corridor, took anchor-first layouts
  that put the mirrored flat's anchors in the wrong corners and crowded out the better flats.
"""
from app.domain.footprint import Entrance, FootprintSpec
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
PRIORITY = {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"}


def _req(width, length, facing, building, floors):
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": building, "floors": floors, "preferences": PRIORITY,
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok", [f.message for f in v.findings]
    return v.normalized


def test_a_narrow_plot_keeps_its_retries_when_the_anchor_first_houses_miss_an_anchor():
    """20 x 40 ft, north road, 2BHK: every anchor exact (as before the anchor-first family), not the anchor-first house
    with the door and the master bedroom off their zones."""
    req = _req(20, 40, "north", {"floors": 1, "house_type": "independent", "parking": False, "lift": False},
               [{"level": 0, "rooms": TWO_BHK}])
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates
    best = out.candidates[0]
    assert best.validation.valid
    rep = best.vastu.anchors
    assert rep.violations == 0, (rep.entrance.status, [r.status for r in rep.rooms])


def test_a_flat_of_an_apartment_building_is_not_planned_anchor_first():
    req = _req(38, 54, "north", {"floors": 4, "house_type": "apartment", "units_per_floor": 2, "parking": None,
                                 "lift": None}, [{"level": 0, "rooms": TWO_BHK}])
    # as planning/apartment.py solves a flat: its corridor side is the flat's road side
    flat = req.model_copy(update={"house_type": "independent", "apartment": None, "road_side": "south",
                                  "facing": "south", "road_sides": ["south"]})
    ctx = FootprintSpec(sides={"south": "corridor"}, entrances=[Entrance(direction="south")])
    gen = LayoutGenerator(flat, settings(), context=ctx)
    assert gen._anchor_jobs(0, list(flat.floors[0].rooms), 1, False, lambda v, count=True: None, None) == []


def test_the_38x54_apartment_keeps_its_flats_with_the_entrance_in_the_north_east():
    req = _req(38, 54, "north", {"floors": 4, "house_type": "apartment", "units_per_floor": 2, "parking": None,
                                 "lift": None}, [{"level": 0, "rooms": TWO_BHK}])
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates
    best = out.candidates[0]
    assert best.validation.valid
    assert best.vastu.anchors.entrance is not None and best.vastu.anchors.entrance.status == "exact"
