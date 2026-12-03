"""The optional ``vastu-detailed`` profile: common rules plus open centre, stair turn, openings, mass balance, open space."""
import pytest

from app.domain.geometry import Rect
from app.domain.plan import (BuildingPlan, FloorPlan, Opening, PlotGeometry, RoomGeometry, RoomSpecSnapshot, StairGeometry,
                             WallSegment)
from app.planning.assemble import stair_geometry
from app.rules import vastu_detailed as VD
from app.rules.vastu import available_profiles, evaluate_vastu, load_profile, steered_rules
from app.domain.plan import WallSpec

SPEC = RoomSpecSnapshot(min_short_mm=1000, min_long_mm=1000, min_area_m2=1, target_area_m2=9, max_aspect=5, exterior="none")
CELL = 3000.0
# 3 x 3 cells, row 0 = south; names by position: SW S SE / W C E / NW N NE
GRID = [["SW", "S", "SE"], ["W", "C", "E"], ["NW", "N", "NE"]]


def plot(setbacks=None, footprint=None, w=9000.0, d=9000.0, provisional=False) -> PlotGeometry:
    return PlotGeometry(width_x_mm=w, depth_y_mm=d, frontage_mm=w, depth_mm=d, road_side="south", facing="south",
                        road_sides=["south"], footprint=footprint or Rect(x=0, y=0, w=w, h=d), setbacks_mm=setbacks,
                        footprint_provisional=provisional, original_unit="ft")


def room(zone: str, rtype: str, is_master: bool = False) -> RoomGeometry:
    r = [(i, j) for j in range(3) for i in range(3) if GRID[j][i] == zone][0]
    rect = Rect(x=r[0] * CELL, y=r[1] * CELL, w=CELL, h=CELL)
    return RoomGeometry(id=f"{rtype}_{zone}", type=rtype, name=f"{rtype.title()} {zone}", level=0, rect=rect, clear=rect,
                        clear_area_m2=9.0, is_master=is_master, spec=SPEC)


def house(types: dict[str, str], **kw) -> BuildingPlan:
    rooms = [room(z, t, is_master=(t == "bedroom" and z == "SW")) for z, t in types.items()]
    fl = FloorPlan(level=0, name="Ground Floor", rooms=rooms, **kw)
    return BuildingPlan(id="t", plot=plot(), floors=[fl], display_unit="ft")


FILL = {"SW": "bedroom", "S": "bedroom", "SE": "kitchen", "W": "bedroom", "C": "living", "E": "living", "NW": "bathroom",
        "N": "living", "NE": "pooja"}


def outcome(plan: BuildingPlan, rule_id: str):
    rep = evaluate_vastu(plan, True, "vastu-detailed", "high")
    return next((o for o in rep.outcomes if o.rule_id == rule_id), None)


# ------------------------------------------------------------------------------------------------ the profile
def test_the_profile_holds_every_common_rule_and_the_new_ones_and_common_is_untouched():
    common, detailed = load_profile("vastu-common"), load_profile("vastu-detailed")
    assert [r["id"] for r in detailed["rules"][:len(common["rules"])]] == [r["id"] for r in common["rules"]]
    assert detailed["rules"][:len(common["rules"])] == common["rules"]
    ids = [r["id"] for r in detailed["rules"]]
    assert len(ids) == len(set(ids))
    assert {"V-BRAHMA-OPEN", "V-STAIR-TURN", "V-OPENINGS", "V-MASS", "V-OPEN-SPACE"} <= set(ids)
    assert detailed["entrance_padas"] == common["entrance_padas"] and detailed["grading"] == common["grading"]
    assert common["version"] == "1.3.0" and not any(r["applies_to"] in ("centre_open", "mass_balance") for r in common["rules"])
    assert {p["id"] for p in available_profiles()} == {"vastu-common", "vastu-detailed", "vastu-planwright-priority"}


def test_focus_weights_do_not_leak_between_profiles():
    boosted = load_profile("vastu-detailed+kitchen")
    plain = load_profile("vastu-common")
    assert next(r for r in boosted["rules"] if r["applies_to"] == "kitchen")["weight"] == 2 * next(
        r for r in plain["rules"] if r["applies_to"] == "kitchen")["weight"]
    assert next(r for r in load_profile("vastu-common")["rules"] if r["applies_to"] == "kitchen")["weight"] == 3


def test_the_common_profile_grades_no_new_rule_and_the_detailed_one_keeps_its_common_score():
    plan = house(FILL)
    common = evaluate_vastu(plan, True, "vastu-common", "high")
    assert not {o.rule_id for o in common.outcomes} & {"V-BRAHMA-OPEN", "V-STAIR-TURN", "V-OPENINGS", "V-MASS", "V-OPEN-SPACE"}
    detailed = evaluate_vastu(plan, True, "vastu-detailed", "high")
    old = [o for o in detailed.outcomes if o.rule_id in {r["id"] for r in load_profile("vastu-common")["rules"]}]
    assert [(o.rule_id, o.outcome, o.credit) for o in old] == [(o.rule_id, o.outcome, o.credit) for o in common.outcomes]
    assert detailed.violations == common.violations  # the new rules are never strict breaks


