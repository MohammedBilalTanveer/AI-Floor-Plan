"""Enumeration of candidate slicing-tree topologies for one floor.

Layout families (local road frame, road at the bottom):

  F1 "front band + spine" (ground floor with a living room)
        +------------------------------+
        | side col | hub col | side col|   body: rooms open off the hub column
        |          | dining  |         |
        +------------------------------+
        |  parking  |     living       |   front band on the road
        +------------------------------+

  F2 "spine"  (all floors)
        +------------------------------+
        | side col | hub col | side col|   hub col: living -> dining / lounge / lobby
        | parking  | living  |         |
        +------------------------------+

Side columns always touch a plot side, so every room placed in them has an
exterior wall for windows. Variants differ in hub-column tail (kitchen),
number of side columns, partition of room groups between columns and their
front-to-rear order. The CP-SAT sizer and the validator decide feasibility.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

from app.domain.catalog import ACCESS_FROM, CATALOG, HUB_TYPES
from app.domain.plan import RoomSpecSnapshot, WallSpec
from app.planning.tree import (
    Leaf,
    Node,
    canonical_signature,
    mirror,
    potential_adjacencies,
    signature,
    split,
    touching,
)
from app.schemas.requirements import RoomInstance

HUB_ORDER = ("living", "dining", "family_lounge", "lobby", "passage")
GROUP_RANK = {
    "parking": 0, "staircase": 1, "pooja": 1, "kitchen": 2, "store": 2, "utility": 2,
    "study": 3, "bathroom": 3, "bedroom": 4,
}
JAMB_MM = 50.0


@dataclass
class Group:
    kind: str  # bed | kit | single
    ids: list[str]
    rank: float
    area: float
    min_w: float
    min_depth: float


@dataclass
class LayoutVariant:
    tree: Node
    family: str
    extra_rooms: list[RoomInstance] = field(default_factory=list)


@dataclass(frozen=True)
class AccessRequirement:
    room: str
    partners: tuple[str, ...]
    min_overlap_mm: float


def snapshot(room_type: str) -> RoomSpecSnapshot:
    c = CATALOG[room_type]
    return RoomSpecSnapshot(min_short_mm=c.min_short_mm, min_long_mm=c.min_long_mm, min_area_m2=c.min_area_m2,
                            target_area_m2=c.target_area_m2, max_aspect=c.max_aspect, exterior=c.exterior)


def auto_room(level: int, room_type: str, name: str) -> RoomInstance:
    return RoomInstance(id=f"f{level}_{room_type[:4]}_auto", type=room_type, name=name, level=level,
                        provenance="inferred", spec=snapshot(room_type))


def door_overlap_mm(room_type: str, wall: WallSpec) -> float:
    width = 1000.0 if room_type in HUB_TYPES or room_type == "staircase" else CATALOG[room_type].door_width_mm
    return width + 2 * JAMB_MM + 2 * wall.exterior_mm


def access_requirements(rooms: list[RoomInstance], tree: Node, level: int, wall: WallSpec,
                        root_room: str | None) -> tuple[list[AccessRequirement], str | None]:
    """Rooms that must share a door-width boundary with an allowed neighbour.

    Returns (requirements, failure_reason). A failure means the topology can
    never give that room a door, so it is pruned before solving.
    """
    by_id = {r.id: r for r in rooms}
    adj: dict[str, set[str]] = {r.id: set() for r in rooms}
    for p in potential_adjacencies(tree):
        adj[p.a].add(p.b)
        adj[p.b].add(p.a)
    kitchen_ids = {r.id for r in rooms if r.type == "kitchen"}
    reqs: list[AccessRequirement] = []
    for r in rooms:
        if r.type in ("parking",) or r.id == root_room:
            continue
        if r.attached_to:
            allowed = {r.attached_to}
        elif r.type == "utility" and kitchen_ids:
            allowed = kitchen_ids | {x.id for x in rooms if x.type in ("passage", "dining")}
        elif r.type in HUB_TYPES:
            allowed = {x.id for x in rooms if x.type in HUB_TYPES and x.id != r.id}
            if level > 0:
                allowed |= {x.id for x in rooms if x.type == "staircase"}
        else:
            types = set(ACCESS_FROM.get(r.type, ())) | ({"bedroom"} if r.type == "terrace" else set())
            allowed = {x.id for x in rooms if x.type in types and x.id != r.id}
        partners = tuple(sorted(adj[r.id] & allowed))
        if not partners:
            return [], f"{by_id[r.id].name} cannot be reached in this arrangement"
        reqs.append(AccessRequirement(r.id, partners, door_overlap_mm(r.type, wall)))
    return reqs, None


def structural_check(tree: Node, rooms: list[RoomInstance], level: int) -> str | None:
    t = touching(tree)
    for r in rooms:
        sides = t.get(r.id)
        if sides is None:
            return f"room {r.id} missing from topology"
        if r.spec.exterior == "hard" and not sides:
            return f"{r.name} has no exterior wall"
        if r.type == "parking" and "front" not in sides:
            return "parking is not on the road side"
    if level == 0:
        entrance = entrance_room(rooms)
        if entrance is None or "front" not in t[entrance.id]:
            return "entrance room is not on the road side"
    return None


def entrance_room(rooms: list[RoomInstance]) -> RoomInstance | None:
    for t in ("living", "lobby", "dining", "family_lounge"):
        r = next((x for x in rooms if x.type == t), None)
        if r:
            return r
    return None


def _groups(rooms: list[RoomInstance], exclude: set[str], wall: WallSpec) -> list[Group]:
    attached = {r.attached_to: r for r in rooms if r.attached_to}
    kitchen = next((r for r in rooms if r.type == "kitchen"), None)
    utility = next((r for r in rooms if r.type == "utility"), None) if kitchen else None
    wall_allow = wall.exterior_mm + wall.interior_mm / 2
    out: list[Group] = []
    for r in rooms:
        if r.id in exclude or r.attached_to or r.type in HUB_TYPES or r.type in ("parking", "terrace"):
            continue
        if utility is not None and r.id == utility.id:
            continue
        ids = [r.id]
        members = [r]
        kind = "single"
        if r.id in attached:
            ids.append(attached[r.id].id)
            members.append(attached[r.id])
            kind = "bed"
        if kitchen is not None and r.id == kitchen.id and utility is not None:
            ids.append(utility.id)
            members.append(utility)
            kind = "kit"
        rank = GROUP_RANK.get(r.type, 3) + (0.5 if r.is_master else 0)
        out.append(Group(kind, ids, rank, sum(m.spec.target_area_m2 for m in members),
                         max(m.spec.min_short_mm for m in members) + wall_allow,
                         sum(m.spec.min_short_mm + wall.interior_mm for m in members)))
    return out


def _group_node(g: Group, bath_first: bool) -> Node:
    if g.kind == "bed":
        bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
        return split("v", [bath, bed] if bath_first else [bed, bath])
    if g.kind == "kit":
        return split("v", [Leaf(g.ids[0]), Leaf(g.ids[1])])
    return Leaf(g.ids[0])


def _orders(groups: list[Group], rooms_by_id: dict[str, RoomInstance], upper: bool, cap: int) -> list[list[Group]]:
    base = sorted(groups, key=lambda g: g.rank)
    variants = [base]

    def move_to_end(pred):
        sel = [g for g in base if pred(g)]
        return [g for g in base if not pred(g)] + sel

    variants.append(move_to_end(lambda g: rooms_by_id[g.ids[0]].type == "kitchen"))
    variants.append(move_to_end(lambda g: rooms_by_id[g.ids[0]].type == "staircase"))
    if upper:
        variants.append(list(reversed(base)))
        # upper floors must meet a pinned staircase: try it at every position in the column
        stair = [g for g in base if rooms_by_id[g.ids[0]].type == "staircase"]
        if stair:
            rest = [g for g in base if g is not stair[0]]
            for i in range(1, len(rest)):
                variants.append(rest[:i] + stair + rest[i:])
            cap += len(rest)
    out: list[list[Group]] = []
    seen: set[tuple] = set()
    for v in variants:
        key = tuple(tuple(g.ids) for g in v)
        if key not in seen:
            seen.add(key)
            out.append(v)
    return out[:cap]


def _column(order: list[Group], prefix: list[Node] | None = None) -> Node:
    nodes: list[Node] = list(prefix or [])
    bed_idx = [i for i, g in enumerate(order) if g.kind == "bed"]
    for i, g in enumerate(order):
        bath_first = g.kind == "bed" and i == len(order) - 1 and len(order) > 1
        nodes.append(_group_node(g, bath_first))
    del bed_idx
    return split("v", nodes)


def _partitions(groups: list[Group], limit: int) -> list[tuple[list[Group], list[Group]]]:
    n = len(groups)
    if n < 2:
        return []
    total = sum(g.area for g in groups) or 1.0
    cands = []
    for mask in range(1, 2 ** n - 1):
        left = [groups[i] for i in range(n) if mask >> i & 1]
        right = [groups[i] for i in range(n) if not mask >> i & 1]
        imbalance = abs(sum(g.area for g in left) - sum(g.area for g in right)) / total
        cands.append((imbalance, mask, left, right))
    cands.sort(key=lambda c: (c[0], c[1]))
    return [(c[2], c[3]) for c in cands[:limit]]


def _corridor_family(rooms_by_id, hubs, groups_all, parking, terrace, passage, level, fp_w_mm, wall, add) -> None:
    """F3 — bands across the plot with a full-width corridor (the classic narrow-plot layout).

        +----------------------------------+
        |  bedroom | bath | bath | bedroom |  rear band: bedrooms side by side, bath beside each
        +----------------------------------+
        |             corridor             |
        +----------------------------------+
        | kitchen |   dining   | stair     |  middle band (optional): dining/lobby + service rooms
        +----------------------------------+
        |   living room    | parking/stair |  front band on the road (lounge/terrace upstairs)
        +----------------------------------+

    A second variant puts the corridor straight behind the front band with every other room behind
    it (for programs without a dining room / small plots).
    """
    # the room on the road side: living downstairs, lounge/living upstairs; when the program has
    # neither, the planner's lobby (or a dining room) plays that role
    order = ("living", "lobby", "dining") if level == 0 else ("family_lounge", "living", "lobby", "dining")
    front_hub = next((r for t in order for r in hubs if r.type == t), None)
    if front_hub is None:
        return
    fh = Leaf(front_hub.id)
    mid_hubs = [Leaf(r.id) for r in hubs if r.id != front_hub.id]
    beds = sorted([g for g in groups_all if rooms_by_id[g.ids[0]].type == "bedroom"], key=lambda g: g.rank)
    others = sorted([g for g in groups_all if g not in beds], key=lambda g: g.rank)
    stair = next((g for g in others if rooms_by_id[g.ids[0]].type == "staircase"), None)
    side_wall = wall.interior_mm

    fronts: list[tuple[list[Node], list[RoomInstance], bool]] = []
    bases: list[tuple[list[Node], list[RoomInstance]]]
    if level == 0:
        bases = [([Leaf(parking.id), fh], []), ([fh, Leaf(parking.id)], [])] if parking else [([fh], [])]
    else:
        bases = [([fh], [])] + ([([fh, Leaf(terrace.id)], [terrace]), ([Leaf(terrace.id), fh], [terrace])] if terrace else [])
    for nodes, extra in bases:
        fronts.append((nodes, extra, False))
        if stair is not None:  # staircase beside the entrance hall — common on small plots
            fronts.append((nodes + [Leaf(stair.ids[0])], extra, True))
            fronts.append(([Leaf(stair.ids[0])] + nodes, extra, True))

    def side_by_side(g: Group, bath_left: bool) -> Node:
        """Bedroom with its bath beside it (both keep the band's front and rear edges)."""
        if g.kind != "bed":
            return Leaf(g.ids[0])
        bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
        return split("u", [bath, bed] if bath_left else [bed, bath])

    def width(gs: list[Group]) -> float:
        return sum(rooms_by_id[i].spec.min_short_mm + side_wall for g in gs for i in g.ids) + wall.exterior_mm

    def behind(g: Group) -> Node:
        """Bedroom with its bath behind it (narrow plots: the bath takes the rear wall)."""
        return split("v", [Leaf(g.ids[0]), Leaf(g.ids[1])]) if g.kind == "bed" else Leaf(g.ids[0])

    def rear_rows(rear: list[Group]) -> list[list[Node]]:
        if not rear:
            return [[]]
        # baths of neighbouring bedrooms meet in the middle (one wet wall), mirrored variant too
        rows = [[side_by_side(g, (i % 2 == 1) != flip) for i, g in enumerate(rear)] for flip in (False, True)]
        if any(g.kind == "bed" for g in rear):
            rows.append([behind(g) for g in rear])
        return rows

    def stacked_width(gs: list[Group]) -> float:
        return sum(max(rooms_by_id[i].spec.min_short_mm for i in g.ids) + side_wall for g in gs) + wall.exterior_mm

    def middle_rows(nodes: list[Node]) -> list[list[Node]]:
        if not mid_hubs:
            return [nodes]
        out = [mid_hubs + nodes, nodes + mid_hubs]
        if len(nodes) >= 2:
            k = len(nodes) // 2
            out.insert(0, nodes[:k] + mid_hubs + nodes[k:])
        return out

    # Where the bedrooms go: all at the rear, or one of them moved to the front band (beside the
    # living room) or to the middle band — narrow plots cannot fit every bedroom side by side.
    placements: list[tuple[list[Group], Group | None, Group | None]] = [(beds, None, None)]
    for g in beds:
        rest = [b for b in beds if b is not g]
        placements += [(rest, g, None), (rest, None, g)]

    for front, fextra, stair_front in fronts:
        mids = [g for g in others if not (stair_front and g is stair)]
        for rear, in_front, in_mid in placements:
            if stacked_width(rear) > fp_w_mm:
                continue
            front_nodes = list(front) + ([behind(in_front) if width([in_front]) > fp_w_mm / 2 else side_by_side(in_front, False)]
                                         if in_front else [])
            mid_nodes = [_group_node(g, False) for g in mids] + ([side_by_side(in_mid, False)] if in_mid else [])
            mid_groups = mids + ([in_mid] if in_mid else [])
            mid_w = sum(g.min_w for g in mid_groups) + len(mid_hubs) * (2400 + side_wall)
            rows = rear_rows(rear) if width(rear) <= fp_w_mm else [[behind(g) for g in rear]]
            for rear_row in rows:
                # A: front band | middle band | corridor | bedrooms
                if mid_nodes or mid_hubs:
                    if mid_w <= fp_w_mm:
                        for mid in middle_rows(mid_nodes):
                            bands = [split("u", front_nodes), split("u", mid), Leaf(passage.id)]
                            add(split("v", bands + ([split("u", rear_row)] if rear_row else [])), "corridor", fextra + [passage])
                elif rear_row:
                    add(split("v", [split("u", front_nodes), Leaf(passage.id), split("u", rear_row)]), "corridor", fextra + [passage])
                back = mid_nodes + list(mid_hubs) + rear_row
                if back:
                    # B: front band | corridor | everything else side by side behind it
                    add(split("v", [split("u", front_nodes), Leaf(passage.id), split("u", back)]), "corridor", fextra + [passage])
                    # C: no corridor — rooms open straight off the front hall (small plots)
                    add(split("v", [split("u", front_nodes), split("u", back)]), "corridor", list(fextra))


def enumerate_layouts(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float,
                      wall: WallSpec, max_trees: int = 140, include_mirrors: bool = False) -> list[LayoutVariant]:
    """Candidate topologies. ``include_mirrors`` adds mirrored trees as separate
    variants (needed when a room is pinned, so solutions cannot be mirrored after solving)."""
    base = _enumerate(rooms, level, fp_w_mm, fp_d_mm, wall)
    if include_mirrors:
        out: list[LayoutVariant] = []
        seen: set[str] = set()
        for v in base:
            for t in (v.tree, mirror(v.tree)):
                s = signature(t)
                if s not in seen:
                    seen.add(s)
                    out.append(LayoutVariant(t, v.family, v.extra_rooms))
        return out[: max_trees * 2]
    return base[:max_trees]


def _enumerate(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float,
               wall: WallSpec) -> list[LayoutVariant]:
    rooms_by_id = {r.id: r for r in rooms}
    upper = level > 0
    hubs = sorted([r for r in rooms if r.type in HUB_TYPES], key=lambda r: HUB_ORDER.index(r.type))
    parking = next((r for r in rooms if r.type == "parking"), None)
    living = next((r for r in hubs if r.type == "living"), None)
    kitchen = next((r for r in rooms if r.type == "kitchen"), None)
    groups_all = _groups(rooms, set(), wall)
    kit_group = next((g for g in groups_all if kitchen is not None and g.ids[0] == kitchen.id), None)

    fp_area = fp_w_mm * fp_d_mm / 1e6
    need = sum(r.spec.target_area_m2 for r in rooms)
    terrace = auto_room(level, "terrace", "Open Terrace") if upper and need < 0.70 * fp_area else None
    if terrace is not None:
        rooms_by_id[terrace.id] = terrace

    variants: list[LayoutVariant] = []
    seen: set[str] = set()

    def side_structures(groups: list[Group]):
        if not groups:
            yield []
            return
        for order in _orders(groups, rooms_by_id, upper, 3):
            yield [order]
        for left, right in _partitions(groups, 4):
            for ol in _orders(left, rooms_by_id, upper, 2):
                for orr in _orders(right, rooms_by_id, upper, 2):
                    yield [ol, orr]

    def add(tree: Node, family: str, extra: list[RoomInstance]) -> None:
        sig = canonical_signature(tree)
        if sig in seen:
            return
        seen.add(sig)
        variants.append(LayoutVariant(tree, family, extra))

    hub_wall = wall.interior_mm
    passage = auto_room(level, "passage", "Passage")

    def hub_variants(base: list[RoomInstance]) -> list[tuple[list[Node], list[RoomInstance], float]]:
        """Hub-column contents: hubs alone, hubs + rear passage, (upper) passage + hubs."""
        if not base:
            return [([Leaf(passage.id)], [passage], passage.spec.min_short_mm + hub_wall)]
        leaves_ = [Leaf(h.id) for h in base]
        w = max(h.spec.min_short_mm for h in base) + hub_wall
        out = [(leaves_, [], w), (leaves_ + [Leaf(passage.id)], [passage], w)]
        if upper:
            out.append(([Leaf(passage.id)] + leaves_, [passage], w))
        return out

    for use_kitchen_tail in ([False, True] if kit_group else [False]):
        groups = [g for g in groups_all if not (use_kitchen_tail and g is kit_group)]
        tail: list[Node] = [_group_node(kit_group, False)] if use_kitchen_tail and kit_group else []

        # ---------------- F1: front band + spine
        # ground: living (+ parking) on the road; upper: lounge — or a living room, e.g. for a
        # separate flat upstairs — (+ terrace/balcony) over the ground-floor front band
        front_hub = living if level == 0 else (next((r for r in hubs if r.type == "family_lounge"), None) or living)
        if front_hub is not None:
            body_hubs = [r for r in hubs if r.id != front_hub.id]
            fh = Leaf(front_hub.id)
            fronts: list[tuple[list[Node], list[RoomInstance]]]
            if level == 0:
                fronts = [([Leaf(parking.id), fh], []), ([fh, Leaf(parking.id)], [])] if parking else [([fh], [])]
            else:
                fronts = [([fh], [])]
                if terrace is not None:
                    fronts += [([fh, Leaf(terrace.id)], [terrace]), ([Leaf(terrace.id), fh], [terrace])]
            for hub_leaves, extra, hub_min_w in hub_variants(body_hubs):
                hub_col = split("v", hub_leaves + tail)
                for front, fextra in fronts:
                    band = split("u", list(front))
                    for cols in side_structures(groups):
                        if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                            continue
                        nodes = [_column(c) for c in cols]
                        body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                        add(split("v", [band, body]), "front-band", extra + fextra)

        # ---------------- F2: spine
        if not hubs:
            continue
        group_sets: list[tuple[list[Group], list[RoomInstance]]] = [(groups, [])]
        if terrace is not None:
            tg = Group("single", [terrace.id], -1, terrace.spec.target_area_m2, terrace.spec.min_short_mm, 1200)
            group_sets.append((groups + [tg], [terrace]))
        for gset, gextra in group_sets:
            for hub_leaves, extra, hub_min_w in hub_variants(hubs):
                hub_col = split("v", hub_leaves + tail)
                for cols in side_structures(gset):
                    if not cols and parking:
                        cols = [[]]
                    widths = [max([g.min_w for g in c] + ([parking.spec.min_short_mm] if parking and i == 0 else [0]))
                              for i, c in enumerate(cols)]
                    if sum(widths) + hub_min_w > fp_w_mm:
                        continue
                    nodes = [_column(c, [Leaf(parking.id)] if (parking and i == 0) else None) for i, c in enumerate(cols)]
                    body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                    add(body, "spine+terrace" if gextra else "spine", extra + gextra)
                    if terrace is not None and not gextra:
                        add(split("v", [body, Leaf(terrace.id)]), "spine+terrace", extra + [terrace])
                        add(split("v", [Leaf(terrace.id), body]), "spine+terrace", extra + [terrace])

    _corridor_family(rooms_by_id, hubs, groups_all, parking, terrace, passage, level, fp_w_mm, wall, add)

    # Interleave families so a cap keeps diversity.
    by_family: dict[str, list[LayoutVariant]] = {}
    for v in variants:
        by_family.setdefault(v.family, []).append(v)
    ordered: list[LayoutVariant] = []
    for batch in itertools.zip_longest(*by_family.values()):
        ordered.extend(v for v in batch if v is not None)
    return ordered
