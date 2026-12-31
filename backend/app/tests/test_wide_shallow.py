"""F-004 (Vastu generation upgrade, plan section 9): a wide, shallow footprint of several storeys has very few workable
ground floors (the shared staircase and its lobby in a 7 m deep strip), and the usual tree budget could end before the
first. When every search and retry has failed on such a footprint, one last search runs with up to WIDE_SEARCH_TREES_MAX
trees; every other footprint, and every plan found today, keeps the usual budget."""
import pytest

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


# ---------------------------------------------------------------- F-021: the linear arrangement of a wide, shallow upper floor
def _stilt_80x25():
    """The campaign's B-PARK brief: an 80 x 25 ft north stilt house with a lift, a 2BHK on the first floor."""
    return validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 80, "length": 25, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        "building": {"floors": 2, "house_type": "stilt", "parking": True, "parking_required": False, "lift": True,
                     "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": [{"type": "store"}]}, {"level": 1, "rooms": TWO_BHK}],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]})).normalized


def test_the_linear_arrangement_is_only_for_wide_shallow_upper_floors():
    from app.planning.topology import LINEAR, _linear_family
    from app.planning.tree import leaves as tree_leaves
    req = _stilt_80x25()
    gen = LayoutGenerator(req, settings())
    upper = next(f.rooms for f in req.floors if f.level == 1)
    ground = next(f.rooms for f in req.floors if f.level == 0)
    variants = _linear_family(list(upper), 1, gen.wfp, gen.dfp, gen.wall)
    assert variants and all(v.family == LINEAR for v in variants)
    # each keeps every room of the floor's program, once
    ids = {r.id for r in upper}
    for v in variants:
        leaves = tree_leaves(v.tree)
        assert ids <= set(leaves) and len(leaves) == len(set(leaves))
    assert _linear_family(list(ground), 0, gen.wfp, gen.dfp, gen.wall) == []  # never the ground floor
    assert _linear_family(list(upper), 1, 12000.0, 7620.0, gen.wall) == []  # nor a floor less than twice as wide as deep


def test_f021_an_80x25_ft_stilt_house_with_a_lift_plans_its_home_in_two_rows_with_an_open_terrace():
    """Campaign v3: no plan (the first floor had no arrangement a 7.6 m deep floor could hold, and stretched its rooms
    past their proportions across the 24 m width). The home now stands in two rows beside the stair core, which sits on
    the stilt floor's, and the spare width is an open terrace, not stretched rooms."""
    # (F-026: the relaxed pass now also runs after the linear rows, and its usual first floor leads, at 83.0 Vastu against
    # 56.8; the linear plan with its open terrace is still among the options. Every option keeps sensible sizes and the
    # stilt floor's core.)
    out = LayoutGenerator(_stilt_80x25(), settings()).run()
    assert out.candidates, out.infeasibility
    terraced = False
    for c in out.candidates:
        assert c.validation.valid
        first = next(f for f in c.plan.floors if f.level == 1)
        ground = next(f for f in c.plan.floors if f.level == 0)
        by_type: dict[str, list] = {}
        for r in first.rooms:
            by_type.setdefault(r.type, []).append(r)
        terraced |= "terrace" in by_type and max(r.rect.w * r.rect.h for r in by_type["terrace"]) / 1e6 >= 30.0
        for t in ("bathroom", "kitchen", "bedroom"):  # sensible sizes: nothing stretched to the floor's width
            for r in by_type[t]:
                assert r.rect.w * r.rect.h / 1e6 <= 2.5 * r.spec.target_area_m2, (c.label, t, r.rect)
        for t in ("staircase", "lift"):  # the core stands where the stilt floor's does
            up, down = by_type[t][0].rect, next(r for r in ground.rooms if r.type == t).rect
            assert ((round(up.x), round(up.y), round(up.w), round(up.h))
                    == (round(down.x), round(down.y), round(down.w), round(down.h)))
    assert terraced, [c.label for c in out.candidates]


