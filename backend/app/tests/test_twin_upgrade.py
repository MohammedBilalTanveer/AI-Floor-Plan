"""Twin houses (Vastu generation upgrade, plan section 10): both homes or none, the frontage split explained, and each
home's entrance graded in its own Vastu frame."""
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.services.serialize import _anchors

from .conftest import settings

HOME = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
        {"type": "bedroom"}, {"type": "bathroom"}]


def _twin(width: int, depth: int, facing: str):
    return RequirementsInput.model_validate({
        "plot": {"width": width, "length": depth, "unit": "ft", "facing": facing, "road_sides": [facing]},
        "building": {"floors": 1, "house_type": "twin"}, "floors": [{"level": 0, "rooms": HOME}],
        "preferences": {"vastu_enabled": True}, "confirmed_assumptions": ["provisional_footprint"]})


def test_a_30_ft_frontage_cannot_hold_two_homes_and_says_how_to_read_the_plot():
    """The reported 30 x 40 ft case: the homes split the 30 ft along the road (15 ft each, below the minimum). Nothing
    is planned (never one home of two), and the message says which side is split and what to do instead."""
    v = validate_requirements(_twin(30, 40, "north"))
    assert v.normalized is None
    f = next(x for x in v.findings if x.code == "FOOTPRINT_TOO_SMALL")
    assert "15.0 ft" in f.message and "along the road" in f.message and "none is planned" in f.message
    assert "longer side" in f.suggestion and "separate flat on each floor" in f.suggestion


def test_the_same_plot_with_the_road_on_its_long_side_plans_two_homes():
    v = validate_requirements(_twin(40, 30, "north"))
    assert v.status == "ok"
    assert any(a.message.startswith("Twin houses") for a in v.assumptions)


def _first(facing: str):
    res = LayoutGenerator(validate_requirements(_twin(50, 40, facing)).normalized, settings()).run()
    assert res.candidates, res.infeasibility
    return res.candidates[0]


def test_every_twin_option_has_both_homes_on_every_floor():
    res = LayoutGenerator(validate_requirements(_twin(50, 40, "north")).normalized, settings()).run()
    for c in res.candidates:
        assert c.validation.valid
        for f in c.plan.floors:
            assert {r.unit for r in f.rooms} >= {"a", "b"}
            party = {w.id for w in f.walls if w.kind == "party"}
            assert party and not [o for o in f.openings if o.wall_id in party]


def test_each_twin_home_entrance_is_graded_in_its_own_frame():
    c = _first("east")
    a = c.vastu.anchors
    assert [e.unit for e in a.unit_entrances] == ["a", "b"]
    for e in a.unit_entrances:
        assert e.scope == "unit_entry_door" and e.boundary_side == "east" and e.accessible_from_road
    # both road doors count, in place of one building entrance: 2 entrances + 2 kitchens + 2 masters
    assert a.total == 6
    labels = [i["label"] for i in _anchors(c)["items"]]
    assert "Home A entrance" in labels and "Home B entrance" in labels


def test_a_south_home_entrance_is_graded_by_its_own_south_padas():
    """(F-028) Each home's road door is graded by the nine padas of its own south side, counted from its south-east
    corner, in that home's own frame: the north-east it cannot reach no longer makes it "infeasible". It is exact only on
    an approved pada; a conditional pada is a compromise, never exact (before: "infeasible" with a frontage fallback,
    because only the north-east zone counted)."""
    entrances = _first("south").vastu.anchors.unit_entrances
    assert {e.unit for e in entrances} == {"a", "b"}
    for e in entrances:
        assert e.entrance_rule == "facing_padas" and e.boundary_side == "south" and e.pada_counted_from == "SE"
        assert e.frontage_fallback is None and e.status != "infeasible"
        assert e.approved_padas == [4] and e.pada is not None and 1 <= e.pada <= 9
        expected = {"preferred": "exact", "conditional": "compromise"}.get(e.pada_class, "not_met")
        assert e.status == expected, (e.unit, e.pada, e.pada_class, e.status)
        assert e.exact_target_met == (e.pada_class == "preferred")
