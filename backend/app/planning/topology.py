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
from typing import Callable

from app.domain.catalog import CAR_LIFT_MM, CATALOG, HUB_TYPES, STILT_OPEN_PREFIX, access_from
from app.domain.footprint import COMMON, HOME, landing_entry, may_enter, unit_of
from app.domain.plan import RoomSpecSnapshot, WallSpec
from app.planning.circulation import corridor_alternatives
from app.planning.tree import (
    Leaf,
    Node,
    Split,
    canonical_signature,
    leaves,
    mirror,
    potential_adjacencies,
    signature,
    split,
    touching,
)
from app.planning.seeds import SEED_MAX, seed_variants
from app.planning.zone_assign import ZONE_ASSIGN_MAX, zone_assign_family
from app.schemas.requirements import RoomInstance

HUB_ORDER = ("living", "dining", "family_lounge", "lobby", "passage")
GROUP_RANK = {
    "parking": 0, "staircase": 1, "pooja": 1, "kitchen": 2, "store": 2, "utility": 2,
    "study": 3, "bathroom": 3, "bedroom": 4,
}
JAMB_MM = 50.0
FOYER_MIN_MM = 1900.0  # an entrance passage a door opens into: the 1 m leaf and 0.9 m to walk past it
SHALLOW_BODY_MM = 2700.0  # the least depth of a room (a bedroom) behind a house's front band
FOYER_SUFFIX = "_foyer"  # id suffix of a Vastu arrangement's entrance foyer
FOYER_TARGET_M2 = 4.5
FOYER_PAIRS = 4  # front-corner room pairs tried beside the foyer
FOYER_MAX = 24  # foyer arrangements tried (the most promising by the Vastu estimate), on top of the usual ones
CORE_DOOR_FAMILY = "core-door"
# (F-031) an upper floor over a staircase along the road: the staircase heading a column of its own (see _enumerate)
CORE_COLUMN_FAMILY = "core-door-column"
BASEMENT_DOOR_FAMILY = "core-base"  # a basement laid out under the door arrangements' staircase in the road-side corner
DOOR_FAMILIES = frozenset({CORE_DOOR_FAMILY, BASEMENT_DOOR_FAMILY, CORE_COLUMN_FAMILY})
DOOR_MAX = 16  # lobby-door arrangements (the stair row with the entry lobby beside it) tried on top of the usual ones
# (F-031) the upper floors' arrangements with the staircase heading its own column, on top of those: only on a floor whose
# staircase is pinned, only those that can put it there, and few (each is solved; the usual lobby-door ones it would
# have crowded out of a shared cap stacked better houses where they fit)
COLUMN_MAX = 4
LATE_MAX = 24  # narrow-house lift-core arrangements tried after the usual ones
NARROW_HOUSE_MM = 9150.0  # a house this wide (30 ft) or narrower may need them: wider ones keep the usual search


@dataclass
class Group:
    kind: str  # bed | kit | core (staircase + lift) | single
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
    # a circulation alternative of the tree before it (planning/circulation.py): tried on top of the search, outside
    # its cap and early stop, so it can only add options
    alternative: bool = False
    # the stair core turned across the road on a shallow footprint (``_turned_first``): kept on a floor only where none
    # of the usual arrangements has a layout, so it adds plans where there were none and never replaces one
    turned_core: bool = False


@dataclass(frozen=True)
class AccessRequirement:
    room: str
    partners: tuple[str, ...]
    min_overlap_mm: float


def snapshot(room_type: str) -> RoomSpecSnapshot:
    c = CATALOG[room_type]
    return RoomSpecSnapshot(min_short_mm=c.min_short_mm, min_long_mm=c.min_long_mm, min_area_m2=c.min_area_m2,
                            target_area_m2=c.target_area_m2, max_aspect=c.max_aspect, exterior=c.exterior)


def auto_room(level: int, room_type: str, name: str, unit: str | None = None) -> RoomInstance:
    return RoomInstance(id=f"f{level}_{room_type[:4]}_auto", type=room_type, name=name, level=level,
                        provenance="inferred", spec=snapshot(room_type), unit=unit)


def floor_unit(rooms: list[RoomInstance]) -> str | None:
    """Who the rooms the planner adds (passage, terrace, open storage) belong to: the owner of the floor's hall
    (a builder floor's flat, the common parts of a shared basement, or the one home)."""
    core_lobby = stair_lobby(rooms)
    return next((r.unit for r in rooms if r.type in HUB_TYPES and r is not core_lobby), None)


def door_overlap_mm(room_type: str, wall: WallSpec) -> float:
    """How long a shared boundary (cell edges, wall centre lines) must be for a door: the door, a jamb at each end and
    the walls that meet the boundary at its two ends, each at most half an outside wall thick on this side of it (the
    door planner keeps the door that far inside the clear span; a whole outside wall at each end kept narrow halls, stair
    landings and lift lobbies from ever getting their door on tight plots)."""
    width = 1000.0 if room_type in HUB_TYPES or room_type == "staircase" else CATALOG[room_type].door_width_mm
    return width + 2 * JAMB_MM + wall.exterior_mm


def access_requirements(rooms: list[RoomInstance], tree: Node, level: int, wall: WallSpec,
                        root_room: str | set[str] | None) -> tuple[list[AccessRequirement], str | None]:
    """Rooms that must share a door-width boundary with an allowed neighbour. ``root_room``: the room(s)
    entered from outside (a house's hall, or the stair lobby the main door opens into).

    Returns (requirements, failure_reason). A failure means the topology can
    never give that room a door, so it is pruned before solving.
    """
    roots = {root_room} if isinstance(root_room, str) else set(root_room or ())
    by_id = {r.id: r for r in rooms}
    adj: dict[str, set[str]] = {r.id: set() for r in rooms}
    for p in potential_adjacencies(tree):
        adj[p.a].add(p.b)
        adj[p.b].add(p.a)
    kitchen_ids = {r.id for r in rooms if r.type == "kitchen"}
    landing = level > 0 and landing_entry(rooms)
    reqs: list[AccessRequirement] = []
    for r in rooms:
        # parking is reached from the road (below ground, from the halls: see access_from)
        if (r.type == "parking" and level >= 0) or r.type == "void" or r.id in roots:
            continue
        if r.attached_to:
            allowed = {r.attached_to}
        elif r.type == "utility" and kitchen_ids:
            allowed = kitchen_ids | {x.id for x in rooms if x.type in ("passage", "dining")}
        elif r.type in HUB_TYPES:
            allowed = {x.id for x in rooms if x.type in HUB_TYPES and x.id != r.id}
            if level != 0:  # upstairs and in a basement, halls open off the staircase
                allowed |= {x.id for x in rooms if x.type == "staircase"}
            if level < 0:  # and a basement's halls off its parking
                allowed |= {x.id for x in rooms if x.type == "parking"}
        else:
            types = set(access_from(r.type, r.id)) | ({"bedroom"} if r.type == "terrace" else set())
            allowed = {x.id for x in rooms if x.type in types and x.id != r.id}
        partners = tuple(sorted(x for x in adj[r.id] & allowed
                                if may_enter(by_id[x].unit, by_id[x].type, r.unit, r.type, HUB_TYPES, landing)))
        if not partners:
            return [], f"{by_id[r.id].name} cannot be reached in this arrangement"
        reqs.append(AccessRequirement(r.id, partners, door_overlap_mm(r.type, wall)))
    if level == 0:
        # a room entered from outside that does not meet the road is entered from the car porch: room for that door
        for root in sorted(roots):
            if root in by_id and (porch := porch_requirement(tree, rooms, wall, root)) is not None:
                reqs.append(porch)
    return reqs, None


ALL_SIDES = frozenset({"front", "rear", "left", "right"})


def structural_check(tree: Node, rooms: list[RoomInstance], level: int,
                     open_sides: frozenset[str] = ALL_SIDES, entry_side: str = "front",
                     porch_ok: bool = False) -> str | None:
    """``open_sides``: footprint sides (road frame) open to the outside; party / retaining sides give no window.
    ``entry_side``: where the main door is (a flat in an apartment building is entered from its corridor).
    ``porch_ok``: a narrow plot's car-porch arrangement, whose front door may open from the porch."""
    t = touching(tree)
    for r in rooms:
        sides = t.get(r.id)
        if sides is None:
            return f"room {r.id} missing from topology"
        if r.spec.exterior == "hard" and not (sides & open_sides):
            return f"{r.name} has no exterior wall"
        if r.type == "parking" and "front" not in sides and not any(
                x.type == "parking" and "front" in t.get(x.id, set()) for x in rooms):
            return "parking is not on the road side"  # (a stilt floor's rear parking joins the front one)
    if level == 0 and entry_side == "front":
        entrance = entrance_room(rooms)
        if entrance is None or ("front" not in t[entrance.id]
                                and not (porch_ok and porch_parking(tree, rooms, entrance.id) is not None)):
            return "entrance room is not on the road side"
    elif level == 0 and side_entry(rooms, t, entry_side) is None:
        return "no hall meets the corridor"
    return None


def porch_parking(tree: Node, rooms: list[RoomInstance], room_id: str) -> str | None:
    """The car porch ``room_id`` is entered from, when it does not meet the road itself: open parking on the road side
    right beside it (a narrow plot's usual front door, in the wall between the porch and the house)."""
    found = _porches(tree, rooms, room_id)
    return found[0] if found else None


def _porches(tree: Node, rooms: list[RoomInstance], room_id: str) -> list[str]:
    t = touching(tree)
    parks = {r.id for r in rooms if r.type == "parking" and "front" in t.get(r.id, set())}
    out = []
    for p in potential_adjacencies(tree):
        if p.a == room_id and p.b in parks:
            out.append(p.b)
        elif p.b == room_id and p.a in parks:
            out.append(p.a)
    return sorted(set(out))


def porch_requirement(tree: Node, rooms: list[RoomInstance], wall: WallSpec,
                      room_id: str | None) -> AccessRequirement | None:
    """A door-width boundary between the entrance room and its car porch, when it is entered from one."""
    if room_id is None or "front" in touching(tree).get(room_id, set()):
        return None
    parks = _porches(tree, rooms, room_id)
    return AccessRequirement(room_id, tuple(parks), door_overlap_mm("lobby", wall)) if parks else None


ENTRY_HALLS = ("living", "lobby", "dining", "family_lounge", "passage")


def side_entry(rooms: list[RoomInstance], t: dict[str, set[str]], side: str) -> RoomInstance | None:
    """The hall a door on ``side`` opens into: the first hall (living first) that meets that side."""
    return next((r for kind in ENTRY_HALLS for r in rooms if r.type == kind and side in t.get(r.id, set())), None)


def entrance_room(rooms: list[RoomInstance]) -> RoomInstance | None:
    """Where the one main entrance opens: into the stair lobby when the staircase stands outside the home (the
    ground floor's home is entered from that lobby through its own door, as every floor's is, so there is one way
    in); a building of flats (or a stilt floor, all common) through its common lobby; else the home's own hall."""
    core = stair_lobby(rooms)
    if core is not None:
        return core
    common = next((x for x in rooms if x.type == "lobby" and unit_of(x.unit) == COMMON), None)
    if common is not None and not any(unit_of(x.unit) == HOME for x in rooms):
        return common
    foyer = next((x for x in rooms if x.id.endswith(FOYER_SUFFIX)), None)
    if foyer is not None:  # a Vastu arrangement's entrance foyer (the living room behind it)
        return foyer
    for t in ("living", "lobby", "dining", "family_lounge"):
        r = next((x for x in rooms if x.type == t), None)
        if r:
            return r
    if not any(x.type in HUB_TYPES for x in rooms):
        # an open stilt floor behind the plot gate (no lobby at all): the staircase is entered from the parking
        return next((x for x in rooms if x.type == "staircase"), None)
    return None


def stair_lobby(rooms: list[RoomInstance]) -> RoomInstance | None:
    """The common lobby of the stair core: the one the planner adds in front of a staircase that stands
    outside the homes (builder floors, an independent or stilt house of several floors); each floor's home
    is entered from it. A floor that merely shares a hall (a builder floors' basement) has none."""
    if not any(r.type == "staircase" for r in rooms):
        return None
    return next((r for r in rooms if r.type == "lobby" and unit_of(r.unit) == COMMON and r.id.endswith(CORE_LOBBY)), None)


CORE_LOBBY = "_clobby"  # id suffix of the stair core's lobby


def _groups(rooms: list[RoomInstance], exclude: set[str], wall: WallSpec) -> list[Group]:
    attached = {r.attached_to: r for r in rooms if r.attached_to}
    kitchen = next((r for r in rooms if r.type == "kitchen"), None)
    utility = next((r for r in rooms if r.type == "utility"), None) if kitchen else None
    stair = next((r for r in rooms if r.type == "staircase"), None)
    lift = next((r for r in rooms if r.type == "lift"), None) if stair else None
    # builder floors: the common lobby is part of the stair core (it is what the flats are entered from)
    common = stair_lobby(rooms)
    wall_allow = wall.exterior_mm + wall.interior_mm / 2
    out: list[Group] = []
    for r in rooms:
        if r.id in exclude or r.attached_to or r.type in HUB_TYPES or r.type in ("parking", "terrace", "void"):
            continue
        if (utility is not None and r.id == utility.id) or (lift is not None and r.id == lift.id):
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
        if lift is not None and r.id == stair.id:  # type: ignore[union-attr]
            # the lift sits at the end of the staircase, so the pair stacks as one block on every floor
            ids.append(lift.id)
            members.append(lift)
            kind = "core"
        if common is not None and r.id == stair.id:  # type: ignore[union-attr]
            ids.append(common.id)  # last id; the node puts it in front of the stairs
            members.append(common)
            kind = "lobbycore"
        rank = GROUP_RANK.get(r.type, 3) + (0.5 if r.is_master else 0)
        min_w = max(m.spec.min_short_mm for m in members) + wall_allow
        min_depth = sum(m.spec.min_short_mm + wall.interior_mm for m in members)
        if kind == "lobbycore" and lift is not None:
            # the lift stands beside the lobby (its doors open onto it), the staircase behind them both
            s, lf, lb = stair.spec.min_short_mm, lift.spec.min_short_mm, common.spec.min_short_mm  # type: ignore[union-attr]
            min_w = max(s, lb + lf + wall.interior_mm) + wall_allow
            min_depth = max(lb, lf) + s + 2 * wall.interior_mm
        out.append(Group(kind, ids, rank, sum(m.spec.target_area_m2 for m in members), min_w, min_depth))
    return out


def _group_node(g: Group, bath_first: bool) -> Node:
    if g.kind == "bed":
        bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
        return split("v", [bath, bed] if bath_first else [bed, bath])
    if g.kind == "kit":
        return split("v", [Leaf(g.ids[0]), Leaf(g.ids[1])])
    if g.kind == "core":
        # [staircase, lift]: the lift in front (the road end, where the stairs start), so the lift doors and the foot
        # of the stairs open side by side onto the same room; behind the stairs it would meet their half landing
        return split("v", [Leaf(g.ids[1]), Leaf(g.ids[0])])
    if g.kind == "lobbycore":
        if len(g.ids) == 3:  # [staircase, lift, lobby]: the lobby with the lift beside it, the staircase behind
            return split("v", [split("u", [Leaf(g.ids[2]), Leaf(g.ids[1])]), Leaf(g.ids[0])])
        return split("v", [Leaf(g.ids[-1]), Leaf(g.ids[0])])  # the lobby, the staircase behind it
    return Leaf(g.ids[0])


