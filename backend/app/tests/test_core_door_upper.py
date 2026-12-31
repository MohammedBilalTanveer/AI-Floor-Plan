"""F-031: an upper floor over a staircase that runs along the road. The ground floor's door arrangement (topology
"core-door") puts the staircase along the road with the shared lobby beside it, so the main door stands off the corner,
on the side's approved padas. The floors above used to keep every room beside the staircase in its shallow front row,
which no bedroom fits, so no house was ever stacked on that ground floor and the corner door was the only one offered."""
from app.planning.generator import LayoutGenerator
from app.planning.topology import (
    CORE_COLUMN_FAMILY,
    CORE_DOOR_FAMILY,
    enumerate_layouts,
)
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

ROOMS_GROUND = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
                {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
ROOMS_UPPER = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]


def _flats(width: int, length: int, facing: str) -> dict:
    return {"plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
            "building": {"floors": 2, "house_type": "flats_per_floor", "parking": False, "parking_required": False,
                         "lift": False, "stair_type": "internal"},
            "floors": [{"level": 0, "rooms": ROOMS_GROUND}, {"level": 1, "rooms": ROOMS_UPPER}],
            "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                            "vastu_strength": "balanced"},
            "confirmed_assumptions": ["provisional_footprint"]}


def _run(body: dict):
    req = validate_requirements(RequirementsInput.model_validate(body)).normalized
    return LayoutGenerator(req, settings()).run()


def test_flats_over_a_road_side_staircase_get_the_main_door_on_an_approved_pada():
    # 49 x 30 ft, west road, a flat on each floor: before F-031 the only houses had the shared door in the north-west
    # corner (pada 2, a fallback) or at the south-west end (pada 9, avoided), Vastu 36.0
    out = _run(_flats(49, 30, "west"))
    assert out.candidates
    lead = out.candidates[0]
    assert lead.validation.valid
    e = lead.vastu.anchors.entrance
    assert (e.boundary_side, e.pada_class, e.status) == ("west", "preferred", "exact")
    assert lead.plan.generator.family == CORE_DOOR_FAMILY
    assert lead.vastu.score > 36.0
    # the upper floor stands on the ground floor's staircase, which runs along the road
    stairs = [next(r for r in f.rooms if r.type == "staircase") for f in lead.plan.floors]
    assert stairs[0].rect == stairs[1].rect


def test_the_upper_floor_puts_the_staircase_at_the_head_of_its_own_column():
    # the arrangement itself: the staircase on the road with something behind it, the lobby beside it with the living
    # room behind, and no bedroom in the staircase's shallow front row; a few of them, on top of the lobby-door
    # arrangements, whose own cap they never share (sharing it crowded out houses those stacked better: F-031)
    req = validate_requirements(RequirementsInput.model_validate(_flats(49, 30, "west"))).normalized
    upper = next(f for f in req.floors if f.level == 1)
    def trees(fits_pins):
        return [v for v in enumerate_layouts(list(upper.rooms), 1, 12000, 8000, settings_wall(), vastu=True,
                                             fits_pins=fits_pins) if v.family == CORE_COLUMN_FAMILY]
    # only on a floor whose staircase is pinned (the floors above a ground floor): never on a free one
    assert not trees(None)
    trees = trees(lambda v: True)
    assert 0 < len(trees) <= 4
    from app.planning.tree import signature
    sigs = [signature(v.tree) for v in trees]
    stair = next(r.id for r in upper.rooms if r.type == "staircase")
    lobby = next(r.id for r in upper.rooms if r.type == "lobby")
    assert any(s.startswith(f"u(v({stair},") and f"v({lobby}," in s for s in sigs)


def settings_wall():
    from app.domain.plan import WallSpec
    return WallSpec()
