"""Sun path (planning/sun.py) and the "sun" score component: the NOAA position, the hours of sun a wall gets, and the
rating of rooms by their windows (information beside the score)."""
from __future__ import annotations

from datetime import datetime

from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan, FloorPlan, Opening, PlotGeometry, RoomGeometry, RoomSpecSnapshot, WallSegment
from app.planning import scoring
from app.planning import sun
from app.planning.scoring import sun_path
from app.tests.conftest import generate, make_input

SPEC = RoomSpecSnapshot(min_short_mm=2700, min_long_mm=3000, min_area_m2=9.5, target_area_m2=11.5, max_aspect=1.8, exterior="hard")


# ------------------------------------------------------------------------------------------ the sun's position
def test_solar_noon_altitude_and_azimuth_at_hyderabad():
    # at 17.4 N the sun at solar noon stands at 90 - 17.4 + declination: 72 on 21 Mar, 49 on 21 Dec, 83 on 21 Jun
    lat, lon = 17.4, 78.5
    for (m, d), alt in (((3, 21), 72.6), ((12, 21), 49.2), ((6, 21), 83.0)):
        best = max((sun.solar_position(lat, lon, datetime(2026, m, d, h, mi)) for h in (11, 12, 13) for mi in range(0, 60, 5)),
                   key=lambda p: p[1])
        assert abs(best[1] - alt) < 1.5, (m, d, best)
    az_dec, _ = sun.solar_position(lat, lon, datetime(2026, 12, 21, 12, 25))
    assert 170 < az_dec < 190  # due south at noon in winter
    az_am, alt_am = sun.solar_position(lat, lon, datetime(2026, 3, 21, 8, 0))
    assert 80 < az_am < 120 and alt_am > 15  # east in the morning
    az_pm, _ = sun.solar_position(lat, lon, datetime(2026, 3, 21, 16, 0))
    assert 240 < az_pm < 290  # west in the afternoon


def test_times_are_indian_standard_time_not_the_servers():
    # the same wall-clock time gives the same sun whatever the machine's zone (the function reads no zone at all)
    a = sun.solar_position(17.4, 78.5, datetime(2026, 6, 21, 15, 0))
    b = sun.solar_position(17.4, 78.5, datetime(2026, 6, 21, 15, 0))
    assert a == b
    # 6:00 IST on 21 Dec is before sunrise at Hyderabad, 7:30 IST is after it
    assert sun.solar_position(17.4, 78.5, datetime(2026, 12, 21, 6, 0))[1] < 0
    assert sun.solar_position(17.4, 78.5, datetime(2026, 12, 21, 7, 30))[1] > 5


def test_wall_exposure_east_gets_the_morning_and_west_the_afternoon():
    east, west = sun.wall_exposure("east"), sun.wall_exposure("west")
    assert east.mean_morning >= 2.5 and west.mean_morning == 0
    assert west.june_afternoon >= 3 and east.june_afternoon == 0
    assert sun.wall_exposure("south").mean_morning < east.mean_morning


# ------------------------------------------------------------------------------------------- rooms by their windows
def _bedroom_plan(direction: str, room_type: str = "bedroom") -> BuildingPlan:
    r = Rect(x=0, y=0, w=3500, h=3500)
    room = RoomGeometry(id="R", type=room_type, name="Bedroom 1", level=0, rect=r, clear=r, clear_area_m2=12.25, spec=SPEC)
    wall = WallSegment(id="W", kind="exterior", orientation="v", line=0, start=0, end=3500, thickness=230, rect=r, rooms=["R"],
                       exterior_direction=direction)  # type: ignore[arg-type]
    win = Opening(id="O", kind="window", wall_id="W", orientation="v", rooms=["R"], center=(0, 1750), width=1200)
    fl = FloorPlan(level=0, name="Ground Floor", rooms=[room], walls=[wall], openings=[win])
    fp = Rect(x=0, y=0, w=12000, h=9000)
    plot = PlotGeometry(width_x_mm=12000, depth_y_mm=9000, frontage_mm=12000, depth_mm=9000, road_side="south", facing="south",
                        road_sides=["south"], footprint=fp, original_unit="m")
    return BuildingPlan(id="p", plot=plot, floors=[fl], display_unit="m")


def test_a_bedroom_with_only_an_east_window_scores_higher_than_one_with_only_a_west_window():
    east, west = sun_path(_bedroom_plan("east")), sun_path(_bedroom_plan("west"))
    assert east is not None and west is not None
    assert east[0] > west[0]
    assert east[0] == 100.0 and west[0] == 0.0
    assert "morning sun" in east[1] and "June afternoon sun" in west[1]
    # south and north sit between them
    assert west[0] < sun_path(_bedroom_plan("north"))[0] < sun_path(_bedroom_plan("south"))[0] < east[0]


def test_explanation_names_the_assumed_location_and_the_time_zone():
    _, text = sun_path(_bedroom_plan("east"))
    assert "17.4 N" in text and "no location" in text and "IST" in text


def test_a_plan_without_a_window_on_an_outside_wall_has_no_sun_rating():
    plan = _bedroom_plan("east")
    plan.floors[0].openings.clear()
    assert sun_path(plan) is None


# ----------------------------------------------------------------------------------------------- the score panel
def test_the_component_is_listed_and_the_default_weight_is_recorded():
    out = generate(make_input())
    c = out.candidates[0]
    comp = next((x for x in c.score.components if x.key == "sun"), None)
    assert comp is not None and 0 <= comp.score <= 100 and comp.weight == scoring.SUN_WEIGHT
    assert "17.4 N" in comp.explanation


def test_with_a_zero_weight_the_component_is_information_only(monkeypatch):
    out = generate(make_input())
    c = out.candidates[0]
    prefs = make_input().preferences
    monkeypatch.setattr(scoring, "SUN_WEIGHT", 0.0)
    monkeypatch.setattr(scoring, "EGRESS_WEIGHT", 0.0)
    monkeypatch.setattr(scoring, "STRUCTURE_WEIGHT", 0.0)
    off = scoring.score_candidate(c.plan, c.validation, c.vastu, prefs)
    comp = next(x for x in off.components if x.key == "sun")
    assert comp.weight == 0 and comp.explanation.startswith("For information, not part of the total.")
    # the total is what it is without the component
    no_analyses = scoring.score_candidate(c.plan, c.validation, c.vastu, prefs, analyses=False)
    assert off.total == no_analyses.total and off.functional == no_analyses.functional
    assert all(x.key != "sun" for x in no_analyses.components)


def test_the_analyses_are_information_only_by_default():
    """sun, egress and structure are listed with the score but are not in the total: a weight above 0 changed which
    option came first (and its Vastu) in the scenario matrix, as the realism score did."""
    assert scoring.SUN_WEIGHT == scoring.EGRESS_WEIGHT == scoring.STRUCTURE_WEIGHT == 0.0
    out = generate(make_input())
    c = out.candidates[0]
    prefs = make_input().preferences
    full = scoring.score_candidate(c.plan, c.validation, c.vastu, prefs)
    bare = scoring.score_candidate(c.plan, c.validation, c.vastu, prefs, analyses=False)
    assert {"sun", "egress", "structure"} <= {x.key for x in full.components}
    assert all(x.weight == 0 and x.explanation.startswith("For information") for x in full.components
               if x.key in ("sun", "egress", "structure"))
    assert full.total == bare.total == c.score.total and full.functional == bare.functional
