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

from collections.abc import Callable
from dataclasses import dataclass

from app.domain.catalog import CATALOG, HUB_TYPES, access_from
from app.domain.footprint import COMMON, landing_entry, may_enter, unit_of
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
CORE_LOBBY_SUFFIX = "_clobby"  # id suffix of a stair core's lobby (planning/topology.py)
LANDING_PERSON_MM = 700.0  # of a doorway onto a stair's floor landing, at least this much opens onto it
# tried in turn round a door's target point: there, then a little either side of it
TARGET_STEPS_MM = (0.0, -300.0, 300.0, -600.0, 600.0)


@dataclass
class RoomInfo:
    id: str
    type: str
    cell: Rect
    clear: Rect
    attached_to: str | None
    unit: str | None = None


# a staircase's way in that spans its whole side (within this) could start the flights at either end
FOOT_TIE_MM = 300.0
LIFT_BESIDE_MM = 400.0  # a lift this close past a staircase's end (one wall between) stands at that end
LEAF_MM = 60.0  # a door leaf's thickness, open against a wall
# a main door into a stair lobby takes Vastu's best spot on its wall only within this of where the stairs start
DOOR_NEAR_STAIRS_MM = 1500.0
MAIN_DOOR_CORNER_GAP_MM = 450.0  # a main door stands at least this far from the corners of the wall it is in


