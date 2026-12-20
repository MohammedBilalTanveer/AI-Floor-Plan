"""planning/fitbound.py: the quick test that a slicing tree can be sized at all. It must never turn away a tree the solver
can size (a lost plan); it should turn away most of the ones it cannot (the time saved)."""
from __future__ import annotations

import pytest

import app.planning.fitbound as FB
import app.planning.generator as G
from app.domain.plan import RoomSpecSnapshot, WallSpec
from app.planning.fitbound import fits
from app.planning.solver import solve_tree
from app.planning.tree import Leaf, split
from app.schemas.requirements import RoomInstance

from .conftest import generate, make_input


def _room(rid: str, rtype: str, short: float, long: float, area: float) -> RoomInstance:
    return RoomInstance(id=rid, type=rtype, name=rid, level=0,
                        spec=RoomSpecSnapshot(min_short_mm=short, min_long_mm=long, min_area_m2=area,
                                              target_area_m2=area * 1.2, max_aspect=2.0, exterior="none"))


def test_three_bedrooms_in_a_row_do_not_fit_a_7m_frontage_and_do_fit_a_12m_one():
    rooms = {f"b{i}": _room(f"b{i}", "bedroom", 3000, 3000, 9.5) for i in range(3)}
    tree = split("u", [Leaf("b0"), Leaf("b1"), Leaf("b2")])
    wall = WallSpec()
    assert not fits(tree, rooms, 700, 600, 10.0, wall)  # 7 x 6 m: three 3 m rooms and their walls need more
    assert fits(tree, rooms, 1200, 600, 10.0, wall)
    # and the solver agrees on both
    assert not solve_tree(tree, rooms, [], 700, 600, 10.0, wall, explain=True).rects
    assert solve_tree(tree, rooms, [], 1200, 600, 10.0, wall).rects


def test_rooms_side_by_side_share_their_band_depth():
    """Rooms side by side across the plot share one band depth: a deep room beside a capped one forces the capped one
    past its cap (F-013: a stair core needing a deep road-side band, a kitchen in the same band)."""
    rooms = {"k": _room("k", "kitchen", 2400, 2400, 6.0), "d": _room("d", "bedroom", 2400, 6000, 15.0),
             "r": _room("r", "bedroom", 3000, 3000, 9.5)}
    tree = split("v", [split("u", [Leaf("k"), Leaf("d")]), Leaf("r")])
    wall = WallSpec()
    assert fits(tree, rooms, 1000, 1200, 10.0, wall)
    # the deep room's 6 m long side cannot run across a 10 m plot beside the kitchen's 2.4 m (with the walls), so the
    # band is 6 m deep, and a kitchen of at most 8 m2 cannot be that deep with 2.4 m of width
    caps = {"kitchen": (8.0, None)}
    assert not fits(tree, rooms, 800, 1200, 10.0, wall, caps=caps)
    assert not solve_tree(tree, rooms, [], 800, 1200, 10.0, wall, caps=caps, explain=True).rects
    assert solve_tree(tree, rooms, [], 800, 1200, 10.0, wall).rects  # (without the cap it is sized)


@pytest.mark.parametrize("brief", [
    make_input(),
    make_input(plot={"width": 40, "length": 30, "unit": "ft", "facing": "north", "road_sides": ["north"]},
               building={"floors": 2, "parking": True},
               floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"}]},
                       {"level": 1, "rooms": [{"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]}]),
])
def test_the_check_never_turns_away_a_tree_the_solver_sizes(brief, monkeypatch):
    """Every tree a real generation sizes, solved with the check off, is one the check lets through."""
    real = FB.fits
    monkeypatch.setattr(FB, "fits", lambda *a, **k: True)
    seen = {"sized": 0, "turned_away": 0}
    unsound = []
    orig = G.solve_tree

    def spy(tree, rooms, access, W, D, grid, wall, **kw):
        r = orig(tree, rooms, access, W, D, grid, wall, **kw)
        ok = real(tree, rooms, W, D, grid, wall, kw.get("sides"), kw.get("stairs_any_way", False), kw.get("caps"))
        if r.rects:
            seen["sized"] += 1
            if not ok:
                unsound.append(tree)
        elif not ok:
            seen["turned_away"] += 1
        return r

    monkeypatch.setattr(G, "solve_tree", spy)
    out = generate(brief)
    assert out.candidates
    assert seen["sized"] > 0 and not unsound
    assert seen["turned_away"] > 0  # (and it does turn trees away)
