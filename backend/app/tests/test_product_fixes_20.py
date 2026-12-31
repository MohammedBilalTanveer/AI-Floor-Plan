"""Regressions for the issues found re-reading campaign v5 (BUG_REGISTER F-030, F-032, F-033, F-034)."""
from app.planning.generator import LayoutGenerator
from app.planning.topology import CORE_COLUMN_FAMILY
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _req(width: int, length: int, facing: str, house_type: str = "independent", floors: list | None = None,
         parking: bool = False, profile: str = "vastu-planwright-priority"):
    body = {"plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
            "building": {"floors": len(floors) if floors else 1, "house_type": house_type, "parking": parking,
                         "parking_required": False, "lift": False, "stair_type": "internal"},
            "floors": floors or [{"level": 0, "rooms": TWO_BHK}],
            "preferences": {"vastu_enabled": True, "vastu_profile": profile, "vastu_strength": "balanced"},
            "confirmed_assumptions": ["provisional_footprint"]}
    return validate_requirements(RequirementsInput.model_validate(body)).normalized


def _run(req):
    return LayoutGenerator(req, settings()).run()


def test_a_living_room_with_the_main_door_in_its_wall_still_gets_a_window():
    # F-033: 34 x 48 ft, south road. The living room's only outside wall is 3.5 m of the south front with the 1 m main
    # door in its middle: the window planner tried only that wall's start, end and centre, each across the door
    out = _run(_req(34, 48, "south"))
    assert out.candidates
    for cand in out.candidates:
        for f in cand.plan.floors:
            for r in f.rooms:
                if r.type in ("living", "bedroom") and r.exterior_sides:
                    assert any(o.kind == "window" and r.id in o.rooms for o in f.openings), (cand.label, r.id)


def test_twin_homes_keep_their_optional_car_bay():
    # F-034: 40 x 60 ft east twin, each home 20 ft wide. The car porch layouts were mirrored as a whole, so against the
    # party wall the car on the open side always had the house behind it the wrong way round; the bay was dropped
    out = _run(_req(40, 60, "east", "twin", parking=True, profile="vastu-common"))
    assert out.candidates
    lead = out.candidates[0]
    assert lead.validation.valid
    bays = [r for r in lead.plan.floors[0].rooms if r.type == "parking"]
    assert len(bays) == 2  # one per home
    assert not any("did not fit" in a for a in lead.plan.assumptions)


def test_shallow_house_with_the_door_in_the_road_corner_plans_again():
    # F-030: 65 x 21 ft north. Under the facing-aware door rule every anchor-first tree with the door mid-front was
    # estimated best and filled the capped list; none could be sized, and the corner-door tree was never tried
    out = _run(_req(65, 21, "north"))
    assert out.candidates
    assert out.candidates[0].validation.valid


def test_flats_on_a_shallow_plot_plan_again():
    # F-030: 42 x 23 ft east, a flat on each floor: no plan since F-028; the retry ordering the search without the
    # main door's estimate finds one
    floors = [{"level": 0, "rooms": TWO_BHK},
              {"level": 1, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]}]
    out = _run(_req(42, 23, "east", "flats_per_floor", floors=floors))
    assert out.candidates
    assert out.candidates[0].validation.valid


def test_staircase_column_layouts_keep_every_room():
    # F-032: the kitchen set aside for the hall column's tail was never put back in the staircase-column layouts, so
    # they lacked it and were dropped unsolved (59 x 42 ft east stilt building, first floor over the stilt floor)
    body = {"plot": {"width": 59, "length": 42, "unit": "ft", "facing": "east", "road_sides": ["east"]},
            "building": {"floors": 3, "house_type": "stilt", "parking": True, "parking_required": True, "lift": True,
                         "stair_type": "internal"},
            "floors": [{"level": 0, "rooms": []}, {"level": 1, "rooms": TWO_BHK},
                       {"level": 2, "rooms": [{"type": "family_lounge"},
                                              {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
            "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                            "vastu_strength": "balanced"},
            "confirmed_assumptions": ["provisional_footprint"]}
    req = validate_requirements(RequirementsInput.model_validate(body)).normalized
    from app.domain.plan import WallSpec
    from app.planning.tree import leaves
    upper = next(f for f in req.floors if f.level == 1)
    ids = {r.id for r in upper.rooms}
    from app.planning.topology import _enumerate
    trees = _enumerate(list(upper.rooms), 1, 14020.8, 10668.0, WallSpec(), True, None).get(CORE_COLUMN_FAMILY, [])
    assert trees
    for v in trees:
        placed = set(leaves(v.tree)) - {r.id for r in v.extra_rooms}
        assert placed == ids, sorted(ids - placed)