def _core_node(g: Group, lobby_right: bool) -> Node:
    """The stair core turned so the lobby's side faces the home's entry room: the lift on the lobby's other side,
    the staircase behind them both."""
    if len(g.ids) == 3:  # [staircase, lift, lobby]
        lobby, lift = Leaf(g.ids[2]), Leaf(g.ids[1])
        return split("v", [split("u", [lift, lobby] if lobby_right else [lobby, lift]), Leaf(g.ids[0])])
    return split("v", [Leaf(g.ids[-1]), Leaf(g.ids[0])])


def _orders(groups: list[Group], rooms_by_id: dict[str, RoomInstance], upper: bool, cap: int,
            vastu: bool = False) -> list[list[Group]]:
    base = sorted(groups, key=lambda g: g.rank)
    variants = [base]

    def move_to_end(pred):
        sel = [g for g in base if pred(g)]
        return [g for g in base if not pred(g)] + sel

    def move_to_front(pred):
        sel = [g for g in base if pred(g)]
        return sel + [g for g in base if not pred(g)]

    def is_type(t):
        return lambda g: rooms_by_id[g.ids[0]].type == t

    def is_master(g):
        return rooms_by_id[g.ids[0]].is_master

    variants.append(move_to_end(is_type("kitchen")))
    variants.append(move_to_end(is_type("staircase")))
    if vastu:
        # Vastu wants the kitchen, master bedroom and stair in particular corners; which end of a column
        # (road side or rear) that corner is depends on the facing, so offer both ends (mirroring after
        # solving covers left/right). Pre-ranking decides which of these are solved first.
        variants.insert(1, move_to_front(is_type("kitchen")))
        variants.insert(2, move_to_end(is_master))
        variants.insert(3, move_to_front(is_master))
        variants.insert(4, move_to_front(is_type("staircase")))
        cap += 4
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


# Vastu wants the master bedroom, the kitchen and the staircase on the same side of the house (south-west, south-east,
# south / west), which is rarely the area-balanced split of the rooms into two columns. With Vastu on, these groups
# (and pairs of them) are also offered as a column of their own; mirroring and pre-ranking pick the right side.
VASTU_SIDE_KINDS = ("master", "kitchen", "staircase")
# below this footprint width, a bedroom may share the front row with the hall (front-band family)
NARROW_FRONT_MM = 9000.0


def _vastu_partitions(groups: list[Group], rooms_by_id: dict[str, RoomInstance]) -> list[tuple[list[Group], list[Group]]]:
    def kind(g: Group) -> str | None:
        r = rooms_by_id[g.ids[0]]
        if r.type == "bedroom" and r.is_master:
            return "master"
        return r.type if r.type in ("kitchen", "staircase") else None

    out = []
    seen: set[frozenset] = set()
    for want in (set(VASTU_SIDE_KINDS), {"master", "kitchen"}, {"master", "staircase"}, {"kitchen", "staircase"}):
        side = [g for g in groups if kind(g) in want]
        rest = [g for g in groups if g not in side]
        key = frozenset(tuple(g.ids) for g in side)
        if len(side) >= 2 and rest and key not in seen:
            seen.add(key)
            out.append((side, rest))
    return out


def _column(order: list[Group], prefix: list[Node] | None = None) -> Node:
    nodes: list[Node] = list(prefix or [])
    bed_idx = [i for i, g in enumerate(order) if g.kind == "bed"]
    for i, g in enumerate(order):
        bath_first = g.kind == "bed" and i == len(order) - 1 and len(order) > 1
        nodes.append(_group_node(g, bath_first))
    del bed_idx
    return split("v", nodes)


OPPOSITE = {"north": "south", "south": "north", "east": "west", "west": "east"}
LETTER = {"north": "N", "south": "S", "east": "E", "west": "W"}
CELL_POS = ("front", "mid", "rear")


