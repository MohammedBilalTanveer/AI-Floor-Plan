"""Upper floors laid out around a staircase that is already fixed.

Every floor above the ground floor takes the staircase where the ground floor put it. The usual families build a floor
from scratch and then hope one of their trees has a slot in exactly that place; for a staircase in the middle of a wall
(the south or west, where Vastu wants it) almost none do, so the house fell back to a staircase in a corner Vastu avoids.

Here the floor is cut around the staircase's own cell first, the way an architect draws a typical floor round the
stair: three columns (the staircase's column split in front of and behind it) or three rows (the staircase's row split
beside it). Each strip then takes some of the rooms, stacked along it, and a strip with more floor than its rooms need
ends in an open terrace (upstairs spare floor is better open to the sky than swallowed by an oversized room or passage).

    columns                      rows
    +-----+-------+-----+        +-------------------+
    |     | rear  |     |        |  rear strip       |
    |  L  +-------+  R  |        +-----+-------+-----+
    |     | stair |     |        |  L  | stair |  R  |
    |     +-------+     |        +-----+-------+-----+
    |     | front |     |        |  front strip      |
    +-----+-------+-----+        +-------------------+

The arrangements only add to the search (tried on top of the usual ones, ranked by the same Vastu estimate), so a floor
that planned before still plans the same way.
"""
from __future__ import annotations

import itertools

from app.domain.footprint import HOME, unit_of
from app.domain.plan import WallSpec
from app.planning.topology import (
    HUB_TYPES, Group, LayoutVariant, _groups, auto_room, floor_unit, rooms_type,
)
from app.planning.tree import Leaf, Node, canonical_signature, split
from app.schemas.requirements import RoomInstance

FAMILY = "around-core"
MAX_TREES = 4000  # arrangements generated before ranking (the best few are solved)
MAX_PER_STRIP = 4  # rooms stacked in one strip
WALL_ALLOW_MM = 250.0  # wall material a strip loses across its width


def _forms(g: Group) -> list[Node]:
    """A group's ways round in a strip: a bedroom with its bath stacked either way along the strip or side by side."""
    if g.kind == "bed":
        bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
        return [split("v", [bed, bath]), split("v", [bath, bed]), split("u", [bed, bath]), split("u", [bath, bed])]
    if g.kind == "kit":
        k, u = Leaf(g.ids[0]), Leaf(g.ids[1])
        return [split("v", [k, u]), split("u", [k, u])]
    return [Leaf(g.ids[0])]


GROUND_FILL = 1.7  # ground floor: a strip holds rooms of at least this share of its floor (no terrace to take the rest)


