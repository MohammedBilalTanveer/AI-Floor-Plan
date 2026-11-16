"""Egress: how far each room is from the way out, along the doors people would walk through.

Ground floor: the way out is the main door (or a side door). Upper floors: the staircase (the walk down it is not
counted: the stair is the enclosed way out). The walk starts at the room's centre, goes door centre to door centre
(straight lines through each room) and ends at the exit. The shorter route is chosen counting ``DOOR_M`` more for each
door passed (0.5 s at a walking pace of 1.2 m/s); the travel reported is the length in metres. A room is flagged when it has only one way out (a door on its route that, if blocked, cuts it off) and the
walk is longer than ``MAX_TRAVEL_M``; a passage with only one way out that is longer than ``MAX_DEAD_END_M`` is a
dead end. Concept-design heuristics, not a fire-code check: a qualified person must review the escape routes.
"""
from __future__ import annotations

import heapq
import math
from dataclasses import dataclass

from app.domain.catalog import CATALOG
from app.domain.plan import BuildingPlan, FloorPlan

DOOR_M = 0.6  # 0.5 s at 1.2 m/s, added for every door passed
MAX_TRAVEL_M = 15.0
MAX_DEAD_END_M = 6.0
EXIT_KINDS = ("main_door", "side_door")
SKIP_CATEGORIES = ("open", "circulation")
SKIP_TYPES = ("shaft", "void")


@dataclass(frozen=True)
class RoomEgress:
    room_id: str
    name: str
    level: int
    travel_m: float
    doors: int
    single_exit: bool

    @property
    def flagged(self) -> bool:
        return self.single_exit and self.travel_m > MAX_TRAVEL_M


@dataclass(frozen=True)
class DeadEnd:
    room_id: str
    name: str
    level: int
    length_m: float


@dataclass
class EgressReport:
    rooms: list[RoomEgress]
    dead_ends: list[DeadEnd]

    @property
    def flagged(self) -> list[RoomEgress]:
        return [r for r in self.rooms if r.flagged]


def _dist_m(a: tuple[float, float], b: tuple[float, float]) -> float:
    return math.hypot(a[0] - b[0], a[1] - b[1]) / 1000.0


def _floor_egress(fl: FloorPlan) -> tuple[list[RoomEgress], list[DeadEnd]]:
    rooms = {r.id: r for r in fl.rooms}
    ops = {o.id: o for o in fl.openings}
    # doors between rooms (the access graph) and doors to the outside
    edges = [(e.a, e.b, ops[e.opening_id].center) for e in fl.access if e.opening_id in ops and e.a in rooms and e.b in rooms]
    outside = [(o.rooms[0], o.center) for o in fl.openings if o.kind in EXIT_KINDS and o.rooms and o.rooms[0] in rooms]
    stairs = [r.id for r in fl.rooms if r.type == "staircase"]
    targets: dict[str, tuple[float, float] | None]
    if fl.level == 0 and outside:
        targets = {rid: c for rid, c in outside}  # room -> the exit door's centre
    else:
        targets = {rid: None for rid in stairs}  # the stair room itself is the exit: entering it is leaving the floor
    if not targets or not edges:
        return [], []
    # Dijkstra from the exit over doors; a door node is the access edge's index, the exit door a node of its own
    n = len(edges)
    door_rooms = [(a, b) for a, b, _ in edges]
    centres = [c for _, _, c in edges]
    by_room: dict[str, list[int]] = {}
    for i, (a, b) in enumerate(door_rooms):
        by_room.setdefault(a, []).append(i)
        by_room.setdefault(b, []).append(i)
    cost = [math.inf] * n
    heap: list[tuple[float, int]] = []
    for rid, c in targets.items():
        for i in by_room.get(rid, []):
            # from this door to the exit: straight to the exit door in the entrance room; entering the stair room costs the door
            d = (_dist_m(centres[i], c) if c is not None else 0.0) + DOOR_M
            if d < cost[i]:
                cost[i] = d
                heapq.heappush(heap, (d, i))
    while heap:
        d, i = heapq.heappop(heap)
        if d > cost[i]:
            continue
        for rid in door_rooms[i]:
            if rid in targets:  # beyond the exit room nothing is shorter
                continue
            for j in by_room.get(rid, []):
                if j == i:
                    continue
                nd = d + _dist_m(centres[i], centres[j]) + DOOR_M
                if nd < cost[j]:
                    cost[j] = nd
                    heapq.heappush(heap, (nd, j))

    def route(rid: str) -> tuple[float, list[int]] | None:
        """(metres, doors on the route) from the room's centre, or None when no door leads out."""
        if rid in targets:
            c = targets[rid]
            return ((_dist_m(rooms[rid].clear.center, c) if c is not None else 0.0), [])
        best = None
        for i in by_room.get(rid, []):
            if cost[i] == math.inf:
                continue
            tot = _dist_m(rooms[rid].clear.center, centres[i]) + cost[i]
            if best is None or tot < best[0]:
                best = (tot, i)
        if best is None:
            return None
        # walk the route back: the doors passed, nearest the room first
        doors, i = [best[1]], best[1]
        while True:
            nxt = None
            for rid2 in door_rooms[i]:
                if rid2 in targets:
                    continue
                for j in by_room.get(rid2, []):
                    if j != i and j not in doors and abs(cost[j] + _dist_m(centres[i], centres[j]) + DOOR_M - cost[i]) < 1e-6:
                        nxt = j
            if nxt is None:
                break
            doors.append(nxt)
            i = nxt
            if len(doors) > n:
                break
        # the length of that route in metres (the door allowance only chose between routes)
        pts = [rooms[rid].clear.center, *[centres[j] for j in doors]]
        last = next((c for rid2 in door_rooms[doors[-1]] for r2, c in [(rid2, targets.get(rid2))] if r2 in targets), None)
        if last is not None:
            pts.append(last)
        return sum(_dist_m(a, b) for a, b in zip(pts, pts[1:])), doors

    def reaches_exit(start: str, blocked: int) -> bool:
        seen, stack = {start}, [start]
        while stack:
            r = stack.pop()
            if r in targets:
                return True
            for i in by_room.get(r, []):
                if i == blocked:
                    continue
                for o in door_rooms[i]:
                    if o not in seen:
                        seen.add(o)
                        stack.append(o)
        return False

    results: list[RoomEgress] = []
    dead: list[DeadEnd] = []
    for r in fl.rooms:
        if r.id in targets or r.type in SKIP_TYPES:
            continue
        cat = CATALOG[r.type].category
        rt = route(r.id)
        if rt is None:
            continue
        travel, doors = rt
        # one way out: some door on the route cuts the room off when blocked
        single = bool(doors) and any(not reaches_exit(r.id, d) for d in doors)
        if cat in SKIP_CATEGORIES:
            if r.type == "passage" and single and r.clear.long_side / 1000.0 > MAX_DEAD_END_M:
                dead.append(DeadEnd(r.id, r.name, fl.level, r.clear.long_side / 1000.0))
            continue
        results.append(RoomEgress(r.id, r.name, fl.level, travel, len(doors), single))
    return results, dead


def analyse_egress(plan: BuildingPlan) -> EgressReport:
    rooms: list[RoomEgress] = []
    dead: list[DeadEnd] = []
    for fl in plan.floors:
        a, b = _floor_egress(fl)
        rooms += a
        dead += b
    return EgressReport(rooms, dead)
