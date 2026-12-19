"""F-004 (Vastu generation upgrade, plan section 9): a wide, shallow footprint of several storeys has very few workable
ground floors (the shared staircase and its lobby in a 7 m deep strip), and the usual tree budget could end before the
first. When every search and retry has failed on such a footprint, one last search runs with up to WIDE_SEARCH_TREES_MAX
trees; every other footprint, and every plan found today, keeps the usual budget."""
from app.planning import generator as G
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
ONE_BHK = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]


def _flats(width: int, depth: int, facing: str = "south"):
    """Separate flats per floor, 2BHK on the ground and 1BHK above (the campaign's A2 brief)."""
    return validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": width, "length": depth, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": {"floors": 2, "house_type": "flats_per_floor", "parking": False, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": ONE_BHK}],
        "preferences": {"vastu_enabled": True, "vastu_strength": "balanced"}, "confirmed_assumptions": ["provisional_footprint"]})).normalized


def test_the_wider_search_is_only_for_wide_shallow_storeys_and_never_widens_twice():
    assert LayoutGenerator(_flats(63, 23), settings())._wide_shallow_storeys()
    assert not LayoutGenerator(_flats(40, 60), settings())._wide_shallow_storeys()
    assert LayoutGenerator(_flats(40, 60), settings())._wide_search() is None
    already = settings(max_layout_trees=G.WIDE_SEARCH_TREES_MAX)
    assert LayoutGenerator(_flats(63, 23), already)._wide_search() is None


def test_f004_a_63x23_ft_plot_plans_a_flat_on_each_floor():
    """Reported NO_FEASIBLE_LAYOUT by the campaign; a 4x wider search found plans (2 of 1,676 ground trees work)."""
    gen = LayoutGenerator(_flats(63, 23), settings())
    out = gen.run()
    assert gen.wide_search_used and out.stats.get("wide_search")
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        assert c.validation.valid
        assert len([f for f in c.plan.floors if f.level >= 0]) == 2
