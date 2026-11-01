"""Furniture fit: a room's defining furniture must fit clear of its door swings and doorways."""
from __future__ import annotations

from app.domain.plan import FloorPlan, Opening
from app.planning.furniture import furniture_fits, keep_clear
from app.tests.test_layout_quality import room


def bedroom_with_door(door_x: float, w: float = 3600, h: float = 3000, swing: bool = True):
    bed = room("B", "bedroom", 0, 0, w, h)
    door = Opening(id="d", kind="door", wall_id="w", orientation="h", rooms=["P", "B"], center=(door_x, 0.0), width=900,
                   swing_room="B" if swing else "P")
    return bed, FloorPlan(level=0, name="Ground Floor", rooms=[bed], openings=[door])


def test_a_door_in_the_corner_leaves_room_for_the_bed():
    bed, fl = bedroom_with_door(550)
    assert furniture_fits(bed, fl) is True


def test_a_narrow_kitchen_with_doorways_on_both_long_walls_has_no_counter_run():
    kit = room("K", "kitchen", 0, 0, 1800, 2500)
    doors = [Opening(id="a", kind="door", wall_id="w1", orientation="v", rooms=["D", "K"], center=(0.0, 1250.0), width=900,
                     swing_room="K"),
             Opening(id="b", kind="door", wall_id="w2", orientation="v", rooms=["K", "U"], center=(1800.0, 1250.0), width=900,
                     swing_room="U")]
    fl = FloorPlan(level=0, name="Ground Floor", rooms=[kit], openings=doors)
    assert furniture_fits(kit, fl) is False  # 0.9 m swing + 0.6 m approach leave 0.3 m: no 0.6 m counter
    assert furniture_fits(kit, fl.model_copy(update={"openings": doors[:1]})) is True


def test_the_space_round_a_bed_may_take_a_door_swing():
    # 3.6 x 3.0 m: the bed stands against the far wall and the door swings into the space at its foot
    bed, fl = bedroom_with_door(1800)
    assert furniture_fits(bed, fl) is True


def test_a_door_swinging_outwards_only_needs_its_approach_kept_clear():
    bed, fl = bedroom_with_door(1800, swing=False)
    (k,) = keep_clear(bed, fl)
    assert k.h == 600  # the approach, not the 900 swing
    assert furniture_fits(bed, fl) is True  # 3.0 m deep: 0.6 m approach + the 2.4 m bed block behind it


def test_rooms_without_defining_furniture_are_not_judged():
    store = room("S", "store", 0, 0, 1000, 1000)
    assert furniture_fits(store, FloorPlan(level=0, name="Ground Floor", rooms=[store])) is None


def test_a_master_bedroom_needs_a_queen_bed_with_space_round_it():
    bed = room("B", "bedroom", 0, 0, 2600, 2600).model_copy(update={"is_master": True})
    assert furniture_fits(bed, FloorPlan(level=0, name="Ground Floor", rooms=[bed])) is False  # 2.7 m needed
    bed = bed.model_copy(update={"is_master": False})
    assert furniture_fits(bed, FloorPlan(level=0, name="Ground Floor", rooms=[bed])) is True


def test_a_room_whose_furniture_does_not_fit_costs_usability_and_is_named():
    from app.planning.metrics import analyse
    from app.tests.test_layout_quality import plan_of

    kit = room("K", "kitchen", 4000, 0, 1800, 2500)
    plan = plan_of([room("L", "living", 0, 0, 4000, 4000), kit], [("L", "K")])
    doors = [Opening(id="a", kind="door", wall_id="w1", orientation="v", rooms=["L", "K"], center=(4000.0, 1250.0), width=900,
                     swing_room="K"),
             Opening(id="b", kind="door", wall_id="w2", orientation="v", rooms=["K"], center=(5800.0, 1250.0), width=900,
                     swing_room="K")]
    fits = analyse(plan)
    plan.floors[0].openings = doors
    cramped = analyse(plan)
    assert cramped.usability < fits.usability
    assert [d.message for d in cramped.deficiencies if d.code == "FURNITURE_DOES_NOT_FIT"] == [
        "K: its 2.4 m counter cannot stand clear of the doors."]
