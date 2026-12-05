"""Vastu grading: zones over the house footprint, area-share credit, stair graded once."""
from app.domain.geometry import Rect
from app.domain.orientation import dominant_zone_in, point_zone_on_edge_in, zone_area_shares_in
from app.rules.vastu import DEFAULT_GRADING, evaluate_vastu, not_met_text, room_credit

G = DEFAULT_GRADING


def test_zones_follow_the_house_not_the_plot():
    # 9 x 12 m plot, south road, 3 m front setback: the house starts 3 m north of the plot edge
    house = Rect(x=0, y=3000, w=9000, h=9000)
    corner_room = Rect(x=0, y=3000, w=3000, h=3000)  # south-west corner of the HOUSE
    assert dominant_zone_in(corner_room, house) == "SW"
    # over the whole plot the same room would straddle SW and W, which is what confused users
    plot = Rect(x=0, y=0, w=9000, h=12000)
    assert set(zone_area_shares_in(corner_room, plot)) == {"SW", "W"}


def test_area_share_credit_and_thresholds():
    house = Rect(x=0, y=0, w=9000, h=9000)
    se = ["SE"]
    fully_se = Rect(x=6000, y=0, w=3000, h=3000)
    half_se = Rect(x=4500, y=0, w=3000, h=3000)  # 50% SE, 50% S
    nw = Rect(x=0, y=6000, w=3000, h=3000)
    assert room_credit(fully_se, house, se, ["NW"], G) == (1.0, 1.0)
    credit, share = room_credit(half_se, house, se, ["NW"], G)
    assert share == 0.5 and 0.8 < credit < 0.85  # 0.5 / 0.6 -> partly met, close to met
    credit, _ = room_credit(nw, house, se, ["NW"], G)
    assert abs(credit - 0.5 / 0.6) < 1e-9  # acceptable zone earns half credit
    credit, _ = room_credit(Rect(x=0, y=0, w=3000, h=3000), house, se, ["NW"], G)
    assert credit == 0.0


def test_avoided_zones_cost_credit():
    house = Rect(x=0, y=0, w=9000, h=9000)
    stair = (["S", "W", "SW"], ["SE", "NW"], ["NE", "C"])
    ne = Rect(x=6000, y=6000, w=3000, h=3000)
    north = Rect(x=3000, y=6000, w=3000, h=3000)
    credit, share = room_credit(ne, house, *stair[:2], G, stair[2])
    assert credit == -1.0 and share == 0.0  # a north-east staircase is worse than a neutral zone
    assert room_credit(north, house, *stair[:2], G, stair[2])[0] == 0.0
    half = Rect(x=4500, y=6000, w=3000, h=3000)  # half north, half north-east
    assert room_credit(half, house, *stair[:2], G, stair[2])[0] == -0.5


def test_entrance_zone_on_the_house_edge():
    house = Rect(x=1000, y=1000, w=9000, h=9000)
    assert point_zone_on_edge_in(house, 10000, 9500) == "NE"  # east wall, north end
    assert point_zone_on_edge_in(house, 5500, 1000) == "S"


def test_report_names_rooms_and_grades_the_stair_once(two_floor_outcome):
    plan = two_floor_outcome.candidates[0].plan
    rep = evaluate_vastu(plan, True)
    stair = [o for o in rep.outcomes if o.rule_id == "V-STAIR"]
    assert len(stair) == 1 and stair[0].level is None and "all floors" in stair[0].title
    rooms = [o for o in rep.outcomes if o.room_name and o.room_name != "Main entrance"]
    assert rooms and all(o.credit is not None and o.share_pct is not None for o in rooms)
    for o in rooms:
        assert o.room_name.lower() in o.explanation
        if o.outcome == "not_met":
            assert o.room_name in not_met_text(o) and "preferred" in not_met_text(o)
    assert 0 <= rep.score <= 100


def test_not_met_names_the_avoided_zone_a_room_spills_into():
    """A bedroom mostly in the east (acceptable) that spills into the avoided north-east is not met, and says why."""
    from app.domain.findings import VastuOutcome
    from app.rules.vastu import gap_text
    o = VastuOutcome(rule_id="V-BEDROOM", title="Bedroom 1 (Ground Floor)", room_ids=["r"], level=0, outcome="not_met",
                     preferred_zones=["S", "W", "NW", "SW"], acceptable_zones=["N", "E"], avoid_zones=["NE", "SE"],
                     actual_zone="E", weight=1.0, explanation="", share_pct=0, avoid_pct=46, acceptable_pct=54, avoid_hit=["NE"],
                     room_name="Bedroom 1")
    text = gap_text(o)
    assert "an acceptable zone" in text and "46%" in text and "in the north-east," in text and "advises against" in text
    assert "preferred" in not_met_text(o)
