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

