"""The main door's entrance segment (pada), where the door is placed along its wall, and the access checks between
the entrance, the staircase and private rooms."""
from __future__ import annotations

import pytest

from app.domain.geometry import Rect
from app.domain.orientation import edge_of_point_in, pada_of_point
from app.domain.plan import WallSegment
from app.planning.metrics import analyse
from app.rules.vastu import entrance_grade, load_profile, main_door_target, violations
from app.tests.test_layout_quality import plan_of, room

HOUSE = Rect(x=0, y=0, w=8000, h=8000)
PROF = load_profile("vastu-common")
RULE = next(r for r in PROF["rules"] if r["applies_to"] == "main_entrance")


# ---------------------------------------------------------------- padas are counted clockwise from the north-east
@pytest.mark.parametrize(("side", "x", "y", "pada"), [
    ("east", 8000, 7900, 1),   # east side: north end first
    ("east", 8000, 100, 8),
    ("south", 7900, 0, 1),     # south side: east end first
    ("south", 100, 0, 8),
    ("west", 0, 100, 1),       # west side: south end first
    ("north", 100, 8000, 1),   # north side: west end first
    ("north", 7900, 8000, 8),
])
def test_padas_run_clockwise_from_the_north_east(side, x, y, pada):
    assert edge_of_point_in(HOUSE, x, y) == side
    assert pada_of_point(HOUSE, x, y, side) == pada


def test_a_door_on_a_good_pada_meets_vastu_even_outside_the_preferred_zone():
    # south side, pada 4 (3-4 m from the south-east corner): the south zone, not a preferred one by zone alone
    res, zone, pada, good = entrance_grade(PROF, RULE, HOUSE, 8000 - 3500, 0, "south")
    assert (zone, pada, good, res) == ("S", 4, True, "met")


def test_a_door_in_a_preferred_zone_but_off_the_good_padas_is_only_partly_met():
    res, zone, pada, good = entrance_grade(PROF, RULE, HOUSE, 8000, 7900, "east")  # the north-east corner, pada E1
    assert (zone, pada, good, res) == ("NE", 1, False, "partly_met")


def test_a_good_pada_inside_an_avoided_zone_is_not_a_strict_violation():
    # west side pada 3 starts in the south-west third of the side
    res, zone, pada, good = entrance_grade(PROF, RULE, HOUSE, 0, 2100, "west")
    assert (zone, pada, good, res) == ("SW", 3, True, "met")


def test_without_a_pada_table_the_zone_alone_decides():
    prof = {k: v for k, v in PROF.items() if k != "entrance_padas"}
    assert entrance_grade(prof, RULE, HOUSE, 8000, 7900, "east")[0] == "met"


def wall(direction: str, line: float, start: float, end: float) -> WallSegment:
    o = "h" if direction in ("north", "south") else "v"
    return WallSegment(id="w", kind="exterior", orientation=o, line=line, start=start, end=end, thickness=230,
                       rect=Rect(x=0, y=0, w=1, h=1), rooms=["L"], exterior_direction=direction)


def test_the_main_door_is_aimed_at_a_good_pada_the_wall_reaches():
    w = wall("east", 8000, 0, 8000)  # the hall spans the whole east side: E3-E4 lie 2-4 m from the north end
    t = main_door_target(HOUSE, w, 0, 8000)
    assert t is not None and 4000 <= t <= 6000
    assert pada_of_point(HOUSE, 8000, t, "east") in (3, 4)


def test_a_wall_without_a_good_pada_aims_at_its_best_zone():
    # a hall on the north part of a west wall: W3-W4 are out of reach, the north-west zone is the best it has
    w = wall("west", 0, 5400, 8000)
    t = main_door_target(HOUSE, w, 5400, 8000)
    assert t is not None and t > 8000 * 2 / 3


# ---------------------------------------------------------------- access between entrance, stairs and private rooms
def test_stairs_reached_only_through_a_bedroom_are_reported():
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("B", "bedroom", 4000, 0, 4000, 4000),
             room("S", "staircase", 8000, 0, 3000, 4000)]
    m = analyse(plan_of(rooms, [("L", "B"), ("B", "S")]))
    assert m.circulation.through_private == ["S"]
    assert any(d.code == "ENTRANCE_STAIR_ACCESS_DISCONNECTED" and d.severity == "major" for d in m.deficiencies)


def test_a_room_entered_through_someone_elses_bedroom_is_reported():
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("B1", "bedroom", 4000, 0, 4000, 4000),
             room("B2", "bedroom", 8000, 0, 4000, 4000)]
    m = analyse(plan_of(rooms, [("L", "B1"), ("B1", "B2")]))
    assert [d.code for d in m.deficiencies if d.code == "ROUTE_THROUGH_PRIVATE_ROOM"] == ["ROUTE_THROUGH_PRIVATE_ROOM"]


def test_an_attached_bathroom_and_a_bedroom_terrace_are_fine():
    bath = room("T", "bathroom", 8000, 0, 2000, 2000).model_copy(update={"attached_to": "B"})
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("B", "bedroom", 4000, 0, 4000, 4000), bath,
             room("X", "terrace", 4000, 4000, 4000, 2000)]
    m = analyse(plan_of(rooms, [("L", "B"), ("B", "T"), ("B", "X")]))
    assert m.circulation.through_private == []
    assert not any(d.code in ("ROUTE_THROUGH_PRIVATE_ROOM", "ENTRANCE_STAIR_ACCESS_DISCONNECTED") for d in m.deficiencies)


def test_generated_options_keep_stairs_and_rooms_off_private_routes(two_floor_outcome):
    for c in two_floor_outcome.candidates:
        assert c.metrics.circulation.through_private == []
        assert not any(d.code in ("ROUTE_THROUGH_PRIVATE_ROOM", "ENTRANCE_STAIR_ACCESS_DISCONNECTED")
                       for d in c.metrics.deficiencies)