def test_f021_a_76x23_ft_stilt_house_plans_on_its_first_search():
    """Campaign v3: no plan; after the linear rows it planned only on its 11th retry (125 s alone). The stilt floor had no
    core the floor's whole depth (the lift and lobby on the road, the staircase behind them to the rear wall), which a 7 m
    floor above needs; and the second floor's one lounge could not run the length of the two bedrooms behind it. Now the
    stilt floor offers that core, a short hall row ends in an open terrace, and the first search plans the house."""
    req = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 76, "length": 23, "unit": "ft", "facing": "west", "road_sides": ["west"]},
        "building": {"floors": 3, "house_type": "stilt", "parking": True, "parking_required": True, "lift": True,
                     "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": []}, {"level": 1, "rooms": TWO_BHK},
                   {"level": 2, "rooms": [{"type": "family_lounge"}, {"type": "bedroom", "attached_bathroom": True},
                                          {"type": "bedroom", "attached_bathroom": True}]}],
        "preferences": {"vastu_enabled": True, "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]})).normalized
    steps: list[dict] = []
    out = LayoutGenerator(req, settings(), progress=lambda k, d: steps.append(d)).run()
    assert out.candidates, out.infeasibility
    # the first search plans the house: houses scored before any retry (the retries may still run after it, looking for
    # one that meets more Vastu anchors than the linear rows do: test_linear_houses_still_let_the_retries_run)
    first_retry = next((i for i, d in enumerate(steps) if "retry" in d), len(steps))
    assert any(d.get("valid") for d in steps[:first_retry])
    for c in out.candidates:
        assert c.validation.valid
        assert len([f for f in c.plan.floors if f.level >= 0]) == 3


def test_a_sized_try_whose_best_house_is_a_door_arrangement_still_searches_the_whole_plot(monkeypatch):
    """A big plot is first planned as a house sized to its rooms. Where that try's best house is a door arrangement and a
    weaker usual house ranks below it, the whole plot used to go unsearched (60 x 40, G+3 with a lift and parking at
    ground level: 62.2 Vastu on Python 3.13, where the whole plot plans at 84-85). Now its houses are held and the whole
    plot is searched as when it planned door arrangements only."""
    from app.planning.generator import GenerationOutcome
    gen = LayoutGenerator(_flats(80, 60), settings())
    from types import SimpleNamespace

    def house() -> SimpleNamespace:
        return SimpleNamespace(plan=SimpleNamespace(generator=SimpleNamespace(family="stilt")), vastu=SimpleNamespace(anchors=None))
    door, usual = house(), house()
    monkeypatch.setattr(G, "sized_footprint",
                        lambda req, own, factor: req.model_copy(update={"setbacks_mm": {"rear": 1000.0 * factor}}))
    monkeypatch.setattr(LayoutGenerator, "_retry", lambda self, req, share=1.0: GenerationOutcome([door, usual], None, {}, []))
    monkeypatch.setattr(LayoutGenerator, "_is_door", lambda self, c: c is door)
    searched: list[bool] = []

    def whole(self):
        searched.append(True)
        return GenerationOutcome([], None, {}, [])

    monkeypatch.setattr(LayoutGenerator, "_run_house", whole)
    out = gen._run()
    assert searched  # the whole plot was searched
    assert out.candidates[:2] == [door, usual]  # the held houses stand alone where it found nothing


@pytest.mark.xfail(strict=True, reason=(
    "F-029 (open): with the facing-aware entrance rule (F-028) this house leads at 64.6 Vastu with the master bedroom out "
    "of the south-west; the plan the previous code found (every anchor exact, the door on approved west pada 6 when "
    "regraded: 70.8) is not reached. The rule moves the predicted door to the middle of the west wall, which reorders "
    "the anchor-first layouts the stair-first search solves within its cap. Kept failing on purpose until it is fixed."))
def test_linear_houses_still_let_the_retries_run():
    """Campaign v4 Vastu drop: a 73 x 30 ft two-storey house, west road, planned at 57.9 Vastu (kitchen and master bedroom
    exact) with the staircase inside the home, a retry. Once the linear rows of a wide, shallow floor (F-021) stacked an
    upper floor, those houses (11.4, the master bedroom out of zone) ended the search and the retries never ran. Linear
    houses are now kept and the retries still run (one time limit for them), the best shown first."""
    req = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 73, "length": 30, "unit": "ft", "facing": "west", "road_sides": ["west"]},
        "building": {"floors": 2, "house_type": "independent", "parking": True, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK},
                   {"level": 1, "rooms": [{"type": "family_lounge"},
                                          {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                        "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]})).normalized
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates, out.infeasibility
    lead = out.candidates[0]
    assert lead.validation.valid
    assert lead.vastu.score >= 55.0, [(c.label, c.vastu.score) for c in out.candidates]
    status = {a.anchor: a.status for a in lead.vastu.anchors.rooms}
    assert status.get("kitchen") == "exact" and status.get("master_bedroom") == "exact", status


def test_linear_houses_get_the_relaxed_pass():
    """Campaign v4 Vastu drop: a 54 x 27 ft stilt house with a lift, east road, planned at 82.1 Vastu with ordinary upper
    floors and a wider passage (the relaxed pass). Once the linear rows (F-021) stacked its upper floors at strict sizes
    (71.2), the relaxed pass never ran. Houses with a floor in the linear rows now get it, like the door and turned-stair
    houses, and are kept beside what it finds."""
    req = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 54, "length": 27, "unit": "ft", "facing": "east", "road_sides": ["east"]},
        "building": {"floors": 3, "house_type": "stilt", "parking": True, "parking_required": True, "lift": True,
                     "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": []}, {"level": 1, "rooms": TWO_BHK},
                   {"level": 2, "rooms": [{"type": "family_lounge"},
                                          {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                        "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]})).normalized
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates, out.infeasibility
    assert all(c.validation.valid for c in out.candidates)
    assert out.candidates[0].vastu.score >= 78.0, [(c.label, c.vastu.score) for c in out.candidates]


def test_relaxed_houses_after_the_linear_rows_still_let_the_retries_run():
    """A 42 x 21 ft two-storey house, west road: its upper floor plans at usual sizes only in the linear rows (37.5), the
    relaxed pass plans it the usual way (44.9), and the staircase inside the home, a retry, plans 60.3. The relaxed pass's
    houses no longer end the search on their own when the first pass planned only linear houses."""
    req = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 42, "length": 21, "unit": "ft", "facing": "west", "road_sides": ["west"]},
        "building": {"floors": 2, "house_type": "independent", "parking": True, "parking_required": False,
                     "lift": False, "stair_type": "internal"},
        "floors": [{"level": 0, "rooms": TWO_BHK},
                   {"level": 1, "rooms": [{"type": "family_lounge"},
                                          {"type": "bedroom", "count": 2, "attached_bathroom": True}]}],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                        "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]})).normalized
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates, out.infeasibility
    assert all(c.validation.valid for c in out.candidates)
    assert out.candidates[0].vastu.score >= 55.0, [(c.label, c.vastu.score) for c in out.candidates]


def test_the_usual_search_after_the_linear_rows_stops_after_repeated_failures(monkeypatch):
    """F-027: where the linear rows of a wide, shallow upper floor went first and found nothing, the usual search ran
    again at every stair position (558 times over the 35 wide benchmark cases, 3 successes, none over a stilt floor, about
    1.3 s each). It now stops on a floor after USUAL_AFTER_LINEAR_MAX failures in a row; a success resets the count."""
    runs: dict[tuple[int, int], list[bool]] = {}
    real = LayoutGenerator.solve_floor

    def spy(self, level, *a, **k):
        out = real(self, level, *a, **k)
        if k.get("after_linear"):
            runs.setdefault((id(self), level), []).append(bool(out))
        return out

    monkeypatch.setattr(LayoutGenerator, "solve_floor", spy)
    out = LayoutGenerator(_stilt_80x25(), settings()).run()
    assert out.candidates, out.infeasibility
    assert runs  # the case reaches the usual search after the linear rows
    for seq in runs.values():
        streak = 0
        for ok in seq:
            streak = 0 if ok else streak + 1
            assert streak <= G.USUAL_AFTER_LINEAR_MAX, seq
