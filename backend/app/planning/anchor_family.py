"""Anchor-first arrangements of a ground floor: layouts built around the three critical Vastu anchors (main entrance
NE, kitchen SE, master bedroom SW) before anything else is placed.

Why: the campaign's root-cause probes (docs/full-test-campaign/evidence/vastu_probes.jsonl) found plots where a valid
plan with all three anchors exact existed but the ordinary families never generated it; keeping more candidates or a
4x wider search did not help, because the arrangement itself was never enumerated. This module enumerates it.

How (deterministic, bounded):
  1. Each anchor's target zone is placed on the road frame: a corner cell (left / right, front / rear) of the
     footprint (topology.ZoneSeeds.zone). The entrance is seeded only when its corner is on the road side (front): a
     door can only open from the road there. When it is not (a south- or west-only road), the entrance hall goes in
     the middle of the road side instead, the band the profile's good padas sit in, leaving both road corners free for
     the kitchen and the master bedroom (the frontage fallback).
  2. Two families of slicing trees are built with each anchor's room group pinned to its corner's end of a band
     (two bands across the plot) or of a column (two columns back from the road); every other room group and hall is
     distributed over the bands / columns. Subsets of the anchors are tried when two of them claim the same corner
     (a narrow plot), most anchors first.
  3. ``rank_anchor_variants`` orders them by how many anchors their proportional layout puts exactly in place (the
     same measures as rules/anchors.py: the room's dominant zone and its share of the target zone; the door's zone
     where the door planner would put it), then by the ordinary Vastu estimate.

The trees only enter the search: they are sized by the same CP-SAT model, validated by the same validator and graded
by the same Vastu engine as every other arrangement. Nothing here grants a plan any score.
"""
from __future__ import annotations

import itertools
from dataclasses import dataclass

from app.domain.catalog import HUB_TYPES
from app.domain.geometry import Rect
from app.domain.orientation import point_zone_on_edge_in, zone_area_shares_in, zone_rects_in
from app.domain.plan import WallSpec
from app.planning.prerank import ESTIMATE_STEP_MM, _front_edge, approx_cells
from app.planning.tree import Leaf, Node, canonical_signature, split
from app.schemas.requirements import RoomInstance

ANCHOR_FAMILY = "anchor"
ANCHOR_TREES_CAP = 2500  # trees generated per floor search, both families together (bounded, deterministic)
ANCHOR_RESERVE = 4  # (F-030) trees one estimated anchor short, tried on top in the retry after nothing was found
ANCHOR_MAX = 16  # the best of them solved, first and outside the early stop (they can only add plans)
INNER_ORDERS = 6  # orders tried for the rooms between a band's / column's ends
SHARE_TOL = 0.01


def _forms(g, topo) -> list[Node]:
    """A bedroom with its bath: bath behind or in front, or beside; other groups as the planner draws them."""
    if g.kind == "bed":
        b, t = Leaf(g.ids[0]), Leaf(g.ids[1])
        return [split("v", [b, t]), split("v", [t, b]), split("u", [b, t]), split("u", [t, b])]
    if g.kind == "lobbycore":
        # a multi-storey ground floor's stair core: the lobby in front with the stairs behind it (as the planner draws
        # it), or the lobby beside the stairs, the flights running along the road. In a band half the plot deep the
        # stairs often cannot run front to back, so without the side forms every anchor tree was infeasible (F-013)
        stair, lobby = Leaf(g.ids[0]), Leaf(g.ids[-1])
        if len(g.ids) == 3:  # [staircase, lift, lobby]: the lift in front of the lobby, by the foot of the stairs
            lift = Leaf(g.ids[1])
            beside = [split("u", [split("v", [lift, lobby]), stair]), split("u", [stair, split("v", [lift, lobby])])]
        else:
            beside = [split("u", [lobby, stair]), split("u", [stair, lobby])]
        return beside + [topo._group_node(g, False)]  # (ties keep this order: the shallow forms are solved first)
    return [topo._group_node(g, False)]


@dataclass
class _Item:
    key: str  # "E" entrance hall, "K" kitchen, "M" master, else an id
    forms: list[Node]


def _corner(zs, zone: str) -> tuple[str, str] | None:
    """(side, pos) of the corner cell whose world zone is ``zone`` (None for an edge or the centre)."""
    for side in ("left", "right"):
        for pos in ("front", "rear"):
            if zs.zone(side, pos) == zone:
                return side, pos
    return None