class OpeningPlanner:
    def __init__(self, level: int, rooms: list[RoomInfo], walls: list[WallSegment]) -> None:
        self.level = level
        self.rooms = {r.id: r for r in rooms}
        self.walls = walls
        self.openings: list[Opening] = []
        self.access: list[AccessEdge] = []
        self.swings: dict[str, list[Rect]] = {}
        # where each door's open leaf rests, by the room it opens into
        self.leaves: dict[str, list[tuple[Rect, Opening]]] = {}
        self.n = 0
        # each staircase's floor landing, once its first opening has fixed which end is its foot
        self.stair_foot: dict[str, Rect] = {}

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

    def _stair_start_along(self, lobby: str, w: WallSegment) -> float | None:
        """For a stair core's lobby: the point along its outside wall ``w`` nearest where its staircase will start (the
        end of their shared wall that ``link`` gives the stairs' way in), or None for any other room."""
        if not lobby.endswith(CORE_LOBBY_SUFFIX):
            return None
        for sid, r in sorted(self.rooms.items()):
            if r.type != "staircase":
                continue
            for sw in self.links(lobby, sid):
                if sw.orientation != w.orientation:
                    return sw.line  # the stairs beside the lobby: its side against them (their foot is at the road end)
                lo, hi = self.usable(sw)
                c = r.clear
                s_lo, s_hi = (c.x, c.x1) if sw.orientation == "h" else (c.y, c.y1)
                return lo if lo - s_lo <= s_hi - hi else hi  # behind the lobby: the end the flights start from
        return None

    def _entry_passage(self, lobby: str, pid: str) -> bool:
        """Whether ``pid`` is a passage beside the stair core's ``lobby`` that leads on into a hall of the home (the room
        the home's front door off the lobby should open into, not a hall that merely comes first by name)."""
        p = self.rooms[pid]
        if p.type != "passage" or not self.links(lobby, pid):
            return False
        return any(x != lobby and x != pid and self.rooms[x].type in HUB_TYPES and not x.endswith(CORE_LOBBY_SUFFIX)
                   and unit_of(self.rooms[x].unit) == unit_of(p.unit) and self.links(pid, x) for x in self.rooms)

    def _lift_end(self, stair: str, w: WallSegment) -> str | None:
        """Which end of the staircase (along ``w``: "lo" or "hi") a lift stands against, end to end with the flights,
        or None. The lift is pinned on every floor, so this picks the same foot all the way up."""
        c = self.rooms[stair].clear
        for r in self.rooms.values():
            if r.type != "lift":
                continue
            lf = r.clear
            if w.orientation == "h":
                (a0, a1), (s0, s1), (l0, l1) = (lf.y, lf.y1), (c.y, c.y1), (lf.x, lf.x1)
                lo, hi = c.x, c.x1
            else:
                (a0, a1), (s0, s1), (l0, l1) = (lf.x, lf.x1), (c.x, c.x1), (lf.y, lf.y1)
                lo, hi = c.y, c.y1
            if min(a1, s1) - max(a0, s0) < 0.5 * min(a1 - a0, s1 - s0):
                continue  # not in line with the flights
            if 0.0 <= l0 - hi <= LIFT_BESIDE_MM:
                return "hi"
            if 0.0 <= lo - l1 <= LIFT_BESIDE_MM:
                return "lo"
        return None

    def _road_line(self, road: str | None, w: WallSegment) -> float | None:
        """Where the road-side face of the building is, across ``w`` (None when ``w`` runs along the road)."""
        lines = [x.line for x in self.walls if road and x.exterior_direction == road and x.orientation != w.orientation]
        return lines[0] if lines else None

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

    def _leaf_doors(self, w: WallSegment, c: float, wd: float) -> list[Opening]:
        """The doors already hung in a room beside ``w`` whose open leaf would rest across a way through it at ``c``."""
        reach = w.thickness / 2 + 150.0
        strip = (Rect(x=c - wd / 2, y=w.line - reach, w=wd, h=2 * reach) if w.orientation == "h"
                 else Rect(x=w.line - reach, y=c - wd / 2, w=2 * reach, h=wd))
        return [o for rid in w.rooms for leaf, o in self.leaves.get(rid, []) if leaf.intersection_area(strip) > 1.0]

    def _rehang(self, o: Opening) -> None:
        """Hang a door from its other jamb, when its leaf would then cover less (no doorway, or a store's door rather
        than the lift's or the stairs')."""
        other = "end" if o.hinge == "start" else "start"
        if o.swing_room is None or self._leaf_covers(o, other) >= self._leaf_covers(o, o.hinge):  # type: ignore[arg-type]
            return
        w = next(x for x in self.walls if x.id == o.wall_id)
        c = o.center[0] if o.orientation == "h" else o.center[1]
        into = self.rooms[o.swing_room]
        if into.type in HUB_TYPES:
            # never so the open leaf stands across a hall: it must rest against the wall there, or leave the way past
            clear = into.clear
            lo, hi, depth = (clear.x, clear.x1, clear.h) if o.orientation == "h" else (clear.y, clear.y1, clear.w)
            hinge_at = c - o.width / 2 if other == "start" else c + o.width / 2
            rests = min(abs(hinge_at - lo), abs(hi - hinge_at)) <= FOLD_TOL
            need = PASSAGE_CLEAR if into.type == "passage" else WAY_CLEAR
            if (into.type == "passage" or not rests) and depth - o.width < need:
                return
        o.hinge = other  # type: ignore[assignment]
        self.leaves[o.swing_room] = [(self._leaf_rect(w, c, o.width, o.swing_room, other), d) if d is o else (r, d)
                                     for r, d in self.leaves[o.swing_room]]

    def _leaf_rect(self, w: WallSegment, c: float, wd: float, room_id: str, hinge: str) -> Rect:
        """The open leaf of a door in ``w`` at ``c``, resting square to the wall at its hinge side."""
        depth, sign = self._face_offset(w, room_id)
        face = w.line + sign * depth
        p = c - wd / 2 if hinge == "start" else c + wd / 2
        a, b = sorted((face, face + sign * wd))
        return (Rect(x=p - LEAF_MM / 2, y=a, w=LEAF_MM, h=b - a) if w.orientation == "h"
                else Rect(x=a, y=p - LEAF_MM / 2, w=b - a, h=LEAF_MM))

    def place(self, w: WallSegment, kind: str, width: float, prefer: str = "start",
              swing_room: str | None = None, corner_gap: float = 100.0, min_width: float | None = None,
              strict: bool = True, target: float | None = None,
              within: tuple[float, float] | None = None, fixed_spot: bool = False,
              enters: str | None = None) -> Opening | None:
        """``fixed_spot``: the way in stands where it must (a staircase's, at its foot), not moved clear of a door's
        open leaf: that door is hung from its other jamb instead, where it can be.
        With ``strict``, a door that would swing open across a hall is not placed (see ``_hinge``).
        ``target``: a point along the wall the opening should sit at (or as near as it fits) before ``prefer``.
        ``within``: a staircase's floor landing along the wall: the opening must open onto it by at least a person's
        width (one a little wider than the landing may run past it beside the first step)."""
        lo0, hi0 = self.usable(w)
        widths = [width]
        if min_width is not None and min_width < width:
            widths.append(min_width)
        for wd in widths:
            lo, hi = lo0, hi0
            if within is not None:
                spill = max(0.0, wd - LANDING_PERSON_MM)
                lo, hi = max(lo, within[0] - spill), min(hi, within[1] + spill)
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
            if target is not None:
                t = min(max(target, lo + gap + wd / 2), hi - gap - wd / 2)
                near = [f"target{i}" for i in range(len(TARGET_STEPS_MM))]
                pos.update({k: t + off for k, off in zip(near, TARGET_STEPS_MM)})
                order = near + order
            if swing_room is not None:
                # a door: first where its leaf folds back against a wall, in the usual order of preference
                order = order + ["start_flush", "end_flush"]
                if target is None:
                    order = sorted(order, key=lambda k: self._hinge(w, pos[k], wd, swing_room)[0] is None)
                else:  # with a target: anywhere the open leaf leaves the way clear, the target first
                    def rank(k: str) -> tuple[bool, bool, bool]:
                        fold, blocks = self._hinge(w, pos[k], wd, swing_room)
                        return blocks, not k.startswith("target"), fold is None
                    order = sorted(order, key=rank)
            if kind in ("door", "opening") and not fixed_spot:
                # first anywhere clear of the doors already hung: not where an open leaf would stand across this way
                order = sorted(order, key=lambda k: bool(self._leaf_doors(w, pos[k], wd)))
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
                rooms = list(w.rooms)
                first = enters if enters in rooms else swing_room  # ``enters``: the room a front door leads into
                if kind in ("main_door", "side_door") and first in rooms:
                    # (a front door from the car porch: the room it opens into first, as for any front door)
                    rooms = [first] + [x for x in rooms if x != first]
                op = Opening(id=f"L{self.level}-O{self.n}", kind=kind, wall_id=w.id, orientation=w.orientation,
                             rooms=rooms, center=center, width=wd, swing_room=swing_room, hinge=hinge,
                             swing_sign=sign, sill_mm=sill, head_mm=head)
                self.openings.append(op)
                if swing_room is not None and hinge is not None:
                    self.leaves.setdefault(swing_room, []).append((self._leaf_rect(w, c, wd, swing_room, hinge), op))
                if kind in ("door", "opening"):
                    for d in self._leaf_doors(w, c, wd):  # a door whose open leaf would cover this way: the other jamb
                        if d is not op:
                            self._rehang(d)
                return op
        return None

    # ------------------------------------------------------------ doors
    def plan_doors(self, starts: list[str] | str | None, entrances: list[tuple[str, str, str]], vastu: bool,
                   door_target: Callable[[WallSegment, float, float], float | None] | None = None,
                   stair_foot: Callable[[str, Opening], Rect] | None = None, road: str | None = None,
                   good_door: Callable[[WallSegment, float, float], float | None] | None = None) -> None:
        """``starts``: where people arrive on an upper floor (its staircases); ``entrances`` = (room_id, world
        direction, door kind) on the ground floor, main entrance first. ``door_target(wall, lo, hi)``: where
        along that wall's free span the main door should sit (Vastu's good entrance segment), if anywhere. ``road``: the
        road side (world direction), where the main door is: a staircase's foot goes to the end of its way in nearer it.
        ``good_door``: like ``door_target``, but only a spot on a traditionally good pada (else None)."""
        starts = [starts] if isinstance(starts, str) else list(starts or [])
        reachable: set[str] = set()
        for rid, direction, kind in entrances:
            # a flat planned on its own: its front door is on the corridor side
            ext = [w for w in self.walls if w.rooms == [rid] and w.exterior_direction == direction
                   and w.kind in ("exterior", "corridor")]
            if not ext:
                # a narrow plot: the room is entered from the car porch, through the wall between them
                ext = [w for w in self.walls if len(w.rooms) == 2 and rid in w.rooms and w.kind == "exterior"
                       and any(self.rooms[x].type == "parking" for x in w.rooms if x != rid)]
            ext.sort(key=lambda w: -(w.end - w.start))
            prefer = "end" if vastu else "center"
            stair_entry = self.rooms[rid].type == "staircase"
            if stair_entry:
                # an open stilt's staircase, entered from the parking: through its end wall facing the road (its foot,
                # the same end the homes above open off), the door opening out into the parking, clear of the steps
                across = "h" if direction in ("north", "south") else "v"
                ext.sort(key=lambda w: (w.orientation != across, -(w.end - w.start)))
                prefer = "start_flush"  # in front of one flight

            def aim(w: WallSegment) -> float | None:
                # into a stair lobby: by where the stairs start, so they are the first thing inside the door; on a good
                # Vastu pada of that wall instead when one is still that close
                if stair_entry:
                    return None
                near = self._stair_start_along(rid, w) if kind == "main_door" else None
                if near is not None:
                    lo, hi = self.usable(w)  # (only where the door can stand: clear of the room's corners)
                    pada = good_door(w, lo + MAIN_DOOR_CORNER_GAP_MM, hi - MAIN_DOOR_CORNER_GAP_MM) if good_door else None
                    return pada if pada is not None and abs(pada - near) <= DOOR_NEAR_STAIRS_MM else near
                return door_target(w, *self.usable(w)) if door_target is not None and kind == "main_door" else None
            def swing(w: WallSegment) -> str:
                return next((x for x in w.rooms if x != rid), rid) if stair_entry else rid

            def gap(w: WallSegment) -> float:  # (a stair's end wall is only two flights wide: no corner gap to spare)
                return 50.0 if stair_entry else MAIN_DOOR_CORNER_GAP_MM
            # hung so it does not stand open across the hall it opens into; failing that, as it fits
            if not any(self.place(w, kind, 1000.0, prefer=prefer, swing_room=swing(w), corner_gap=gap(w),
                                  target=aim(w), enters=rid) for w in ext):
                any(self.place(w, kind, 1000.0, prefer=prefer, swing_room=swing(w), corner_gap=gap(w),
                               strict=False, target=aim(w), enters=rid) for w in ext)
            reachable.add(rid)
        reachable |= set(starts)
        # parking is reached from the road
        if self.level >= 0:  # (below ground it gets a door from the halls)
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
            foot = self.stair_foot.get(stair) if stair is not None else None
            for sw, strict in tries:
                for w in cands:
                    within = None
                    if foot is not None:
                        # the stair's foot is fixed: a further way in must open onto its floor landing, not onto the
                        # flights or the half landing (unusable, though it looks like a way in on the drawing)
                        across = (foot.y, foot.y1) if w.orientation == "h" else (foot.x, foot.x1)
                        if not across[0] - w.thickness - 1.0 <= w.line <= across[1] + w.thickness + 1.0:
                            continue
                        within = (foot.x, foot.x1) if w.orientation == "h" else (foot.y, foot.y1)
                    if stair is not None and kind == "opening":
                        # into a staircase: flush against the stair's nearer side wall, so the opening stands in front
                        # of the first step (the stair is laid out from where its opening is)
                        lo, hi = self.usable(w)
                        c = self.rooms[stair].clear
                        s_lo, s_hi = (c.x, c.x1) if w.orientation == "h" else (c.y, c.y1)
                        prefer = "start_flush" if lo - s_lo <= s_hi - hi else "end_flush"
                        front = self._road_line(road, w)
                        lift_end = self._lift_end(stair, w)
                        if abs((lo - s_lo) - (s_hi - hi)) <= FOOT_TIE_MM and lift_end is not None:
                            # either end can be the foot: the one the lift stands at, so the lift doors open right
                            # beside the first step (at the other end the lift would meet the half landing, walled off)
                            prefer = "start_flush" if lift_end == "lo" else "end_flush"
                        elif front is not None and abs((lo - s_lo) - (s_hi - hi)) <= FOOT_TIE_MM:
                            # either end can be the foot: the one nearer the road, where the main door is, so the
                            # stairs start right inside the entrance (the same end on every floor, so flights stack)
                            prefer = "start_flush" if abs(lo - front) <= abs(hi - front) else "end_flush"
                    op = self.place(w, kind, width, prefer=prefer, swing_room=sw, min_width=min_width, strict=strict,
                                    within=within, fixed_spot=stair is not None and kind == "opening")
                    if op is not None:
                        self.access.append(AccessEdge(a=a, b=b, opening_id=op.id))
                        if stair is not None and kind == "opening" and foot is None and stair_foot is not None:
                            self.stair_foot[stair] = stair_foot(stair, op)
                        return True
                if swing is None:
                    break
            return False

        landing = self.level > 0 and landing_entry(list(self.rooms.values()))

        def may(a: str, b: str) -> bool:
            ra, rb = self.rooms[a], self.rooms[b]
            return may_enter(ra.unit, ra.type, rb.unit, rb.type, HUB_TYPES, landing)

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
                # the stair core's own lobby first: a staircase's first way in fixes which end is its foot, and that is
                # the end its lobby stands at on every floor
                # (and a home's front door off the lobby opens into the entrance passage beside it when there is one, not
                # into whichever hall comes first by name: that left the passage a dead end behind the living room)
                lobby_a = a.endswith(CORE_LOBBY_SUFFIX)
                for b, rb in sorted(self.rooms.items(), key=lambda kv: (not kv[0].endswith(CORE_LOBBY_SUFFIX),
                                                                       not (lobby_a and self._entry_passage(a, kv[0])))):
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
                    order = list(access_from(r.type, r.id))
                    if r.type == "terrace":
                        order.append("bedroom")
                    if r.type == "lift" and unit_of(r.unit) == COMMON:  # a building's lift opens onto its lobby
                        order = ["lobby"] + [t for t in order if t != "lobby"]
                    allowed = [x for t in order for x in sorted(self.rooms) if self.rooms[x].type == t]
                for p in allowed:
                    if p not in reachable or not self.links(r.id, p) or not may(p, r.id):
                        continue
                    if unit_of(self.rooms[p].unit) != unit_of(r.unit):
                        continue  # a home is entered once, through its front door (step 1), never by a second door
                    width = CATALOG[r.type].door_width_mm
                    # a lift has its own sliding doors: drawn as an opening, no swing into the car
                    kind, swing = ("opening", None) if r.type == "lift" else ("door", r.id)
                    if link(p, r.id, kind, width, swing, min_width=min(width, 750.0)):
                        reachable.add(r.id)
                        changed = True
                        break
        self._free_leaves()

    def _leaf_covers(self, o: Opening, hinge: str) -> int:
        """Whether ``o``'s leaf, hinged at ``hinge`` and opened back against the wall beside it, would stand across
        another doorway of the room it opens into: 2 across the lift's doors or the stairs' way in, 1 across another
        doorway, 0 across none."""
        walls = {w.id: w for w in self.walls}
        w = walls.get(o.wall_id)
        if w is None or o.swing_room is None:
            return False
        depth, sign = self._face_offset(w, o.swing_room)
        along = o.center[0] if o.orientation == "h" else o.center[1]
        p = along - o.width / 2 if hinge == "start" else along + o.width / 2
        face = w.line + sign * depth
        leaf = (min(face, face + sign * o.width), max(face, face + sign * o.width))
        worst = 0
        for q in self.openings:
            if q is o or q.kind in ("window", "ventilator") or q.orientation == o.orientation:
                continue
            if o.swing_room not in q.rooms:
                continue
            qw = walls.get(q.wall_id)
            q_line = q.center[0] if q.orientation == "v" else q.center[1]
            if abs(q_line - p) > (qw.thickness if qw else 230.0) / 2 + 150.0:
                continue
            qa = q.center[1] if q.orientation == "v" else q.center[0]
            if min(leaf[1], qa + q.width / 2) - max(leaf[0], qa - q.width / 2) > 50.0:
                core = any(self.rooms[x].type in ("lift", "staircase") for x in q.rooms if x in self.rooms)
                worst = max(worst, 2 if core else 1)
        return worst

    def _free_leaves(self) -> None:
        """A door whose open leaf would cover another doorway is hung from its other jamb, when that side is clear."""
        for o in self.openings:
            if o.hinge is None or o.swing_room is None:
                continue
            if self._leaf_covers(o, o.hinge):
                self._rehang(o)

    # ------------------------------------------------------------ windows
    def plan_windows(self, ventilation: str, prefer_ne: bool = False) -> None:
        """``prefer_ne`` (Vastu: more openings toward the north and east): a room's windows go on its north and east walls
        first, the longest wall first among them, then on the others."""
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
            if prefer_ne:
                eligible.sort(key=lambda w: (w.exterior_direction not in ("north", "east"), -(w.end - w.start)))
            else:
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
                if (self.place(w, kind, width, prefer="center", corner_gap=300.0, min_width=minimum)
                        or self._place_in_gap(w, kind, pref, minimum)):
                    placed += 1
                    used_dirs.add(d)

    def free_gaps(self, w: WallSegment) -> list[tuple[float, float]]:
        """The stretches of ``w``'s usable length clear of the openings already on its line (each kept ``MIN_GAP`` from
        them), longest first."""
        lo, hi = self.usable(w)
        taken = []
        for o in self.openings:
            if o.orientation != w.orientation:
                continue
            o_line = o.center[1] if w.orientation == "h" else o.center[0]
            if abs(o_line - w.line) > max(w.thickness, 1.0):
                continue
            oc = o.center[0] if w.orientation == "h" else o.center[1]
            taken.append((oc - o.width / 2 - MIN_GAP, oc + o.width / 2 + MIN_GAP))
        gaps, at = [], lo
        for a, b in sorted(taken):
            if a > at:
                gaps.append((at, min(a, hi)))
            at = max(at, b)
        if at < hi:
            gaps.append((at, hi))
        return sorted((g for g in gaps if g[1] > g[0]), key=lambda g: g[0] - g[1])

    def _place_in_gap(self, w: WallSegment, kind: str, pref: float, minimum: float) -> Opening | None:
        """A window that fits none of a wall's usual spots (its start, end or centre: a door stands across them, say)
        in the longest clear stretch beside the openings already there, as wide as that stretch allows down to the
        room's minimum (a living room's south wall with the main door in its middle still gets its window)."""
        lo, hi = self.usable(w)
        for a, b in self.free_gaps(w):
            # a gap's end at an opening is already ``MIN_GAP`` clear of it; only an end at the wall's end keeps a
            # jamb's width (50 mm) from the corner, as ``place`` does (F-036: both ends lost 50 mm, and a 985 mm
            # stretch beside a living room's door could not take its 900 mm window)
            a1 = a + (50.0 if a <= lo + TOL_MM else 0.0)
            b1 = b - (50.0 if b >= hi - TOL_MM else 0.0)
            width = min(pref, b1 - a1)
            if width < minimum - TOL_MM:
                continue
            op = self.place(w, kind, width, prefer="center", corner_gap=50.0, target=(a1 + b1) / 2)
            if op is not None:
                return op
        return None