class ZoneSeeds:
    """Arrangements built from the Vastu map instead of only ranked by it: each room group with a Vastu rule goes to the
    side column and end (front / middle / rear) whose world zone suits it best on this plot. The search works in the
    road frame, so the zones come from where the road (front) and the frame's left side face. Mirroring after solving
    tries the other hand, so one assignment covers both."""

    def __init__(self, front: str, left: str, profile_id: str, rooms_by_id: dict[str, RoomInstance]) -> None:
        from app.rules.vastu import load_profile, rule_targets

        self.rules = [r for r in load_profile(profile_id)["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
        self.targets = rule_targets
        self.front, self.left = front, left
        self.rooms_by_id = rooms_by_id

    def zone(self, side: str, pos: str) -> str:
        """World zone of a local cell: side left / mid / right, position front / mid / rear."""
        dirs = [self.front if pos == "front" else OPPOSITE[self.front] if pos == "rear" else None,
                self.left if side == "left" else OPPOSITE[self.left] if side == "right" else None]
        letters = [LETTER[d] for d in dirs if d]
        ns = "".join(x for x in letters if x in "NS")
        ew = "".join(x for x in letters if x in "EW")
        return (ns + ew) or "C"

    def rule(self, g: Group) -> dict | None:
        r = self.rooms_by_id[g.ids[0]]
        return next((x for x in self.rules if self.targets(x, r.type, r.is_master)), None)

    @staticmethod
    def fit(rule: dict, zone: str) -> int:
        return (2 if zone in rule["preferred"] else 1 if zone in rule["acceptable"]
                else -2 if zone in rule.get("avoid", []) else 0)

    def partitions(self, groups: list[Group]) -> list[tuple[list[Group], list[Group]]]:
        """(left column, right column), each front to rear: the best cell for every group with a rule (heaviest rules
        first, the lighter column on ties), the rest balancing the columns; also with the kitchen in its second-best
        cell (its acceptable corner), the commonest trade when two key rooms want the same side."""
        anchors = sorted((g for g in groups if self.rule(g)), key=lambda g: -self.rule(g)["weight"])  # type: ignore[index]
        free = [g for g in groups if not self.rule(g)]
        out: list[tuple[list[Group], list[Group]]] = []
        seen: set[tuple] = set()
        for kitchen_second in (False, True):
            area = {"left": 0.0, "right": 0.0}
            place: dict[int, tuple[str, str]] = {}
            for g in anchors:
                rule = self.rule(g)
                cells = sorted(((s, p) for s in ("left", "right") for p in CELL_POS),
                               key=lambda c: (-self.fit(rule, self.zone(*c)), area[c[0]], CELL_POS.index(c[1])))  # type: ignore[arg-type]
                second = kitchen_second and self.rooms_by_id[g.ids[0]].type == "kitchen"
                place[id(g)] = cells[1] if second else cells[0]
                area[place[id(g)][0]] += g.area
            for g in free:
                side = min(area, key=lambda s: area[s])
                place[id(g)] = (side, "mid")
                area[side] += g.area
            ordered = sorted(groups, key=lambda g: CELL_POS.index(place[id(g)][1]))
            cols = tuple([g for g in ordered if place[id(g)][0] == s] for s in ("left", "right"))
            key = tuple(tuple(tuple(g.ids) for g in c) for c in cols)
            if key not in seen:
                seen.add(key)
                out.append(cols)  # type: ignore[arg-type]
        return out

    def row(self, groups: list[Group], hubs: list[RoomInstance]) -> list[Node]:
        """One row at the rear, left to right by where Vastu wants each group along the back of the house (the halls
        in the middle)."""
        def where(g: Group) -> int:
            rule = self.rule(g)
            if rule is None:
                return 1
            return max(range(3), key=lambda i: (self.fit(rule, self.zone(("left", "mid", "right")[i], "rear")), -abs(i - 1)))
        items: list[tuple[int, int, Node]] = [(where(g), i, _group_node(g, False)) for i, g in enumerate(groups)]
        items += [(1, -1, Leaf(h.id)) for h in hubs]
        return [n for _, _, n in sorted(items, key=lambda x: (x[0], x[1]))]


def _row_bodies(groups: list[Group], hubs: list[RoomInstance], rooms_by_id: dict[str, RoomInstance], fp_w_mm: float,
                hub_wall: float) -> list[list[Node]]:
    """One row of rooms side by side (a shallow plot's body behind its front band): the bedrooms, each with its bath
    behind it, at the two ends for their windows; the halls, the kitchen and the rest between. A small room (a bath,
    store) may stand behind the kitchen, saving the row a room's width."""
    beds = [g for g in groups if g.kind == "bed" or rooms_by_id[g.ids[0]].type == "bedroom"]
    kit = next((g for g in groups if rooms_by_id[g.ids[0]].type == "kitchen"), None)
    smalls = [g for g in groups if g not in beds and g is not kit]
    if not beds and kit is None:
        return []
    hub_nodes: list[Node] = [Leaf(h.id) for h in hubs]
    hub_w = sum(h.spec.min_short_mm + hub_wall for h in hubs)
    # the kitchen and the small rooms: each in its own place, or the first small room stacked behind the kitchen
    services: list[tuple[list[Node], float]] = [([_group_node(g, False) for g in ([kit] if kit else []) + smalls],
                                                 sum(g.min_w for g in ([kit] if kit else []) + smalls))]
    if kit is not None and smalls and kit.kind == "single" and smalls[0].kind == "single":
        stack = split("v", [Leaf(kit.ids[0]), Leaf(smalls[0].ids[0])])
        services.append(([stack] + [_group_node(g, False) for g in smalls[1:]],
                         max(kit.min_w, smalls[0].min_w) + sum(g.min_w for g in smalls[1:])))
    splits = {(len(beds) + 1) // 2, len(beds) // 2}  # how many bedrooms stand at the left end
    out: list[list[Node]] = []
    for mids, mid_w in services:
        if sum(g.min_w for g in beds) + mid_w + hub_w > fp_w_mm:
            continue
        for middle in (hub_nodes + mids, mids + hub_nodes):
            for k in sorted(splits):
                out.append([_group_node(g, False) for g in beds[:k]] + middle + [_group_node(g, False) for g in beds[k:]])
    return out


TWO_ROW_SPLITS = 3  # the most even ways of sharing the rooms between the two rows
ACROSS_BODIES = 6  # side-column arrangements tried behind a lift core set across the front


def _two_rows(groups: list[Group], hubs: list[RoomInstance], rooms_by_id: dict[str, RoomInstance], fp_w_mm: float,
              hub_wall: float, force: bool = False) -> list[tuple[list[Node], list[Node]]]:
    """The rooms behind a front band in two rows with a corridor between them, used only when they are too wide for
    one row: the halls (dining) in the front row, so they open off the entry room; every other room opens off the
    corridor. A bedroom keeps its bath beside it and stands at a row's end, against a side wall for its windows."""
    if not hubs:
        return []
    beds = [g for g in groups if g.kind == "bed" or rooms_by_id[g.ids[0]].type == "bedroom"]

    def width(g: Group) -> float:
        return g.min_w + (1200 + hub_wall if g.kind == "bed" else 0.0)

    hub_w = sum(h.spec.min_short_mm + hub_wall for h in hubs)
    if not force and sum(width(g) for g in groups) + hub_w <= fp_w_mm:
        return []  # one row fits: the classic house behind its corridor covers it

    def node(g: Group, left: bool) -> Node:
        if g.kind == "bed":
            bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
            return split("u", [bed, bath] if left else [bath, bed])
        return _group_node(g, False)

    def row(gs: list[Group], halls: list[Node]) -> list[Node]:
        b = [g for g in gs if g in beds]
        mids = halls + [_group_node(g, False) for g in gs if g not in beds]
        return [node(g, True) for g in b[:1]] + mids + [node(g, False) for g in b[1:]]

    n = len(groups)
    splits = []
    for mask in range(0, 2 ** n):
        front = [groups[i] for i in range(n) if mask >> i & 1]
        back = [groups[i] for i in range(n) if not mask >> i & 1]
        w1, w2 = sum(width(g) for g in front) + hub_w, sum(width(g) for g in back)
        if not back or w1 > fp_w_mm or w2 > fp_w_mm or sum(1 for g in front if g in beds) > 2 \
                or sum(1 for g in back if g in beds) > 2:
            continue
        splits.append((abs(w1 - w2), mask, front, back))
    splits.sort(key=lambda s: (s[0], s[1]))
    halls = [Leaf(h.id) for h in hubs]
    return [(row(f, halls), row(b, [])) for _, _, f, b in splits[:TWO_ROW_SPLITS]]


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


def _corridor_family(rooms_by_id, hubs, groups_all, parking, terrace, passage, level, fp_w_mm, wall, add,
                     vastu: bool = False) -> None:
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
    order = ("living", "lobby", "dining") if level == 0 else ("void", "family_lounge", "living", "lobby", "dining")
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
            fronts.append((nodes + [_group_node(stair, False)], extra, True))
            fronts.append(([_group_node(stair, False)] + nodes, extra, True))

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

    kit = next((g for g in others if rooms_by_id[g.ids[0]].type == "kitchen"), None)
    # Vastu: on south- and west-facing plots the master bedroom (SW) and kitchen (SE) belong in road-side
    # corners, so also offer a front band of  bedroom | entrance hall | kitchen  (mirroring after solving
    # gives the other hand). Without Vastu the search space is unchanged.
    combos = [(f, k) for f in fronts for k in ([False, True] if (vastu and kit is not None) else [False])]

    for (front, fextra, stair_front), kit_front in combos:
        mids = [g for g in others if not (stair_front and g is stair) and not (kit_front and g is kit)]
        for rear, in_front, in_mid in placements:
            if stacked_width(rear) > fp_w_mm:
                continue
            bed_nodes = ([behind(in_front) if width([in_front]) > fp_w_mm / 2 else side_by_side(in_front, False)]
                         if in_front else [])
            if kit_front:
                bed_w = (width([in_front]) - wall.exterior_mm if width([in_front]) <= fp_w_mm / 2 else in_front.min_w) \
                    if in_front else 0  # a bath beside the bedroom adds its width; a bath behind it does not
                band_w = (sum(rooms_by_id[n.room].spec.min_short_mm + side_wall for n in front if isinstance(n, Leaf))
                          + bed_w + kit.min_w)
                if band_w > fp_w_mm:
                    continue
                front_nodes = bed_nodes + list(front) + [_group_node(kit, False)]
            else:
                front_nodes = list(front) + bed_nodes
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


def _stilt_family(rooms: list[RoomInstance], wall: WallSpec, fp_w_mm: float | None = None) -> list[LayoutVariant]:
    """Stilt floor: an enclosed core column on one side (entrance lobby on the road with any store / toilet
    beside it, and the staircase (+ lift)), open parking beside the column and behind the core. The core sits
    behind the lobby, behind the lobby and the rear parking, or on the road beside the lobby, so upper floors
    have several staircase positions to meet. Mirroring after solving puts the core on the other side."""
    lobby = next((r for r in rooms if r.type == "lobby"), None)
    # the open areas: parking, or the same open floor kept for storage (a basement at ground level)
    parkings = [r for r in rooms if r.type == "parking" or (r.type == "store" and r.id.startswith(STILT_OPEN_PREFIX))]
    core = next((g for g in _groups(rooms, set(), wall) if g.kind in ("core", "lobbycore") or rooms_type(rooms, g.ids[0]) == "staircase"), None)
    if lobby is None and parkings and core is not None and core.kind == "single" and len(rooms) == len(parkings) + 1:
        # an open stilt behind the plot gate (a narrow plot, see generator.gated_stilt): the car across the front, the
        # staircase behind it against either side wall, entered from the parking; the rest of the rear stays open
        stair = Leaf(core.ids[0])
        side = [Leaf(r.id) for r in parkings[1:]]
        bands = [split("u", [stair] + side), split("u", side + [stair])] if side else [stair]
        return [LayoutVariant(split("v", [Leaf(parkings[0].id), band]), STILT_PORCH, []) for band in bands]
    if lobby is None or not parkings or core is None:
        return []
    main, behind = parkings[0], parkings[1:]  # open parking beside the core, and behind it
    # everything else stands in the core's column: stores, a toilet, and (a basement) its own hall
    used = set(core.ids) | {r.id for r in parkings} | ({lobby.id} if core.kind != "lobbycore" else set())
    services = [Leaf(r.id) for r in rooms if r.id not in used]
    out = []

    def add(column: Node) -> None:
        out.append(LayoutVariant(split("u", [column, Leaf(main.id)]), "stilt", []))

    rear = [Leaf(r.id) for r in behind]
    if fp_w_mm is not None and fp_w_mm <= PORCH_MAX_WIDTH_MM and core.kind == "lobbycore":
        # a narrow plot (up to ~23 ft): the car across the whole front and the core behind it, its lobby entered
        # from the open parking (no room for the car beside the staircase); any rear open area beside or behind it
        lobby_id = lobby.id
        others = [i for i in core.ids if i != lobby_id]
        cols = [_group_node(core, False)]
        if len(others) == 1:
            cols += [split("u", [Leaf(lobby_id), Leaf(others[0])]), split("u", [Leaf(others[0]), Leaf(lobby_id)])]
        for col in cols:
            col = split("v", services + [col]) if services else col
            out.append(LayoutVariant(split("v", [Leaf(main.id), col] + rear), STILT_PORCH, []))
            if rear:
                out.append(LayoutVariant(split("v", [Leaf(main.id), split("u", [col] + rear)]), STILT_PORCH, []))
                # ... or the other open area in the front band too, beside the car
                for band in (split("u", [Leaf(main.id)] + rear), split("u", rear + [Leaf(main.id)])):
                    out.append(LayoutVariant(split("v", [band, col]), STILT_PORCH, []))
    # a core with a lift: its lobby on either side of the lift, so it faces whichever side the floors above enter
    # their homes from (mirroring after solving puts the core against either wall)
    cores = [_group_node(core, False)]
    if core.kind == "lobbycore" and len(core.ids) == 3:
        cores.append(_core_node(core, True))
    for c in cores:
        if len(behind) == 1:
            # the core column between the two open areas (a stair set in the middle of the house above)
            cols = [c] + ([split("v", services + [c]), split("v", [c] + services)] if services else [])
            for col in cols:
                out.append(LayoutVariant(split("u", [Leaf(main.id), col, rear[0]]), "stilt", []))
            # ... with open parking behind the core too, so the staircase keeps its own length instead of running to the
            # rear wall (a core with a lift, wider than a bare staircase, is often set mid-front by the floors above); a
            # store beside the core opens onto its lobby
            extra = auto_room(main.level, "parking", "Parking (behind core)", main.unit)
            svc_cols = [split("u", services + [c]), split("u", [c] + services)] if services else []
            for col in [c] + svc_cols:
                out.append(LayoutVariant(split("u", [Leaf(main.id), split("v", [col, Leaf(extra.id)]), rear[0]]), "stilt",
                                         [extra]))
        if core.kind == "lobbycore":
            # the core carries its own lobby (in front, on the road, the lift beside it): the same core as on every
            # floor above, so the staircase and lift stand in one place all the way up
            if not services:
                add(split("v", [c] + rear))
                if rear:
                    add(split("v", [c, split("u", rear)]))
                    # ... or the core the floor's whole depth, all the parking beside it (a shallow plot: the lift and
                    # lobby on the road, the staircase behind them to the rear wall, as the floors above may need, F-021)
                    out.append(LayoutVariant(split("u", [c, split("v", [Leaf(main.id)] + rear)]), "stilt", []))
                    out.append(LayoutVariant(split("u", [c, Leaf(main.id)] + rear), "stilt", []))
                continue
            svc = split("v", services)
            add(split("v", [split("u", [c, svc])] + rear))
            add(split("v", [split("u", [svc, c])] + rear))
            add(split("v", [c] + services + rear))
            add(split("v", services + [c] + rear))  # the core behind them (a basement under a stair set back)
            if rear:
                add(split("v", [c, split("u", services + rear)]))
    if core.kind == "lobbycore":
        return out
    c = cores[0]
    fronts = [Leaf(lobby.id)] if not services else [split("u", [Leaf(lobby.id)] + services),
                                                   split("u", services + [Leaf(lobby.id)])]
    for front in fronts:
        add(split("v", [front, c] + rear))
        if rear:
            add(split("v", [split("u", [front] + rear), c]))
            add(split("v", [split("u", [c, front])] + rear))
    return out


def _stilt_door_family(rooms: list[RoomInstance], wall: WallSpec, fp_w_mm: float | None,
                       car_lift: bool = False) -> list[LayoutVariant]:
    """Stilt floor, Vastu's door arrangements: the staircase (flights along the road) and its lobby side by side in a
    band across the road front, open parking in the rest of the band, the car behind. The lobby (the main door) then
    stands off the corner, in the road side's middle part, while the staircase keeps the corner; the floors above meet
    the same staircase cell, as for the door arrangements of a house on the ground floor."""
    parkings = [r for r in rooms if r.type == "parking" or (r.type == "store" and r.id.startswith(STILT_OPEN_PREFIX))]
    core = next((g for g in _groups(rooms, set(), wall) if g.kind == "lobbycore"), None)
    n_core = len(core.ids) if core is not None else 0
    if not parkings or n_core not in (2, 3) or len(rooms) != len(parkings) + n_core:
        return []
    by_id = {r.id: r for r in rooms}
    lift_id = core.ids[1] if n_core == 3 else None  # (staircase, [lift,] lobby)
    stair_id, lobby_id = core.ids[0], core.ids[-1]
    stair, lob = by_id[stair_id], by_id[lobby_id]
    main = parkings[0]
    extra: list[RoomInstance] = []
    if len(parkings) > 1:
        small, behind = parkings[1], parkings[2:]
    else:
        small = auto_room(main.level, "parking", "Parking (front)", main.unit)
        extra, behind = [small], []
    # (the staircase beside a lift's row may run front to back, a bare one's flights run along the road)
    row_w = ((stair.spec.min_long_mm if lift_id is None else stair.spec.min_short_mm) + lob.spec.min_short_mm
             + (by_id[lift_id].spec.min_short_mm if lift_id else 0) + (n_core + 1) * wall.interior_mm + wall.exterior_mm)
    fits = fp_w_mm is None or row_w + small.spec.min_short_mm <= fp_w_mm
    S, B, L, P = Leaf(stair_id), Leaf(lobby_id), Leaf(lift_id) if lift_id else None, Leaf(small.id)
    rows = [[S, B, P], [P, B, S]] if L is None else [[S, B, L, P], [P, L, B, S], [P, S, B, L], [L, B, S, P]]
    out = []
    bodies = [Leaf(main.id)] + ([split("u", [Leaf(main.id)] + [Leaf(r.id) for r in behind]),
                                 split("u", [Leaf(r.id) for r in behind] + [Leaf(main.id)])] if behind else [])
    for row in rows if fits else []:
        for body in bodies:
            out.append(LayoutVariant(split("v", [split("u", row), body]), CORE_DOOR_FAMILY, list(extra)))
    any_way_w = (stair.spec.min_short_mm + lob.spec.min_short_mm + (by_id[lift_id].spec.min_short_mm if lift_id else 0)
                 + (n_core + 1) * wall.interior_mm + wall.exterior_mm)
    if car_lift and len(parkings) > 1 and (fp_w_mm is None or any_way_w + CAR_LIFT_MM[0] <= fp_w_mm):
        # a car lift to a basement parking stands at the road, in a parking as deep as the lift: the parking takes a whole
        # column (the road front to the rear) and the staircase row with its lobby the other, the rest of the open floor
        # behind them
        rest = [Leaf(r.id) for r in parkings[1:]]
        for row in ([S, B], [B, S]) if L is None else ([S, B, L], [L, B, S]):
            col = split("v", [split("u", row)] + rest)
            out.append(LayoutVariant(split("u", [col, Leaf(main.id)]), CORE_DOOR_FAMILY, []))
            out.append(LayoutVariant(split("u", [Leaf(main.id), col]), CORE_DOOR_FAMILY, []))
    return out


def _basement_row_family(rooms: list[RoomInstance], wall: WallSpec) -> list[LayoutVariant]:
    """A parking basement under a stilt floor's door arrangement with a car lift (see ``_stilt_door_family``): the
    staircase and its lobby side by side across the road front, the lift's parking beside them in a column of its own,
    the rest of the basement behind the row."""
    parkings = [r for r in rooms if r.type == "parking"]
    core = next((g for g in _groups(rooms, set(), wall) if g.kind == "lobbycore"), None)
    if not parkings or core is None or len(core.ids) not in (2, 3):
        return []
    stair_id, lobby_id = core.ids[0], core.ids[-1]  # (staircase, [lift,] lobby)
    S, B = Leaf(stair_id), Leaf(lobby_id)
    rows = [[S, B], [B, S]] if len(core.ids) == 2 else [[S, B, Leaf(core.ids[1])], [Leaf(core.ids[1]), B, S]]
    used = set(core.ids) | {r.id for r in parkings}
    rest = [Leaf(r.id) for r in rooms if r.id not in used] + [Leaf(r.id) for r in parkings[1:]]
    if not rest:
        return []
    out = []
    for row in rows:
        for col in (split("v", [split("u", row)] + rest), split("v", [split("u", row), split("u", rest)])):
            out.append(LayoutVariant(split("u", [col, Leaf(parkings[0].id)]), BASEMENT_DOOR_FAMILY, []))
    return out


def _basement_under_car_family(rooms: list[RoomInstance], wall: WallSpec) -> list[LayoutVariant]:
    """A parking basement under a house whose ground floor keeps its staircase inside the home, right behind the
    car-lift parking (a single-storey house: no stair core with a lobby of its own). The basement's stairs stand
    under the ground floor's, so they touch one side wall only, with the car bays in front of them: the cars across
    the road front (the lift's bay and the other one beside it), the staircase behind the lift's bay, and behind or
    beside it the basement's hall and an open area, so a car can still drive from the front bays to the rear one.
        +----------------------+          +----------------------+
        |  hall  |  open area  |          |   hall / open area   |
        | stairs |             |          | stairs |    hall     |
        | car (lift) | parking |          | car (lift) | parking |
        +----------------------+          +----------------------+
    (mirroring puts the lift's bay in the other front corner)."""
    parkings = [r for r in rooms if r.type == "parking"]
    lobby = next((r for r in rooms if r.type == "lobby"), None)
    core = next((g for g in _groups(rooms, set(), wall) if rooms_type(rooms, g.ids[0]) == "staircase"), None)
    if len(parkings) < 2 or lobby is None or core is None or core.kind == "lobbycore":
        return []
    used = set(core.ids) | {r.id for r in parkings} | {lobby.id}
    if any(r.id not in used for r in rooms):
        return []  # (stores, a theatre: the usual stilt-like arrangements place them)
    car, other = Leaf(parkings[0].id), [Leaf(r.id) for r in parkings[1:]]
    front = split("u", [car] + other)
    S, L = _group_node(core, False), Leaf(lobby.id)
    open_area = auto_room(parkings[0].level, "parking", "Parking (behind core)", parkings[0].unit)
    O = Leaf(open_area.id)
    out = []
    for rear in (split("u", [split("v", [S, L]), O]),  # the hall behind the stairs, the open area beside them
                 split("u", [split("v", [S, O]), L]),  # the open area behind the stairs, the hall beside them
                 split("v", [split("u", [S, L]), O])):  # the hall beside the stairs, the open area behind both
        out.append(LayoutVariant(split("v", [front, rear]), "stilt", [open_area]))
    return out


STILT_PORCH = "stilt-porch"  # a narrow stilt floor: the car in front, the core behind it entered from the parking
PORCH_MAX = 48  # car-porch arrangements tried on a narrow plot, after the usual ones
# only this narrow a footprint (about 23 ft) is entered from its car porch: a wider one has the room for the car
# beside the entrance on the road, as the usual arrangements place them
PORCH_MAX_WIDTH_MM = 7000.0
PORCH_LANDING = "_plandg"  # id suffix of the landing a porch column's stairs and lift open onto
PORCH_BODIES = 14  # house bodies tried behind each porch band
PORCH_FILLERS = 3  # rooms tried over the car porch upstairs (besides an open terrace)
# (body families that bring a hall of their own to the front, which the porch band replaces)
PORCH_SKIP_FAMILIES = frozenset({"foyer", CORE_DOOR_FAMILY, BASEMENT_DOOR_FAMILY, "core-front", "core-row", "core-rows", "core-across", "stilt"})


def _porch_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float, wall: WallSpec,
                  vastu: bool, seeds: tuple[str, str, str] | None, one_sided: bool = False) -> list[LayoutVariant]:
    """A narrow plot whose front cannot hold the car parking beside the entrance (a 20-25 ft home, a twin's half):
    the car porch takes one front corner and a narrow column stands beside it, the stair core (its lobby at the
    rear, against the porch, the stairs in front) or a small room; the rest of the house is behind them both. The
    front door opens from the porch: into the stair lobby, or into the hall right behind the porch. Upstairs the same
    column holds the core, with an open terrace or a room over the porch.
        +-------------------------------+
        |  rest of the house (bodies of the usual families)  |
        +-------------------------------+
        | car porch |  stair (+lift)    |  front band on the road; the lobby at the rear of the
        |           |  lobby | lift     |  column, its door from the porch
        +-------------------------------+
    """
    if level < 0 or fp_w_mm > PORCH_MAX_WIDTH_MM:
        return []
    by_id = {r.id: r for r in rooms}
    stair = next((r for r in rooms if r.type == "staircase"), None)
    lift = next((r for r in rooms if r.type == "lift"), None) if stair else None
    lobby = stair_lobby(rooms)
    parking = next((r for r in rooms if r.type == "parking"), None)
    if level == 0 and parking is None:
        return []
    if level > 0 and stair is None:
        return []
    core_ids: list[str] = []
    cols: list[Node] = []
    core_extra: list[RoomInstance] = []  # a landing the planner adds to the core
    if stair is not None and lobby is not None:
        core_ids = [stair.id, lobby.id] + ([lift.id] if lift else [])
        if lift is not None:  # the lobby against the porch (its door), the lift beside it; or the other way round
            cols = [split("v", [Leaf(stair.id), split("u", [Leaf(lobby.id), Leaf(lift.id)])]),
                    split("v", [Leaf(stair.id), split("u", [Leaf(lift.id), Leaf(lobby.id)])])]
        else:
            cols = [split("v", [Leaf(stair.id), Leaf(lobby.id)])]
    elif stair is not None:
        core_ids = [stair.id] + ([lift.id] if lift else [])
        cols = [Leaf(stair.id)]  # the stairs on the road, their foot opening into the hall behind
        if lift is not None:
            # the stairs on the road; behind them the lift and a landing beside it, which the stairs come down onto,
            # the lift opens onto and which leads into the hall behind
            landing = RoomInstance(id=f"f{level}{PORCH_LANDING}", type="lobby", name="Stair Landing", level=level,
                                   provenance="inferred", unit=floor_unit(rooms), spec=snapshot("lobby"))
            by_id[landing.id] = landing
            core_ids.append(landing.id)
            cols = [split("v", [Leaf(stair.id), split("u", [Leaf(landing.id), Leaf(lift.id)])]),
                    split("v", [Leaf(stair.id), split("u", [Leaf(lift.id), Leaf(landing.id)])])]
            core_extra = [landing]
    groups = [g for g in _groups([r for r in rooms if r.id not in core_ids], set(), wall)]
    core_set = set(core_ids)
    # the column beside the porch without the stairs (they stay in the house behind): a small room
    smalls = sorted((g for g in groups if g.kind in ("single", "bed", "kit") and by_id[g.ids[0]].type not in ("staircase",)),
                    key=lambda g: (g.min_w, g.ids))
    col_sets: list[tuple[Node, list[str]]] = [(c, list(core_ids)) for c in cols]
    if level == 0 and lobby is None:
        col_sets += [(_group_node(g, False), list(g.ids)) for g in smalls[:PORCH_FILLERS]]
    # what stands over the porch upstairs: an open terrace (a balcony over the car), or a room
    terrace = auto_room(level, "terrace", "Open Terrace", floor_unit(rooms)) if level > 0 else None
    corners: list[tuple[Node, list[str], list[RoomInstance]]] = []
    if level == 0:
        corners = [(Leaf(parking.id), [parking.id], [])]  # type: ignore[union-attr]
    else:
        corners = [(Leaf(terrace.id), [], [terrace])]  # type: ignore[union-attr]
        corners += [(_group_node(g, False), list(g.ids), []) for g in smalls[:PORCH_FILLERS] if g.kind != "kit"]
    out: list[LayoutVariant] = []
    seen: set[str] = set()
    for col, col_ids in col_sets:
        for corner, corner_ids, corner_extra in corners:
            if set(corner_ids) & set(col_ids):
                continue
            used = set(col_ids) | set(corner_ids)
            body_rooms = [r for r in rooms if r.id not in used]
            if not any(r.type in HUB_TYPES for r in body_rooms):
                continue
            band_d = max(5000.0, (stair.spec.min_long_mm + 1500.0 + wall.interior_mm) if stair is not None and stair.id in col_ids
                         else 0.0)
            fams = _enumerate(body_rooms, level, fp_w_mm, max(3000.0, fp_d_mm - band_d - wall.interior_mm), wall, vastu,
                              seeds)
            bodies = [v for batch in itertools.zip_longest(*[vs for f, vs in fams.items() if f not in PORCH_SKIP_FAMILIES])
                      for v in batch if v is not None]
            if fp_w_mm <= NARROW_BODY_MM:  # a narrow house's own bodies first: never more than two rooms across
                bodies = [LayoutVariant(t, "narrow", x) for t, x in _narrow_bodies(body_rooms, level, wall, vastu)] + bodies
            n = 0
            for b in bodies:
                extra_ids = {r.id for r in b.extra_rooms}
                if extra_ids & ({terrace.id} if terrace is not None and corner_extra else set()):
                    continue  # (the body's own terrace: the porch's is the one)
                extra = corner_extra + (core_extra if core_set & set(col_ids) else []) + list(b.extra_rooms)
                # (F-034) against a party wall the two orientations of a whole tree are not alike: the car on the open
                # side may need the house behind it the other way round (its bedrooms' windows on the open side)
                trees = [split("v", [split("u", [corner, col]), b.tree])]
                if one_sided:
                    trees.append(split("v", [split("u", [corner, col]), mirror(b.tree)]))
                fresh = False
                for tree in trees:
                    sig = canonical_signature(tree)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    out.append(LayoutVariant(tree, "porch", extra))
                    fresh = True
                if not fresh:
                    continue
                n += 1
                if n >= PORCH_BODIES:
                    break
    return out


REAR_CORE = "rear-core"  # a narrow upper floor over a car-in-front stilt floor: the home in front, the core behind
REAR_CORE_BODIES = 16  # house bodies tried in front of the rear core


def _flip_v(n: Node) -> Node:
    """The tree turned front to back (the rear rooms to the front)."""
    if isinstance(n, Leaf):
        return n
    kids = [_flip_v(c) for c in n.children]
    return split(n.axis, kids[::-1] if n.axis == "v" else kids)


def _rear_core_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float, wall: WallSpec,
                      vastu: bool, seeds: tuple[str, str, str] | None) -> list[LayoutVariant]:
    """A narrow upper floor whose staircase stands across the rear with its lobby beside it (as on a stilt floor
    with the car in front): the home in front of them, its hall at the back, where the lobby's door opens.
        +-------------------------------+
        |  lobby  |  staircase          |  rear band (the stairs run front to back)
        +-------------------------------+
        |  the home (bodies of the usual families, hall towards the rear)  |
        +-------------------------------+   road
    """
    if level <= 0 or fp_w_mm > PORCH_MAX_WIDTH_MM:
        return []
    stair = next((r for r in rooms if r.type == "staircase"), None)
    lobby = stair_lobby(rooms)
    if stair is None or any(r.type == "lift" for r in rooms):
        return []
    if lobby is None:
        return _rear_landing_family(rooms, level, fp_w_mm, fp_d_mm, wall, vastu, seeds, stair)             if landing_entry(rooms) else []
    body_rooms = [r for r in rooms if r.id not in (stair.id, lobby.id)]
    if not any(r.type in HUB_TYPES for r in body_rooms):
        return []
    band_d = stair.spec.min_long_mm + wall.interior_mm
    fams = _enumerate(body_rooms, level, fp_w_mm, max(3000.0, fp_d_mm - band_d - wall.interior_mm), wall, vastu, seeds)
    bodies = [v for batch in itertools.zip_longest(*[vs for f, vs in fams.items() if f not in PORCH_SKIP_FAMILIES])
              for v in batch if v is not None]
    if fp_w_mm <= NARROW_BODY_MM:
        bodies = [LayoutVariant(t, "narrow", x) for t, x in _narrow_bodies(body_rooms, level, wall, vastu)] + bodies
    bands = [split("u", [Leaf(lobby.id), Leaf(stair.id)]), split("u", [Leaf(stair.id), Leaf(lobby.id)])]
    out: list[LayoutVariant] = []
    seen: set[str] = set()
    for b in bodies:
        # the hall at the rear first (the lobby's door opens into it); and each body's mirror image too: with the band's
        # two orders that gives every arrangement of the body against the band (mirroring the solved floor only turns
        # both round together)
        for body in (_flip_v(b.tree), b.tree, mirror(_flip_v(b.tree)), mirror(b.tree)):
            for band in bands:
                tree = split("v", [body, band])
                sig = canonical_signature(tree)
                if sig in seen:
                    continue
                seen.add(sig)
                out.append(LayoutVariant(tree, REAR_CORE, list(b.extra_rooms)))
        if len(out) >= 8 * REAR_CORE_BODIES:
            break
    return out


# rooms that may stand beside the stairs (a bedroom too: the south-west corner beside a south-east staircase)
REAR_FILLERS = ("kitchen", "bathroom", "utility", "store", "pooja", "study", "bedroom")


def _rear_landing_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float, wall: WallSpec,
                         vastu: bool, seeds: tuple[str, str, str] | None, stair: RoomInstance) -> list[LayoutVariant]:
    """The rear-core floor without a stair lobby (each home's door off the stair landing, the narrow-plot fallback):
    the staircase across the rear with a small room of the home beside it (kitchen, bath, store ...), the rest of the
    home in front, its hall at the back where the landing's door opens."""
    others = [r for r in rooms if r.id != stair.id]
    fillers = [g for g in _groups(others, set(), wall)
               if all(rooms_type(rooms, i) in REAR_FILLERS for i in g.ids)]
    band_d = stair.spec.min_long_mm + wall.interior_mm
    out: list[LayoutVariant] = []
    seen: set[str] = set()
    for g in fillers:
        body_rooms = [r for r in others if r.id not in g.ids]
        if not any(r.type in HUB_TYPES for r in body_rooms):
            continue
        fams = _enumerate(body_rooms, level, fp_w_mm, max(3000.0, fp_d_mm - band_d - wall.interior_mm), wall, vastu, seeds)
        bodies = [v for batch in itertools.zip_longest(*[vs for f, vs in fams.items() if f not in PORCH_SKIP_FAMILIES])
                  for v in batch if v is not None]
        if fp_w_mm <= NARROW_BODY_MM:
            bodies = [LayoutVariant(t, "narrow", x) for t, x in _narrow_bodies(body_rooms, level, wall, vastu)] + bodies
        filler = _group_node(g, False)
        bands = [split("u", [filler, Leaf(stair.id)]), split("u", [Leaf(stair.id), filler])]
        n = 0
        for b in bodies:
            # the hall at the rear first (the landing's door opens into it); each body's mirror image too (see above)
            for body in (_flip_v(b.tree), b.tree, mirror(_flip_v(b.tree)), mirror(b.tree)):
                for band in bands:
                    tree = split("v", [body, band])
                    sig = canonical_signature(tree)
                    if sig in seen:
                        continue
                    seen.add(sig)
                    out.append(LayoutVariant(tree, REAR_CORE, list(b.extra_rooms)))
                    n += 1
            if n >= 8 * REAR_CORE_BODIES // max(1, len(fillers)) + 16:
                break
    return out


