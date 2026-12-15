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

AnchorEstimator scores the same trees on how their anchors work together, Vastu or not (the guide's "place the
entrance, the stairs and the hall jointly"): how far the stairs are from where the main door will be, whether the
stairs can open straight off the hall the door opens into, and whether the kitchen can open off the dining room.
"""
from __future__ import annotations

from app.domain.catalog import CATALOG
from app.domain.geometry import Rect
from app.domain.orientation import Direction, LocalFrame, zone_area_shares_in, zone_rects_in
from app.domain.priors import band_for, door_prob
from app.planning.tree import Leaf, Node, Split, leaves, potential_adjacencies
from app.rules import vastu_detailed as VD
from app.rules.vastu import door_spot, grading, load_profile, room_credit, rule_targets
from app.schemas.requirements import RoomInstance

CENTRE_BLOCKED_PENALTY = 0.5  # credit lost when a wet room / stair / kitchen sits mostly in the centre
ENTRANCE_HUBS = ("living", "lobby", "dining", "family_lounge")  # same order as the door planner


# Door-pair prior (ResPlan aggregates): room pairs that may share a door and do so in real homes (door_prob >= LIKELY)
# earn credit, pairs that almost never do (<= UNLIKELY, for example kitchen next to bedroom) cost it
ADJ_LIKELY, ADJ_UNLIKELY = 0.3, 0.05


def adjacency_prior(tree: Node, rooms: dict[str, RoomInstance]) -> float:
    """-1..1: (likely pairs - unlikely pairs) / pairs, over the room pairs the arrangement could put side by side
    whose types ResPlan knows. A tie-breaker between arrangements, never a rule: access is decided by the solver."""
    n_bed = sum(1 for r in rooms.values() if r.type == "bedroom")
    _, band = band_for(n_bed)
    like = unlike = known = 0
    for p in potential_adjacencies(tree):
        a, b = rooms.get(p.a), rooms.get(p.b)
        if a is None or b is None:
            continue
        prob = door_prob(band, a.type, b.type)
        if prob is None:
            continue
        known += 1
        like += prob >= ADJ_LIKELY
        unlike += prob <= ADJ_UNLIKELY
    return (like - unlike) / known if known else 0.0


WASTED_PASSAGE_RANK = 0.5  # rank lost per passage that can only ever lead to one room (a Vastu estimate spans -1..1)


def wasted_passages(tree: Node, rooms: dict[str, RoomInstance]) -> int:
    """Passages that, by the arrangement alone, can never serve more than one room: however the cells are sized,
    the passage has at most one room it could open into, so its floor area buys no shared access. A passage
    serving several rooms is never counted: passages are legitimate circulation. Exact, not an estimate."""
    adj: dict[str, set[str]] = {}
    for p in potential_adjacencies(tree):
        adj.setdefault(p.a, set()).add(p.b)
        adj.setdefault(p.b, set()).add(p.a)
    wasted = 0
    for rid in leaves(tree):
        r = rooms.get(rid)
        if r is None or r.type != "passage":
            continue
        reach = [n for n in adj.get(rid, ()) if n in rooms and CATALOG[rooms[n].type].category in ("habitable", "service", "wet")]
        wasted += len(reach) <= 1
    return wasted


# (passage_surplus is a diagnostic estimate: ranking trees by it reordered the search enough to lose Vastu-clean
# layouts, while the finished plans' scores already weigh circulation across every floor; it does not order the search)
WALKWAY_MM = 1200.0  # a passage's useful width, for the estimate
PASSAGE_BASE_LEN_M, PASSAGE_LEN_PER_ROOM_M = 1.2, 1.6  # as metrics.allowed_area_m2


def passage_surplus(tree: Node, rooms: dict[str, RoomInstance], w_mm: float, d_mm: float) -> float:
    """Estimated passage area beyond what the rooms it can reach justify, as a share of the floor (0 = none). The
    passage's length is its long side in the proportional layout (a passage cut across the house is as long as the
    house), at a walkway's width; what it may take is what metrics.allowed_area_m2 allows for that many rooms."""
    cells = None
    adj: dict[str, set[str]] = {}
    total = 0.0
    for rid in leaves(tree):
        r = rooms.get(rid)
        if r is None or r.type != "passage":
            continue
        if cells is None:
            cells = approx_cells(tree, rooms, w_mm, d_mm)
            for pa in potential_adjacencies(tree):
                adj.setdefault(pa.a, set()).add(pa.b)
                adj.setdefault(pa.b, set()).add(pa.a)
        c = cells[rid]
        n = sum(1 for x in adj.get(rid, ()) if x in rooms and CATALOG[rooms[x].type].category in ("habitable", "service", "wet"))
        area = max(c.w, c.h) / 1000 * WALKWAY_MM / 1000
        allowed = WALKWAY_MM / 1000 * (PASSAGE_BASE_LEN_M + PASSAGE_LEN_PER_ROOM_M * max(1, n))
        total += max(0.0, area - allowed)
    return total / (w_mm * d_mm / 1e6) if total else 0.0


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


