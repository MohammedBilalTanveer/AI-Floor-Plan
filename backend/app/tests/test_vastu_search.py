"""Vastu in the search, not only in the ranking: houses are built from the ground floors whose finished house breaks the
fewest strict placements (a room's break counts on every floor that repeats it, the staircase's once), arrangements
are also built from the Vastu map, a placement repeated on every floor is listed once, and a shared staircase that
must stand at the entrance says why its zone is what it is."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.findings import VastuOutcome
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
