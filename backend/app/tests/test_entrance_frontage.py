"""South- and west-only plots (Vastu generation upgrade, plan sections 4 and 7.1): the external main door cannot reach
the north-east, so the entrance stays ``infeasible`` (never exact), is graded on the frontage it must use, and an
entrance foyer's inner opening is reported on its own as an internal threshold, never as the main entrance."""
import pytest

from app.planning.generator import LayoutGenerator
from app.rules.anchors import FRONTAGE_COST, _frontage_fallback
from app.rules.vastu import load_profile
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _main(facing: str, width: int = 30, depth: int = 40):
    raw = {"plot": {"width": width, "length": depth, "unit": "ft", "facing": facing, "road_sides": [facing]},
           "building": {"floors": 1, "house_type": "independent"}, "floors": [{"level": 0, "rooms": TWO_BHK}],
           "preferences": {"vastu_enabled": True}, "confirmed_assumptions": ["provisional_footprint"]}
    v = validate_requirements(RequirementsInput.model_validate(raw))
    res = LayoutGenerator(v.normalized, settings()).run()
    return [c for c in res.candidates if c.group == "main"]


@pytest.mark.parametrize("facing", ["south", "west"])
def test_an_unreachable_north_east_entrance_is_never_exact_and_is_graded_on_its_frontage(facing):
    main = _main(facing)
    assert main
    for c in main:
        e = c.vastu.anchors.entrance
        assert c.validation.valid
        assert e.status == "infeasible" and not e.exact_target_met
        assert e.actual_zone not in ("NE",)
        assert e.frontage_fallback in FRONTAGE_COST
        assert e.boundary_side == facing


def test_the_internal_threshold_never_counts_as_the_main_entrance():
    for c in _main("south"):
        e = c.vastu.anchors.entrance
        if e.internal_threshold_zone is not None:
            assert e.status == "infeasible" and not e.exact_target_met
            assert "never counted as the main entrance" in e.reason
            assert e.internal_threshold_opening_id in {o.id for o in c.plan.floor(0).openings}


def test_a_reachable_north_east_has_no_frontage_fallback():
    for c in _main("north", 29, 30):
        assert c.vastu.anchors.entrance.frontage_fallback is None


def test_frontage_grades_follow_the_profile():
    prof = load_profile("vastu-planwright-priority")
    assert _frontage_fallback(prof, "S", True, True) == "frontage_preferred"
    assert _frontage_fallback(prof, "S", False, True) == "frontage_acceptable"
    assert _frontage_fallback(prof, "SW", True, True) == "frontage_poor"  # an avoided zone, whatever its pada
    assert FRONTAGE_COST["frontage_preferred"] < FRONTAGE_COST["frontage_acceptable"] < FRONTAGE_COST["frontage_poor"] < 1.0
