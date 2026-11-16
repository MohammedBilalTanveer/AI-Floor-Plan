"""Indicative structural grid (planning/structure.py): columns at wall crossings, extra columns on long spans, stacking
between floors, the "structure" score component and the STRUCTURE drawing layer (off by default)."""
from __future__ import annotations

from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan, FloorPlan, PlotGeometry, WallSegment
from app.drawing.primitives import DrawOptions, build_drawing
from app.planning import scoring, structure
from app.tests.conftest import generate, make_input


def wall(i: int, orient: str, line: float, a: float, b: float) -> WallSegment:
    r = Rect(x=a, y=line, w=b - a, h=230) if orient == "h" else Rect(x=line, y=a, w=230, h=b - a)
    return WallSegment(id=f"W{i}", kind="interior", orientation=orient, line=line, start=a, end=b, thickness=230, rect=r,  # type: ignore[arg-type]
                       rooms=[])


def floor(level: int, width: float, mid: float, depth: float = 4000.0) -> FloorPlan:
    """A rectangle `width` x `depth` mm with one cross wall at x = mid."""
    walls = [wall(1, "h", 0, 0, width), wall(2, "h", depth, 0, width), wall(3, "v", 0, 0, depth), wall(4, "v", width, 0, depth),
             wall(5, "v", mid, 0, depth)]
    return FloorPlan(level=level, name=f"F{level}", rooms=[], walls=walls)


def building(floors: list[FloorPlan]) -> BuildingPlan:
    fp = Rect(x=0, y=0, w=20000, h=9000)
    plot = PlotGeometry(width_x_mm=20000, depth_y_mm=9000, frontage_mm=20000, depth_mm=9000, road_side="south", facing="south",
                        road_sides=["south"], footprint=fp, original_unit="m")
    return BuildingPlan(id="p", plot=plot, floors=floors, display_unit="m")


def test_columns_at_wall_crossings_and_ends():
    fs = structure.floor_structure(floor(0, 9000, 4500))
    got = {(c.x, c.y) for c in fs.columns}
    assert got == {(0, 0), (4500, 0), (9000, 0), (0, 4000), (4500, 4000), (9000, 4000)}
    assert not any(c.added for c in fs.columns) and max(fs.spans_mm) <= structure.SPAN_MAX_MM


def test_long_walls_get_columns_so_no_span_is_over_4_5_m():
    fs = structure.floor_structure(floor(0, 12000, 6000))
    assert sum(1 for c in fs.columns if c.added) == 4  # one in the middle of each of the four 6 m spans
    assert max(fs.spans_mm) == 6000  # the natural spans are reported before the extra columns
    xs = sorted(c.x for c in fs.columns if c.y == 0)
    assert all(b - a <= structure.SPAN_MAX_MM for a, b in zip(xs, xs[1:]))
    # a very long wall gets as many as it needs
    xs = sorted(c.x for c in structure.floor_structure(floor(0, 20000, 10000)).columns if c.y == 0)
    assert len(xs) == 7 and all(b - a <= structure.SPAN_MAX_MM for a, b in zip(xs, xs[1:]))


def test_columns_stack_when_the_same_walls_are_above():
    rep = structure.analyse_structure(building([floor(0, 9000, 4500), floor(1, 9000, 4500)]))
    assert rep.stack_checked == 6 and rep.stacked == 6
    # an upper cross wall 500 mm off: its two columns and the two extra ones on its 5 m spans have none below, the four
    # corners do
    rep = structure.analyse_structure(building([floor(0, 9000, 4500), floor(1, 9000, 4000)]))
    assert rep.stack_checked == 8 and rep.stacked == 4
    # within 100 mm still stacks
    rep = structure.analyse_structure(building([floor(0, 9000, 4500), floor(1, 9000, 4450)]))
    assert rep.stacked == 6


def test_score_is_lower_for_long_spans_and_for_columns_that_do_not_stack():
    good = scoring.structure_score(building([floor(0, 9000, 4500), floor(1, 9000, 4500)]))
    long_ = scoring.structure_score(building([floor(0, 12000, 6000)]))
    off = scoring.structure_score(building([floor(0, 9000, 4500), floor(1, 9000, 4000)]))
    assert good is not None and long_ is not None and off is not None
    assert good[0] == 100.0 and long_[0] < 50 and 50 < off[0] < 70  # 3 of 7 spans short enough / 5 of 7 and 4 of 8 stack
    assert "Indicative only" in good[1] and "4 more along long walls" in long_[1]
    assert scoring.structure_score(building([FloorPlan(level=0, name="G", rooms=[])])) is None


def test_generated_plans_have_the_component_with_its_explanation(two_floor_outcome):
    for c in [*generate(make_input()).candidates[:2], *two_floor_outcome.candidates[:2]]:
        comp = next(x for x in c.score.components if x.key == "structure")
        assert 0 <= comp.score <= 100 and comp.weight == scoring.STRUCTURE_WEIGHT and "not a structural design" in comp.explanation
    comp = next(x for x in two_floor_outcome.candidates[0].score.components if x.key == "structure")
    assert "upper floors" in comp.explanation


def test_structure_layer_is_drawn_only_when_asked_for():
    plan = generate(make_input()).candidates[0].plan
    fl = plan.floors[0]
    assert not any(p.layer == "STRUCTURE" for p in build_drawing(plan, fl).prims)
    cols = [p for p in build_drawing(plan, fl, DrawOptions(structure=True)).prims if p.layer == "STRUCTURE"]
    assert len(cols) == len(structure.floor_structure(fl).columns) >= 4
