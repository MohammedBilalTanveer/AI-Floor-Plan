"""Anchor-first ground floors under a staircase the floor above fixed (BUG_REGISTER.md, F-017).

On several storeys the upper floor can lead: it places the staircase and the ground floor is planned round it. The
anchor-first family (NE entrance, SE kitchen, SW master bedroom) used to sit out those ground floors, so a duplex whose
plan came that way only got the usual families. It now takes part, with the even splits of the rooms over its two
lanes first (most arrangements crowd one band and cannot fit round fixed stairs), and on its own time budget: on the
shared one it used up the time of the anchor ground floors stacked later and lost their plans.
"""
from app.planning.anchor_family import anchor_variants
from app.planning.generator import LayoutGenerator
from app.planning.tree import canonical_signature
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
UPPER = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]
PRIORITY = {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"}


def _req(width, length, facing, house_type, parking):
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": {"floors": 2, "house_type": house_type, "parking": parking, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": UPPER}], "preferences": PRIORITY,
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok", [f.message for f in v.findings]
    return v.normalized


def _anchor(cand, name):
    rep = cand.vastu.anchors
    return next(r.status for r in rep.rooms if r.anchor == name)


def test_a_duplex_planned_round_its_upper_floor_stairs_gets_anchor_first_ground_floors():
    """36 x 28 ft duplex, north road: the plan comes with the stairs fixed by the upper floor; with the anchor-first
    ground floors there the kitchen and master bedroom stay exact and the score rises (73.8 before, 86.1 after)."""
    out = LayoutGenerator(_req(36, 28, "north", "duplex", True), settings()).run()
    best = out.candidates[0]
    assert best.validation.valid
    assert _anchor(best, "kitchen") == "exact"
    assert _anchor(best, "master_bedroom") == "exact"
    assert best.vastu.score >= 80.0, best.vastu.score


def test_the_pinned_anchor_floors_do_not_spend_the_budget_of_the_later_anchor_floors():
    """45 x 58 ft, west road, two storeys: sharing one budget, the pinned anchor floors used it up and the anchor
    ground floor that put the master bedroom in the south-west was never stacked (score 41.4 -> 0.0)."""
    out = LayoutGenerator(_req(45, 58, "west", "independent", True), settings()).run()
    best = out.candidates[0]
    assert best.validation.valid
    assert _anchor(best, "master_bedroom") == "exact"
    assert _anchor(best, "kitchen") == "exact"


def test_the_even_split_order_only_reorders_the_same_trees():
    """``balanced`` changes the order the capped arrangements are tried in; with a cap that keeps them all, the two
    orders give the same trees."""
    req = _req(36, 28, "north", "duplex", True)
    rooms = list(req.floors[0].rooms)
    seeds = ("north", "east", "vastu-planwright-priority")
    plain = anchor_variants(rooms, 0, 36 * 304.8, req.wall_spec, seeds, cap=100000)
    even = anchor_variants(rooms, 0, 36 * 304.8, req.wall_spec, seeds, cap=100000, balanced=True)
    assert plain
    assert sorted(canonical_signature(v.tree) for v in plain) == sorted(canonical_signature(v.tree) for v in even)
