"""Vastu in the search, not only in the ranking: houses are built from the ground floors whose finished house breaks the
fewest strict placements (a room's break counts on every floor that repeats it, the staircase's once), arrangements
are also built from the Vastu map, a placement repeated on every floor is listed once, and a shared staircase that
must stand at the entrance says why its zone is what it is."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.findings import VastuOutcome
from app.planning import generator as G
from app.planning.generator import LayoutGenerator
from app.planning.topology import Group, ZoneSeeds
from app.rules.vastu import grouped, outcome_counts
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from app.tests.test_layout_quality import room

SCENARIOS = Path(__file__).resolve().parents[2] / "scripts" / "scenarios"


def brief(name: str):
    data = json.loads((SCENARIOS / name).read_text(encoding="utf-8"))
    return validate_requirements(RequirementsInput.model_validate(data)).normalized


@pytest.fixture(scope="module")
def rental_31x40():
    return LayoutGenerator(brief("reported_31x40_lobby_door.json"), settings(generation_workers=4)).run()


def test_the_first_option_breaks_no_more_than_a_much_longer_search_finds(rental_31x40):
    shown = len(rental_31x40.candidates[0].vastu.violations)
    longer = LayoutGenerator(brief("reported_31x40_lobby_door.json"), settings(generation_workers=4, max_candidates=30)).run()
    assert shown <= min(len(c.vastu.violations) for c in longer.candidates)
    assert shown <= 1  # was 3: Bedroom 2 in the south-east on every floor


def test_every_option_shown_breaks_the_fewest_placements(rental_31x40):
    main = [c for c in rental_31x40.candidates if c.group == "main"]
    assert len({len(c.vastu.violations) for c in main}) == 1
    assert all(c.vastu.score >= 75 for c in main)


def outcome(title: str, level: int | None, result: str = "not_met", zone: str = "SE") -> VastuOutcome:
    return VastuOutcome(rule_id="V-BEDROOM", title=title, room_ids=[f"r{level}"], level=level, outcome=result,
                        preferred_zones=["S", "W"], actual_zone=zone, weight=1.5, explanation="", room_name="Bedroom 2",
                        share_pct=0)


def test_a_placement_repeated_on_every_floor_is_listed_once():
    outs = [outcome(f"Bedroom 2 ({n})", lvl) for lvl, n in enumerate(("Ground Floor", "First Floor", "Second Floor"))]
    g = grouped(outs)
    assert [o.title for o in g] == ["Bedroom 2 (all floors)"]
    assert g[0].room_ids == ["r0", "r1", "r2"]
    assert outcome_counts(outs) == {"met": 0, "partly_met": 0, "not_met": 1, "total": 1}


def test_different_results_on_different_floors_stay_apart():
    outs = [outcome("Bedroom 2 (Ground Floor)", 0), outcome("Bedroom 2 (First Floor)", 1, "met", "S"),
            outcome("Bedroom 2 (Second Floor)", 2)]
    assert sorted(o.title for o in grouped(outs)) == ["Bedroom 2 (First Floor)", "Bedroom 2 (Ground Floor, Second Floor)"]


def test_the_shared_staircase_at_the_entrance_says_what_the_road_allows():
    c = LayoutGenerator(brief("reported_39x28_shared_stair.json"), settings(generation_workers=4)).run().candidates[0]
    assert any("north-west is the best Vastu allows" in x for x in c.vastu.conflicts)
    stair = next(o for o in c.vastu.outcomes if o.rule_id == "V-STAIR")
    assert "stands at the entrance on the north side" in stair.explanation


def test_zones_of_the_road_frame_follow_the_plot():
    z = ZoneSeeds("north", "east", "vastu-common", {})
    assert [z.zone(s, "rear") for s in ("left", "mid", "right")] == ["SE", "S", "SW"]
    assert [z.zone(s, "front") for s in ("left", "mid", "right")] == ["NE", "N", "NW"]
    assert z.zone("mid", "mid") == "C"
    e = ZoneSeeds("east", "north", "vastu-common", {})
    assert e.zone("right", "rear") == "SW" and e.zone("right", "front") == "SE"


def test_seeded_columns_put_the_master_south_west_and_the_kitchen_south_east():
    rooms = {r.id: r for r in (room("bed1", "bedroom", 0, 0, 1, 1), room("kit", "kitchen", 0, 0, 1, 1),
                               room("bed2", "bedroom", 0, 0, 1, 1))}
    rooms["bed1"].is_master = True
    groups = [Group("single", [rid], 3, 10.0, 2700, 2700) for rid in rooms]
    z = ZoneSeeds("north", "east", "vastu-common", rooms)
    left, right = z.partitions(groups)[0]  # left = east side, right = west side on a north road
    where = {g.ids[0]: ("left" if g in left else "right", (left if g in left else right).index(g)) for g in groups}
    assert where["kit"][0] == "left" and where["bed1"][0] == "right"  # south-east and south-west columns
    assert right[-1].ids[0] == "bed1"  # the master at the rear (south) end of its column


@pytest.mark.parametrize("facing", ["south", "west"])
def test_a_two_storey_house_can_put_its_stair_core_mid_front(facing):
    """With Vastu, the ground floor's stair core may stand between two rooms on the road, not only in a front corner, so
    the corners Vastu wants for the master bedroom and kitchen stay free and on a south or west road the stairs can stand
    in their preferred zone. Without it, G+1 houses on these roads lost about 25 Vastu points against one floor."""
    from scripts.scenarios.common import P2, U_LOUNGE2, plot, req

    sc = req("g1", "works", plot(30, 40, facing=facing), [P2, U_LOUNGE2], vastu=True, profile="vastu-common")  # pinned: written for vastu-common (the default before the upgrade)
    out = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized,
                          settings(generation_workers=4)).run()
    c = out.candidates[0]
    # was 53 (south) and 41 (west); 64 since the staircase is kept to the width of its two flights (west 66 -> 64)
    assert c.vastu.score >= 64, c.vastu.score
    stair = next(o for o in c.vastu.outcomes if o.rule_id == "V-STAIR")
    assert stair.outcome != "not_met", stair.explanation


# ---------------------------------------------------------------- the solver pulls rooms into their Vastu zones
def _single_floor(facing: str, strength: str = "balanced"):
    from scripts.scenarios.common import P2, plot, req

    sc = req("z", "works", plot(30, 40, facing=facing), [P2], vastu=True, strength=strength, profile="vastu-common")  # pinned: written for vastu-common (the default before the upgrade)
    return validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized


@pytest.mark.parametrize("facing", ["north", "east", "south", "west"])
def test_each_room_is_pulled_towards_one_of_its_preferred_zones(facing):
    from app.domain.geometry import Rect
    from app.domain.orientation import dominant_zone_in
    from app.planning.topology import enumerate_layouts
    from app.rules.vastu import load_profile, rule_targets

    req = _single_floor(facing, "high")
    g = LayoutGenerator(req, settings())
    rooms = req.floors[0].rooms
    zoner = g._zoner(0, 1, explicit=True)  # explicit: the targets are for the arrangement as it stands, unmirrored
    rules = [r for r in load_profile("vastu-common")["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
    tree = enumerate_layouts(rooms, 0, g.wfp, g.dfp, g.wall, 20, include_mirrors=True, vastu=True)[0]
    rmap = {r.id: r for r in rooms + tree.extra_rooms}
    zones = zoner(tree.tree, rmap)
    assert zones
    for rid, (x0, y0, x1, y1, k) in zones.items():
        room = rmap[rid]
        rule = next(r for r in rules if rule_targets(r, room.type, room.is_master))
        # the target box, in the world, is one of the room's preferred zones
        cx, cy = (x0 + x1) / 2 * g.grid, (y0 + y1) / 2 * g.grid
        world = g.frame.to_world_rect(Rect(x=g.u0 + cx - 1, y=g.v0 + cy - 1, w=2, h=2))
        assert dominant_zone_in(world, g.plot.footprint) in rule["preferred"], (rid, rule["preferred"])
        assert k == round(G.VASTU_PULL["high"] * rule["weight"])


def test_the_pull_moves_a_room_into_its_zone():
    """Two rooms side by side across the plot: with a pull on the first towards the left third, it ends up there."""
    from app.planning.solver import solve_tree
    from app.planning.tree import Leaf, split

    req = _single_floor("east")
    g = LayoutGenerator(req, settings())
    bed, kit = (next(r for r in req.floors[0].rooms if r.type == t) for t in ("bedroom", "kitchen"))
    tree = split("u", [Leaf(kit.id), Leaf(bed.id)])
    rooms = {kit.id: kit, bed.id: bed}
    W, D = g.W, int(4000 / g.grid)  # a 4 m deep strip across the plot
    third = W // 3
    free = solve_tree(tree, rooms, [], W, D, g.grid, g.wall, sides=g.local_sides)
    pulled = solve_tree(tree, rooms, [], W, D, g.grid, g.wall, sides=g.local_sides,
                        zones={kit.id: (0, 0, third, D, 1_000_000)})  # (strong: proves the mechanism)
    assert free.rects and pulled.rects
    # the kitchen narrows towards its third (as far as the bedroom's size and shape allow: the pull is a preference)
    assert pulled.rects[kit.id][2] < free.rects[kit.id][2]


def test_only_strict_vastu_pulls_rooms_in_the_solver():
    assert G.VASTU_PULL["low"] == G.VASTU_PULL["balanced"] == 0 < G.VASTU_PULL["high"]
    assert LayoutGenerator(_single_floor("east", "balanced"), settings())._zoner(0, 1, explicit=True) is None


def test_strict_vastu_reaches_every_placement_on_a_40x60_south_plot():
    """Measured: with the solver's pull, this 3BHK breaks no strict placement (it broke one without)."""
    from scripts.scenarios import all_scenarios

    sc = next(x for x in all_scenarios() if x["name"] == "VASTU | G | 40x60 ft south | 3BHK, strength high")
    sc["data"]["preferences"]["vastu_profile"] = "vastu-common"  # pinned: written for vastu-common (the default before the upgrade)
    out = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized,
                          settings(generation_workers=4)).run()
    assert len(out.candidates[0].vastu.violations) == 0
    assert out.candidates[0].vastu.score >= 80


