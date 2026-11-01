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
