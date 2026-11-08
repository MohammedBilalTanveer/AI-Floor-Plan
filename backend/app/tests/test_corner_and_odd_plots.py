"""Corner plots (a side door on the second road) and irregular plots (the house in the largest rectangle that
fits inside the plot after setbacks)."""
import pytest

from app.domain.plot_shape import buildable, fit_plot, largest_rectangle, outline_polygon
from app.drawing.primitives import PolygonP, TextP, build_drawing
from app.services.requirements import validate_requirements

from .conftest import generate, make_input

FT = 304.8
P2 = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
      {"type": "bedroom"}, {"type": "bathroom"}]
L_SHAPE = [[0, 0], [40, 0], [40, 35], [25, 35], [25, 60], [0, 60]]  # ft, notch at the rear right


# ---------------------------------------------------------------- corner plots
def corner(side_door=True, **plot):
    return make_input(plot={"width": 40, "length": 50, "unit": "ft", **plot}, building={"floors": 1, "side_entrance": side_door},
                      floors=[{"level": 0, "rooms": P2}])


def test_a_corner_plot_has_one_entrance_unless_a_side_door_is_asked_for():
    plain = validate_requirements(corner(side_door=None, facing="east", road_sides=["east", "north"]))
    assert plain.normalized.side_entrances == []
    assert "one entrance" in next(f.message for f in plain.findings if f.code == "CORNER_PLOT")
    asked = validate_requirements(corner(facing="east", road_sides=["east", "north"]))
    assert asked.normalized.side_entrances == ["north"]
    assert "side door is planned on the north road" in next(f.message for f in asked.findings if f.code == "CORNER_PLOT")


def test_vastu_picks_the_main_road_when_none_is_given():
    v = validate_requirements(corner(facing=None, road_sides=["south", "west"]))  # Vastu is on in make_input
    assert v.status == "ok" and v.normalized.facing == "west" and v.normalized.side_entrances == ["south"]
    assert any(a.id == "facing_from_vastu" for a in v.assumptions)


@pytest.fixture(scope="module")
def corner_plan():
    out = generate(corner(facing="east", road_sides=["east", "north"]))
    return next(c.plan for c in out.candidates if any(o.kind == "side_door" for o in c.plan.floors[0].openings))


def test_side_entrance_is_drawn_and_listed(corner_plan):
    g = corner_plan.floors[0]
    walls = {w.id: w for w in g.walls}
    assert [walls[o.wall_id].exterior_direction for o in g.openings if o.kind == "side_door"] == ["north"]
    texts = [p.text for p in build_drawing(corner_plan, g).prims if isinstance(p, TextP)]
    assert "MAIN ENTRANCE" in texts and "SIDE ENTRANCE" in texts


# ---------------------------------------------------------------- irregular plots
def test_largest_rectangle_in_an_l_shape_and_a_trapezoid():
    poly, _ = outline_polygon([(x * FT, y * FT) for x, y in L_SHAPE])
    r = largest_rectangle(poly)
    assert r.w * r.h == pytest.approx(25 * 60 * FT * FT, rel=0.02) and r.x == pytest.approx(0, abs=60)
    trap, _ = outline_polygon([(0, 0), (30 * FT, 0), (40 * FT, 50 * FT), (0, 50 * FT)])
    r = largest_rectangle(trap)
    assert r.w == pytest.approx(30 * FT, rel=0.02) and r.h == pytest.approx(50 * FT, rel=0.02)
    assert outline_polygon([(0, 0), (10, 10), (10, 0), (0, 10)]) is None  # edges cross


def test_setbacks_come_off_the_shape():
    poly, _ = outline_polygon([(x * FT, y * FT) for x, y in L_SHAPE])
    region = buildable(poly, 40 * FT, 60 * FT, {"front": 5 * FT, "rear": 3 * FT, "left": 3 * FT, "right": 3 * FT})
    minx, miny, maxx, maxy = region.bounds
    assert miny == pytest.approx(5 * FT) and minx == pytest.approx(3 * FT) and maxy == pytest.approx(57 * FT)
    fit = fit_plot([(x * FT, y * FT) for x, y in L_SHAPE], {"front": 5 * FT, "rear": 3 * FT, "left": 3 * FT, "right": 3 * FT})
    assert fit.rect.w == pytest.approx(19 * FT, rel=0.03) and fit.rect.h == pytest.approx(52 * FT, rel=0.03)
    # the house follows the L instead of standing in that rectangle alone
    assert fit.cuts and fit.house_area_m2 > 1.2 * fit.rect.area / 1e6


def irregular(outline, **plot):
    return make_input(plot={"unit": "ft", "facing": "east", "shape": "irregular", "outline": outline, **plot},
                      floors=[{"level": 0, "rooms": P2}])


def test_irregular_plot_is_validated_from_its_corners():
    v = validate_requirements(irregular(L_SHAPE))
    assert v.status == "ok"
    n = v.normalized
    assert n.frontage_mm == pytest.approx(40 * FT) and n.depth_mm == pytest.approx(60 * FT)
    assert n.plot_outline_mm and n.footprint_cuts_mm  # the house follows the L ...
    assert n.rect_setbacks_mm["right"] == pytest.approx(15 * FT, rel=0.02)  # ... or, failing that, its largest rectangle
    assert any(a.id == "irregular_plot" for a in v.assumptions)
    missing = validate_requirements(make_input(plot={"unit": "ft", "facing": "east", "shape": "irregular"}))
    assert [q.id for q in missing.questions] == ["plot.outline"]
    crossed = validate_requirements(irregular([[0, 0], [30, 30], [30, 0], [0, 30]]))
    assert any(f.code == "PLOT_OUTLINE_INVALID" for f in crossed.findings)
    area = validate_requirements(irregular(L_SHAPE, stated_area=2025))  # 40x35 + 25x25
    assert not any(f.code == "AREA_DIMENSION_MISMATCH" for f in area.findings)


def test_irregular_plot_is_planned_inside_its_outline():
    out = generate(irregular(L_SHAPE))
    assert out.candidates
    plan = out.candidates[0].plan
    assert out.candidates[0].validation.valid and plan.plot.outline_mm and len(plan.plot.outline_mm) == 6
    poly, _ = outline_polygon(plan.plot.outline_mm)
    from shapely.geometry import Polygon

    assert poly.buffer(1).contains(Polygon(plan.plot.footprint_ring()))  # the house (its L shape) sits inside the plot
    d = build_drawing(plan, plan.floors[0])
    outline = next(p for p in d.prims if isinstance(p, PolygonP) and p.layer == "PLOT")
    assert len(outline.rings[0]) == 7  # six corners, closed
    assert any(isinstance(p, PolygonP) and p.layer == "SETBACK" for p in d.prims)
