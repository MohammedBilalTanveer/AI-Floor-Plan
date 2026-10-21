import math

from hypothesis import given, settings
from hypothesis import strategies as st

from app.domain.geometry import Rect
from app.domain.orientation import LocalFrame, zone_area_shares, zone_of_point
from app.domain.units import area_to_m2, format_area, format_length, from_mm, to_mm


def test_conversions():
    assert to_mm(30, "ft") == 9144.0
    assert to_mm(1, "m") == 1000.0
    assert math.isclose(area_to_m2(1200, "ft"), 111.48, rel_tol=1e-3)


def test_format_length():
    assert format_length(3048, "ft") == "10'-0\""
    assert format_length(3200.4, "ft") == "10'-6\""
    assert format_length(3175, "ft") == "10'-5\""
    assert format_length(3187.7, "ft") == "10'-5½\""
    assert format_length(3050, "m") == "3.05"
    assert format_area(10.0, "m") == "10.0 m²"


@given(st.floats(min_value=0.01, max_value=5000, allow_nan=False), st.sampled_from(["ft", "m"]))
def test_unit_round_trip(v, unit):
    assert math.isclose(from_mm(to_mm(v, unit), unit), v, rel_tol=1e-12)


def test_road_frames_map_front_to_road():
    F, D = 9144.0, 12192.0
    for road, (x, y) in {"south": (F / 2, 0), "north": (F / 2, D), "east": (D, F / 2), "west": (0, F / 2)}.items():
        fr = LocalFrame(road, F, D)
        wx, wy = fr.to_world_point(F / 2, 0)  # middle of the road edge
        assert math.isclose(wx, x) and math.isclose(wy, y), road
        assert fr.world_direction("front") == road


@settings(max_examples=60)
@given(st.sampled_from(["north", "south", "east", "west"]),
       st.floats(1000, 30000), st.floats(1000, 30000), st.floats(0, 1), st.floats(0, 1), st.floats(0.01, 1), st.floats(0.01, 1))
def test_rect_transform_preserves_area_and_bounds(road, F, D, fx, fy, fw, fh):
    fr = LocalFrame(road, F, D)
    x, y = fx * F * 0.9, fy * D * 0.9
    r = Rect(x=x, y=y, w=(F - x) * fw, h=(D - y) * fh)
    w = fr.to_world_rect(r)
    assert math.isclose(w.area, r.area, rel_tol=1e-9, abs_tol=1e-6)
    W, H = fr.world_size
    assert Rect(x=0, y=0, w=W, h=H).contains(w)


def test_zones():
    assert zone_of_point(1, 1, 9, 9) == "SW"
    assert zone_of_point(8, 8, 9, 9) == "NE"
    assert zone_of_point(4.5, 4.5, 9, 9) == "C"
    shares = zone_area_shares(Rect(x=0, y=0, w=9, h=3), 9, 9)
    assert set(shares) == {"SW", "S", "SE"} and math.isclose(sum(shares.values()), 1.0)
