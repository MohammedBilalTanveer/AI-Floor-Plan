"""Egress (planning/egress.py): the walk from each room to the way out, the "egress" score component and the
LONG_EGRESS validator warning (a warning, never a fail)."""
from __future__ import annotations

from app.domain.geometry import Rect
from app.domain.plan import (
    AccessEdge,
    BuildingPlan,
    FloorPlan,
    Opening,
    PlotGeometry,
    RoomGeometry,
    RoomSpecSnapshot,
)
from app.planning import egress, scoring
from app.tests.conftest import generate, make_input

SPEC = RoomSpecSnapshot(min_short_mm=1000, min_long_mm=1000, min_area_m2=1.0, target_area_m2=2.5, max_aspect=12.0, exterior="none")


def room(rid: str, typ: str, x: float, y: float, w: float, h: float, level: int = 0) -> RoomGeometry:
    r = Rect(x=x, y=y, w=w, h=h)
    return RoomGeometry(id=rid, type=typ, name=rid, level=level, rect=r, clear=r, clear_area_m2=w * h / 1e6, spec=SPEC)


def door(oid: str, x: float, y: float, rooms: list[str], kind: str = "door") -> Opening:
    return Opening(id=oid, kind=kind, wall_id="W", orientation="v", rooms=rooms, center=(x, y), width=900)  # type: ignore[arg-type]


def building(floors: list[FloorPlan]) -> BuildingPlan:
    fp = Rect(x=0, y=0, w=30000, h=9000)
    plot = PlotGeometry(width_x_mm=30000, depth_y_mm=9000, frontage_mm=30000, depth_mm=9000, road_side="south", facing="south",
                        road_sides=["south"], footprint=fp, original_unit="m")
    return BuildingPlan(id="p", plot=plot, floors=floors, display_unit="m")


def floor(level, rooms, doors, edges, exit_room="L") -> FloorPlan:
    return FloorPlan(level=level, name="Ground Floor" if level == 0 else f"Floor {level}", rooms=rooms, openings=doors,
                     access=[AccessEdge(a=a, b=b, opening_id=o) for a, b, o in edges], entrance_room_id=exit_room)


def long_passage_plan() -> BuildingPlan:
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("P", "passage", 4000, 0, 10000, 1000),
             room("B", "bedroom", 14000, 0, 3500, 3500)]
    doors = [door("m", 0, 2000, ["L"], "main_door"), door("d1", 4000, 500, ["L", "P"]), door("d2", 14000, 500, ["P", "B"])]
    return building([floor(0, rooms, doors, [("L", "P", "d1"), ("P", "B", "d2")])])


def compact_plan() -> BuildingPlan:
    rooms = [room("L", "living", 0, 0, 4000, 4000), room("K", "kitchen", 4000, 0, 3000, 3000),
             room("B", "bedroom", 0, 4000, 3500, 3500), room("T", "bathroom", 3500, 4000, 1800, 2500)]
    doors = [door("m", 0, 2000, ["L"], "main_door"), door("d1", 4000, 1500, ["L", "K"]), door("d2", 1750, 4000, ["L", "B"]),
             door("d3", 3500, 4800, ["B", "T"])]
    return building([floor(0, rooms, doors, [("L", "K", "d1"), ("L", "B", "d2"), ("B", "T", "d3")])])


def test_a_bedroom_at_the_end_of_a_10_m_passage_is_flagged():
    rep = egress.analyse_egress(long_passage_plan())
    bed = next(r for r in rep.rooms if r.room_id == "B")
    assert bed.single_exit and bed.travel_m > egress.MAX_TRAVEL_M and bed.flagged
    assert 16 < bed.travel_m < 17.5  # 2.2 m to its door, 10 m of passage, 4.3 m to the main door
    assert bed.doors == 2
    assert [d.room_id for d in rep.dead_ends] == ["P"] and rep.dead_ends[0].length_m == 10.0


def test_a_compact_home_is_not_flagged():
    rep = egress.analyse_egress(compact_plan())
    assert rep.rooms and not rep.flagged and not rep.dead_ends
    assert max(r.travel_m for r in rep.rooms) < 10


def test_a_second_way_out_clears_the_flag():
    plan = long_passage_plan()
    fl = plan.floors[0]
    fl.openings.append(door("s", 17500, 1750, ["B"], "side_door"))  # an outside door in the bedroom itself
    rep = egress.analyse_egress(plan)
    assert all(r.room_id != "B" for r in rep.rooms)  # the room with an exit is at the exit
    assert rep.dead_ends == []  # the passage now has a way out at each end
    # a loop back to the living room gives the passage a second way out and a shorter walk (the bedroom still has one door)
    plan = long_passage_plan()
    plan.floors[0].openings.append(door("d3", 13000, 1000, ["P", "L"]))
    plan.floors[0].access.append(AccessEdge(a="P", b="L", opening_id="d3"))
    rep = egress.analyse_egress(plan)
    assert rep.dead_ends == []


def test_upper_floor_walks_to_the_staircase():
    rooms = [room("S", "staircase", 0, 0, 2000, 4000, 1), room("P", "passage", 2000, 0, 12000, 1000, 1),
             room("B", "bedroom", 14000, 0, 3500, 3500, 1)]
    doors = [door("d1", 2000, 500, ["S", "P"]), door("d2", 14000, 500, ["P", "B"])]
    rep = egress.analyse_egress(building([floor(1, rooms, doors, [("S", "P", "d1"), ("P", "B", "d2")], "S")]))
    bed = next(r for r in rep.rooms if r.room_id == "B")
    assert bed.level == 1 and bed.single_exit and 14 < bed.travel_m < 15  # 2.2 m + 12 m of passage
    assert not any(r.room_id == "S" for r in rep.rooms)


def test_floors_without_doors_or_exit_have_nothing_to_report():
    rep = egress.analyse_egress(building([FloorPlan(level=0, name="Ground Floor", rooms=[room("X", "parking", 0, 0, 3000, 5000)])]))
    assert rep.rooms == [] and rep.dead_ends == []


# ------------------------------------------------------------------------------------------- score and validator
def test_component_scores_a_long_route_lower_with_an_explanation():
    ok, bad = scoring.egress_score(compact_plan()), scoring.egress_score(long_passage_plan())
    assert ok is not None and bad is not None
    assert ok[0] == 100.0 and bad[0] < ok[0] - 20
    assert "B" in bad[1] and "one way out" in bad[1] and "15 m" in bad[1]


def test_long_egress_is_a_warning_never_a_fail():
    from app.validation.validator import validate_plan

    report = validate_plan(long_passage_plan())
    found = [f for f in report.findings if f.code == "LONG_EGRESS"]
    assert found and all(f.severity == "warning" for f in found)
    assert "B" in found[0].message
    assert not [f for f in validate_plan(compact_plan()).findings if f.code == "LONG_EGRESS"]


def test_generated_homes_have_the_component_and_no_failing_egress(two_floor_outcome):
    for c in [*generate(make_input()).candidates[:2], *two_floor_outcome.candidates[:2]]:
        comp = next(x for x in c.score.components if x.key == "egress")
        assert 0 <= comp.score <= 100 and "route" in comp.explanation
        assert not [f for f in c.validation.findings if f.code == "LONG_EGRESS" and f.severity != "warning"]
