"""Every way into a staircase opens onto its foot (the floor landing), never onto the flights or the half landing:
a basement whose passage opened onto the side of the stairs could not be walked into or out of."""
from __future__ import annotations

from app.domain.geometry import Rect
from app.domain.plan import FloorPlan, Opening, StairGeometry
from app.planning.assemble import floor_landing, off_landing
from app.tests.conftest import generate, make_input

STAIR = StairGeometry(room_id="S", rect=Rect(x=0, y=0, w=2400, h=5000), axis="y", flight_width=1000, landing_depth=1000,
                      risers=18, riser_mm=166, tread_mm=250, treads_per_flight=8, start_end="high", first_flight_side="high",
                      connects=[-1, 0], goes_up=True, goes_down=False)


def floor_with(*openings: Opening) -> FloorPlan:
    return FloorPlan(level=-1, name="Basement", rooms=[], openings=list(openings), stair=STAIR)


def side_door(y: float, width: float = 1000) -> Opening:
    return Opening(id=f"o{y}", kind="opening", wall_id="w", orientation="v", rooms=["S", "P"], center=(2400.0, y), width=width)


def test_the_floor_landing_is_at_the_stairs_foot():
    # 5 m well: 1 m half landing, 8 treads of 250, so 2 m of floor landing at the high (start) end
    assert floor_landing(STAIR) == Rect(x=0, y=3000, w=2400, h=2000)


def test_a_side_door_onto_the_landing_is_fine_and_one_onto_the_flights_is_not():
    on, flights = side_door(4200), side_door(1500)
    assert off_landing(floor_with(on, flights)) == [flights]


def test_a_doorway_a_little_wider_than_the_landing_still_counts():
    assert off_landing(floor_with(side_door(3300, width=1200))) == []  # 0.9 m of it opens onto the landing


def test_a_basement_can_be_walked_into_and_out_of():
    out = generate(make_input(
        plot={"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": 2, "parking": False, "basement": True},
        preferences={"vastu_enabled": False},
        floors=[{"level": -1, "rooms": [{"type": "store"}]},
                {"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "attached_bathroom": True}]},
                {"level": 1, "rooms": [{"type": "family_lounge"}, {"type": "bedroom", "count": 2}, {"type": "bathroom"}]}]))
    assert out.candidates
    for c in out.candidates:
        assert c.metrics.circulation.unreachable_rooms == []
        for fl in c.plan.floors:
            assert off_landing(fl) == [], (c.label, fl.level)
