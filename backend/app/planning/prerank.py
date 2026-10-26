"""Cheap Vastu estimate for a slicing tree *before* it is solved.

The solver only sizes the arrangements it is given, and early stopping keeps the first good ones, so the
order in which arrangements are tried decides which plans the user sees. When Vastu is selected, trees
are ordered by an estimate of where their key rooms will end up:

  approx_cells — lay the tree out proportionally (each child gets width/depth in proportion to its
                 rooms' target areas); microseconds per tree, close enough to know which corner a
                 room lands in.
  estimate     — map those cells to the world frame (road side, setbacks, optional mirror) and grade
                 them with the same rule code as the final report (rules.vastu.room_credit).

The estimate only orders the search; it never removes an arrangement, so a brief that could be solved
before can still be solved.
"""
from __future__ import annotations

from app.domain.geometry import Rect
from app.domain.orientation import LocalFrame, zone_area_shares_in, zone_rects_in
from app.planning.tree import Leaf, Node, Split
from app.rules.vastu import grading, load_profile, room_credit, rule_targets
from app.schemas.requirements import RoomInstance

CENTRE_BLOCKED_PENALTY = 0.5  # credit lost when a wet room / stair / kitchen sits mostly in the centre
ENTRANCE_HUBS = ("living", "lobby", "dining", "family_lounge")  # same order as the door planner


def approx_cells(tree: Node, rooms: dict[str, RoomInstance], w_mm: float, d_mm: float) -> dict[str, Rect]:
    """Proportional layout of ``tree`` in local road-frame mm (u along the road, v away from it)."""
    weights: dict[int, float] = {}

    def weigh(n: Node) -> float:
        if isinstance(n, Leaf):
            r = rooms.get(n.room)
            v = max(r.spec.target_area_m2, r.spec.min_area_m2) if r else 1.0
        else:
            v = sum(weigh(c) for c in n.children)
        weights[id(n)] = max(v, 1e-6)
        return weights[id(n)]

    weigh(tree)
    out: dict[str, Rect] = {}

    def place(n: Node, x: float, y: float, w: float, h: float) -> None:
        if isinstance(n, Leaf):
            out[n.room] = Rect(x=x, y=y, w=w, h=h)
            return
        assert isinstance(n, Split)
        total = sum(weights[id(c)] for c in n.children)
        off = 0.0
        for c in n.children:
            f = weights[id(c)] / total
            if n.axis == "u":
                place(c, x + off, y, w * f, h)
                off += w * f
            else:
                place(c, x, y + off, w, h * f)
                off += h * f

    place(tree, 0.0, 0.0, w_mm, d_mm)
    return out


class VastuEstimator:
    """Scores trees for one floor; build once per ``solve_floor`` call."""

    def __init__(self, profile_id: str, frame: LocalFrame, u0: float, v0: float, w_mm: float, d_mm: float,
                 footprint_world: Rect, n_floors: int, ground: bool = False) -> None:
        self.prof = load_profile(profile_id)
        self.g = grading(self.prof)
        self.frame, self.u0, self.v0, self.w, self.d = frame, u0, v0, w_mm, d_mm
        self.house = footprint_world
        self.centre = zone_rects_in(footprint_world)["C"]
        self.rules = [r for r in self.prof["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
        centre_rule = next((r for r in self.prof["rules"] if r["applies_to"] == "centre"), None)
        self.blocked = set(centre_rule.get("blocked_types", [])) if centre_rule else set()
        # the ground-floor stair fixes the stair on every floor above, so it counts more in tall houses
        self.stair_factor = self.g["stair_multi_storey_factor"] * max(1, n_floors - 1) if n_floors > 1 else 1.0
        # ground floor: the main door goes on the road-side wall of the entrance hall, so where that hall
        # meets the road decides whether the entrance can be in a preferred zone
        self.entrance = next((r for r in self.prof["rules"] if r["applies_to"] == "main_entrance"), None) if ground else None

    def _world(self, r: Rect, mirrored: bool) -> Rect:
        x = self.w - r.x - r.w if mirrored else r.x
        return self.frame.to_world_rect(Rect(x=self.u0 + x, y=self.v0 + r.y, w=r.w, h=r.h))

    def estimate(self, tree: Node, rooms: dict[str, RoomInstance], mirrored: bool = False) -> float:
        cells = approx_cells(tree, rooms, self.w, self.d)
        num = den = 0.0
        for rid, local in cells.items():
            room = rooms.get(rid)
            if room is None:
                continue
            world = self._world(local, mirrored)
            for rule in self.rules:
                if not rule_targets(rule, room.type, room.is_master):
                    continue
                credit, _ = room_credit(world, self.house, rule["preferred"], rule["acceptable"], self.g,
                                        rule.get("avoid", []))
                w = rule["weight"] * (self.stair_factor if room.type == "staircase" else 1.0)
                num += credit * w
                den += w
            if room.type in self.blocked and world.area > 0 and world.intersection_area(self.centre) / world.area > 0.5:
                num -= CENTRE_BLOCKED_PENALTY
        if self.entrance is not None:
            hub = next((rid for t in ENTRANCE_HUBS for rid in cells if rooms.get(rid) and rooms[rid].type == t), None)
            if hub is not None and cells[hub].y < 1.0:
                c = cells[hub]
                edge = self._world(Rect(x=c.x, y=0.0, w=c.w, h=1.0), mirrored)
                touched = zone_area_shares_in(edge, self.house)
                pref, acc = self.entrance["preferred"], self.entrance["acceptable"]
                avoid = self.entrance.get("avoid", [])
                credit = max((1.0 if z in pref else 0.5 if z in acc else -1.0 if z in avoid else 0.0 for z in touched),
                             default=0.0)
                num += credit * self.entrance["weight"]
                den += self.entrance["weight"]
        return num / den if den else 0.0

    def best_orientation(self, tree: Node, rooms: dict[str, RoomInstance]) -> float:
        """Unpinned floors are mirrored after solving, so a tree is as good as its better orientation."""
        return max(self.estimate(tree, rooms, False), self.estimate(tree, rooms, True))