def anchor_variants(rooms: list[RoomInstance], level: int, fp_w_mm: float, wall: WallSpec,
                    seeds: tuple[str, str, str], cap: int = ANCHOR_TREES_CAP, balanced: bool = False):
    """The anchor-first slicing trees of a ground floor (LayoutVariant, family ``anchor``). Empty when the floor has
    no hall, no kitchen and no bedroom to anchor, or is not a ground floor."""
    import app.planning.topology as T
    from app.rules.anchors import anchor_policy
    from app.rules.vastu import load_profile

    if level != 0 or not seeds:
        return []
    rooms_by_id = {r.id: r for r in rooms}
    zs = T.ZoneSeeds(*seeds, rooms_by_id)
    pol = anchor_policy(load_profile(seeds[2]))["anchors"]
    groups = T._groups(rooms, set(), wall)
    entry = T.entrance_room(rooms)
    if entry is None:
        return []
    kitchen = next((r for r in rooms if r.type == "kitchen"), None)
    beds = [r for r in rooms if r.type == "bedroom"]
    master = next((r for r in beds if r.is_master), None) or (max(beds, key=lambda r: (r.spec.target_area_m2, r.id))
                                                             if beds else None)
    gk = next((g for g in groups if kitchen is not None and kitchen.id in g.ids), None)
    gm = next((g for g in groups if master is not None and master.id in g.ids), None)
    ge = next((g for g in groups if entry.id in g.ids), None)  # a stair lobby: the core group is the entry item
    hubs = [r for r in rooms if r.type in HUB_TYPES and (ge is not None or r.id != entry.id)]
    hubs = [h for h in hubs if not (ge is not None and h.id in ge.ids)]
    parking = next((r for r in rooms if r.type == "parking"), None)

    items: dict[str, _Item] = {}
    items["E"] = _Item("E", _forms(ge, T) if ge is not None else [Leaf(entry.id)])
    if gk is not None and gk is not ge:
        items["K"] = _Item("K", _forms(gk, T))
    if gm is not None and gm is not ge:
        items["M"] = _Item("M", _forms(gm, T))
    taken = {id(x) for x in (gk, gm, ge) if x is not None}
    for g in groups:
        if id(g) not in taken:
            items[g.ids[0]] = _Item(g.ids[0], _forms(g, T))
    for h in hubs:
        items[h.id] = _Item(h.id, [Leaf(h.id)])
    if parking is not None:  # the car stands on the road: always in the front band / at a column's front
        items[parking.id] = _Item(parking.id, [Leaf(parking.id)])

    want = {"E": _corner(zs, pol["main_entrance"]["target"]), "K": _corner(zs, pol["kitchen"]["target"]),
            "M": _corner(zs, pol["master_bedroom"]["target"])}
    ne_on_road = want["E"] is not None and want["E"][1] == "front"
    pins_all: dict[str, tuple[str, str]] = {}
    for k in ("K", "M"):
        if k in items and want[k] is not None:
            pins_all[k] = want[k]  # type: ignore[assignment]
    if ne_on_road:
        pins_all["E"] = want["E"]  # type: ignore[assignment]

    # most anchors first; a subset only when the full set claims one corner twice
    subsets: list[dict[str, tuple[str, str]]] = []
    keys = list(pins_all)
    for n in range(len(keys), 0, -1):
        for combo in itertools.combinations(keys, n):
            pins = {k: pins_all[k] for k in combo}
            if len(set(pins.values())) == len(pins):
                subsets.append(pins)
    if not subsets:
        return []

    passage = T.auto_room(level, "passage", "Passage", T.floor_unit(rooms))
    out: list = []
    seen: set[str] = set()

    def add(tree: Node, extra: list[RoomInstance]) -> bool:
        sig = canonical_signature(tree)
        if sig in seen:
            return True
        seen.add(sig)
        out.append(T.LayoutVariant(tree, ANCHOR_FAMILY, extra))
        return len(out) < cap

    free_keys = [k for k in items if k not in ("E", "K", "M")]
    # each item's target floor area (m2): its group's rooms, or the core's
    by_id = {r.id: r for r in rooms}
    group_of = {"E": ge, "K": gk, "M": gm}
    area: dict[str, float] = {}
    for k in items:
        g = group_of.get(k) or next((g for g in groups if g.ids[0] == k), None)
        ids = g.ids if g is not None else ([entry.id] if k == "E" else [k])
        area[k] = sum(by_id[i].spec.target_area_m2 for i in ids if i in by_id)

    def lines(pins: dict[str, tuple[str, str]], axis_of_pin, ends: tuple[str, str], lanes: tuple[str, str],
              e_lane_front: bool):
        """Every distribution of the free items over the two lanes (bands or columns) with the pinned items at their
        lane ends; yields (lane0 items, lane1 items) as ordered key lists."""
        movable = [k for k in ("E", "K", "M") if k in items and k not in pins] + free_keys
        masks = range(1 << len(movable))
        if balanced:
            # (several storeys, F-017) the most even split of the rooms' floor area over the two lanes first: the cap is
            # spent on arrangements that can fit, not on every room crowded into one band (bit order stays the tie-break)
            fixed_area = [sum(area[k] for k, p in pins.items() if axis_of_pin(p)[0] == ln) for ln in lanes]

            def imbalance(mask: int) -> float:
                a = list(fixed_area)
                for i, k in enumerate(movable):
                    a[mask >> i & 1] += area[k]
                return abs(a[0] - a[1])
            masks = sorted(masks, key=lambda m: (imbalance(m), m))
        for mask in masks:
            lane_items = {lanes[0]: [], lanes[1]: []}
            for i, k in enumerate(movable):
                lane_items[lanes[1] if mask >> i & 1 else lanes[0]].append(k)
            if parking is not None and e_lane_front and parking.id in lane_items[lanes[1]]:
                continue  # (bands) the parking stays in the front band
            if "E" not in pins and e_lane_front and "E" in lane_items[lanes[1]]:
                continue  # (bands) the entrance hall stays on the road
            first = {lane: [k for k, p in pins.items() if axis_of_pin(p)[0] == lane and axis_of_pin(p)[1] == ends[0]]
                     for lane in lanes}
            last = {lane: [k for k, p in pins.items() if axis_of_pin(p)[0] == lane and axis_of_pin(p)[1] == ends[1]]
                    for lane in lanes}
            if not all(first[ln] or last[ln] or lane_items[ln] for ln in lanes):
                continue
            yield first, lane_items, last

    def orders(keys_: list[str]) -> list[tuple[str, ...]]:
        return list(itertools.islice(itertools.permutations(keys_), INNER_ORDERS))

    def build(seq: list[str], axis: str, choice: dict[str, Node]) -> Node:
        return split(axis, [choice[k] for k in seq]) if len(seq) > 1 else choice[seq[0]]

    for pins in subsets:
        # --- two bands across the plot (front band on the road): band = pos, end = side
        def band_of(p):
            return ("front" if p[1] == "front" else "rear", "first" if p[0] == "left" else "last")
        for first, mid, last in lines(pins, band_of, ("first", "last"), ("front", "rear"), True):
            fronts = orders(mid["front"]) or [()]
            rears = orders(mid["rear"]) or [()]
            if "E" not in pins and "E" in mid["front"]:
                # frontage fallback: the hall away from the road corners (the good padas are mid-side)
                fronts = [o for o in fronts if 0 < (len(first["front"]) + list(o).index("E")) <
                          len(first["front"]) + len(o) + len(last["front"]) - 1] or fronts
            for fo, ro in itertools.product(fronts, rears):
                fseq = first["front"] + list(fo) + last["front"]
                rseq = first["rear"] + list(ro) + last["rear"]
                if not fseq or not rseq:
                    continue
                if parking is not None and parking.id in rseq:
                    continue
                for choice in itertools.product(*[items[k].forms for k in fseq + rseq]):
                    pick = dict(zip(fseq + rseq, choice))
                    fb, rb = build(fseq, "u", pick), build(rseq, "u", pick)
                    if not add(split("v", [fb, rb]), []):
                        return out
                    if not add(split("v", [fb, Leaf(passage.id), rb]), [passage]):
                        return out
        # --- two columns back from the road: column = side, end = pos (front first)
        def col_of(p):
            return (p[0], "first" if p[1] == "front" else "last")
        for first, mid, last in lines(pins, col_of, ("first", "last"), ("left", "right"), False):
            lo = orders(mid["left"]) or [()]
            ro_ = orders(mid["right"]) or [()]
            for a, b in itertools.product(lo, ro_):
                lseq = first["left"] + list(a) + last["left"]
                rseq = first["right"] + list(b) + last["right"]
                if not lseq or not rseq:
                    continue
                if "E" not in (lseq[0], rseq[0]):
                    continue  # the entrance hall heads a column, on the road
                if parking is not None and parking.id not in (lseq[0], rseq[0]):
                    continue
                for choice in itertools.product(*[items[k].forms for k in lseq + rseq]):
                    pick = dict(zip(lseq + rseq, choice))
                    if not add(split("u", [build(lseq, "v", pick), build(rseq, "v", pick)]), []):
                        return out
    return out