def test_swapping_two_rooms_brings_every_room_of_a_strict_house_into_its_zone():
    """Measured: on the strict G+2 east house the room-swap step leaves no placement unmet (three were before), and
    the pulled and swapped variants never replace the plain layouts, only rank beside them."""
    from scripts.scenarios import all_scenarios

    sc = next(x for x in all_scenarios() if x["name"].startswith("VASTU STRICT | G+2 identical floors | 30x40 ft east"))
    sc["data"]["preferences"]["vastu_profile"] = "vastu-common"  # pinned: written for vastu-common (the default before the upgrade)
    gen = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized,
                          settings(generation_workers=4))
    out = gen.run()
    c = out.candidates[0]
    assert not [o for o in c.vastu.outcomes if o.outcome == "not_met"]
    assert c.vastu.score >= 85
    assert gen.stats[0].swaps > 0 and gen.stats[0].pulled > 0


# ---------------------------------------------------------------- entrance foyer, priorities, notes, suggestions
@pytest.mark.parametrize(("facing", "least"), [("south", 88), ("west", 78)])
def test_an_entrance_foyer_lets_the_living_room_leave_the_road_on_south_and_west_plots(facing, least):
    """On a south or west road the living room as entrance hall must face the road (Vastu wants it north / east): an
    entrance foyer mid-front, between the rooms that suit the front corners, puts it at the rear instead."""
    c = LayoutGenerator(_single_floor(facing), settings(generation_workers=4)).run().candidates[0]
    assert c.plan.generator.family == "foyer"
    assert c.vastu.score >= least  # was 78 (south) and 71 (west)
    living = next(o for o in c.vastu.outcomes if o.rule_id == "V-LIVING")
    assert living.outcome == "met", living.explanation
    g = c.plan.floor(0)
    assert g.room(g.entrance_room_id).name == "Entrance Foyer"