LINEAR = "linear"  # a wide, shallow upper floor: the home in two rows, the stair core in line, open terraces beyond (F-021)
LINEAR_RATIO = 2.0  # a footprint this many times as wide along the road as it is deep
LINEAR_MAX = 96  # linear arrangements tried, after the usual ones
LINEAR_SHORT_HALLS = 1.0  # a hall row whose room row is this much larger (as a share of the halls' area) ends in a terrace
LINEAR_ROOM_SHARE = 1.4  # the rooms' share of the floor, as a multiple of their target areas (walls, a little growth)


def _linear_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float,
                   wall: WallSpec) -> list[LayoutVariant]:
    """F-021: an upper floor much wider along the road than it is deep (an 80 x 25 ft plot over a stilt floor). The
    usual arrangements stack rooms from the road to the rear, so on a 7 m floor they run out of depth, and with the
    spare width they leave bedrooms and halls far longer than they may be. Here the home stands in two rows, each one
    room deep: the halls and the kitchen in one, the bedrooms (each with its bath beside it) and the other rooms in
    the other, every room opening off a hall. The stair core stands in line with the home, its lobby on the home's
    side, so it can be pinned anywhere along the floor the stilt floor below puts it; a room or an open terrace
    behind the staircase, and the rest of the width open terrace at either end.

        +--------+-------------------------------+----------+
        |        | bedroom | bath | bath | bedroom|  stair  |
        | terrace+-------------------------------+---------+  terrace
        |        |  living   |  dining  | kitchen | lobby|lift
        +--------+-------------------------------+----------+   road
    """
    if level <= 0 or fp_d_mm <= 0 or fp_w_mm < LINEAR_RATIO * fp_d_mm:
        return []
    by_id = {r.id: r for r in rooms}
    groups = _groups(rooms, set(), wall)
    core = next((g for g in groups if g.kind in ("core", "lobbycore") or by_id[g.ids[0]].type == "staircase"), None)
    hubs = [r for r in rooms if r.type in HUB_TYPES and (core is None or r.id not in core.ids)]
    hubs.sort(key=lambda r: HUB_ORDER.index(r.type) if r.type in HUB_ORDER else len(HUB_ORDER))
    if core is None or not hubs:
        return []
    rest = [g for g in groups if g is not core]
    kit = [g for g in rest if by_id[g.ids[0]].type == "kitchen"]
    beds = [g for g in rest if g.kind == "bed" or by_id[g.ids[0]].type == "bedroom"]
    others = [g for g in rest if g not in kit and g not in beds]
    unit = floor_unit(rooms)
    # the terraces are where the floor's spare area goes (as a wing's open space does, planning/shape.py): sized to it,
    # so the solver grows them rather than stretching the rooms to the floor's width
    spare = fp_w_mm * fp_d_mm / 1e6 - LINEAR_ROOM_SHARE * sum(r.spec.target_area_m2 for r in rooms)
    base = auto_room(level, "terrace", "Open Terrace", unit)

    def open_terrace(rid: str, name: str, target: float) -> RoomInstance:
        spec = base.spec.model_copy(update={"target_area_m2": round(max(base.spec.target_area_m2, target), 1)})
        return RoomInstance(id=rid, type="terrace", name=name, level=level, provenance="inferred", unit=unit, spec=spec)
    terrace = open_terrace(base.id, "Open Terrace", spare)
    rear_terrace = open_terrace(f"f{level}_terr_lin2", "Open Terrace (2)", base.spec.target_area_m2)

    def bed_node(g: Group, bath_right: bool) -> Node:
        if g.kind != "bed":
            return Leaf(g.ids[0])
        return split("u", [Leaf(g.ids[0]), Leaf(g.ids[1])] if bath_right else [Leaf(g.ids[1]), Leaf(g.ids[0])])

    # the hall row runs away from the core, the entry hall (lounge, or living) next to its lobby; the room row behind or
    # in front of it, with the kitchen behind the last hall (entered from it), so the row of halls ends in a hall the
    # terrace beyond can open off; or the kitchen at the hall row's end (no terrace there)
    hub_leaves = [Leaf(h.id) for h in hubs]
    kit_nodes = [_group_node(g, False) for g in kit]
    # the room row: the bedrooms (baths of neighbours meeting at one wet wall), the other rooms at either end
    bed_rows: list[list[Node]] = []
    for flip in (False, True):
        bed_rows.append([bed_node(g, (i % 2 == 0) != flip) for i, g in enumerate(beds)])
    on = [_group_node(g, False) for g in others]
    # (hall row, room row, whether a terrace may stand beyond the home's far end, rooms the arrangement adds)
    plans: list[tuple[list[Node], list[Node], bool, list[RoomInstance]]] = []
    # a hall row much shorter than the room row behind it (one lounge before two bedrooms) would have to stretch its
    # halls to the room row's length, past their proportions: there an open terrace ends the hall row, beyond its last
    # hall, sized to the difference
    hall_area = sum(r.spec.target_area_m2 for r in hubs)
    row_area = sum(by_id[i].spec.target_area_m2 for g in rest for i in g.ids)
    row_terrace = open_terrace(f"f{level}_terr_lin3", "Open Terrace (3)", row_area - hall_area)
    short_halls = row_area - hall_area > LINEAR_SHORT_HALLS * hall_area
    for bn in bed_rows:
        for rr in ([on + bn, bn + on] if on else [bn]):
            plans.append((hub_leaves, rr + kit_nodes, True, []))
            if kit_nodes:
                plans.append((hub_leaves + kit_nodes, rr, False, []))
            if short_halls:
                plans.append((hub_leaves + [Leaf(row_terrace.id)], rr + kit_nodes, True, [row_terrace]))
    # what stands behind the staircase (a stair core is shallower than the floor): nothing, an open terrace or one of
    # the small rooms of the program (it then leaves the room row)
    fillers: list[tuple[Node | None, Group | None, list[RoomInstance]]] = [(None, None, [])]
    fillers.append((Leaf(rear_terrace.id), None, [rear_terrace]))
    for g in others:
        if g.kind == "single" and by_id[g.ids[0]].type in ("bathroom", "store", "utility", "pooja", "study"):
            fillers.append((Leaf(g.ids[0]), g, []))

    def core_node(lobby_right: bool, filler: Node | None) -> Node:
        if core.kind == "lobbycore" and len(core.ids) == 3:
            stair, lift, lobby = Leaf(core.ids[0]), Leaf(core.ids[1]), Leaf(core.ids[2])
            front = split("u", [lift, lobby] if lobby_right else [lobby, lift])
            parts = [front, stair]
        elif core.kind == "lobbycore":
            parts = [Leaf(core.ids[-1]), Leaf(core.ids[0])]
        elif core.kind == "core":
            parts = [Leaf(core.ids[1]), Leaf(core.ids[0])]
        else:
            parts = [Leaf(core.ids[0])]
        return split("v", parts + ([filler] if filler is not None else []))

    out: list[LayoutVariant] = []
    seen: set[str] = set()

    def add(tree: Node, extra: list[RoomInstance]) -> None:
        sig = canonical_signature(tree)
        if sig not in seen:
            seen.add(sig)
            out.append(LayoutVariant(tree, LINEAR, extra))

    for filler, taken, fextra in fillers:
        for hall, room_row, open_end, pextra in plans:
            rr = [n for n in room_row if not (taken is not None and isinstance(n, Leaf) and n.room in taken.ids)]
            if not rr:
                continue
            for halls_front in (True, False):
                for home_right in (True, False):
                    # the halls and rooms run away from the core: the entry hall next to its lobby
                    h = hall if home_right else hall[::-1]
                    r_ = rr if home_right else rr[::-1]
                    home = split("v", [split("u", h), split("u", r_)] if halls_front else [split("u", r_), split("u", h)])
                    c = core_node(home_right, filler)
                    pair = [c, home] if home_right else [home, c]
                    if not pextra:  # (a hall row ending in a terrace always has the spare width open beyond it too)
                        add(split("u", pair), fextra)
                    if open_end:  # the spare width open, beyond the home's last hall
                        add(split("u", pair + [Leaf(terrace.id)] if home_right else [Leaf(terrace.id)] + pair),
                            [terrace] + pextra + fextra)
    return out