def _front_edge(house: Rect, side: Direction, world: Rect) -> tuple[str, float, float, float]:
    """(orientation, line, lo, hi) of the part of the house's ``side`` edge that a room cell (world) runs along."""
    if side in ("south", "north"):
        return "h", house.y if side == "south" else house.y1, world.x, world.x1
    return "v", house.x if side == "west" else house.x1, world.y, world.y1


def _gap(px: float, py: float, r: Rect) -> float:
    """Walking distance (along the axes) from a point to the nearest point of a rectangle."""
    return max(r.x - px, 0.0, px - r.x1) + max(r.y - py, 0.0, py - r.y1)


# Anchor estimate: the stairs within STAIR_NEAR_MM of the main door are as good as it gets; credit falls to nothing
# STAIR_FAR_MM further on. Weighted against each other inside 0..1, then scaled in the ranker.
STAIR_NEAR_MM = 3000.0
ESTIMATE_STEP_MM = 250.0  # door positions sampled for an estimate (the planner itself uses finer steps)
STAIR_FAR_MM = 9000.0
ANCHOR_PARTS = {"stair_near": 0.5, "stair_off_hall": 0.3, "kitchen_off_dining": 0.2}


class AnchorEstimator:
    """How well a ground-floor tree's anchors work together (0..1, higher first); build once per floor search."""

    def __init__(self, frame: LocalFrame, u0: float, v0: float, w_mm: float, d_mm: float, footprint_world: Rect,
                 vastu_profile: str | None) -> None:
        self.frame, self.u0, self.v0, self.w, self.d = frame, u0, v0, w_mm, d_mm
        self.house = footprint_world
        self.side: Direction = frame.world_direction("front")
        self.profile = vastu_profile

    def _world(self, r: Rect, mirrored: bool) -> Rect:
        x = self.w - r.x - r.w if mirrored else r.x
        return self.frame.to_world_rect(Rect(x=self.u0 + x, y=self.v0 + r.y, w=r.w, h=r.h))

    def door_point(self, hub_world: Rect) -> tuple[float, float]:
        """Where the main door is expected on the hall's road-side wall: on its best Vastu spot, else the middle."""
        o, line, lo, hi = _front_edge(self.house, self.side, hub_world)
        at = (lo + hi) / 2
        if self.profile is not None:
            spot = door_spot(self.house, self.side, o, line, lo, hi, profile_id=self.profile, step=ESTIMATE_STEP_MM)
            if spot is not None:
                at = spot[1]
        return (at, line) if o == "h" else (line, at)

    def estimate(self, tree: Node, rooms: dict[str, RoomInstance], mirrored: bool = False) -> float:
        from app.planning.topology import entrance_room  # (topology imports the planner modules)

        cells = approx_cells(tree, rooms, self.w, self.d)
        present = [rooms[r] for r in cells if r in rooms]
        hub = entrance_room(present)
        if hub is None or hub.id not in cells or cells[hub.id].y > 1.0:
            return 0.0  # no hall on the road: the search prunes it anyway
        adj: dict[str, set[str]] = {}
        for p in potential_adjacencies(tree):
            adj.setdefault(p.a, set()).add(p.b)
            adj.setdefault(p.b, set()).add(p.a)
        score = weight = 0.0
        stairs = [r.id for r in present if r.type == "staircase"]
        if stairs:
            door = self.door_point(self._world(cells[hub.id], mirrored))
            gap = min(_gap(*door, self._world(cells[s], mirrored)) for s in stairs)
            near = 1.0 - min(1.0, max(0.0, gap - STAIR_NEAR_MM) / STAIR_FAR_MM)
            off_hall = any(hub.id in adj.get(s, ()) for s in stairs)
            score += ANCHOR_PARTS["stair_near"] * near + ANCHOR_PARTS["stair_off_hall"] * off_hall
            weight += ANCHOR_PARTS["stair_near"] + ANCHOR_PARTS["stair_off_hall"]
        kitchen = next((r.id for r in present if r.type == "kitchen"), None)
        dining = next((r.id for r in present if r.type == "dining"), None)
        if kitchen and dining:
            score += ANCHOR_PARTS["kitchen_off_dining"] * (dining in adj.get(kitchen, ()))
            weight += ANCHOR_PARTS["kitchen_off_dining"]
        return score / weight if weight else 0.0


