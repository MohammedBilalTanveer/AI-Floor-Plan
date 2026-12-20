"""A quick necessary test that a slicing tree can be sized on its footprint at all.

The sizing solver (solver.solve_tree) is the judge; this is a lower bound on the space a tree needs, from each room's
minimum sides, minimum long side, minimum area and aspect limit, with the wall material the solver adds around every
cell. A tree it rejects is one the solver would find INFEASIBLE, so filtering with it never loses a plan; it only spares
solves (the anchor-first family builds thousands of trees and solves a few, so solving the impossible ones wasted its
whole budget: on multi-storey ground floors all 16 picked trees crammed the stair core, parking and three rooms into the
road-side band, F-013)."""
from __future__ import annotations

import math
from typing import Mapping

from app.schemas.requirements import RoomInstance
from app.domain.catalog import CATALOG
from app.planning.solver import (CORE_LOBBY_DEPTH_CAP, GROWTH_HALLS, ROOM_GROWTH_CAP, lobbies_before_stairs,
                                  side_insets_mm, stairs_behind_lobby, stairs_beside_lobby)
from app.planning.tree import Leaf, Node, is_outside
from app.domain.plan import WallSpec

INF = 10 ** 9
CROSS_RANGES = 6  # ranges a band's shared depth (or a column's width) is tried in