GRID = "vastu-grid"
GRID_MAX = 24  # Vastu-grid arrangements solved on top of the usual ones
GRID_KEEP = 8  # best zone assignments turned into arrangements (each with a couple of hall layouts)
GRID_SIDES = ("left", "mid", "right")
SMALL_TYPES = ("bathroom", "store", "pooja", "utility")  # may share a zone with another room


def _grid_node(it, pos: str, side: str, mode: str, core_mode: str = "v") -> Node:
    """A room or group in its zone. A bedroom with its bath: the bedroom toward the middle of the house (so it
    opens off a hall there), the bath behind it (``v``) or beside it toward the middle column (``u``)."""
    g = it[1]
    if not isinstance(g, Group):
        return Leaf(g)
    if g.kind == "lobbycore" and len(g.ids) == 2 and core_mode != "v":
        # the lobby beside the stairs (not in front of them): it meets the road and the hall behind as well
        stair_, lobby_ = Leaf(g.ids[0]), Leaf(g.ids[1])
        return split("u", [lobby_, stair_] if core_mode == "lobby_left" else [stair_, lobby_])
    if g.kind != "bed":
        return _group_node(g, False)
    bed, bath = Leaf(g.ids[0]), Leaf(g.ids[1])
    if mode == "u":
        return split("u", [bath, bed] if side == "right" else [bed, bath])
    return split("v", [bath, bed] if pos == "front" else [bed, bath])


def _vastu_grid_family(rooms: list[RoomInstance], level: int, wall: WallSpec,
                       seeds: tuple[str, str, str] | None, entry_hub: str | None) -> list[LayoutVariant]:
    """The floor laid out on the Vastu map itself: a 3 x 3 grid of zones (front / middle / rear rows, left / middle /
    right columns, read in the plot's real directions), every room with a Vastu rule in the best zone left for it
    (heaviest rule first), what must face the road (the car parking, the entrance lobby or hall) in the front row in
    every way it can, the halls in the zones left over so each room opens off one. Each row is a band of the house
    across its width; the solver sizes them. Only a few best assignments are kept: they are tried on top of the usual
    arrangements, never instead of them."""
    if seeds is None or level < 0:
        return []
    from app.rules.vastu import load_profile, rule_targets

    rmap = {r.id: r for r in rooms}
    zs = ZoneSeeds(*seeds, rmap)
    rules = [r for r in load_profile(seeds[2])["rules"] if r["applies_to"] not in ("main_entrance", "centre")]

    def rule_of(r: RoomInstance) -> dict | None:
        return next((x for x in rules if rule_targets(x, r.type, r.is_master)), None)

    core = stair_lobby(rooms)
    # (key, group or room id, rule, front only, small)
    items: list[tuple[str, object, dict | None, bool, bool]] = []
    for g in _groups(rooms, set(), wall):
        first = rmap[g.ids[0]]
        front = level == 0 and g.kind == "lobbycore" and core is not None and entry_hub == core.id
        items.append((g.ids[0], g, rule_of(first), front, first.type in SMALL_TYPES and g.kind == "single"))
    for r in rooms:
        if r.type == "parking":
            items.append((r.id, r.id, rule_of(r), level == 0, False))
    hubs = [r for r in rooms if r.type in HUB_TYPES and (core is None or r.id != core.id)]
    for h in hubs:
        if h.type == "living":
            items.append((h.id, h.id, rule_of(h), level == 0 and entry_hub == h.id, False))
    halls = [h for h in hubs if h.type != "living"]
    cells = [(pos, side) for pos in CELL_POS for side in GRID_SIDES]

    def fit(rule: dict | None, cell: tuple[str, str]) -> int:
        return ZoneSeeds.fit(rule, zs.zone(cell[1], cell[0])) if rule else 0

    weight = {it[0]: (it[2]["weight"] if it[2] else 0.5) for it in items}
    fronts = [it for it in items if it[3]]
    others = sorted((it for it in items if not it[3]), key=lambda it: (-weight[it[0]], it[0]))
    front_cells = [c for c in cells if c[0] == "front"]
    assignments: list[tuple[float, dict]] = []
    for perm in (itertools.permutations(front_cells, len(fronts)) if len(fronts) <= 3 else []):
        grid: dict[tuple[str, str], list] = {c: [] for c in cells}
        score = 0.0
        for it, c in zip(fronts, perm):
            grid[c].append(it)
            score += weight[it[0]] * fit(it[2], c)
        for it in others:
            free = [c for c in cells if not grid[c]]
            if it[4]:  # a small room may also share a zone with one room that is not a fixed front item
                free += [c for c in cells if len(grid[c]) == 1 and not grid[c][0][3] and not grid[c][0][4]]
            if not free:
                free = cells
            best = max(free, key=lambda c: (fit(it[2], c), -len(grid[c]), -cells.index(c)))
            grid[best].append(it)
            score += weight[it[0]] * fit(it[2], best)
        assignments.append((score, grid))
    assignments.sort(key=lambda a: -a[0])

    out: list[LayoutVariant] = []
    seen: set[str] = set()
    passage = auto_room(level, "passage", "Passage", floor_unit(rooms))
    hall_ids = {h.id for h in halls}
    for _score, grid in assignments[:GRID_KEEP]:
        empty = [c for c in cells if not grid[c]]
        # the halls in the zones left over, the middle of the house first (every room opens off one)
        empty.sort(key=lambda c: (c != ("mid", "mid"), c[0] != "mid", cells.index(c)))
        for mode, core_mode, with_passage in itertools.product(("v", "u"), ("v", "lobby_left", "lobby_right"),
                                                                (False, True)):
            if True:
                g2 = {c: list(v) for c, v in grid.items()}
                spots = list(empty)
                for h in halls:
                    g2[spots.pop(0) if spots else ("mid", "mid")].append((h.id, h.id, None, False, False))
                extra: list[RoomInstance] = []
                if with_passage:
                    g2[("mid", "mid")].append((passage.id, passage.id, None, False, False))
                    extra = [passage]
                # the same zones as three columns, each running front to rear (a small program: a column per side)
                cols = []
                for side in GRID_SIDES:
                    col = [_grid_node(it, pos, side, mode, core_mode) for pos in CELL_POS for it in g2[(pos, side)]]
                    if col:
                        cols.append(split("v", col) if len(col) > 1 else col[0])
                if len(cols) > 1:
                    ctree = split("u", cols)
                    csig = canonical_signature(ctree)
                    if csig not in seen:
                        seen.add(csig)
                        out.append(LayoutVariant(ctree, GRID, extra if passage.id in leaves(ctree) else []))
                # the columns again, buildable: a column of small rooms only (a bath, a store, the passage) would be a
                # strip the whole depth of the house, so it joins its neighbour (in its own row there); and with a
                # passage, the passage as a spine down the middle that every room on either side opens onto
                for ctree in _grid_columns(g2, passage.id, with_passage, lambda it, pos, side: _grid_node(it, pos, side, mode, core_mode), fit):
                    csig = canonical_signature(ctree)
                    if csig not in seen:
                        seen.add(csig)
                        out.append(LayoutVariant(ctree, GRID, extra if passage.id in leaves(ctree) else []))
                # a row holding one room only would stretch it across the whole house: it joins the next row's
                # room on its side instead (stacked in that zone)
                for pos, nxt in (("rear", "mid"), ("front", "mid"), ("mid", "rear")):
                    row = [c for c in cells if c[0] == pos and g2[c]]
                    if len(row) == 1 and not any(it[3] for it in g2[row[0]]):
                        c = row[0]
                        target = (nxt, c[1]) if g2[(nxt, c[1])] else next(
                            (x for x in cells if x[0] == nxt and g2[x]), None)
                        if target is not None:
                            moved = g2[c]
                            g2[c] = []
                            g2[target] = (moved + g2[target]) if pos == "front" else (g2[target] + moved)
                rows: list[Node] = []
                for pos in CELL_POS:
                    row = []
                    for side in GRID_SIDES:
                        its = g2[(pos, side)]
                        if not its:
                            continue
                        nodes = [_grid_node(it, pos, side, mode, core_mode) for it in its]
                        row.append(split("v", nodes) if len(nodes) > 1 else nodes[0])
                    if row:
                        rows.append(split("u", row) if len(row) > 1 else row[0])
                if len(rows) < 2 and not any(isinstance(r, Split) for r in rows):
                    continue
                tree = split("v", rows) if len(rows) > 1 else rows[0]
                sig = canonical_signature(tree)
                if sig in seen:
                    continue
                seen.add(sig)
                out.append(LayoutVariant(tree, GRID, extra if passage.id in leaves(tree) else []))
    _ = hall_ids
    return out


def _grid_columns(g2: dict, passage_id: str, with_passage: bool, make, fit) -> list[Node]:
    """Column trees of a Vastu-grid assignment ``g2`` ((position, side) -> items) that the solver can size: a column
    holding only small rooms or the passage joins the neighbouring column, keeping each item's row order (so a bath
    in a front corner stands in front of its neighbour's room instead of running to the rear wall); with the passage,
    also the two side columns either side of a passage spine (the middle zones' rooms go to the side they suit
    best). ``make(item, position, side)`` builds an item's node, ``fit(rule, (position, side))`` scores a zone."""
    def small(it) -> bool:
        return bool(it[4]) or it[0] == passage_id

    cols = {s: [(CELL_POS.index(p), it) for p in CELL_POS for it in g2[(p, s)]] for s in GRID_SIDES}
    for s in ("left", "right", "mid"):
        if cols[s] and all(small(it) for _, it in cols[s]):
            others = [t for t in GRID_SIDES if t != s and cols[t]]
            if not others:
                continue
            t = "mid" if s != "mid" and "mid" in others else min(others, key=lambda x: (len(cols[x]), x))
            cols[t] = sorted(cols[t] + cols[s], key=lambda x: x[0])
            cols[s] = []

    def tree_of(columns: dict) -> Node | None:
        parts = []
        for s in GRID_SIDES:
            if s == "spine":
                continue
            nodes = [make(it, CELL_POS[p], s) for p, it in columns.get(s, [])]
            if nodes:
                parts.append(split("v", nodes) if len(nodes) > 1 else nodes[0])
        return split("u", parts) if len(parts) > 1 else None

    out = [t for t in [tree_of(cols)] if t is not None]
    if with_passage:
        sides = {"left": [x for x in cols["left"] if x[1][0] != passage_id],
                 "right": [x for x in cols["right"] if x[1][0] != passage_id]}
        for p, it in (x for x in cols["mid"] if x[1][0] != passage_id):
            best = max(("left", "right"), key=lambda s: (fit(it[2], (CELL_POS[p], s)), -len(sides[s]), s == "left"))
            sides[best] = sorted(sides[best] + [(p, it)], key=lambda x: x[0])
        if sides["left"] and sides["right"]:
            left = [make(it, CELL_POS[p], "left") for p, it in sides["left"]]
            right = [make(it, CELL_POS[p], "right") for p, it in sides["right"]]
            out.append(split("u", [split("v", left) if len(left) > 1 else left[0], Leaf(passage_id),
                                   split("v", right) if len(right) > 1 else right[0]]))
    return out


NARROW_BODY_MM = 7000.0  # a footprint this narrow (about 23 ft) or narrower also gets the narrow-house arrangements
NARROW_ORDERS = 4  # column orders tried per rear room
NARROW_MAX = 60  # narrow-house arrangements tried, after the usual ones


