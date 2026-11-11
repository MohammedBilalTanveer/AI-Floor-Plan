"""Wide leftover passages are named for what they are, and strips of passage join the hall beside them.

A slicing tree sometimes leaves a passage far wider than anyone needs to walk: the rooms around it cannot grow
(a living room would get too long and narrow, a bedroom too big), so the solver gives the surplus to the
passage. At least WIDE_HALL_MM wide, it is the lobby the rooms round it open off, and is named so. It stays
circulation: it is never turned into a room the brief did not ask for (it used to become a "Dining" room on a
floor without one, which read as a room added on its own).
"""
from __future__ import annotations

from app.domain.geometry import Rect
from app.schemas.requirements import RoomInstance

WIDE_HALL_MM = 3000.0  # the passage's short side (cell): a 1 m walkway plus ~2 m for a table and chairs
WIDE_HALL_NAME = "Lobby"  # a passage at least WIDE_HALL_MM wide


def name_wide_halls(rooms: list[RoomInstance], cells: dict[str, Rect], level: int,
                    wall_mm: float = 0.0) -> list[RoomInstance]:
    """``rooms`` with each wide auto-added passage named for what it is: a lobby, the hall the rooms round it open off.
    It stays circulation (type passage): it is never turned into a room nobody asked for (a dining room or a family
    area, as it once was). Returns ``rooms`` itself when nothing changes."""
    out: list[RoomInstance] = []
    changed = False
    for r in rooms:
        c = cells.get(r.id)
        if r.type == "passage" and r.provenance == "inferred" and c is not None and min(c.w, c.h) >= WIDE_HALL_MM:
            out.append(r.model_copy(update={"name": WIDE_HALL_NAME}))
            changed = True
        else:
            out.append(r)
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