def fits(tree: Node, rooms: dict[str, RoomInstance], W: int, D: int, grid_mm: float, wall: WallSpec,
         sides: Mapping[str, str] | None = None, stairs_any_way: bool = False,
         caps: Mapping[str, tuple[float | None, float | None]] | None = None) -> bool:
    """False only when no sizing of ``tree`` on a W x D footprint (grid units) can meet the rooms' minimum sizes (and,
    given the solve's ``caps``, their upper limits: the most area a room may grow to, the widest a capped room may be
    and how deep a core lobby in front of its stairs may be)."""
    ins = side_insets_mm(tree, rooms, wall, sides)
    along = set() if stairs_any_way else stairs_beside_lobby(tree)
    back = stairs_behind_lobby(tree)
    caps = caps or {}
    lobby_depth = caps.get(CORE_LOBBY_DEPTH_CAP, (None, None))[1]
    shallow = lobbies_before_stairs(tree) if lobby_depth else set()
    growth = caps.get(ROOM_GROWTH_CAP)
    g2 = grid_mm * grid_mm
    memo: dict[tuple, int] = {}

    def upper(r: RoomInstance) -> tuple[int, int]:
        """(most clear area, most short side) in grid units, as the solver caps them (INF: no cap)."""
        a_max = s_max = INF
        cat = CATALOG[r.type]
        if growth and (cat.category in ("habitable", "service", "wet") or r.type == "parking"):
            f = growth[0] if r.type in GROWTH_HALLS else growth[1]
            a_max = max(math.ceil(r.spec.min_area_m2 * 1e6 / g2), int(math.floor(f * r.spec.target_area_m2 * 1e6 / g2)))
        if r.type in caps:
            ma, msh = caps[r.type]
            if ma is not None:
                a_max = min(a_max, max(1, int(math.floor(ma * 1e6 / g2))))
            if msh is not None:
                s_max = max(math.ceil(r.spec.min_short_mm / grid_mm - 1e-9), int(math.floor(msh / grid_mm)))
        return a_max, s_max

    def leaf(rid: str, axis: str, a_lo: int, a_hi: int, c_lo: int, c_hi: int) -> int:
        """Least gross extent along ``axis`` ("u" across the plot, "v" front to back) of room ``rid``, within
        [a_lo, a_hi] along and [c_lo, c_hi] across (INF: none)."""
        r = rooms.get(rid)
        if r is None or is_outside(rid):
            return max(1, a_lo)  # a part of the outer rectangle off the plot: no minimum of its own
        i = ins.get(rid, {})
        in_u = math.ceil((i.get("left", 0.0) + i.get("right", 0.0)) / grid_mm - 1e-9)
        in_v = math.ceil((i.get("front", 0.0) + i.get("rear", 0.0)) / grid_mm - 1e-9)
        in_a, in_c = (in_u, in_v) if axis == "u" else (in_v, in_u)
        ms = math.ceil(r.spec.min_short_mm / grid_mm - 1e-9)
        ml = math.ceil(r.spec.min_long_mm / grid_mm - 1e-9)
        ratio = r.spec.max_aspect
        area = math.ceil(r.spec.min_area_m2 * 1e6 / g2 - 1e-9)
        # the long side forced onto one axis (as the solver does for a stair core)
        long_on = "u" if rid in along else "v" if rid in back else None
        a_max, s_max = upper(r)
        # clear extents: along [lo_a, hi_a], across [lo_c, hi_c]
        lo_a, hi_a = max(ms, a_lo - in_a), a_hi - in_a
        lo_c, hi_c = max(ms, c_lo - in_c), c_hi - in_c
        if rid in shallow:  # a core lobby before its stairs: at most so deep front to back ("v")
            d_cap = max(ms, int(math.floor(lobby_depth / grid_mm)))
            if axis == "u":
                hi_c = min(hi_c, d_cap)
            else:
                hi_a = min(hi_a, d_cap)
        if long_on == axis:
            lo_a = max(lo_a, ml)
        if hi_c < lo_c:
            return INF
        # (no smaller side along can work: the area needs a / hi_c, the aspect lo_c / ratio)
        lo_a = max(lo_a, math.ceil(area / hi_c - 1e-9), math.ceil(lo_c / ratio - 1e-9))
        for a in range(lo_a, hi_a + 1):
            lo = max(lo_c, math.ceil(a / ratio - 1e-9), math.ceil(area / a - 1e-9))
            if long_on is not None and long_on != axis:
                lo = max(lo, ml, a)
            elif ml > ms and a < ml:
                lo = max(lo, ml)
            hi = min(hi_c, math.floor(ratio * a + 1e-9))
            if long_on == axis:
                hi = min(hi, a)
            # (the smallest cross side suits both upper limits best: the least area, the narrowest short side)
            if lo <= hi and a * lo <= a_max and min(a, lo) <= s_max:
                return a + in_a
        return INF

    def ext(n: Node, axis: str, a_lo: int, a_hi: int, c_lo: int, c_hi: int) -> int:
        """Least extent along ``axis`` of ``n`` within [a_lo, a_hi] along and [c_lo, c_hi] across (INF: none)."""
        if a_lo > a_hi or c_lo > c_hi or c_hi <= 0 or a_hi <= 0:
            return INF
        key = (id(n), axis, a_lo, a_hi, c_lo, c_hi, ranges[0])
        if key in memo:
            return memo[key]
        memo[key] = INF  # (re-entry guard)
        other = "v" if axis == "u" else "u"
        if isinstance(n, Leaf):
            out = leaf(n.room, axis, a_lo, a_hi, c_lo, c_hi)
        elif n.axis == axis:
            # side by side along the axis: one shared cross extent, at least what each child needs across
            lo = c_lo
            for c in n.children:
                lo = max(lo, ext(c, other, c_lo, c_hi, 1, a_hi))
            # The shared extent is tried in a few ranges, each child within the same one: a lower bound over each
            # range, the least of them the bound (one range for all lets one child be shallow and another deep)
            out = INF
            if lo <= c_hi:
                step = max(1, -(-(c_hi - lo + 1) // ranges[0]))
                for r_lo in range(lo, c_hi + 1, step):
                    r_hi = min(c_hi, r_lo + step - 1)
                    tot = 0
                    for c in n.children:
                        tot += ext(c, axis, 1, a_hi, r_lo, r_hi)
                        if tot > a_hi:
                            break
                    if tot <= a_hi:
                        out = min(out, max(tot, a_lo))
        else:
            # stacked across the axis: one shared extent along it; each child has the cross extent the others leave
            lo = a_lo
            for c in n.children:
                lo = max(lo, ext(c, axis, a_lo, a_hi, 1, c_hi))
            if lo > a_hi:
                out = INF
            else:
                mins = [ext(c, other, 1, c_hi, lo, a_hi) for c in n.children]
                tot = sum(mins)
                if tot > c_hi:
                    out = INF
                else:
                    out = lo
                    for c, m in zip(n.children, mins):
                        out = max(out, ext(c, axis, lo, a_hi, 1, c_hi - (tot - m)))
                    if out > a_hi:
                        out = INF
        memo[key] = out
        return out

    def ok() -> bool:
        return ext(tree, "u", W, W, D, D) <= W and ext(tree, "v", D, D, W, W) <= D

    # one range for a shared extent first (cheap, and it turns away nearly every tree that cannot fit), then the finer
    # ranges for the trees it lets through
    ranges = [1]
    if not ok():
        return False
    ranges[0] = CROSS_RANGES
    return ok()
