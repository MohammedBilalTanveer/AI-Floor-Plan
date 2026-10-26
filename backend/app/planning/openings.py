"""Door, opening and window placement on validated wall segments.

Doors are placed by a deterministic access search from the entrance (ground
floor) or the staircase (upper floors): hubs are linked with wide openings,
every other room gets one door from its most appropriate reachable neighbour
(attached baths only from their bedroom). Positions avoid other openings on
the same wall line and overlapping door swings.

A door is hung as a builder hangs it: hinged at a corner of the room it opens
into, so the open leaf rests against the wall beside it. A door opens into a
passage only where the passage is wide enough to walk past the open door
(PASSAGE_CLEAR); into a lobby or other hall it must rest against a wall there
or leave the way clear. Failing that it opens into the other room.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain.catalog import ACCESS_FROM, CATALOG, HUB_TYPES
from app.domain.footprint import COMMON, may_enter, unit_of
from app.domain.geometry import Rect
from app.domain.plan import AccessEdge, Opening, WallSegment
from app.domain.units import TOL_MM

MIN_GAP = 100.0  # clear gap between neighbouring openings on one wall line
FOLD_TOL = 250.0  # a hinge this close to a corner lets the open leaf rest against the wall there
WAY_CLEAR = 750.0  # what an open leaf must leave clear across a hall it does not rest against
PASSAGE_CLEAR = 900.0  # a passage a door opens into: the open leaf plus this much to walk past it
WINDOW_RULES: dict[str, tuple[float, float, str]] = {
    # type: (preferred width, minimum width, kind)
    "living": (1800, 900, "window"),
    "bedroom": (1500, 900, "window"),
    "family_lounge": (1500, 900, "window"),
    "dining": (1200, 900, "window"),
    "study": (1200, 900, "window"),
    "kitchen": (1200, 900, "window"),
    "staircase": (900, 600, "window"),
    "utility": (900, 600, "ventilator"),
    "bathroom": (600, 450, "ventilator"),
    "store": (600, 450, "ventilator"),
    "pooja": (600, 450, "ventilator"),
}


@dataclass
class RoomInfo:
    id: str
    type: str
    cell: Rect
    clear: Rect
    attached_to: str | None
    unit: str | None = None


class OpeningPlanner:
    def __init__(self, level: int, rooms: list[RoomInfo], walls: list[WallSegment]) -> None:
        self.level = level
        self.rooms = {r.id: r for r in rooms}
        self.walls = walls
        self.openings: list[Opening] = []
        self.access: list[AccessEdge] = []
        self.swings: dict[str, list[Rect]] = {}
        self.n = 0

    # ------------------------------------------------------------ geometry
    def usable(self, w: WallSegment) -> tuple[float, float]:
        lo, hi = w.start, w.end
        for rid in w.rooms:
            c = self.rooms[rid].clear
            if w.orientation == "h":
                lo, hi = max(lo, c.x), min(hi, c.x1)
            else:
                lo, hi = max(lo, c.y), min(hi, c.y1)
        return lo, hi

    def links(self, a: str, b: str) -> list[WallSegment]:
        """Walls a door between a and b could go through (never a party wall between two dwellings)."""
        return [w for w in self.walls if len(w.rooms) == 2 and a in w.rooms and b in w.rooms and w.kind != "party"]

    def _face_offset(self, w: WallSegment, room_id: str) -> tuple[float, int]:
        """Distance from the wall reference line to the wall face inside ``room_id`` and side sign."""
        cell = self.rooms[room_id].cell
        if w.orientation == "h":
            sign = 1 if cell.center[1] > w.line else -1
        else:
            sign = 1 if cell.center[0] > w.line else -1
        depth = w.thickness if len(w.rooms) == 1 else w.thickness / 2
        return depth, sign

    def _swing_rect(self, w: WallSegment, center: float, width: float, room_id: str) -> Rect:
        depth, sign = self._face_offset(w, room_id)
        face = w.line + sign * depth
        far = face + sign * width
        if w.orientation == "h":
            return Rect.from_bounds(center - width / 2, face, center + width / 2, far)
        return Rect.from_bounds(face, center - width / 2, far, center + width / 2)

    def _collides(self, w: WallSegment, center: float, width: float) -> bool:
        a, b = center - width / 2, center + width / 2
        for o in self.openings:
            if o.orientation != w.orientation:
                continue
            o_line = o.center[1] if w.orientation == "h" else o.center[0]
            if abs(o_line - w.line) > max(w.thickness, 1.0):
                continue
            oc = o.center[0] if w.orientation == "h" else o.center[1]
            if a < oc + o.width / 2 + MIN_GAP and b > oc - o.width / 2 - MIN_GAP:
                return True
        return False

    def _hinge(self, w: WallSegment, c: float, wd: float, room_id: str) -> tuple[str | None, bool]:
        """The hinge side that lets the open leaf rest against a wall of ``room_id`` (the end of the opening at a
        corner of that room), and whether the open leaf stands across the room where people walk (a hall too
        narrow to pass the leaf, the leaf not folded against a wall)."""
        clear = self.rooms[room_id].clear
        lo, hi = (clear.x, clear.x1) if w.orientation == "h" else (clear.y, clear.y1)
        depth = clear.h if w.orientation == "h" else clear.w  # how far the room reaches away from the wall
        at_lo, at_hi = abs(c - wd / 2 - lo) <= FOLD_TOL, abs(hi - (c + wd / 2)) <= FOLD_TOL
        hinge = "start" if at_lo else "end" if at_hi else None
        kind = self.rooms[room_id].type
        if kind == "passage":  # people walk along it: the open door must leave the way past it, wherever it is hung
            blocks = depth - wd < PASSAGE_CLEAR
        else:
            blocks = hinge is None and kind in HUB_TYPES and depth - wd < WAY_CLEAR
        return hinge, blocks

    def place(self, w: WallSegment, kind: str, width: float, prefer: str = "start",
              swing_room: str | None = None, corner_gap: float = 100.0, min_width: float | None = None,
              strict: bool = True) -> Opening | None:
        """With ``strict``, a door that would swing open across a hall is not placed (see ``_hinge``)."""
        lo, hi = self.usable(w)
        widths = [width]
        if min_width is not None and min_width < width:
            widths.append(min_width)
        for wd in widths:
            if hi - lo < wd + 2 * 50 - TOL_MM:
                continue
            gap = corner_gap if hi - lo >= wd + 2 * corner_gap else 50.0
            pos = {"start": lo + gap + wd / 2, "end": hi - gap - wd / 2, "center": (lo + hi) / 2,
                   # flush to a corner (a jamb's width from it), where a leaf folds back against the wall
                   "start_flush": lo + 50 + wd / 2, "end_flush": hi - 50 - wd / 2}
            order = {"start": ["start", "end", "center"], "end": ["end", "start", "center"],
                     "center": ["center", "start", "end"],
                     "start_flush": ["start_flush", "end_flush", "start", "end", "center"],
                     "end_flush": ["end_flush", "start_flush", "end", "start", "center"]}[prefer]
            if swing_room is not None:
                # a door: first where its leaf folds back against a wall, in the usual order of preference
                order = order + ["start_flush", "end_flush"]
                order = sorted(order, key=lambda k: self._hinge(w, pos[k], wd, swing_room)[0] is None)
            for key in order:
                c = pos[key]
                if c - wd / 2 < lo + 50 - TOL_MM or c + wd / 2 > hi - 50 + TOL_MM:
                    continue
                if self._collides(w, c, wd):
                    continue
                swing_sq = None
                fold: str | None = None
                if swing_room is not None:
                    fold, blocks = self._hinge(w, c, wd, swing_room)
                    if strict and blocks:
                        continue
                    swing_sq = self._swing_rect(w, c, wd, swing_room)
                    clear = self.rooms[swing_room].clear
                    if not clear.contains(swing_sq, tol=5.0):
                        continue
                    if any(s.intersection_area(swing_sq) > 1.0 for s in self.swings.get(swing_room, [])):
                        continue
                self.n += 1
                hinge = None
                sign = None
                if swing_room is not None:
                    hinge = fold or ("start" if key.startswith("start") or key == "center" else "end")
                    sign = self._face_offset(w, swing_room)[1]
                    self.swings.setdefault(swing_room, []).append(swing_sq)  # type: ignore[arg-type]
                center = (c, w.line) if w.orientation == "h" else (w.line, c)
                sill, head = (None, 2100.0)
                if kind == "window":
                    sill = 900.0
                elif kind == "ventilator":
                    sill = 1800.0
                op = Opening(id=f"L{self.level}-O{self.n}", kind=kind, wall_id=w.id, orientation=w.orientation,
                             rooms=list(w.rooms), center=center, width=wd, swing_room=swing_room, hinge=hinge,
                             swing_sign=sign, sill_mm=sill, head_mm=head)
                self.openings.append(op)
                return op
        return None

    # ------------------------------------------------------------ doors
    def plan_doors(self, starts: list[str] | str | None, entrances: list[tuple[str, str, str]], vastu: bool) -> None:
        """``starts``: where people arrive on an upper floor (its staircases); ``entrances`` = (room_id, world
        direction, door kind) on the ground floor, main entrance first."""
        starts = [starts] if isinstance(starts, str) else list(starts or [])
        reachable: set[str] = set()
        for rid, direction, kind in entrances:
            # a flat planned on its own: its front door is on the corridor side
            ext = [w for w in self.walls if w.rooms == [rid] and w.exterior_direction == direction
                   and w.kind in ("exterior", "corridor")]
            ext.sort(key=lambda w: -(w.end - w.start))
            prefer = "end" if vastu else "center"
            # hung so it does not stand open across the hall it opens into; failing that, as it fits
            if not any(self.place(w, kind, 1000.0, prefer=prefer, swing_room=rid, corner_gap=450.0) for w in ext):
                any(self.place(w, kind, 1000.0, prefer=prefer, swing_room=rid, corner_gap=450.0, strict=False) for w in ext)
            reachable.add(rid)
        reachable |= set(starts)
        # parking is reached from the road
        reachable |= {r.id for r in self.rooms.values() if r.type == "parking"}

        def link(a: str, b: str, kind: str, width: float, swing: str | None, min_width: float | None = None) -> bool:
            cands = sorted(self.links(a, b), key=lambda w: -(self.usable(w)[1] - self.usable(w)[0]))
            prefer = "center" if kind == "opening" else "start"
            stair = next((x for x in (a, b) if self.rooms[x].type == "staircase"), None)
            # a door opens into ``swing``; where it would stand open across a hall there, into the other room (a
            # door opening onto a staircase or into a lift is never hung that way); the last resort as before
            other = a if swing == b else b
            tries = [(swing, True)]
            if swing is not None and self.rooms[other].type not in ("staircase", "lift"):
                tries.append((other, True))
            tries.append((swing, False))
            for sw, strict in tries:
                for w in cands:
                    if stair is not None and kind == "opening":
                        # into a staircase: flush against the stair's nearer side wall, so the opening stands in front
                        # of the first step (the stair is laid out from where its opening is)
                        lo, hi = self.usable(w)
                        c = self.rooms[stair].clear
                        s_lo, s_hi = (c.x, c.x1) if w.orientation == "h" else (c.y, c.y1)
                        prefer = "start_flush" if lo - s_lo <= s_hi - hi else "end_flush"
                    op = self.place(w, kind, width, prefer=prefer, swing_room=sw, min_width=min_width, strict=strict)
                    if op is not None:
                        self.access.append(AccessEdge(a=a, b=b, opening_id=op.id))
                        return True
                if swing is None:
                    break
            return False

        def may(a: str, b: str) -> bool:
            ra, rb = self.rooms[a], self.rooms[b]
            return may_enter(ra.unit, ra.type, rb.unit, rb.type, HUB_TYPES)

        # 1) open network: hubs (+ staircase as a leaf on ground, as the start upstairs); a home's front door
        # from a common lobby is a real door, once per home
        entered: set[str] = set()
        changed = True
        while changed:
            changed = False
            for a in sorted(reachable):
                ta = self.rooms[a].type
                if ta not in HUB_TYPES and not (ta == "staircase" and a in starts):
                    continue
                for b, rb in self.rooms.items():
                    if b in reachable or not self.links(a, b) or not may(a, b):
                        continue
                    if unit_of(rb.unit) != unit_of(self.rooms[a].unit):
                        if unit_of(rb.unit) not in entered and link(a, b, "door", 1000.0, b, min_width=900.0):
                            entered.add(unit_of(rb.unit))
                            reachable.add(b)
                            changed = True
                    elif rb.type in HUB_TYPES or rb.type == "staircase":
                        if link(a, b, "opening", 1200.0 if rb.type in HUB_TYPES else 1000.0, None, min_width=900.0):
                            reachable.add(b)
                            changed = True

        # 2) every other room gets a door from its preferred reachable neighbour
        changed = True
        while changed:
            changed = False
            pending = [r for r in self.rooms.values() if r.id not in reachable]
            pending.sort(key=lambda r: (r.attached_to is not None, CATALOG[r.type].privacy_rank, r.id))
            for r in pending:
                if r.attached_to:
                    allowed: list[str] = [r.attached_to]
                else:
                    order = list(ACCESS_FROM.get(r.type, ()))
                    if r.type == "terrace":
                        order.append("bedroom")
                    if r.type == "lift" and unit_of(r.unit) == COMMON:  # a building's lift opens onto its lobby
                        order = ["lobby"] + [t for t in order if t != "lobby"]
                    allowed = [x for t in order for x in sorted(self.rooms) if self.rooms[x].type == t]
                for p in allowed:
                    if p not in reachable or not self.links(r.id, p) or not may(p, r.id):
                        continue
                    width = CATALOG[r.type].door_width_mm
                    # a lift has its own sliding doors: drawn as an opening, no swing into the car
                    kind, swing = ("opening", None) if r.type == "lift" else ("door", r.id)
                    if link(p, r.id, kind, width, swing, min_width=min(width, 750.0)):
                        reachable.add(r.id)
                        changed = True
                        break

    # ------------------------------------------------------------ windows
    def plan_windows(self, ventilation: str) -> None:
        for rid, r in sorted(self.rooms.items()):
            rule = WINDOW_RULES.get(r.type)
            if rule is None:
                continue
            pref, minimum, kind = rule
            eligible = []
            for w in self.walls:
                if rid not in w.rooms:
                    continue
                if len(w.rooms) == 1 and w.kind == "exterior":
                    eligible.append(w)
                elif len(w.rooms) == 2:
                    other = w.rooms[0] if w.rooms[1] == rid else w.rooms[1]
                    if self.rooms[other].type == "terrace":
                        eligible.append(w)
            eligible.sort(key=lambda w: -(w.end - w.start))
            want = 1
            if kind == "window" and r.type not in ("kitchen", "staircase") and len(eligible) > 1:
                if ventilation == "high" or r.clear.area / 1e6 >= 12.0:
                    want = 2
            placed = 0
            used_dirs: set[str] = set()
            for w in eligible:
                if placed >= want:
                    break
                d = w.exterior_direction or f"{w.orientation}{w.line:.0f}"
                if d in used_dirs:
                    continue
                lo, hi = self.usable(w)
                width = min(pref, (hi - lo) - 600)
                if width < minimum:
                    continue
                if self.place(w, kind, width, prefer="center", corner_gap=300.0, min_width=minimum):
                    placed += 1
                    used_dirs.add(d)
