"""Wide leftover passages are named as the lobby they are, never turned into a room the brief did not ask for (a
30 x 35 ft north brief without a dining room showed a 'Dining' on every floor)."""
from __future__ import annotations

from app.domain.geometry import Rect
from app.planning.halls import WIDE_HALL_NAME, name_wide_halls
from app.planning.topology import auto_room


def floor(level: int = 0, *types: str):
    rooms = [auto_room(level, t, t) for t in types]
    return rooms, {r.id: r for r in rooms}


def test_a_wide_passage_is_named_a_lobby_and_stays_circulation():
    for level, first in ((0, "living"), (0, "dining"), (1, "bedroom")):
        rooms, _ = floor(level, first, "passage")
        cells = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=3300, h=4500)}
        out = name_wide_halls(rooms, cells, level, 115)
        assert [r.type for r in out] == [first, "passage"], level
        assert out[1].name == WIDE_HALL_NAME and out[1].id == rooms[1].id and out[1].spec == rooms[1].spec


def test_an_ordinary_passage_or_one_the_user_asked_for_stays():
    rooms, _ = floor(0, "living", "passage")
    narrow = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=1200, h=6000)}
    assert name_wide_halls(rooms, narrow, 0, 115) is rooms
    asked = [rooms[0], rooms[1].model_copy(update={"provenance": "user"})]
    wide = {rooms[0].id: Rect(x=0, y=0, w=4000, h=4000), rooms[1].id: Rect(x=4000, y=0, w=3300, h=4500)}
    assert name_wide_halls(asked, wide, 0, 115) is asked
