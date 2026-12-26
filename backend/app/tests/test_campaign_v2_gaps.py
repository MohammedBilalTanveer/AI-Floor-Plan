"""Briefs the second full campaign (docs/full-test-campaign-v2) left without a plan, F-019 and F-020.

- F-019: a single-storey house with its parking below ground. The car lift stands in the ground-floor parking's road
  corner and the staircase right behind it, so the basement's stairs touch one side wall only, with the cars in
  front of them; no basement arrangement had that shape, so no ground layout ever got its basement.
- F-020: twin houses with two different homes of two storeys. Each home was checked as an independent house of
  several floors, which gave it a stair lobby with a separate door for each floor (a building of separate floors),
  not one family's house with its inside staircase as an identical twin gets. And the ground floor of each home used
  the whole of the home's share of the time, so its upper floor was never tried.
"""
from app.planning.generator import GROUND_TIME_SHARE, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
BALANCED = {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "balanced"}


def _validate(body):
    return validate_requirements(RequirementsInput.model_validate({
        "confirmed_assumptions": ["provisional_footprint"], "preferences": BALANCED, **body}))


def test_a_single_storey_house_gets_its_parking_basement_under_the_car_lift():
    v = _validate({
        "plot": {"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        "building": {"floors": 1, "house_type": "independent", "parking": True, "parking_required": False,
                     "lift": False, "basement": True, "basement_level": "below", "basement_use": "parking"},
        "floors": [{"level": 0, "rooms": TWO_BHK}]})
    assert v.status == "ok"
    out = LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates, out.infeasibility
    best = out.candidates[0]
    assert best.validation.valid
    levels = {f.level for f in best.plan.floors}
    assert levels == {-1, 0}
    base = next(f for f in best.plan.floors if f.level == -1)
    ground = next(f for f in best.plan.floors if f.level == 0)
    # the car comes down by the lift onto the basement parking, the stairs stand in the same place on both floors
    assert ground.car_lift is not None and base.car_lift == ground.car_lift
    lift = base.car_lift
    park = next(r for r in base.rooms if r.id == "f-1_park1")
    assert park.rect.x <= lift.x and park.rect.y <= lift.y
    assert park.rect.x + park.rect.w >= lift.x + lift.w and park.rect.y + park.rect.h >= lift.y + lift.h
    s0 = next(r for r in ground.rooms if r.type == "staircase").rect
    s1 = next(r for r in base.rooms if r.type == "staircase").rect
    assert (round(s0.x), round(s0.y), round(s0.w), round(s0.h)) == (round(s1.x), round(s1.y), round(s1.w), round(s1.h))


DIFF_TWIN = {
    "plot": {"width": 60, "length": 50, "unit": "ft", "facing": "west", "road_sides": ["west"]},
    "building": {"floors": 2, "house_type": "twin", "parking": False, "parking_required": False, "lift": False},
    "floors": [{"level": 0, "rooms": TWO_BHK}],
    "units": [
        {"id": "a", "floors": [{"level": 0, "rooms": TWO_BHK},
                               {"level": 1, "rooms": [{"type": "family_lounge"},
                                                      {"type": "bedroom", "count": 2, "attached_bathroom": True}]}]},
        {"id": "b", "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"},
                                                      {"type": "bathroom"}]},
                               {"level": 1, "rooms": [{"type": "family_lounge"},
                                                      {"type": "bedroom", "attached_bathroom": True}]}]}]}


def test_each_home_of_a_twin_keeps_its_inside_staircase():
    v = _validate(DIFF_TWIN)
    assert v.status == "ok"
    for unit in v.normalized.units:
        for f in unit.floors:
            assert not any(r.type == "lobby" for r in f.rooms), (unit.id, f.level, [r.id for r in f.rooms])
            stair = next(r for r in f.rooms if r.type == "staircase")
            assert stair.unit != "common"
    # an independent house of two floors still gets its stair lobby (one main door, a home on each floor)
    ind = _validate({**{k: DIFF_TWIN[k] for k in ("plot",)},
                     "building": {"floors": 2, "house_type": "independent", "parking": False, "lift": False},
                     "floors": DIFF_TWIN["units"][0]["floors"]})
    assert any(r.type == "lobby" for f in ind.normalized.floors for r in f.rooms)


def test_the_ground_floor_of_several_storeys_leaves_the_floors_above_their_time():
    """A tight budget (one home of a twin pair gets a share of the job): the ground floor stops at its share of the time
    once it has layouts, so the floor above is planned too. Taking the whole budget (the earlier behaviour, a share of
    1) this duplex never reached its first floor and had no plan, even after its retries."""
    v = _validate({"plot": {"width": 30, "length": 50, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                   "building": {"floors": 2, "house_type": "duplex", "parking": False, "lift": False},
                   "floors": DIFF_TWIN["units"][0]["floors"]})
    assert v.status == "ok"
    assert 0 < GROUND_TIME_SHARE < 1
    # (the budget on the search's clock, paced as a machine half this one's speed (planning/workclock.py): a machine
    # much faster than that finishes the whole ground floor inside its share, and the share is then never needed)
    gen = LayoutGenerator(v.normalized, settings().model_copy(update={"generation_timeout_seconds": 8.0,
                                                                      "generation_speed": 2.0}))
    out = gen.run()
    assert 1 in gen.stats and gen.stats[1].trees > 0  # the first floor was searched
    assert gen.stats[0].solver["SKIPPED_TIME_SHARE"] > 0
    assert out.candidates
    assert out.candidates[0].validation.valid
