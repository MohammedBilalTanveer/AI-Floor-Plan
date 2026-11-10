"""Wide leftover passages become the hall they really are.

A slicing tree sometimes leaves a passage far wider than anyone needs to walk: the rooms around it cannot grow
(a living room would get too long and narrow, a bedroom too big), so the solver gives the surplus to the
passage. Shown as "Passage", that is the leftover corridor the planning guide warns about. A passage at least
WIDE_HALL_MM wide keeps a ~1 m walkway along one side and still has room for a table, so it is named for that
use: the floor's dining area when it has none, else a family area. Its doors and the rooms it serves do not
change (both are halls, entered and passed through the same way).

Only auto-added passages are renamed, only when the new room type's own minimums are met, and the caller keeps the
passage when the renamed floor fails validation, so a plan that worked never stops working.
"""
from __future__ import annotations

from app.domain.catalog import CATALOG
from app.domain.geometry import Rect
from app.planning.topology import snapshot
from app.schemas.requirements import RoomInstance

WIDE_HALL_MM = 3000.0  # the passage's short side (cell): a 1 m walkway plus ~2 m for a table and chairs
HALL_NAMES = {"dining": "Dining", "family_lounge": "Family Area"}


def name_wide_halls(rooms: list[RoomInstance], cells: dict[str, Rect], level: int,
                    wall_mm: float = 0.0) -> list[RoomInstance]:
    """``rooms`` with each wide auto-added passage turned into a dining or family area (at most one of each per
    floor, never one the floor already has). Returns ``rooms`` itself when nothing changes."""
    have = {r.type for r in rooms}
    out: list[RoomInstance] = []
    changed = False
    for r in rooms:
        c = cells.get(r.id)
        new_type = None
        if r.type == "passage" and r.provenance == "inferred" and c is not None and min(c.w, c.h) >= WIDE_HALL_MM:
            for t in (("dining", "family_lounge") if level == 0 else ("family_lounge",)):
                spec = CATALOG[t]
                short, long_ = min(c.w, c.h) - wall_mm, max(c.w, c.h) - wall_mm
                if (t not in have and short >= spec.min_short_mm and long_ >= spec.min_long_mm
                        and short * long_ / 1e6 >= spec.min_area_m2 and long_ <= spec.max_aspect * short):
                    new_type = t
                    break
        if new_type is None:
            out.append(r)
            continue
        have.add(new_type)
        changed = True
        out.append(r.model_copy(update={"type": new_type, "name": HALL_NAMES[new_type], "spec": snapshot(new_type)}))
    return out if changed else rooms


# ---------------------------------------------------------------------------------------------------------------
# A passage laid as a strip along a hall is part of that hall.
#
# A slicing tree such as v(kitchen, passage, living room) puts the passage and the living room side by side in one
# split, so the passage runs the living room's whole side and is open to it: a 1 m strip of the living room with a
# wall drawn along it. Every room it reaches (here the kitchen and the master bedroom) can open off the living room
# itself, so the strip is merged back into the hall: the same rooms, the same arrangement, one wall and one
# "Passage" fewer. A passage that serves a common bathroom stays (a toilet door straight off the living room is
# commonly avoided), and the caller keeps the passage whenever the merged floor fails validation.

STRIP_HALLS = ("living", "dining", "family_lounge")


def _touch(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> bool:
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if ax + aw == bx or bx + bw == ax:
        return min(ay + ah, by + bh) - max(ay, by) > 0
    if ay + ah == by or by + bh == ay:
        return min(ax + aw, bx + bw) - max(ax, bx) > 0
    return False


def merge_strip_passages(tree, rooms: list[RoomInstance], cells: dict[str, tuple[int, int, int, int]]):
    """(tree, rooms, cells) with each auto-added passage that stands beside a hall in one split merged into that hall,
    or None when there is none. ``cells`` are the solver's grid cells (x, y, w, h) by room id."""
    from app.planning.tree import Leaf, Split

    by_id = {r.id: r for r in rooms}
    merged: dict[str, str] = {}  # passage id -> hall id
    new_cells = dict(cells)

    def mergeable(pid: str, hid: str) -> bool:
        p, h = by_id.get(pid), by_id.get(hid)
        if (p is None or h is None or p.type != "passage" or p.provenance != "inferred" or h.type not in STRIP_HALLS
                or p.unit != h.unit or pid not in new_cells or hid not in new_cells):
            return False
        served = [by_id[k] for k, c in new_cells.items() if k not in (pid, hid) and k in by_id and _touch(c, new_cells[pid])]
        return not any(r.type == "bathroom" and not r.attached_to for r in served)

    def walk(n):
        if isinstance(n, Leaf):
            return n
        kids = [walk(c) for c in n.children]
        i = 0
        while i < len(kids):
            k = kids[i]
            if isinstance(k, Leaf):
                for j in (i - 1, i + 1):
                    if 0 <= j < len(kids) and isinstance(kids[j], Leaf) and mergeable(k.room, kids[j].room):
                        hid = kids[j].room
                        (px, py, pw, ph), (hx, hy, hw, hh) = new_cells[k.room], new_cells[hid]
                        if n.axis == "u":
                            union = (min(px, hx), hy, pw + hw, hh)
                        else:
                            union = (hx, min(py, hy), hw, ph + hh)
                        spec = by_id[hid].spec
                        lo, hi = sorted(union[2:])
                        if lo <= 0 or hi > spec.max_aspect * lo:
                            continue
                        new_cells[hid] = union
                        del new_cells[k.room]
                        merged[k.room] = hid
                        del kids[i]
                        i -= 1
                        break
            i += 1
        return kids[0] if len(kids) == 1 else Split(n.axis, tuple(kids))

    new_tree = walk(tree)
    if not merged:
        return None
    return new_tree, [r for r in rooms if r.id not in merged], new_cells