class VastuEstimator:
    """Scores trees for one floor; build once per ``solve_floor`` call."""

    def __init__(self, profile_id: str, frame: LocalFrame, u0: float, v0: float, w_mm: float, d_mm: float,
                 footprint_world: Rect, n_floors: int, ground: bool = False) -> None:
        self.profile_id = profile_id
        self.prof = load_profile(profile_id)
        self.g = grading(self.prof)
        self.frame, self.u0, self.v0, self.w, self.d = frame, u0, v0, w_mm, d_mm
        self.house = footprint_world
        zones = zone_rects_in(footprint_world)
        self.centre = zones["C"]
        policy = self.prof.get("anchor_policy") or {}
        self.targets = {name: zones[anchor["target"]] for name, anchor in policy.get("anchors", {}).items()}
        self.anchor_share = policy.get("min_target_share", 0.5)
        self.rules = [r for r in self.prof["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
        centre_rule = next((r for r in self.prof["rules"] if r["applies_to"] == "centre"), None)
        self.blocked = set(centre_rule.get("blocked_types", [])) if centre_rule else set()
        # the ground-floor stair fixes the stair on every floor above, so it counts more in tall houses
        self.stair_factor = self.g["stair_multi_storey_factor"] * max(1, n_floors - 1) if n_floors > 1 else 1.0
        # ground floor: the main door goes on the road-side wall of the entrance hall, so where that hall
        # meets the road decides whether the entrance can be in a preferred zone
        self.entrance = next((r for r in self.prof["rules"] if r["applies_to"] == "main_entrance"), None) if ground else None
        # vastu-detailed: the open-centre rule, when it is steered ("steer": true); a floor's share of it is its rule
        # weight over the storeys, as in the final grade
        # (V-MASS is graded only: steering the search by it moved no plan and made the search 2-3 times slower)
        self.open_rule = next((r for r in self.prof["rules"] if r["applies_to"] == "centre_open" and r.get("steer")), None)
        self.n_floors = max(1, n_floors)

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
                target = self.targets.get(rule["applies_to"])
                if target is not None:
                    # Compare the estimated overlap with what this room can put inside one zone.
                    # This only orders enumerated layouts. Exactness is measured after sizing.
                    cap = min(world.w, target.w) * min(world.h, target.h)
                    needed = min(world.area * self.anchor_share, cap)
                    if needed > 0:
                        credit = min(1.0, world.intersection_area(target) / needed)
                    w *= 2
                num += credit * w
                den += w
            if room.type in self.blocked and world.area > 0 and world.intersection_area(self.centre) / world.area > 0.5:
                num -= CENTRE_BLOCKED_PENALTY
        if self.open_rule is not None:
            r = self.open_rule
            placed = [(rooms[rid].type, self._world(c, mirrored)) for rid, c in cells.items() if rid in rooms]
            w = r["weight"] / self.n_floors
            num += w * VD.graded_credit(VD.centre_open_share(placed, self.centre, r["open_types"]), r["met_share"], r["partly_share"])
            den += w
        if self.entrance is not None:
            hub = next((rid for t in ENTRANCE_HUBS for rid in cells if rooms.get(rid) and rooms[rid].type == t), None)
            if hub is not None and cells[hub].y < 1.0:
                # the best spot the door planner can find on that hall's road-side wall (its good pada, or zone)
                world = self._world(cells[hub], mirrored)
                side = self.frame.world_direction("front")
                o, line, lo, hi = _front_edge(self.house, side, world)
                spot = door_spot(self.house, side, o, line, lo, hi, profile_id=self.profile_id, step=ESTIMATE_STEP_MM)
                if spot is not None:
                    credit = spot[0]
                else:
                    edge = self._world(Rect(x=cells[hub].x, y=0.0, w=cells[hub].w, h=1.0), mirrored)
                    pref, acc = self.entrance["preferred"], self.entrance["acceptable"]
                    avoid = self.entrance.get("avoid", [])
                    credit = max((1.0 if z in pref else 0.5 if z in acc else -1.0 if z in avoid else 0.0
                                  for z in zone_area_shares_in(edge, self.house)), default=0.0)
                num += credit * self.entrance["weight"]
                den += self.entrance["weight"]
        return num / den if den else 0.0

    def best_orientation(self, tree: Node, rooms: dict[str, RoomInstance]) -> float:
        """Unpinned floors are mirrored after solving, so a tree is as good as its better orientation."""
        return max(self.estimate(tree, rooms, False), self.estimate(tree, rooms, True))