def test_vastu_priorities_count_double():
    from app.rules.vastu import load_profile
    from app.schemas.requirements import Preferences
    from app.services.requirements import effective_preferences

    plain = {r["applies_to"]: r["weight"] for r in load_profile("vastu-common")["rules"]}
    focus = {r["applies_to"]: r["weight"] for r in load_profile("vastu-common+kitchen,master_bedroom")["rules"]}
    assert focus["kitchen"] == 2 * plain["kitchen"] and focus["master_bedroom"] == 2 * plain["master_bedroom"]
    assert focus["staircase"] == plain["staircase"]
    p = effective_preferences(Preferences(vastu_enabled=True, vastu_profile="vastu-common",
                                          vastu_focus=["master_bedroom", "kitchen"]))
    assert p.vastu_profile == "vastu-common+kitchen,master_bedroom"
    # the default profile changed to the anchor-first one in the Vastu generation upgrade
    assert effective_preferences(Preferences(vastu_enabled=True)).vastu_profile == "vastu-planwright-priority"


def test_a_living_room_on_the_road_says_why():
    from scripts.scenarios.common import P2, plot, req

    sc = req("p", "works", plot(30, 40, facing="south"), [P2], vastu=True, parking=True)
    c = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized,
                        settings(generation_workers=4)).run().candidates[0]
    living = next(o for o in c.vastu.outcomes if o.rule_id == "V-LIVING")
    if living.outcome != "met" and c.plan.floor(0).entrance_room_id in living.room_ids:
        assert "entrance hall" in living.explanation
        assert any("Entrance hall on a south-facing plot" in x for x in c.vastu.conflicts)


