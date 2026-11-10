"""A passage laid as a strip along the living room is merged into it, and no plan shows a staircase stretched far
wider than its flights (a 30 x 40 ft north G+3 with a lift showed both)."""
from __future__ import annotations

import pytest

from app.planning.generator import STAIR_OVERSIZED_MM, LayoutGenerator
from app.planning.halls import merge_strip_passages
from app.planning.tree import Leaf, Split, signature
from app.schemas.requirements import RoomInstance
from app.planning.topology import snapshot
from app.services.requirements import validate_requirements
from app.tests.conftest import make_input, settings


def _room(rid, t, provenance="user", attached_to=None):
    return RoomInstance(id=rid, type=t, name=rid, level=0, spec=snapshot(t), provenance=provenance,
                        attached_to=attached_to)


def test_a_passage_beside_the_living_room_in_one_split_is_merged_into_it():
    rooms = [_room("k", "kitchen"), _room("p", "passage", "inferred"), _room("l", "living"), _room("b", "bedroom")]
    tree = Split("u", (Leaf("b"), Split("v", (Leaf("k"), Leaf("p"), Leaf("l")))))
    cells = {"b": (0, 0, 13, 40), "k": (13, 0, 17, 8), "p": (13, 8, 17, 4), "l": (13, 12, 17, 28)}
    tree_m, rooms_m, cells_m = merge_strip_passages(tree, rooms, cells)
    assert signature(tree_m) == "u(b,v(k,l))"
    assert [r.id for r in rooms_m] == ["k", "l", "b"]
    assert cells_m["l"] == (13, 8, 17, 32) and "p" not in cells_m


def test_a_passage_serving_a_common_bathroom_stays():
    rooms = [_room("t", "bathroom"), _room("p", "passage", "inferred"), _room("l", "living")]
    tree = Split("v", (Leaf("t"), Leaf("p"), Leaf("l")))
    cells = {"t": (0, 0, 20, 6), "p": (0, 6, 20, 4), "l": (0, 10, 20, 20)}
    assert merge_strip_passages(tree, rooms, cells) is None


@pytest.fixture(scope="module")
def g3_lift():
    flat = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "is_master": True, "attached_bathroom": True},
            {"type": "bedroom", "attached_bathroom": True}]
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 4, "parking": None, "parking_required": False, "lift": True},
                     floors=[{"level": i, "rooms": flat} for i in range(4)],
                     preferences={"vastu_enabled": True, "vastu_strength": "high"},
                     confirmed_assumptions=["provisional_footprint"])
    return LayoutGenerator(validate_requirements(inp).normalized, settings(generation_workers=2)).run()


def test_no_option_keeps_a_strip_passage_or_a_stretched_staircase(g3_lift):
    assert g3_lift.candidates
    for c in g3_lift.candidates:
        assert c.validation.valid
        for fl in c.plan.floors:
            rooms = {r.id: r for r in fl.rooms}
            for p in (r for r in fl.rooms if r.type == "passage"):
                for h in (r for r in fl.rooms if r.type == "living"):
                    a, b = p.rect, h.rect
                    same_column = (abs(a.x - b.x) < 1 and abs(a.w - b.w) < 1
                                   and min(abs(a.y + a.h - b.y), abs(b.y + b.h - a.y)) < 1)
                    same_row = (abs(a.y - b.y) < 1 and abs(a.h - b.h) < 1
                                and min(abs(a.x + a.w - b.x), abs(b.x + b.w - a.x)) < 1)
                    assert not (same_column or same_row), (c.group, fl.level, p.rect, h.rect)
            stair = next(r for r in rooms.values() if r.type == "staircase")
            assert min(stair.rect.w, stair.rect.h) <= STAIR_OVERSIZED_MM