class AnchorCounter:
    """How many critical anchors a tree's proportional layout puts exactly in place (an estimate, to order the
    anchor family; exactness is measured on the sized plan by rules/anchors.py)."""

    def __init__(self, profile_id: str, frame, u0: float, v0: float, w_mm: float, d_mm: float, house: Rect,
                 road_sides: list[str]) -> None:
        from app.rules.anchors import anchor_policy
        from app.rules.vastu import entrance_rule, load_profile

        self.profile_id = profile_id
        self.prof = load_profile(profile_id)
        self.pol = anchor_policy(self.prof)
        self.facing = entrance_rule(self.prof) is not None
        self.frame, self.u0, self.v0, self.w, self.d = frame, u0, v0, w_mm, d_mm
        self.house = house
        self.zones = zone_rects_in(house)
        self.side = frame.world_direction("front")
        self.road_sides = road_sides
        self.need = float(self.pol.get("min_target_share", 0.5))

    def _world(self, r: Rect, mirrored: bool) -> Rect:
        x = self.w - r.x - r.w if mirrored else r.x
        return self.frame.to_world_rect(Rect(x=self.u0 + x, y=self.v0 + r.y, w=r.w, h=r.h))

    def _room_exact(self, world: Rect, target: str) -> bool:
        from app.rules.anchors import capacity_share

        shares = zone_area_shares_in(world, self.house)
        if not shares:
            return False
        dom = max(shares, key=lambda z: shares[z])
        req = min(self.need, capacity_share(world, self.zones[target]))
        return dom == target and shares.get(target, 0.0) >= req - SHARE_TOL

    def count(self, tree: Node, rooms: dict[str, RoomInstance], mirrored: bool = False) -> int:
        import app.planning.topology as T
        from app.rules.vastu import door_spot

        cells = approx_cells(tree, rooms, self.w, self.d)
        present = [rooms[r] for r in cells if r in rooms]
        n = 0
        k = next((r for r in present if r.type == "kitchen"), None)
        if k is not None and self._room_exact(self._world(cells[k.id], mirrored), self.pol["anchors"]["kitchen"]["target"]):
            n += 1
        beds = [r for r in present if r.type == "bedroom"]
        m = next((r for r in beds if r.is_master), None) or (max(beds, key=lambda r: (r.spec.target_area_m2, r.id))
                                                            if beds else None)
        if m is not None and self._room_exact(self._world(cells[m.id], mirrored),
                                              self.pol["anchors"]["master_bedroom"]["target"]):
            n += 1
        hub = T.entrance_room(present)
        if hub is not None and hub.id in cells and cells[hub.id].y < 1.0 and self.side in self.road_sides:
            world = self._world(cells[hub.id], mirrored)
            o, line, lo, hi = _front_edge(self.house, self.side, world)
            spot = door_spot(self.house, self.side, o, line, lo, hi, profile_id=self.profile_id, step=ESTIMATE_STEP_MM)
            at = spot[1] if spot is not None else (lo + hi) / 2
            x, y = (at, line) if o == "h" else (line, at)
            if self.facing:
                # (facing-aware entrance rule: exact on an approved pada of the door's own side)
                from app.rules.vastu import facing_pada

                fp = facing_pada(self.prof, self.house, x, y, self.side)
                if fp is not None and fp[1] == "preferred":
                    n += 1
            elif point_zone_on_edge_in(self.house, x, y) == self.pol["anchors"]["main_entrance"]["target"]:
                n += 1
        return n


