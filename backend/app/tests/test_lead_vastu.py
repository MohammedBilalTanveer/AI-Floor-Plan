"""Which plan leads when the overall scores are close and the Vastu scores are not (campaign v4 Vastu drops).

The plan shown first is the best overall, unless one within NEAR_TIE (1 point) has at least VASTU_TIE_MARGIN (5 points)
more Vastu. A plan 1.5 points behind with 11.4 more Vastu lost (39 x 31 ft, north road: 98.8 -> 87.4 once the room-size
measure moved the overall scores). The tie now widens with the Vastu lead, 1 point per 5 Vastu points, up to
NEAR_TIE_HIGH (4 points).
"""
from app.planning.generator import LayoutGenerator
from app.planning.selection import NEAR_TIE_HIGH
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
PRIORITY = {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority", "vastu_strength": "balanced"}


def _run(width, length, facing):
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": width, "length": length, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": {"floors": 1, "house_type": "independent", "parking": False, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK}], "preferences": PRIORITY,
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok", [f.message for f in v.findings]
    return LayoutGenerator(v.normalized, settings()).run().candidates


def test_a_close_plan_with_far_better_vastu_leads():
    cands = _run(39, 31, "north")
    lead = cands[0]
    assert lead.validation.valid
    assert lead.vastu.score >= 98.0, [(c.label, c.vastu.score, c.score.total) for c in cands]
    assert max(c.score.total for c in cands if c.group == "main") - lead.score.total <= NEAR_TIE_HIGH



def test_floors_are_ranked_without_the_swollen_room_weight():
    """F-026: weighing a swollen room's surplus more (F-023) when the search ranks single floors dropped good-Vastu
    layouts before any plan was assembled (43 x 31 ft, two storeys, south road: 46.6 -> 23.8). The search ranks floors
    with the linear measure; the final ranking keeps the heavier one."""
    from app.planning.scoring import area_fit
    from app.schemas.requirements import RequirementsInput as R

    req = validate_requirements(R.model_validate({
        "plot": {"width": 43, "length": 31, "unit": "ft", "facing": "south", "road_sides": ["south"]},
        "building": {"floors": 2, "house_type": "independent", "parking": True, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK},
                   {"level": 1, "rooms": [{"type": "family_lounge"},
                                          {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
        "preferences": PRIORITY, "confirmed_assumptions": ["provisional_footprint"]})).normalized
    cands = LayoutGenerator(req, settings()).run().candidates
    assert cands and cands[0].validation.valid
    # (45 under the zone-graded entrance; facing-aware rule, 1.2.0: the plan that scored 46.6 has its door on the south
    # side's avoided pada 6 and regrades to 33.7 with three critical anchors missed. The plan chosen now misses two, its
    # door on conditional pada 2, at 39.3)
    # (F-030: the house now keeps the optional car bay asked for. Before, a first attempt found nothing and the bay was
    # dropped, and the plan without it scored 39.3; the retry ordering the search without the door estimate plans it
    # with the bay at 36.3, the same two anchors missed. The failure this guards against scored 23.8)
    assert any(r.type == "parking" for r in cands[0].plan.floors[0].rooms)
    assert cands[0].vastu.score >= 35.0, [(c.label, c.vastu.score) for c in cands]
    assert cands[0].vastu.anchors.violations <= 2
    plan = cands[0].plan
    assert area_fit(plan)[0] <= area_fit(plan, far_surplus=False)[0]  # the final measure is the heavier one