def test_changes_that_could_meet_vastu_better_are_proposed():
    from app.services.alternatives import vastu_proposals
    from scripts.scenarios import all_scenarios

    sc = next(x for x in all_scenarios() if x["name"] == "VASTU | G+1 | 30x40 ft west | 2BHK + parking / lounge + 2 en-suites")
    keys = [p.key for p in vastu_proposals(RequirementsInput.model_validate(sc["data"]))]
    assert keys[0] == "inside_stair" and "no_parking" in keys and "living_dining_vastu" in keys
    rental = RequirementsInput.model_validate(json.loads((SCENARIOS / "reported_39x28_shared_stair.json").read_text(
        encoding="utf-8")))
    assert [p.key for p in vastu_proposals(rental)] == ["living_dining_vastu"]  # separate homes: no inside stair


# ---------------------------------------------------------------- lift with parking
def _lift_brief(level: str):
    data = json.loads((SCENARIOS / "reported_30x42_lift_basement.json").read_text(encoding="utf-8"))
    data["building"]["basement_level"] = level
    return validate_requirements(RequirementsInput.model_validate(data)).normalized


def test_a_lift_with_parking_at_ground_level_fits_a_30_ft_plot():
    """The parking floor's lift core may face either way and stand mid-front with parking behind it, so it meets the
    homes above wherever their stair core is (it failed on every arrangement before)."""
    out = LayoutGenerator(_lift_brief("ground"), settings(generation_workers=4)).run()
    assert out.candidates
    c = out.candidates[0]
    for fl in c.plan.floors:
        assert any(r.type == "lift" for r in fl.rooms)


def test_a_car_lift_and_a_lift_fit_at_compact_sizes_and_ground_parking_is_offered():
    from app.services.alternatives import proposals
    from scripts.scenarios.reported import _load

    # at standard room sizes the car lift's bay, the lift core and the living room cannot stand side by side; the
    # plan comes from the last fallback, every room at compact (building-code minimum) sizes, and says so
    out = LayoutGenerator(_lift_brief("below"), settings(generation_workers=4)).run()
    assert out.candidates
    for c in out.candidates:
        assert c.validation.valid
        assert any("compact sizes" in a for a in c.plan.assumptions)
    keys = [p.key for p in proposals(RequirementsInput.model_validate(_load("reported_30x42_lift_basement.json")))]
    assert keys[0] == "ground_parking"


def test_a_lift_core_may_have_a_larger_staircase():
    assert G.STAIR_CAP_LIFT_M2 > G.STAIR_CAP_M2
    assert LayoutGenerator(_lift_brief("ground"), settings())._caps(1)["staircase"][0] == G.STAIR_CAP_LIFT_M2


def test_two_bedrooms_trade_roles_so_the_master_takes_the_south_west():
    """A west road: the bedroom in the south-west corner was the second bedroom, the master beside it, its bath across
    the house. The two bedrooms trade roles where they stand (the baths beside them with them): the master takes the
    south-west."""
    from scripts import vastu_bench as VB

    out = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(
        VB.request("30x45 G 2BHK+dining+park", "west", "vastu-common"))).normalized, settings(generation_workers=2)).run()
    c = out.candidates[0]
    master = next(r for r in c.plan.floor(0).rooms if r.type == "bedroom" and r.is_master)
    assert master.zone == "SW", master.zone
    assert c.vastu.score >= 75, c.vastu.score
