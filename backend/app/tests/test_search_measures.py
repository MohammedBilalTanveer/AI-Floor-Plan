"""F-026 round 3: plans the search lost before the final ranking (campaign v4, multi-storey Vastu drops).

- The door-arrangement guard compared overall scores with the heavier room-size measure (F-023) before the trims cut
  swollen rooms back: a door house 1.4 points behind the best usual one, with 13 more Vastu, was dropped (30 x 50 ft,
  north road, basement store: 89.2 -> 77.8). The guard uses the linear measure.
- An apartment's flats, planned on their own, were ranked with the heavier measure, which dropped the flat layout of a
  69.3-Vastu building (78 x 55 ft, east road: 61.9). Flats are ranked with the linear measure; the building is scored
  as a whole after.
- A first pass whose houses all have a floor in the linear rows of a wide, shallow floor now also gets the relaxed pass
  (a larger lobby, a wider passage), like the door and turned-stair houses (54 x 27 ft, east road, stilt + lift: 71.2 ->
  82-84 Vastu).
"""
from app.planning.generator import LayoutGenerator
from app.planning.scoring import LINEAR_SIZES, area_fit
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _norm(body):
    v = validate_requirements(RequirementsInput.model_validate({**body, "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok", [f.message for f in v.findings]
    return v.normalized


def test_the_linear_sizes_switch_only_drops_the_swollen_room_weight():
    req = _norm({"plot": {"width": 40, "length": 60, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                 "building": {"floors": 1, "house_type": "independent", "parking": False, "parking_required": False,
                              "lift": False, "stair_type": "internal"},
                 "floors": [{"level": 0, "rooms": TWO_BHK}]})
    plan = LayoutGenerator(req, settings()).run().candidates[0].plan
    token = LINEAR_SIZES.set(True)
    try:
        linear = area_fit(plan)
    finally:
        LINEAR_SIZES.reset(token)
    assert linear == area_fit(plan, far_surplus=False)
    assert area_fit(plan)[0] <= linear[0]


def test_a_door_house_with_far_better_vastu_is_kept():
    req = _norm({"plot": {"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                 "building": {"floors": 2, "house_type": "independent", "parking": None, "parking_required": False,
                              "lift": False, "stair_type": "internal", "basement": True, "basement_level": "below",
                              "basement_use": "storage"},
                 "floors": [{"level": -1, "rooms": [{"type": "store", "count": 2}]}, {"level": 0, "rooms": TWO_BHK},
                            {"level": 1, "rooms": [{"type": "family_lounge"},
                                                   {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
                 "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "balanced"}})
    cands = LayoutGenerator(req, settings()).run().candidates
    assert cands and all(c.validation.valid for c in cands)
    assert cands[0].vastu.score >= 85.0, [(c.label, c.vastu.score, c.score.total) for c in cands]


def test_apartment_flats_are_ranked_on_the_linear_measure():
    req = _norm({"plot": {"width": 70, "length": 59, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                 "building": {"floors": 4, "house_type": "apartment", "parking": None, "parking_required": False,
                              "lift": None, "stair_type": "internal", "units_per_floor": 2},
                 "floors": [{"level": 0, "rooms": TWO_BHK}],
                 "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                                 "vastu_strength": "balanced"}})
    cands = LayoutGenerator(req, settings()).run().candidates
    assert cands and all(c.validation.valid for c in cands)
    assert cands[0].vastu.score >= 66.0, [(c.label, c.vastu.score) for c in cands]
    assert not LINEAR_SIZES.get()  # reset after the flats