# ------------------------------------------------------------------------------------------------ 8.1 open centre
def test_a_living_room_in_the_centre_is_open_and_a_bedroom_is_not():
    met = outcome(house({**FILL, "C": "living"}), "V-BRAHMA-OPEN")
    assert met.outcome == "met" and met.credit == 1.0
    bad = outcome(house({**FILL, "C": "bedroom"}), "V-BRAHMA-OPEN")
    assert bad.outcome == "not_met" and bad.credit == 0.0
    assert "bedroom c" in bad.why_not and bad.room_ids == ["bedroom_C"]
    # the toilet-free centre rule is separate: a bedroom there is fine for it, a bath is not
    assert outcome(house({**FILL, "C": "bathroom"}), "V-CENTRE").outcome == "not_met"


def test_centre_openness_thresholds():
    centre = Rect(x=0, y=0, w=1000, h=1000)
    items = [("living", Rect(x=0, y=0, w=650, h=1000)), ("bedroom", Rect(x=650, y=0, w=350, h=1000))]
    assert VD.centre_open_share(items, centre, ["living"]) == pytest.approx(0.65)
    items = [("living", Rect(x=0, y=0, w=400, h=1000)), ("bedroom", Rect(x=400, y=0, w=600, h=1000))]
    assert VD.centre_open_share(items, centre, ["living"]) == pytest.approx(0.4)  # partly (>= 0.35, < 0.6)
    assert VD.graded_credit(0.6, 0.6, 0.35) == 1.0 and VD.graded_credit(0.35, 0.6, 0.35) == 0.5
    assert VD.graded_credit(0.0, 0.6, 0.35) == 0.0 and 0.5 < VD.graded_credit(0.5, 0.6, 0.35) < 1.0


# ------------------------------------------------------------------------------------------------ 8.2 stair turn
@pytest.mark.parametrize("axis,start,side,clockwise", [
    ("y", "low", "low", True), ("y", "low", "high", False), ("y", "high", "high", True), ("y", "high", "low", False),
    ("x", "low", "high", True), ("x", "low", "low", False), ("x", "high", "low", True), ("x", "high", "high", False)])
def test_stair_turn_direction(axis, start, side, clockwise):
    assert VD.ascent_is_clockwise(axis, start, side) is clockwise
    assert VD.clockwise_first_side(axis, start) in ("low", "high")
    assert VD.ascent_is_clockwise(axis, start, VD.clockwise_first_side(axis, start))


def test_turn_words_name_the_directions():
    assert VD.turn_words("y", "low", "low") == "the first flight climbs toward the north and the stair turns right, to the east"
    assert "left" in VD.turn_words("y", "low", "high") and "west" in VD.turn_words("y", "low", "high")


def stair_floor(axis, start, side) -> FloorPlan:
    well = Rect(x=0, y=0, w=3000, h=3000)
    st = StairGeometry(room_id="stair_SW", rect=well, axis=axis, flight_width=900, landing_depth=900, risers=18, riser_mm=166,
                       tread_mm=250, treads_per_flight=8, start_end=start, first_flight_side=side, connects=[0, 1],
                       goes_up=True, goes_down=False)
    return FloorPlan(level=0, name="Ground Floor", rooms=[room("SW", "staircase")], stair=st)


def test_the_stair_turn_rule_grades_the_lowest_floor_and_skips_houses_without_stairs():
    for axis, start, side, cw in [("y", "low", "low", True), ("y", "low", "high", False), ("x", "low", "high", True)]:
        plan = BuildingPlan(id="t", plot=plot(), floors=[stair_floor(axis, start, side)], display_unit="ft")
        o = outcome(plan, "V-STAIR-TURN")
        assert o.outcome == ("met" if cw else "not_met") and o.level is None and o.room_ids == ["stair_SW"]
        assert (o.why_not is None) == cw
    assert outcome(house(FILL), "V-STAIR-TURN") is None


def test_stair_geometry_turns_clockwise_when_asked_wherever_the_door_is():
    clear = Rect(x=0, y=0, w=2400, h=4000)  # the flights run along y

    def door(x: float, y: float) -> Opening:
        return Opening(id="d", kind="opening", wall_id="w", orientation="h", rooms=["a", "b"], center=(x, y), width=1000)
    wall = WallSpec()
    for cx in (500.0, 1200.0, 1900.0):  # near the left edge, the middle, near the right edge
        for cy in (0.0, 4000.0):
            st = stair_geometry("s", clear, door(cx, cy), 0, 2, wall, turn_clockwise=True)
            assert VD.ascent_is_clockwise(st.axis, st.start_end, st.first_flight_side), (cx, cy)
            assert st.start_end == ("low" if cy == 0.0 else "high")  # the end the door is at never changes
    # off: exactly as before (the flight nearest the door), and both turns occur
    turns = set()
    for cx in (300.0, 1200.0, 2100.0):
        a = stair_geometry("s", clear, door(cx, 0.0), 0, 2, wall)
        assert a == stair_geometry("s", clear, door(cx, 0.0), 0, 2, wall, turn_clockwise=False)
        assert a.first_flight_side == ("low" if cx <= 1200.0 else "high")
        turns.add(VD.ascent_is_clockwise(a.axis, a.start_end, a.first_flight_side))
    assert turns == {True, False}