def _narrow_bodies(rooms: list[RoomInstance], level: int, wall: WallSpec, vastu: bool,
                   hall_first: bool = True) -> list[tuple[Node, list[RoomInstance]]]:
    """The rooms of a narrow house behind its front: the hall across the whole width (``hall_first``), then a column
    of rooms beside a slim corridor running back from it (each room opening onto the corridor's long side), and a
    bedroom with its bath beside it across the rear, where the corridor ends. Returns (tree, rooms it adds)."""
    by_id = {r.id: r for r in rooms}
    hubs = [r for r in rooms if r.type in HUB_TYPES and r.id != (stair_lobby(rooms).id if stair_lobby(rooms) else None)]
    hall = next((r for t in ("living", "family_lounge", "dining", "lobby") for r in hubs if r.type == t), None)
    if hall_first and hall is None:
        return []
    others_hubs = [h for h in hubs if h is not hall] if hall_first else hubs
    groups = _groups([r for r in rooms if r.type != "lobby" or not r.id.endswith(CORE_LOBBY)], set(), wall)
    if any(g.kind == "lobbycore" for g in groups):
        return []  # (a stair core with its own lobby stands in the front band: see the porch arrangements)
    passage = auto_room(level, "passage", "Passage", floor_unit(rooms))

    def node(g: Group) -> Node:
        if g.kind == "bed":  # the bath beside its bedroom, both opening off the corridor side... the bath from the bed
            return split("u", [Leaf(g.ids[0]), Leaf(g.ids[1])])
        return _group_node(g, False)

    beds = [g for g in groups if g.kind == "bed" or by_id[g.ids[0]].type == "bedroom"]
    out: list[tuple[Node, list[RoomInstance]]] = []
    seen: set[str] = set()
    for rear in [None] + beds[:2]:
        col_groups = [g for g in groups if g is not rear]
        if not col_groups and not others_hubs:
            continue
        orders = _orders(col_groups, by_id, level != 0, NARROW_ORDERS, vastu) if col_groups else [[]]
        for order in orders[:NARROW_ORDERS + (4 if vastu else 0)]:
            col_nodes = [Leaf(h.id) for h in others_hubs] + [node(g) for g in order]
            col = split("v", col_nodes)
            spine = split("u", [col, Leaf(passage.id)])
            parts = ([Leaf(hall.id)] if hall_first and hall else []) + [spine] + ([node(rear)] if rear else [])
            tree = split("v", parts)
            sig = canonical_signature(tree)
            if sig not in seen:
                seen.add(sig)
                out.append((tree, [passage]))
    return out


def _narrow_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, wall: WallSpec,
                   vastu: bool) -> list[LayoutVariant]:
    """A narrow house (a 20-23 ft home, a twin's half): rows from the road back, never more than two rooms side by
    side. The front: the car parking beside the living room where both fit, else the living room across the width;
    upstairs the lounge (or an open terrace beside it). Behind it the narrow bodies above.
        +--------------------------+
        | bedroom        | bath    |   rear: a bedroom across the width
        +--------------------------+
        | kitchen        |         |
        | bath           | corridor|   a column of rooms beside the corridor
        | bedroom + bath |         |
        +--------------------------+
        | parking  | living room   |   front on the road (or the living room alone)
        +--------------------------+
    """
    if level < 0 or fp_w_mm > NARROW_BODY_MM or stair_lobby(rooms) is not None:
        return []
    parking = next((r for r in rooms if r.type == "parking"), None)
    out: list[LayoutVariant] = []
    seen: set[str] = set()

    def add(tree: Node, extra: list[RoomInstance]) -> None:
        sig = canonical_signature(tree)
        if sig not in seen:
            seen.add(sig)
            out.append(LayoutVariant(tree, "narrow", extra))

    hall = next((r for t in ("living", "family_lounge", "dining") for r in rooms if r.type == t), None)
    if hall is None:
        return []
    inner = fp_w_mm - 2 * wall.exterior_mm
    if level == 0 and parking is not None:
        rest = [r for r in rooms if r.id != parking.id]
        if parking.spec.min_short_mm + wall.exterior_mm + hall.spec.min_short_mm <= inner + wall.exterior_mm / 2:
            # the car beside the living room on the road; the rooms behind
            for body, extra in _narrow_bodies([r for r in rest if r.id != hall.id], level, wall, vastu,
                                              hall_first=False):
                for band in (split("u", [Leaf(parking.id), Leaf(hall.id)]), split("u", [Leaf(hall.id), Leaf(parking.id)])):
                    add(split("v", [band, body]), extra)
        return out  # (the car porch with the living room behind it: see the porch arrangements)
    if level == 0:
        for body, extra in _narrow_bodies(rooms, level, wall, vastu):
            add(body, extra)
        return out
    # upstairs: the lounge across the front, or an open terrace beside it over the car below
    terrace = auto_room(level, "terrace", "Open Terrace", floor_unit(rooms))
    for body, extra in _narrow_bodies(rooms, level, wall, vastu):
        add(body, extra)
        if isinstance(body, Split) and body.children and isinstance(body.children[0], Leaf):
            first = body.children[0]
            for band in (split("u", [Leaf(terrace.id), first]), split("u", [first, Leaf(terrace.id)])):
                add(split("v", [band] + list(body.children[1:])), extra + [terrace])
    return out


def _with_circulation_alternatives(chosen: list[LayoutVariant], rooms: list[RoomInstance]) -> list[LayoutVariant]:
    """Each chosen tree with a passage cut across the whole house is followed by the same rooms with a short connector
    or with no passage at all (planning/circulation.py), so the corridor has to win rather than be the default. The
    alternatives come on top of the capped list: the trees tried before are all still tried, in the same order."""
    base = {r.id: r for r in rooms}
    seen = {canonical_signature(v.tree) for v in chosen}
    out: list[LayoutVariant] = []
    for v in chosen:
        out.append(v)
        rmap = {**base, **{r.id: r for r in v.extra_rooms}}
        for tree, _kind, dropped in corridor_alternatives(v.tree, rmap):
            sig = canonical_signature(tree)
            if sig in seen:
                continue
            seen.add(sig)
            out.append(LayoutVariant(tree, v.family, [r for r in v.extra_rooms if r.id != dropped], alternative=True,
                                     turned_core=v.turned_core))
    return out


def _turn_core(n: Node, lobby_id: str, stair_id: str, lobby_first: bool) -> Node:
    """``n`` with its stair core (the lobby with the staircase right behind it) turned to stand side by side across the
    road: the flights then run along the road and the lobby meets their short end, so the core is only a flight wide
    from front to rear instead of a lobby plus a whole flight deep."""
    if isinstance(n, Leaf):
        return n
    kids = [_turn_core(c, lobby_id, stair_id, lobby_first) for c in n.children]
    if n.axis == "v":
        for i in range(len(kids) - 1):
            a, b = kids[i], kids[i + 1]
            if isinstance(a, Leaf) and isinstance(b, Leaf) and a.room == lobby_id and b.room == stair_id:
                pair = [a, b] if lobby_first else [b, a]
                kids = kids[:i] + [split("u", pair)] + kids[i + 2:]
                break
    return split(n.axis, kids)


def _core_too_deep(rooms: list[RoomInstance], fp_d_mm: float, wall: WallSpec) -> bool:
    """A footprint too shallow for the stair core run front to back: its lobby, a whole flight behind it, a passage and
    a bedroom (the shallowest row a home puts behind them) do not fit between the front and rear walls."""
    core = stair_lobby(rooms)
    stair = next((r for r in rooms if r.type == "staircase"), None)
    if core is None or stair is None or any(r.type == "lift" for r in rooms):
        return False
    need = (core.spec.min_short_mm + stair.spec.min_long_mm + CATALOG["passage"].min_short_mm
            + CATALOG["bedroom"].min_short_mm + 2 * wall.exterior_mm + 3 * wall.interior_mm)
    return fp_d_mm < need


def _turned_first(chosen: list[LayoutVariant], rooms: list[RoomInstance]) -> list[LayoutVariant]:
    """On a footprint too shallow for the usual stair core (the generator's last retry, ``turn_cores``), each
    arrangement is followed right away by its turned core (``_turn_core``), early enough for the time limit to reach
    them. They are tried outside the early stop and kept only where the usual arrangements found nothing
    (``turned_core``)."""
    out: list[LayoutVariant] = []
    seen = {canonical_signature(v.tree) for v in chosen}
    core = stair_lobby(rooms)
    stair = next(r for r in rooms if r.type == "staircase")
    for v in chosen:
        out.append(v)
        for lobby_first in (True, False):
            t = _turn_core(v.tree, core.id, stair.id, lobby_first)  # type: ignore[union-attr]
            sig = canonical_signature(t)
            if sig not in seen:
                seen.add(sig)
                out.append(LayoutVariant(t, v.family, v.extra_rooms, alternative=True, turned_core=True))
    return out


def rooms_type(rooms: list[RoomInstance], rid: str) -> str:
    return next(r.type for r in rooms if r.id == rid)


def enumerate_layouts(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float,
                      wall: WallSpec, max_trees: int = 140, include_mirrors: bool = False,
                      rank: Callable[[LayoutVariant], float] | None = None, vastu: bool = False,
                      use: str = "home", seeds: tuple[str, str, str] | None = None,
                      n_floors: int = 1, zone_family: bool = False, car_lift: bool = False,
                      zone_diagnostics: list | None = None, turn_cores: bool = False,
                      linear_only: bool = False,
                      fits_pins: Callable[[LayoutVariant], bool] | None = None,
                      one_sided: bool = False) -> list[LayoutVariant]:
    """Candidate topologies. ``include_mirrors`` adds mirrored trees as separate variants (needed when a
    room is pinned, so solutions cannot be mirrored after solving). ``rank`` (higher = try first) orders
    the arrangements inside each family *before* families are interleaved and the list is capped, so the
    cap keeps the most promising ones (used for Vastu). ``use="parking"``: a stilt floor. ``seeds``: (the world
    direction of the road side, of the frame's left side, the Vastu profile) to build arrangements from the Vastu map.
    ``fits_pins``: on a floor whose staircase is pinned, whether an arrangement can put it there; the staircase-column
    arrangements (F-031) are tried only there, filtered by it before their cap (COLUMN_MAX). ``one_sided``: one side of
    the footprint is a party wall (a twin's half): the car porch's band is also tried with the house behind it the
    other way round (F-034)."""
    families = {"stilt": _stilt_family(rooms, wall, fp_w_mm), CORE_DOOR_FAMILY: _stilt_door_family(rooms, wall, fp_w_mm, car_lift)} \
        if use == "parking" else _enumerate(rooms, level, fp_w_mm, fp_d_mm, wall, vastu, seeds)
    if level < 0 and use != "parking" and any(r.type == "parking" for r in rooms):
        # basement parking: laid out like a stilt floor (the stair core in a column, the cars beside it)
        families = {"stilt": _stilt_family(rooms, wall) + _basement_under_car_family(rooms, wall), BASEMENT_DOOR_FAMILY: _basement_row_family(rooms, wall), **families}

    def interleave(fams: dict[str, list[LayoutVariant]]) -> list[LayoutVariant]:
        # interleave families so a cap keeps diversity
        out: list[LayoutVariant] = []
        for batch in itertools.zip_longest(*fams.values()):
            out.extend(v for v in batch if v is not None)
        return out

    def with_mirrors(items: list[LayoutVariant], seen: set[str]) -> list[LayoutVariant]:
        out: list[LayoutVariant] = []
        for v in items:
            for t in (v.tree, mirror(v.tree)):
                sig = signature(t)
                if sig not in seen:
                    seen.add(sig)
                    out.append(LayoutVariant(t, v.family, v.extra_rooms))
        return out

    # Vastu's entrance-foyer arrangements come on top of the capped list (solved first, never counted towards the early
    # stop), so the arrangements tried before are all still tried
    foyers = families.pop("foyer", [])
    # the stair row with its lobby beside it (the main door off the lobby away from the stair corner), likewise on top
    door = families.pop(CORE_DOOR_FAMILY, []) + families.pop(BASEMENT_DOOR_FAMILY, [])
    column = families.pop(CORE_COLUMN_FAMILY, [])
    column = [v for v in column if fits_pins(v)] if fits_pins is not None else []
    # the narrow-house lift cores (two rows behind the core, or the core across the front) come after the capped list:
    # tried once everything that was tried before has been, so they only add plans, never crowd out the usual ones
    late = families.pop("core-rows", []) + families.pop("core-across", [])
    # a narrow plot's car-porch arrangements (the front door from the porch), likewise after everything else
    porch = _porch_family(rooms, level, fp_w_mm, fp_d_mm, wall, vastu, seeds, one_sided) if use == "home" else []
    # a narrow house's own rows (two rooms across at most), likewise
    narrow = _narrow_family(rooms, level, fp_w_mm, wall, vastu) if use == "home" else []
    # ... and a narrow upper floor's home in front of a staircase across the rear, likewise
    rear_core = _rear_core_family(rooms, level, fp_w_mm, fp_d_mm, wall, vastu, seeds) if use == "home" else []
    # ... and a wide, shallow upper floor's home in two rows beside its stair core, likewise (F-021)
    # with Vastu, arrangements laid out on the Vastu grid itself, tried first on top of the rest
    entry = entrance_room(rooms) if level == 0 else None
    grid = _vastu_grid_family(rooms, level, wall, seeds, entry.id if entry else None) if vastu and use == "home" else []
    # ... and the same zones assigned by a small CP-SAT model that knows how wide and deep each column and row can be
    zoned = (zone_assign_family(rooms, level, fp_w_mm, fp_d_mm, wall, seeds,
                                entry.id if entry else None, n_floors, zone_diagnostics)
             if vastu and use == "home" and zone_family else [])

    # ... and the curated seeds (standard plans of the library, planning/seeds/), retargeted to this brief: solved first,
    # as alternatives (none until a person has approved a seed)
    seeded = (seed_variants(rooms, level, fp_w_mm, fp_d_mm, seeds[0], vastu, n_floors, floor_unit(rooms))
              if vastu and use == "home" and seeds else [])

    def extras(items: list[LayoutVariant], chosen: list[LayoutVariant], most: int,
               spread: bool = False) -> list[LayoutVariant]:
        items = with_mirrors(items, {signature(v.tree) for v in chosen}) if include_mirrors else list(items)
        if rank is not None:
            items.sort(key=lambda v: -rank(v))
        if spread:
            # (F-032) the best of each number of columns first, then the rest: the ranking alone kept trying one shape
            # (every room in a single column beside the stairs), never the two columns a mid-front staircase needs
            by_n: dict[int, list[LayoutVariant]] = {}
            for v in items:
                by_n.setdefault(len(v.tree.children) if isinstance(v.tree, Split) else 1, []).append(v)
            heads = [vs[0] for vs in by_n.values()]
            items = heads + [v for v in items if all(v is not h for h in heads)]
        return [LayoutVariant(v.tree, v.family, v.extra_rooms, alternative=True) for v in items[:most]]

    if linear_only:
        # a wide, shallow upper floor's home in two rows beside its stair core, open terraces beyond: asked for only once
        # no usual arrangement of the floor sizes (the generator's solve_floor), so it never stands in for one (F-021)
        return extras(_linear_family(rooms, level, fp_w_mm, fp_d_mm, wall) if use == "home" else [], [], LINEAR_MAX)

    shallow = turn_cores and _core_too_deep(rooms, fp_d_mm, wall)

    def with_foyers(chosen: list[LayoutVariant]) -> list[LayoutVariant]:
        if shallow:
            chosen = _turned_first(chosen, rooms)
        return (extras(seeded, chosen, SEED_MAX) + extras(foyers, chosen, FOYER_MAX) + extras(door, chosen, DOOR_MAX) + extras(column, chosen, COLUMN_MAX, spread=True) + extras(grid, chosen, GRID_MAX)
                + extras(zoned, chosen, ZONE_ASSIGN_MAX) + chosen + extras(late, chosen, LATE_MAX)
                + extras(narrow, chosen, NARROW_MAX) + extras(porch, chosen, PORCH_MAX)
                + extras(rear_core, chosen, 8 * REAR_CORE_BODIES + 16))

    if rank is None:  # unchanged order: interleave first, then each tree followed by its mirror
        base = interleave(families)
        chosen = with_mirrors(base, set())[: max_trees * 2] if include_mirrors else base[:max_trees]
        return _with_circulation_alternatives(with_foyers(chosen), rooms)
    # Ranked order, but alternate it with the original order so half the cap still holds the arrangements
    # that would have been tried without ranking: ranking can then only add good options, never lose a
    # brief that used to be solvable.
    cap = max_trees * 2 if include_mirrors else max_trees
    original = interleave(families)
    if include_mirrors:
        original = with_mirrors(original, set())
    seen: set[str] = set()
    ranked_fams = {}
    for fam in families:
        items = with_mirrors(families[fam], seen) if include_mirrors else families[fam]
        ranked_fams[fam] = sorted(items, key=lambda v: -rank(v))  # stable: ties keep enumeration order
    ranked = interleave(ranked_fams)
    out: list[LayoutVariant] = []
    taken: set[str] = set()
    for pair in itertools.zip_longest(ranked, original):
        for v in pair:
            if v is not None and signature(v.tree) not in taken:
                taken.add(signature(v.tree))
                out.append(v)
        if len(out) >= cap:
            break
    ordered = out[:cap]
    from app.rules.vastu import load_profile

    if seeds and load_profile(seeds[2]).get("anchor_policy"):
        # Restore the unranked budget's tail. Ranking can move a tree earlier without
        # removing a topology that the ordinary enumeration would have tried.
        kept = {signature(v.tree) for v in ordered}
        ordered += [v for v in original[:cap] if signature(v.tree) not in kept]
    return _with_circulation_alternatives(with_foyers(ordered), rooms)