def around_core(rooms: list[RoomInstance], level: int, cell: tuple[int, int, int, int], W: int, D: int,
                grid_mm: float, wall: WallSpec, ground: bool = False) -> list[LayoutVariant]:
    """Arrangements of a floor around its pinned staircase ``cell`` (x, y, w, h in grid units of a W x D
    floor). Empty when the floor has more than a staircase pinned (a lift, a stair lobby, a void) or no hall.
    ``ground``: the ground floor of a house whose staircase is chosen first (planning of the stair-first search): its
    car parking is a room of its own in a strip, and a strip is filled by rooms (no open terrace on the ground)."""
    if (level <= 0) != ground:
        return []
    stair = next((r for r in rooms if r.type == "staircase"), None)
    if stair is None or any(r.type in ("lift", "void") for r in rooms) or (not ground and any(r.type == "parking" for r in rooms)):
        return []
    if ground and any(unit_of(r.unit) != HOME for r in rooms):
        return []
    hubs = [r for r in rooms if r.type in HUB_TYPES]
    if not hubs or any(r.type == "lobby" for r in hubs):
        return []
    x, y, w, h = cell
    groups = [g for g in _groups([r for r in rooms if r.id != stair.id], set(), wall)
              if rooms_type(rooms, g.ids[0]) != "staircase"]
    items: list[tuple[str, float, float, list[Node]]] = []  # (key, least width mm, least area m2, forms)
    by_id = {r.id: r for r in rooms}
    for hb in hubs:
        items.append((hb.id, hb.spec.min_short_mm, hb.spec.min_area_m2, [Leaf(hb.id)]))
    for pk in (r for r in rooms if r.type == "parking"):
        items.append((pk.id, pk.spec.min_short_mm, pk.spec.min_area_m2, [Leaf(pk.id)]))
    for g in groups:
        area = sum(by_id[i].spec.min_area_m2 for i in g.ids)
        items.append((g.ids[0], g.min_w - WALL_ALLOW_MM, area, _forms(g)))
    ids_of = {hb.id: [hb.id] for hb in hubs} | {r.id: [r.id] for r in rooms if r.type == "parking"} | {g.ids[0]: g.ids for g in groups}
    target = [sum(by_id[i].spec.target_area_m2 for i in ids_of[it[0]]) for it in items]
    unit = floor_unit(rooms)
    g2 = grid_mm * grid_mm / 1e6

    def strips(kind: str) -> list[tuple[str, int, int, int, int]]:
        """(name, x, y, w, h) of the strips round the staircase, in tree order; zero-size ones left out."""
        if kind == "cols":
            cand = [("L", 0, 0, x, D), ("F", x, 0, w, y), ("B", x, y + h, w, D - y - h), ("R", x + w, 0, W - x - w, D)]
        else:
            cand = [("F", 0, 0, W, y), ("L", 0, y, x, h), ("R", x + w, y, W - x - w, h), ("B", 0, y + h, W, D - y - h)]
        return [s for s in cand if s[3] > 0 and s[4] > 0]

    out: list[LayoutVariant] = []
    seen: set[str] = set()
    for kind in ("cols", "rows"):
        regs = strips(kind)
        if not regs:
            continue
        caps = [(min(s[3], s[4]) * grid_mm, s[3] * s[4] * g2) for s in regs]  # (short side mm, area m2)
        # every room in one strip; a strip it fits (wide enough, the strip's floor enough for all it holds)
        options = [[i for i, (short, _) in enumerate(caps) if it[1] <= short] for it in items]
        if any(not o for o in options):
            continue
        for assign in itertools.product(*options):
            load = [0.0] * len(regs)
            count = [0] * len(regs)
            tload = [0.0] * len(regs)
            for it, ri, tg in zip(items, assign, target):
                load[ri] += it[2]
                tload[ri] += tg
                count[ri] += 1
            if any(load[i] > caps[i][1] * 0.92 for i in range(len(regs))) or max(count) > MAX_PER_STRIP:
                continue
            if ground and any(count[i] == 0 or caps[i][1] > GROUND_FILL * tload[i] for i in range(len(regs))):
                continue
            if not any(count[i] and any(items[k][0] in {h.id for h in hubs}
                                        for k, ri in enumerate(assign) if ri == i) for i in range(len(regs))):
                continue
            per = [[k for k, ri in enumerate(assign) if ri == i] for i in range(len(regs))]
            orders = [list(itertools.permutations(p)) if p else [()] for p in per]
            for combo in itertools.product(*orders):
                # spare floor in a strip: an open terrace at its rear, its front, or both (the hall in the middle of a
                # long strip beside the stairs, so it meets the stairs and the rooms in front of and behind them)
                # ground floor: a strip on the road may start with two rooms side by side (the car port and the
                # living room each meet the road, the way a front band does)
                if ground:
                    can_pair = [regs[i][2] == 0 and len(ks) >= 2 and regs[i][4] >= regs[i][3]
                                and caps[i][0] >= items[ks[0]][1] + items[ks[1]][1] + WALL_ALLOW_MM
                                for i, ks in enumerate(combo)]
                    modes = [m for m in itertools.product((False, True), repeat=len(regs))
                             if all(can_pair[i] or not on for i, on in enumerate(m))]
                else:
                    modes = ["rear", "front", "both"]
                for mode in modes:
                    terr_end = None if ground else mode
                    nodes: list[Node] = []
                    extra: list[RoomInstance] = []
                    for i, ks in enumerate(combo):
                        name, rx, ry, rw, rh = regs[i]
                        axis = "v" if rh >= rw else "u"
                        parts: list = [items[k][3][0] for k in ks]
                        spare = caps[i][1] - load[i]
                        if not ground and (not ks or spare > max(6.0, 0.6 * load[i])):
                            ends = ("rear", "front") if terr_end == "both" and ks else (terr_end if ks else "rear",)
                            for end in ends:
                                t = auto_room(level, "terrace", "Open Terrace", unit)
                                t = t.model_copy(update={"id": f"f{level}_terr_{name.lower()}{end[0]}"})
                                extra.append(t)
                                parts = parts + [Leaf(t.id)] if end == "rear" else [Leaf(t.id)] + parts
                        if ground and mode[i]:
                            parts = [split("u", parts[:2])] + parts[2:]
                        nodes.append(split(axis, parts) if len(parts) > 1 else parts[0])
                    if kind == "cols":
                        tree = _cols(regs, nodes, stair.id)
                    else:
                        tree = _rows(regs, nodes, stair.id)
                    sig = canonical_signature(tree)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    out.append(LayoutVariant(tree, FAMILY, extra, alternative=True))
                    # the bedroom groups' other ways round, once per arrangement
                    for k in itertools.chain.from_iterable(combo):
                        for alt in items[k][3][1:]:
                            t2 = _swap_leafgroup(tree, items[k][3][0], alt)
                            s2 = canonical_signature(t2)
                            if s2 not in seen:
                                seen.add(s2)
                                out.append(LayoutVariant(t2, FAMILY, extra, alternative=True))
                    if len(out) >= MAX_TREES:
                        return out
    return out


def _cols(regs, nodes: list[Node], stair_id: str) -> Node:
    named = dict(zip([r[0] for r in regs], nodes))
    mid = [n for n in (named.get("F"), Leaf(stair_id), named.get("B")) if n is not None]
    cols = [n for n in (named.get("L"), split("v", mid) if len(mid) > 1 else mid[0], named.get("R")) if n is not None]
    return split("u", cols) if len(cols) > 1 else cols[0]


def _rows(regs, nodes: list[Node], stair_id: str) -> Node:
    named = dict(zip([r[0] for r in regs], nodes))
    mid = [n for n in (named.get("L"), Leaf(stair_id), named.get("R")) if n is not None]
    rows = [n for n in (named.get("F"), split("u", mid) if len(mid) > 1 else mid[0], named.get("B")) if n is not None]
    return split("v", rows) if len(rows) > 1 else rows[0]


def _swap_leafgroup(tree: Node, old: Node, new: Node) -> Node:
    """The tree with subtree ``old`` (by equality) replaced by ``new``."""
    if tree == old:
        return new
    if isinstance(tree, Leaf):
        return tree
    from app.planning.tree import Split

    return Split(tree.axis, tuple(_swap_leafgroup(c, old, new) for c in tree.children))
