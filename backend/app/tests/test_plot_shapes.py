"""Houses that follow an irregular plot (L, T, U, Z, triangles), and a basement kept only for parking."""
from __future__ import annotations

import pytest

from app.domain.plot_shape import fit_plot
from app.planning.generator import LayoutGenerator
from app.planning.shape import wing_plan
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

FT = 304.8
L_FRONT_CUT = [(0, 0), (25, 0), (25, 20), (40, 20), (40, 40), (0, 40)]  # 1300 sq ft, the road along (0,0)-(25,0)


def fit(points):
    return fit_plot([(x * FT, y * FT) for x, y in points], None)


def test_an_l_shaped_plot_is_covered_exactly():
    f = fit([(0, 0), (40, 0), (40, 20), (25, 20), (25, 40), (0, 40)])
    assert len(f.cuts) == 1
    assert f.house_area_m2 == pytest.approx(f.area_m2, rel=0.01)  # the whole plot, not its largest rectangle
    assert f.house_area_m2 > 1.25 * f.rect.area / 1e6


@pytest.mark.parametrize("points,cuts", [
    ([(10, 0), (30, 0), (30, 20), (40, 20), (40, 40), (0, 40), (0, 20), (10, 20)], 2),  # T
    ([(0, 0), (40, 0), (40, 50), (28, 50), (28, 30), (12, 30), (12, 50), (0, 50)], 1),  # U
    ([(0, 0), (25, 0), (25, 20), (40, 20), (40, 50), (15, 50), (15, 30), (0, 30)], 2),  # Z
])
def test_straight_edged_shapes_are_followed_to_their_edges(points, cuts):
    f = fit(points)
    assert len(f.cuts) == cuts
    assert f.house_area_m2 == pytest.approx(f.area_m2, rel=0.01)


def test_a_triangle_gets_a_wing_but_never_reaches_past_its_edges():
    f = fit([(0, 0), (60, 0), (30, 60)])
    assert f.cuts and f.rect.area / 1e6 < f.house_area_m2 < f.area_m2


def test_the_main_rectangle_and_wings():
    # L: the main rectangle full depth on the left, a wing in front of the cut on the right
    axis, strips = wing_plan((0, 0, 300, 480), [(300, 240, 180, 240)], 480, 480)
    assert axis == "u" and strips[0] == [] and [p[0] for p in strips[1]] == ["wing", "cut"]
    # Z: no single main rectangle with wings beside it (the cut leaves are placed in the trees instead)
    assert wing_plan((0, 0, 250, 300), [(250, 0, 150, 200), (0, 300, 150, 200)], 400, 500) is None


@pytest.fixture(scope="module")
def l_house():
    data = {"plot": {"unit": "ft", "shape": "irregular", "outline": L_FRONT_CUT, "facing": "north", "road_sides": ["north"]},
            "building": {"floors": 2, "parking": False}, "confirmed_assumptions": ["provisional_footprint"],
            "floors": [{"level": 0, "rooms": [{"type": t} for t in ("living", "kitchen", "bedroom", "bathroom")]},
                       {"level": 1, "rooms": [{"type": "bedroom", "count": 2}, {"type": "bathroom"}]}]}
    v = validate_requirements(RequirementsInput.model_validate(data))
    assert v.status == "ok" and v.normalized.footprint_cuts_mm
    return LayoutGenerator(v.normalized, settings(generation_workers=4)).run()


def test_the_house_fills_the_l_shaped_plot(l_house):
    """It used to stand in the plot's largest rectangle, leaving a 15 x 20 ft corner of the plot empty."""
    assert l_house.candidates
    for c in l_house.candidates:
        plot = c.plan.plot
        assert c.validation.valid  # every room inside the plot's real outline (ROOM_OUTSIDE_FOOTPRINT otherwise)
        assert plot.footprint_cuts
        assert plot.built_area_mm2 / 1e6 * 10.7639 == pytest.approx(1300, abs=15)
        assert c.metrics.floors[0].gross_m2 == pytest.approx(plot.built_area_mm2 / 1e6, rel=0.01)


def test_parking_only_basement_needs_no_rooms_of_its_own():
    data = {"plot": {"unit": "ft", "width": 40, "length": 80, "facing": "north", "road_sides": ["north"]},
            "building": {"floors": 2, "basement": True, "basement_level": "below", "basement_use": "parking"},
            "confirmed_assumptions": ["provisional_footprint"],
            "floors": [{"level": -1, "rooms": []},
                       {"level": 0, "rooms": [{"type": t} for t in ("living", "kitchen", "bedroom", "bathroom")]},
                       {"level": 1, "rooms": [{"type": "bedroom", "count": 2}, {"type": "bathroom"}]}]}
    v = validate_requirements(RequirementsInput.model_validate(data))
    assert v.status == "ok", [q.question for q in v.questions]
    below = next(f for f in v.normalized.floors if f.level == -1)
    assert [r.type for r in below.rooms if r.type != "staircase"] and all(
        r.type in ("parking", "staircase", "lobby") for r in below.rooms)