def test_a_generated_main_door_on_a_good_pada_is_never_a_violation(two_floor_outcome):
    for c in two_floor_outcome.candidates:
        o = next(o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE")
        if "this door is on one" in o.explanation:
            assert o.outcome == "met" and o not in violations(c.vastu.outcomes)


def test_one_vastu_break_fewer_does_not_lead_with_a_broken_layout(two_floor_outcome):
    from app.domain.metrics import Deficiency
    from app.planning.selection import select_final

    sound, flawed = (c.model_copy(deep=True) for c in two_floor_outcome.candidates[:2])
    sound.vastu.strict = flawed.vastu.strict = True
    sound.vastu.violations = ["Vastu: kitchen in the north-east", "Vastu: stairs in the centre"]
    flawed.vastu.violations = ["Vastu: kitchen in the north-east"]
    flawed.metrics.deficiencies = [Deficiency(code="CIRCULATION_EXCESS", severity="major", message="huge lobby")]
    sound.metrics.deficiencies = []
    flawed.score.total, sound.score.total = 58.0, 72.0
    assert select_final([flawed, sound], 4)[0] is sound
    # without the flaw, the plan with fewer Vastu breaks leads, as before
    flawed.metrics.deficiencies = []
    assert select_final([flawed, sound], 4)[0] is flawed


def test_far_stairs_explain_the_vastu_trade_off(two_floor_outcome):
    from app.planning.selection import stair_conflict_note

    opt, alt = (c.model_copy(deep=True) for c in two_floor_outcome.candidates[:2])
    opt.metrics.entrance.walk_to_stair_m, alt.metrics.entrance.walk_to_stair_m = 18.0, 6.0
    alt.label = "Alternative 1"
    note = stair_conflict_note(opt, [alt])
    assert note is not None and "18 m" in note and "Alternative 1 has them 6 m away" in note
    # stairs already close to the door, or no nearer alternative: nothing to explain
    opt.metrics.entrance.walk_to_stair_m = 5.0
    assert stair_conflict_note(opt, [alt]) is None
    opt.metrics.entrance.walk_to_stair_m = 8.0
    assert stair_conflict_note(opt, [alt]) is None


def test_anchor_estimate_prefers_stairs_off_the_entrance_hall():
    from app.domain.orientation import LocalFrame
    from app.planning.prerank import AnchorEstimator
    from app.planning.topology import auto_room
    from app.planning.tree import Leaf, split

    liv, stair, bed, kit = (auto_room(0, t, t) for t in ("living", "staircase", "bedroom", "kitchen"))
    rooms = {r.id: r for r in (liv, stair, bed, kit)}
    frame = LocalFrame("south", 9000, 15000)
    est = AnchorEstimator(frame, 0, 0, 9000, 15000, Rect(x=0, y=0, w=9000, h=15000), None)
    near = split("v", [Leaf(liv.id), split("u", [Leaf(stair.id), Leaf(kit.id)]), Leaf(bed.id)])
    far = split("v", [Leaf(liv.id), split("u", [Leaf(bed.id), Leaf(kit.id)]), Leaf(stair.id)])
    assert est.estimate(near, rooms) > est.estimate(far, rooms)


# ---------------------------------------------------------------- why a key room missed its zone; anchor conflicts
def _two_anchor_plan(stair_in_sw: bool):
    from app.rules.vastu import evaluate_vastu

    # 12 x 9 m house on a south road: the south-west third is x 0-4 m, y 0-3 m
    master = room("M", "bedroom", 8000, 6000, 4000, 3000).model_copy(update={"is_master": True})  # north-east
    other = room("S", "staircase", 0, 0, 4000, 3000) if stair_in_sw else room("K", "kitchen", 0, 0, 4000, 3000)
    rooms = [room("L", "living", 4000, 0, 4000, 6000), other, master, room("X", "store", 0, 3000, 4000, 6000)]
    return evaluate_vastu(plan_of(rooms, [("L", other.id), ("L", "M"), ("L", "X")]), True, strength="high")


def test_a_key_room_out_of_its_zone_says_what_stands_there():
    rep = _two_anchor_plan(stair_in_sw=False)
    master = next(o for o in rep.outcomes if o.rule_id == "V-MASTER")
    assert master.why_not == "Why not the south-west: the k takes it."
    assert rep.conflicts == []


def test_two_key_rooms_wanting_the_same_corner_are_reported_as_a_conflict():
    rep = _two_anchor_plan(stair_in_sw=True)
    master = next(o for o in rep.outcomes if o.rule_id == "V-MASTER")
    assert "compete for that corner" in master.why_not
    assert rep.conflicts == ["The m and the s both prefer the south-west; the s has it."]


def test_every_unmet_or_partly_met_vastu_placement_is_stated_with_the_plan(two_floor_outcome):
    from app.rules.vastu import grouped, vastu_gaps
    from app.services.serialize import candidate_summary

    for c in two_floor_outcome.candidates:
        gaps = vastu_gaps(c.vastu)
        # a placement repeated on every floor is stated once, "(all floors)"
        placements = grouped(c.vastu.outcomes)
        missed = [o for o in placements if o.outcome == "not_met"]
        partly = [o for o in placements if o.outcome == "partly_met"]
        assert [g["outcome"] for g in gaps] == ["not_met"] * len(missed) + ["partly_met"] * len(partly)
        assert all(g["text"] and "Vastu:" not in g["text"] for g in gaps)
        summary = candidate_summary(c, "p", 1, with_previews=False)["vastu"]
        assert summary["gaps"] == gaps
        assert summary["not_met"] == len(missed) and summary["partly_met"] == len(partly)