# ------------------------------------------------------------------------------------------------ 8.3 openings
def wall(wid: str, direction: str) -> WallSegment:
    return WallSegment(id=wid, kind="exterior", orientation="h", line=0, start=0, end=3000, thickness=230,
                       rect=Rect(x=0, y=0, w=3000, h=230), rooms=["r"], exterior_direction=direction)


def win(oid: str, wall_id: str, width: float) -> Opening:
    return Opening(id=oid, kind="window", wall_id=wall_id, orientation="h", rooms=["r"], center=(1500, 0), width=width)


def openings_plan(widths: dict[str, float]) -> BuildingPlan:
    walls = [wall(f"w_{d}", d) for d in widths]
    ops = [win(f"o_{d}", f"w_{d}", w) for d, w in widths.items()]
    return BuildingPlan(id="t", plot=plot(), floors=[FloorPlan(level=0, name="Ground Floor", rooms=[room("C", "living")],
                                                              walls=walls, openings=ops)], display_unit="ft")


def test_opening_ratio_north_east_against_south_west():
    assert VD.opening_widths(openings_plan({"north": 1500, "east": 900, "south": 1000, "west": 1000})) == (2400, 2000)
    assert outcome(openings_plan({"north": 1500, "east": 900, "south": 1000, "west": 1000}), "V-OPENINGS").outcome == "met"  # 1.2
    assert outcome(openings_plan({"north": 1500, "south": 1500}), "V-OPENINGS").outcome == "partly_met"  # 1.0
    bad = outcome(openings_plan({"north": 900, "south": 1500}), "V-OPENINGS")
    assert bad.outcome == "not_met" and bad.why_not
    assert outcome(openings_plan({"north": 900}), "V-OPENINGS").outcome == "met"  # nothing on the south and west
    assert outcome(house(FILL), "V-OPENINGS") is None  # no openings at all: not graded


# ------------------------------------------------------------------------------------------------ 8.4 mass balance
def test_stair_in_the_south_west_and_living_in_the_north_east_is_met_and_the_mirror_is_not():
    good = {**FILL, "SW": "staircase", "NE": "living", "NW": "living", "SE": "living", "W": "bedroom", "S": "bathroom",
            "N": "living", "E": "living", "C": "living"}
    o = outcome(house(good), "V-MASS")
    assert o.outcome == "met"
    mirror = {**good, "SW": "living", "NE": "staircase", "W": "living", "S": "living"}
    o = outcome(house(mirror), "V-MASS")
    assert o.outcome == "not_met" and "staircase" in o.why_not.lower()


def test_mass_totals_weigh_types_and_only_the_two_halves():
    frame = Rect(x=0, y=0, w=9000, h=9000)
    heavy = {"staircase": 2.0, "bedroom": 1.0}
    sw, ne = VD.mass_totals([("staircase", Rect(x=0, y=0, w=3000, h=3000)), ("bedroom", Rect(x=6000, y=6000, w=3000, h=3000)),
                             ("living", Rect(x=3000, y=0, w=3000, h=3000)), ("bedroom", Rect(x=0, y=6000, w=3000, h=3000))],
                            frame, heavy)
    assert (sw, ne) == (18.0, 9.0)  # staircase 9 m2 x 2 in the SW; bedroom 9 in the NE; the NW bedroom is in neither half


# ------------------------------------------------------------------------------------------------ 8.5 open space
def test_open_space_north_and_east_against_south_and_west():
    p = plot(setbacks={"front": 900, "rear": 2000, "left": 1000, "right": 1500}, footprint=Rect(x=1000, y=900, w=6500, h=6100))
    sides = VD.open_space_by_side(p)
    assert sides["north"] == pytest.approx(2000 * 6500 / 1e6) and sides["west"] == pytest.approx(1000 * 6100 / 1e6)
    plan = house(FILL)
    plan = plan.model_copy(update={"plot": p})
    o = outcome(plan, "V-OPEN-SPACE")
    assert o.outcome == "met" and o.weight == 0.5
    bad = plan.model_copy(update={"plot": plot(setbacks={"front": 3000}, footprint=Rect(x=0, y=3000, w=9000, h=6000))})
    o = outcome(bad, "V-OPEN-SPACE")
    assert o.outcome == "not_met" and "set-backs" in o.why_not
    assert VD.open_space_by_side(plot(provisional=True)) is None and outcome(house(FILL), "V-OPEN-SPACE") is None


# ------------------------------------------------------------------------------------------------ steering switches
def test_the_steering_set_follows_the_profile():
    assert steered_rules("vastu-common") == frozenset() and steered_rules(None) == frozenset()
    assert steered_rules("vastu-detailed") <= {"centre_open", "stair_turn", "openings_ne", "mass_balance"}
    assert "open_space" not in steered_rules("vastu-detailed")