def rank_anchor_variants(variants: list, rooms: list[RoomInstance], counter: AnchorCounter, rank, mirror_free: bool,
                         most: int = ANCHOR_MAX, reserve: int = 0) -> list:
    """The ``most`` anchor trees to solve: the most anchors estimated exact first (in either orientation when the floor
    is mirrored after solving), then the ordinary pre-ranking; ties keep the enumeration order (deterministic)."""
    base = {r.id: r for r in rooms}
    scored = []
    for i, v in enumerate(variants):
        rm = {**base, **{r.id: r for r in v.extra_rooms}}
        n = max(counter.count(v.tree, rm, m) for m in ((False, True) if mirror_free else (False,)))
        scored.append((-n, -(rank(v) if rank is not None else 0.0), i, v))
    scored.sort(key=lambda x: x[:3])
    best = scored[0][0] if scored else 0
    # the best anchor count first; a lower count only fills the remaining slots
    top = [v for n, _, _, v in scored if n == best]
    picked = top[:most]
    if len(picked) < most:
        picked += [v for n, _, _, v in scored if n != best][:most - len(picked)]
    elif reserve and len(top) > most:
        # (F-030, the retry after nothing was found: ``reserve``) more trees at the best count than slots: a few of the next count too, on top of them. The count is
        # only an estimate from proportional cells; on a long, shallow house every tree with the door mid-front (all
        # three anchors estimated) was impossible, and the door in the road corner (one fallback pada short) was the
        # plan the house had
        picked += [v for n, _, _, v in scored if n == best + 1][:reserve]
    return picked
