"""Wide leftover passages are named as the hall they are (planning guide: no leftover corridors)."""
from __future__ import annotations

from app.domain.geometry import Rect
from app.planning.halls import name_wide_halls
from app.planning.topology import auto_room


def floor(level: int = 0, *types: str):
    rooms = [auto_room(level, t, t) for t in types]
    return rooms, {r.id: r for r in rooms}


def test_a_wide_passage_becomes_the_dining_area():
    rooms, by = floor(0, "living", "passage")
    cells = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000),
             rooms[1].id: Rect(x=4000, y=0, w=3300, h=4500)}
    out = name_wide_halls(rooms, cells, 0, 115)
    assert [r.type for r in out] == ["living", "dining"] and out[1].name == "Dining" and out[1].id == rooms[1].id


def test_with_a_dining_room_already_it_becomes_a_family_area_and_upstairs_always():
    rooms, _ = floor(0, "dining", "passage")
    cells = {rooms[0].id: Rect(x=0, y=0, w=3000, h=3000), rooms[1].id: Rect(x=3000, y=0, w=3300, h=4500)}
    assert name_wide_halls(rooms, cells, 0, 115)[1].type == "family_lounge"
    up, _ = floor(1, "bedroom", "passage")
    cells = {up[0].id: Rect(x=0, y=0, w=3000, h=3000), up[1].id: Rect(x=3000, y=0, w=3300, h=4500)}
    assert name_wide_halls(up, cells, 1, 115)[1].type == "family_lounge"


def test_an_ordinary_passage_or_one_the_user_asked_for_stays():
    rooms, _ = floor(0, "living", "passage")
    narrow = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=1200, h=6000)}
    assert name_wide_halls(rooms, narrow, 0, 115) is rooms
    asked = [rooms[0], rooms[1].model_copy(update={"provenance": "user"})]
    wide = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=3300, h=4500)}
    assert name_wide_halls(asked, wide, 0, 115) is asked


def test_a_long_thin_strip_is_not_called_a_dining_room():
    rooms, _ = floor(0, "living", "passage")
    cells = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=3100, h=9000)}
    assert name_wide_halls(rooms, cells, 0, 115) is rooms  # 9 m long: beyond a dining room's proportions


def test_spare_ground_floor_space_never_piles_into_a_bathroom():
    from app.domain.catalog import BATH_CAP_M2
    from app.tests.conftest import generate, make_input

    # a big plot with few rooms: before, the spare space could turn the attached bath into a 300 sq ft room
    out = generate(make_input(
        plot={"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        preferences={"vastu_enabled": False},
        floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                       {"type": "bedroom", "attached_bathroom": True}]}]))
    assert out.candidates
    for c in out.candidates:
        for r in c.plan.floor(0).rooms:
            if r.type == "bathroom":
                assert r.clear_area_m2 <= BATH_CAP_M2 + 0.5, (r.name, r.clear_area_m2)


def test_the_ground_floor_caps_lift_when_nothing_fits_with_them():
    from app.planning.generator import LayoutGenerator
    from app.services.requirements import validate_requirements
    from app.tests.conftest import make_input, settings

    gen = LayoutGenerator(validate_requirements(make_input()).normalized, settings())
    assert "bathroom" in gen._caps(0) and "bathroom" not in gen._caps(0, ground_room_caps=False)