def _enumerate(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float,
               wall: WallSpec, vastu: bool = False,
               seeds: tuple[str, str, str] | None = None) -> dict[str, list[LayoutVariant]]:
    rooms_by_id = {r.id: r for r in rooms}
    zoned = ZoneSeeds(*seeds, rooms_by_id) if vastu and seeds else None
    upper = level != 0  # upper floors and basements are entered by the stairs
    core_lobby = stair_lobby(rooms)
    hubs = sorted([r for r in rooms if r.type in HUB_TYPES and r is not core_lobby], key=lambda r: HUB_ORDER.index(r.type))
    # a void sits where the double-height hall below it is: it takes the hall's place in each arrangement
    hubs = [r for r in rooms if r.type == "void"] + hubs
    parking = next((r for r in rooms if r.type == "parking"), None)
    living = next((r for r in hubs if r.type == "living"), None)
    kitchen = next((r for r in rooms if r.type == "kitchen"), None)
    fp_area = fp_w_mm * fp_d_mm / 1e6
    need = sum(r.spec.target_area_m2 for r in rooms)
    # a basement with a small program gets open storage for the rest of the floor (upstairs, a terrace does that)
    storage = None
    if level < 0 and need < 0.70 * fp_area and parking is None:  # (a parking basement: the cars take the rest)
        storage = RoomInstance(id=f"f{level}_stor_auto", type="store", name="Open Storage", level=level,
                               provenance="inferred", unit=floor_unit(rooms), spec=snapshot("store").model_copy(update={
                                   "max_aspect": 10.0, "target_area_m2": round(fp_area - need, 1)}))
        rooms = rooms + [storage]
        rooms_by_id[storage.id] = storage
    groups_all = _groups(rooms, set(), wall)
    kit_group = next((g for g in groups_all if kitchen is not None and g.ids[0] == kitchen.id), None)
    core_group = next((g for g in groups_all if g.kind == "lobbycore"), None)
    terrace = auto_room(level, "terrace", "Open Terrace", floor_unit(rooms)) if level > 0 and need < 0.70 * fp_area else None
    if terrace is not None:
        rooms_by_id[terrace.id] = terrace

    variants: list[LayoutVariant] = []
    seen: set[str] = set()

    def side_structures(groups: list[Group]):
        if not groups:
            yield []
            return
        if zoned is not None:  # first the arrangements built from the Vastu map
            for left, right in zoned.partitions(groups):
                yield [c for c in (left, right) if c]
        for order in _orders(groups, rooms_by_id, upper, 3, vastu):
            yield [order]
        parts = _partitions(groups, 4)
        if vastu:  # the side Vastu wants for the master bedroom, kitchen and stairs, as a column of its own
            balanced = {(frozenset(tuple(g.ids) for g in a), frozenset(tuple(g.ids) for g in b)) for a, b in parts}
            parts += [(a, b) for a, b in _vastu_partitions(groups, rooms_by_id)
                      if (frozenset(tuple(g.ids) for g in a), frozenset(tuple(g.ids) for g in b)) not in balanced]
        for left, right in parts:
            for ol in _orders(left, rooms_by_id, upper, 2, vastu):
                for orr in _orders(right, rooms_by_id, upper, 2, vastu):
                    yield [ol, orr]

    def add(tree: Node, family: str, extra: list[RoomInstance]) -> None:
        sig = canonical_signature(tree)
        if sig in seen:
            return
        seen.add(sig)
        variants.append(LayoutVariant(tree, family, extra + ([storage] if storage is not None else [])))

    hub_wall = wall.interior_mm
    passage = auto_room(level, "passage", "Passage", floor_unit(rooms))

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
        front_hub = living if level == 0 else (next((r for r in hubs if r.type == "void"), None)
                                               or next((r for r in hubs if r.type == "family_lounge"), None) or living)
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
            # (front row, rooms it adds, the group it takes from the body)
            band_rows: list[tuple[list[Node], list[RoomInstance], Group | None]] = [(f, x, None) for f, x in fronts]
            if fp_w_mm < NARROW_FRONT_MM:
                # a narrow home: a bedroom (with its bath) in the front row beside the hall, so the rooms behind need
                # less depth and the staircase can stand right behind the hall, near the door, on every floor
                used_w = front_hub.spec.min_short_mm + hub_wall
                for g in groups:
                    if g.kind != "bed" or used_w + g.min_w > fp_w_mm:
                        continue
                    band_rows += [([fh, _group_node(g, False)], [], g), ([_group_node(g, False), fh], [], g)]
            for hub_leaves, extra, hub_min_w in hub_variants(body_hubs):
                hub_col = split("v", hub_leaves + tail)
                for front, fextra, taken in band_rows:
                    band = split("u", list(front))
                    for cols in side_structures([g for g in groups if g is not taken]):
                        if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                            continue
                        nodes = [_column(c) for c in cols]
                        body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                        add(split("v", [band, body]), "front-band", extra + fextra)

        # ---------------- F5: the entrance foyer (Vastu). The main door opens mid-front into a small foyer (the side's
        # good door padas) between the two rooms that suit the front corners best (on a south road the master bedroom
        # in the south-west and the kitchen in the south-east); the hall column runs back from it, the dining room
        # first and the living room at the rear, where Vastu wants it (north / east) instead of on the road.
        #   +----------------------------------+
        #   | side col | living   | side col   |
        #   |          | dining   |            |
        #   +----------------------------------+
        #   | corner   | foyer    | corner     |   front band on the road
        #   +----------------------------------+
        if (level == 0 and zoned is not None and living is not None and core_lobby is None and not use_kitchen_tail
                and len(hubs) >= 1):
            foyer = RoomInstance(id=f"f{level}{FOYER_SUFFIX}", type="lobby", name="Entrance Foyer", level=level,
                                 provenance="inferred", unit=floor_unit(rooms), spec=snapshot("lobby").model_copy(update={
                                     "min_short_mm": FOYER_MIN_MM, "target_area_m2": FOYER_TARGET_M2, "max_aspect": 2.5}))
            rooms_by_id[foyer.id] = foyer
            corners = (zoned.zone("left", "front"), zoned.zone("right", "front"))

            def suited(zone: str, taken: set[int]) -> list[Group]:
                """The groups whose Vastu rule likes this corner, best first (two at most)."""
                ranked = []
                for g in groups:
                    rule = zoned.rule(g)
                    if rule is None or id(g) in taken:
                        continue
                    fit = zoned.fit(rule, zone)
                    if fit > 0:
                        ranked.append((-fit, -rule["weight"], g.ids[0], g))
                return [g for *_, g in sorted(ranked, key=lambda x: x[:3])][:2]

            pairs: list[tuple[Node, Node, list[Group]]] = []
            if parking is not None:
                # the car parking is on the road: it takes one front corner, the room that suits the other corner best
                # takes that one (each way round: the corners' zones differ). A pair without the parking would leave
                # it out of the plan, so it never could be one.
                pairs += [(Leaf(parking.id), _group_node(b, False), [b]) for b in suited(corners[1], set())]
                pairs += [(_group_node(a, False), Leaf(parking.id), [a]) for a in suited(corners[0], set())]
            else:
                for a in suited(corners[0], set()):
                    for b in suited(corners[1], {id(a)}):
                        pairs.append((_group_node(a, False), _group_node(b, False), [a, b]))
            hub_orders = [list(reversed(hubs)), list(hubs)] if len(hubs) > 1 else [list(hubs)]
            for a_node, b_node, used in pairs[:FOYER_PAIRS]:
                rest = [g for g in groups if all(g is not u for u in used)]
                band = split("u", [a_node, Leaf(foyer.id), b_node])
                for order in hub_orders:  # living at the rear (Vastu), or right behind the foyer
                    hub_col = split("v", [Leaf(h.id) for h in order])
                    hub_min_w = max(h.spec.min_short_mm for h in order) + hub_wall
                    for cols in side_structures(rest):
                        if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                            continue
                        nodes = [_column(c) for c in cols]
                        body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                        add(split("v", [band, body]), "foyer", [foyer])

        # ---------------- F4: the stair core on the road (the ground floor of a house whose staircase stands in an
        # entrance lobby). The one main door opens into the lobby; across the front stand the parking, the core
        # (lobby with the lift beside it, the staircase behind) and the home's entry room, the living room or, on
        # a narrow plot, a foyer leading back to it, with the lobby's side door opening into it.
        #   +----------------------------------+
        #   |  bedrooms / kitchen / living ... |  body behind, as in F1
        #   +----------------------------------+
        #   | parking | lift|lobby  | entry    |  front band on the road (staircase behind the lobby and lift)
        #   +----------------------------------+
        # Upper floors repeat the band with the core in the same place (the staircase and lift are pinned): the
        # home's entry room (lounge or living room, or a foyer) beside the lobby, a room or the terrace over the
        # parking.
        if level < 0 and core_group is not None and len(core_group.ids) == 3 and fp_w_mm <= NARROW_HOUSE_MM:
            # a basement under a lift core set across the front (see below): the same row of lift, lobby and staircase,
            # the basement's hall, stores and open storage behind it
            stair_id, lift_id, lobby_id = core_group.ids
            if (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm
                    + rooms_by_id[lift_id].spec.min_short_mm + 2 * hub_wall + 2 * wall.exterior_mm) <= fp_w_mm:
                rest = [g for g in groups if g is not core_group]
                for band in ([Leaf(lift_id), Leaf(lobby_id), Leaf(stair_id)],
                             [Leaf(stair_id), Leaf(lobby_id), Leaf(lift_id)]):
                    # (no hall of its own: the stores open off the stair lobby, or off a passage behind it)
                    for hub_leaves, extra, hub_min_w in hub_variants(hubs):
                        hub_col = split("v", hub_leaves + tail)
                        for k, cols in enumerate(side_structures(rest)):
                            if k >= ACROSS_BODIES:
                                break
                            nodes = [_column(c) for c in cols]
                            body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                            add(split("v", [split("u", band), body]), "core-across", extra)
                            if not hubs and nodes:
                                add(split("v", [split("u", band)] + nodes) if len(nodes) == 1
                                    else split("v", [split("u", band), split("u", nodes)]), "core-across", [])
        if level < 0 and core_group is not None and len(core_group.ids) == 2 and parking is None:
            # a basement under a staircase on the road-side corner of the ground floor (Vastu's door arrangements put it
            # there): the same row of staircase and lobby across the front, the stores behind it
            stair_id, lobby_id = core_group.ids
            if (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm
                    + 2 * hub_wall + 2 * wall.exterior_mm) <= fp_w_mm:
                rest = [g for g in groups if g is not core_group]
                for row in ([Leaf(stair_id), Leaf(lobby_id)], [Leaf(lobby_id), Leaf(stair_id)]):
                    for hub_leaves, extra, hub_min_w in hub_variants(hubs):  # (the basement's hall, if it has one)
                        hub_col = split("v", hub_leaves + tail)
                        for k, cols in enumerate(side_structures(rest)):
                            if k >= ACROSS_BODIES:
                                break
                            if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                                continue
                            nodes = [_column(c) for c in cols]
                            body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                            add(split("v", [split("u", row), body]), BASEMENT_DOOR_FAMILY, extra)
        if level >= 0 and core_lobby is not None and core_group is not None:
            rest = [g for g in groups if g is not core_group]
            room_hub = living if level == 0 else next((r for r in hubs if r.type in ("family_lounge", "living")), None)
            # what stands on the core's far side: the parking downstairs; upstairs nothing, the terrace or any room
            fillers: list[tuple[Node | None, float, Group | None, list[RoomInstance]]] = \
                [(Leaf(parking.id), parking.spec.min_short_mm + hub_wall, None, [])] if level == 0 and parking else [(None, 0.0, None, [])]
            if level > 0:
                if terrace is not None:
                    fillers.append((Leaf(terrace.id), terrace.spec.min_short_mm + hub_wall, None, [terrace]))
                fillers += [(_group_node(g, False), g.min_w, g, []) for g in rest]
            elif level == 0 and not parking and vastu:
                # Vastu: a room on the core's far side puts the core, the main door and the stairs mid-front (the side's
                # good door padas; on a south or west road, the stairs' preferred zone) and frees the front corners
                fillers += [(_group_node(g, False), g.min_w, g, []) for g in rest]
            # the entrance passage the home's front door opens into: wide enough for the open door and a person
            # walking past it
            foyer = passage.model_copy(update={"spec": passage.spec.model_copy(update={"min_short_mm": FOYER_MIN_MM})})
            # too shallow for the staircase behind its lobby with a room behind them both
            shallow = len(core_group.ids) == 2 and (
                rooms_by_id[core_group.ids[1]].spec.min_short_mm + rooms_by_id[core_group.ids[0]].spec.min_long_mm
                + 3 * hub_wall + SHALLOW_BODY_MM + 2 * wall.exterior_mm > fp_d_mm)
            for entry in ([room_hub] if room_hub is not None else []) + [foyer]:
                body_hubs = [r for r in hubs if r is not entry]
                if entry is foyer and not body_hubs:
                    continue
                for filler, filler_w, filler_group, filler_extra in fillers:
                    if core_group.min_w + entry.spec.min_short_mm + hub_wall + filler_w > fp_w_mm:
                        continue
                    others = [g for g in rest if g is not filler_group]
                    fronts: list[list[Node]] = []
                    for core_left in (True, False):  # the core left of the entry room (its lobby on its right), or right
                        pair = [_core_node(core_group, core_left), Leaf(entry.id)] if core_left \
                            else [Leaf(entry.id), _core_node(core_group, False)]
                        fronts += [[filler] + pair, pair + [filler]] if filler is not None else [pair]
                    if (vastu or shallow) and len(core_group.ids) == 2:
                        # Vastu: the staircase *beside* the lobby along the road, not behind it, so the entrance can be
                        # in its preferred corner while the stairs stand in theirs (on a west road: door in the
                        # north-west, stairs in the west). The flights run along the road from the lobby. A shallow
                        # plot needs the same: the core behind its lobby would leave no depth for the rooms behind.
                        stair_id, lobby_id = core_group.ids
                        beside_w = (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm
                                    + entry.spec.min_short_mm + 3 * hub_wall + filler_w)
                        if beside_w <= fp_w_mm:
                            for row in ([Leaf(stair_id), Leaf(lobby_id), Leaf(entry.id)],
                                        [Leaf(entry.id), Leaf(lobby_id), Leaf(stair_id)]):
                                fronts += [[filler] + row, row + [filler]] if filler is not None else [row]
                    if entry is not foyer:
                        # first the classic house behind the band: a corridor across, and a back row with the
                        # bedrooms against the two side walls (their windows) and the kitchen and the rest between
                        beds = [g for g in others if g.kind == "bed" or rooms_by_id[g.ids[0]].type == "bedroom"]
                        middle = [_group_node(g, False) for g in others if g not in beds] + [Leaf(h.id) for h in body_hubs]
                        mid_w = sum(g.min_w for g in others if g not in beds) + sum(h.spec.min_short_mm + hub_wall for h in body_hubs)
                        for bed_node in ("behind", "beside"):
                            def bnode(g: Group, left: bool) -> Node:
                                if g.kind != "bed":
                                    return Leaf(g.ids[0])
                                if bed_node == "behind":
                                    return split("v", [Leaf(g.ids[0]), Leaf(g.ids[1])])
                                return split("u", [Leaf(g.ids[1]), Leaf(g.ids[0])] if not left else [Leaf(g.ids[0]), Leaf(g.ids[1])])
                            # a bath beside its bedroom adds its width (a bedroom without one adds nothing)
                            bed_w = sum(g.min_w + (1200 + hub_wall if bed_node == "beside" and g.kind == "bed" else 0)
                                        for g in beds)
                            if bed_w + mid_w > fp_w_mm:
                                continue
                            rows: list[list[Node]] = []
                            if len(beds) >= 2:
                                rows.append([bnode(beds[0], True)] + middle + [bnode(b, False) for b in beds[1:]])
                                rows.append([bnode(b, True) for b in beds[:-1]] + middle + [bnode(beds[-1], False)])
                            elif beds:
                                rows += [[bnode(beds[0], True)] + middle, middle + [bnode(beds[0], False)]]
                            elif middle:
                                rows.append(middle)
                            for row in rows:
                                for front in fronts:
                                    add(split("v", [split("u", front), Leaf(passage.id), split("u", row)]), "core-front",
                                        [passage] + filler_extra)
                        for row1, row2 in (_two_rows(others, body_hubs, rooms_by_id, fp_w_mm, hub_wall)
                                           if fp_w_mm <= NARROW_HOUSE_MM else []):
                            # too many rooms for one row behind the corridor (a narrow house with a lift's wider core):
                            # a row on each side of it, the dining hall in the front one, against the entry room
                            for front in fronts:
                                add(split("v", [split("u", front), split("u", row1), Leaf(passage.id), split("u", row2)]),
                                    "core-rows", [passage] + filler_extra)
                    if entry is not foyer and filler is None and len(core_group.ids) == 3 and fp_w_mm <= NARROW_HOUSE_MM:
                        # a narrow house with a lift: the lift, the lobby and the staircase in one row across the front
                        # (the flights running along the road, the lobby at their foot, the lift doors facing the
                        # stairs across it), so the core is a staircase's width deep instead of a lift's depth plus a
                        # staircase's length; the home is entered from the lobby into its entry room behind
                        stair_id, lift_id, lobby_id = core_group.ids
                        across_w = (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm
                                    + rooms_by_id[lift_id].spec.min_short_mm + 2 * hub_wall + 2 * wall.exterior_mm)
                        if across_w <= fp_w_mm:
                            all_hubs = [entry] + body_hubs
                            for band in ([Leaf(lift_id), Leaf(lobby_id), Leaf(stair_id)],
                                         [Leaf(stair_id), Leaf(lobby_id), Leaf(lift_id)]):
                                bnode = split("u", band)
                                for row1, row2 in _two_rows(others, all_hubs, rooms_by_id, fp_w_mm, hub_wall, force=True):
                                    add(split("v", [bnode, split("u", row1), Leaf(passage.id), split("u", row2)]),
                                        "core-across", [passage])
                                for hub_leaves, extra, hub_min_w in hub_variants(all_hubs):
                                    hub_col = split("v", hub_leaves + tail)
                                    for k, cols in enumerate(side_structures(others)):
                                        if k >= ACROSS_BODIES:
                                            break
                                        if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                                            continue
                                        nodes = [_column(c) for c in cols]
                                        body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                                        add(split("v", [bnode, body]), "core-across", extra)
                    if entry is not foyer and not use_kitchen_tail and shallow:
                        # a shallow plot: one row of rooms behind the band, no corridor, each opening off the hall in
                        # front of it or off its neighbour; the staircase may stand beside its lobby along the road, so
                        # the band is only a room deep
                        row_fronts = list(fronts)
                        row_w = sum(g.min_w for g in others) + sum(h.spec.min_short_mm + hub_wall for h in body_hubs)
                        zoned_rows = [zoned.row(others, body_hubs)] if zoned is not None and row_w <= fp_w_mm else []
                        for row in zoned_rows + _row_bodies(others, body_hubs, rooms_by_id, fp_w_mm, hub_wall):
                            for front in row_fronts:
                                add(split("v", [split("u", front), split("u", row)]), "core-row", list(filler_extra))
                        # or the kitchen in the band beside the entry room, so the row behind has room for the
                        # dining hall to reach under the entry room (the rooms behind the core open off it)
                        kit_g = next((g for g in others if rooms_by_id[g.ids[0]].type == "kitchen"), None)
                        if kit_g is not None:
                            def band_w(front: list[Node]) -> float:
                                w = kit_g.min_w
                                for n in front:
                                    if n is filler:
                                        w += filler_w
                                    elif not isinstance(n, Leaf):
                                        w += core_group.min_w
                                    else:
                                        r = rooms_by_id[n.room]
                                        beside = r.type == "staircase"  # a lone staircase leaf runs along the road
                                        w += (r.spec.min_long_mm if beside else r.spec.min_short_mm) + hub_wall
                                return w
                            rest = [g for g in others if g is not kit_g]
                            rest_rows = _row_bodies(rest, body_hubs, rooms_by_id, fp_w_mm, hub_wall)
                            if zoned is not None and row_w - kit_g.min_w <= fp_w_mm:
                                rest_rows = [zoned.row(rest, body_hubs)] + rest_rows
                            for front in row_fronts:
                                if band_w(front) > fp_w_mm:
                                    continue
                                kn = _group_node(kit_g, False)
                                for band in (front + [kn], [kn] + front):
                                    for row in rest_rows:
                                        add(split("v", [split("u", band), split("u", row)]), "core-row",
                                            list(filler_extra))
                    hub_sets = hub_variants(body_hubs) if entry is not foyer \
                        else [([Leaf(h.id) for h in body_hubs], [], max(h.spec.min_short_mm for h in body_hubs) + hub_wall)]
                    for hub_leaves, extra, hub_min_w in hub_sets:
                        hub_col = split("v", hub_leaves + tail)
                        for front in fronts:
                            band = split("u", front)
                            for cols in side_structures(others):
                                if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                                    continue
                                nodes = [_column(c) for c in cols]
                                body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                                add(split("v", [band, body]), "core-front",
                                    extra + filler_extra + ([foyer] if entry is foyer else []))

            if vastu and level == 0 and not parking and len(core_group.ids) == 2 and hubs:
                # Vastu, on a plot too narrow for the entry room beside the lobby: the staircase along the road, the lobby
                # beside it, and a small room (the pooja room first of all, the north-east's) in the front corner; the home's
                # halls stand behind the lobby, whose door opens into them. The main door is then in the lobby's own part of
                # the front, mid-front, while the stairs keep their corner.
                #   +----------------------------------+
                #   |  halls and rooms behind          |
                #   +----------------------------------+
                #   | staircase | lobby | small room   |   front band on the road
                #   +----------------------------------+
                stair_id, lobby_id = core_group.ids
                all_rest = [g for g in groups if g is not core_group]
                for g_small in all_rest:
                    if g_small.kind != "single" or rooms_by_id[g_small.ids[0]].type not in SMALL_TYPES:
                        continue
                    if (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm + g_small.min_w
                            + 3 * hub_wall) > fp_w_mm:
                        continue
                    left = [g for g in all_rest if g is not g_small]
                    for row in ([Leaf(stair_id), Leaf(lobby_id), _group_node(g_small, False)],
                                [_group_node(g_small, False), Leaf(lobby_id), Leaf(stair_id)]):
                        for hub_leaves, extra, hub_min_w in hub_variants(hubs):
                            hub_col = split("v", hub_leaves + tail)
                            for cols in side_structures(left):
                                if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                                    continue
                                nodes = [_column(c) for c in cols]
                                body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                                add(split("v", [split("u", row), body]), CORE_DOOR_FAMILY, extra)

            if vastu and not parking and len(core_group.ids) == 3 and hubs and (level == 0 or core_lobby is not None):
                # Vastu, with a lift: the same row across the road front (staircase, lobby and lift side by side, a room
                # at the end of it), so the lobby (the main door) stands off the corner on a wider plot, while the stairs
                # keep theirs; on every floor, so the staircase and the lift keep their cells all the way up
                stair_id, lift_id, lobby_id = core_group.ids
                all_rest = [g for g in groups if g is not core_group]
                if level == 0:
                    fills: list[tuple[Group | None, Node, float, list[RoomInstance]]] = [
                        (g, _group_node(g, False), g.min_w, []) for g in all_rest
                        if g.kind == "single" and rooms_by_id[g.ids[0]].type in SMALL_TYPES]
                else:
                    fills = ([(None, Leaf(terrace.id), terrace.spec.min_short_mm + hub_wall, [terrace])] if terrace is not None else []) \
                        + [(g, _group_node(g, False), g.min_w, []) for g in all_rest]
                for g_fill, fill_node, fill_w, fill_extra in fills:
                    row_w = (rooms_by_id[stair_id].spec.min_long_mm + rooms_by_id[lobby_id].spec.min_short_mm
                             + rooms_by_id[lift_id].spec.min_short_mm + fill_w + 4 * hub_wall + wall.exterior_mm)
                    if row_w > fp_w_mm:
                        continue
                    left = [g for g in all_rest if g is not g_fill]
                    S, B, L = Leaf(stair_id), Leaf(lobby_id), Leaf(lift_id)
                    for row in ([S, B, L, fill_node], [fill_node, L, B, S], [fill_node, S, B, L], [L, B, S, fill_node]):
                        for hub_leaves, extra, hub_min_w in hub_variants(hubs):
                            hub_col = split("v", hub_leaves + tail)
                            for cols in side_structures(left):
                                if sum(max(g.min_w for g in c) for c in cols) + hub_min_w > fp_w_mm:
                                    continue
                                nodes = [_column(c) for c in cols]
                                body = split("u", [nodes[0], hub_col] + nodes[1:]) if nodes else hub_col
                                add(split("v", [split("u", row), body]), CORE_DOOR_FAMILY, extra + fill_extra)

            if level > 0 and vastu and core_lobby is not None and len(core_group.ids) in (2, 3) and room_hub is not None:
                # (F-031) an upper floor over a staircase along the road (the ground floor's door arrangement, which puts
                # the lobby and its main door off the corner): the staircase heads a column of its own, a passage, room
                # or the open terrace behind it; the lobby (the lift beside it) heads the next column, the home's entry
                # room behind it; the other rooms in full-depth columns. The rows above keep every room beside the
                # staircase as shallow as it is, which no bedroom is, so no such floor ever sized.
                #   +--------+----------+--------+
                #   | stairs | lobby    |        |   on the road
                #   +--------+----------+ rooms  |
                #   | X      | living   |        |
                #   +--------+----------+--------+
                stair_id, lobby_id = core_group.ids[0], core_group.ids[-1]
                lift_id = core_group.ids[1] if len(core_group.ids) == 3 else None
                rest = [g for g in groups if g is not core_group]
                heads = ([Leaf(lobby_id)] if lift_id is None
                         else [split("u", [Leaf(lobby_id), Leaf(lift_id)]), split("u", [Leaf(lift_id), Leaf(lobby_id)])])
                behinds: list[tuple[Node, Group | None, list[RoomInstance]]] = [(Leaf(passage.id), None, [passage])]
                if terrace is not None:
                    behinds.append((Leaf(terrace.id), None, [terrace]))
                behinds += [(_group_node(g, False), g, []) for g in rest]
                others_hubs = [Leaf(h.id) for h in hubs if h is not room_hub]
                for behind, g_behind, b_extra in behinds:
                    left = [g for g in rest if g is not g_behind]
                    stair_col = split("v", [Leaf(stair_id), behind])
                    for head in heads:
                        hub_col = split("v", [head, Leaf(room_hub.id)] + others_hubs + tail)  # (the kitchen at the tail)
                        for cols in side_structures(left):
                            nodes = [_column(c) for c in cols]
                            # the stairs at the side wall, the rooms beyond the lobby's column; or (the stairs mid-front,
                            # a passage behind them) rooms on both sides
                            # (the staircase where its pin puts it: any number of room columns on either side; a
                            # stair mid-front over a stilt floor, the lift on the side wall, F-032)
                            trees = [split("u", nodes[:k] + [stair_col, hub_col] + nodes[k:]) for k in range(len(nodes) + 1)]
                            for t in trees:
                                add(t, CORE_COLUMN_FAMILY, list(b_extra))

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

    _corridor_family(rooms_by_id, hubs, groups_all, parking, terrace, passage, level, fp_w_mm, wall, add, vastu)

    by_family: dict[str, list[LayoutVariant]] = {}
    for v in variants:
        by_family.setdefault(v.family, []).append(v)
    return by_family
