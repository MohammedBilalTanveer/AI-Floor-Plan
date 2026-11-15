"""Seeds retargeted to a brief: map a seed's room roles onto the brief's rooms and return slicing-tree variants.

The seed's shares are not used here: the CP-SAT sizer sizes every cell. What a seed contributes is the arrangement
(which room beside which, in the local road frame). Rooms the seed marks optional are dropped when the brief lacks
them; small rooms the brief has and the seed lacks (pooja, utility, store) are put beside a compatible room; anything
else that does not map skips the seed.
"""
from __future__ import annotations

from typing import Any

from app.planning.seeds.loader import AUTO_TYPES, Seed, load_seeds, role_type, tree_roles
from app.planning.tree import Leaf, Node, Split, split

SEED_MAX = 16  # seed arrangements solved on top of the usual ones
RANGE_SLACK = 0.10  # a seed serves footprints within its own range plus this share
SMALL_ROOMS = {"pooja": ("living", "dining"), "utility": ("kitchen",), "store": ("kitchen",)}
# brief rooms of these kinds are never mapped (a seed is a plain home: no stair-core lobby, lift, void, flats)
UNMAPPABLE = frozenset({"lobby", "lift", "void", "shaft", "terrace", "passage"})


def _brief_roles(rooms: list) -> dict[str, Any] | None:
    """role -> room of the brief, or None when the brief has rooms a seed cannot hold."""
    by_role: dict[str, Any] = {}
    bedrooms = sorted((r for r in rooms if r.type == "bedroom"), key=lambda r: (not r.is_master, r.id))
    master = next((r for r in bedrooms if r.is_master), None)
    others = [r for r in bedrooms if r is not master]
    if master is not None:
        by_role["bedroom:master"] = master
    for i, r in enumerate(others, 1):
        by_role[f"bedroom:{i}"] = r
    bed_role = {r.id: k for k, r in by_role.items()}
    free_baths = []
    for r in sorted((x for x in rooms if x.type == "bathroom"), key=lambda x: x.id):
        if r.attached_to and r.attached_to in bed_role:
            by_role["bath:" + bed_role[r.attached_to].split(":", 1)[1]] = r
        elif r.attached_to:
            return None  # attached to a room that is not a bedroom of the brief
        else:
            free_baths.append(r)
    for i, r in enumerate(free_baths, 1):
        by_role["bath:common" if i == 1 else f"bath:common{i}"] = r
    if master is not None and not others:  # a one-bedroom home: its master is also "the" bedroom (a 1BHK seed's bedroom:1)
        by_role["bedroom:1"] = master
        if "bath:master" in by_role:
            by_role["bath:1"] = by_role["bath:master"]
    for t in ("living", "dining", "kitchen", "staircase", "parking", "family_lounge", "study", "pooja", "utility", "store"):
        found = sorted((r for r in rooms if r.type == t), key=lambda x: x.id)
        for i, r in enumerate(found, 1):
            by_role[t if i == 1 else f"{t}:{i}"] = r
    if any(r.type in UNMAPPABLE or r.unit not in (None, "home") for r in rooms):
        return None
    return by_role


def _optional(program: dict[str, Any], role: str) -> bool:
    return program.get(role) == "optional" or program.get(role_type(role)) == "optional"


def _build(node: dict[str, Any], by_role: dict[str, Any], program: dict[str, Any], autos: dict[str, Any],
           used: set[str]) -> Node | None | bool:
    """The tree for a seed node; None = removed (an optional room the brief lacks); False = cannot be mapped."""
    if "room" in node:
        role = node["room"]
        if role_type(role) in AUTO_TYPES:
            room = autos[role_type(role)]
            used.add(room.id)
            return Leaf(room.id)
        room = by_role.get(role)
        if room is None:
            return None if _optional(program, role) else False
        used.add(room.id)
        return Leaf(room.id)
    kids: list[Node] = []
    for c in node["children"]:
        b = _build(c, by_role, program, autos, used)
        if b is False:
            return False
        if b is not None:
            kids.append(b)  # type: ignore[arg-type]
    if not kids:
        return None
    return split(node["split"], kids)


def _leaf_ids(n: Node) -> list[str]:
    return [n.room] if isinstance(n, Leaf) else [x for c in n.children for x in _leaf_ids(c)]


def _insert(tree: Node, anchors: tuple[str, ...], rooms_by_id: dict[str, Any], leaf: Leaf) -> Node | None:
    """``leaf`` beside the first leaf whose type is one of ``anchors``: the anchor's cell is split across the axis of
    its parent, so the small room takes a strip of the anchor's own cell."""
    target = next((r for t in anchors for r in _leaf_ids(tree) if rooms_by_id[r].type == t), None)
    if target is None:
        return None

    def go(n: Node, parent_axis: str | None) -> Node:
        if isinstance(n, Leaf):
            if n.room != target:
                return n
            axis = "v" if parent_axis == "u" else "u"
            return Split(axis, (n, leaf))
        return Split(n.axis, tuple(go(c, n.axis) for c in n.children))
    return go(tree, None)


def map_seed(seed: Seed, rooms: list, level: int, unit: str | None) -> tuple[Node, list] | None:
    """(tree over the brief's room ids, rooms the planner adds) for this floor, or None when the seed does not fit."""
    from app.planning.topology import FOYER_MIN_MM, FOYER_SUFFIX, auto_room, snapshot
    from app.schemas.requirements import RoomInstance

    node = seed.tree if level == 0 else seed.upper_tree
    program = seed.program if level == 0 else seed.upper_program
    if node is None:
        return None
    by_role = _brief_roles(rooms)
    if by_role is None:
        return None
    autos: dict[str, Any] = {}
    kinds = {role_type(r) for r in tree_roles(node)}
    if "passage" in kinds:
        autos["passage"] = auto_room(level, "passage", "Passage", unit)
    if "verandah" in kinds:
        autos["verandah"] = RoomInstance(
            id=f"f{level}{FOYER_SUFFIX}", type="lobby", name="Entrance Verandah", level=level, provenance="inferred",
            unit=unit, spec=snapshot("lobby").model_copy(update={"min_short_mm": FOYER_MIN_MM, "target_area_m2": 6.0,
                                                                  "max_aspect": 3.0}))
    used: set[str] = set()
    tree = _build(node, by_role, program, autos, used)
    if tree is False or tree is None:
        return None
    rooms_by_id = {r.id: r for r in rooms} | {r.id: r for r in autos.values()}
    # rooms of the brief the seed does not hold: small ones go beside a compatible room, anything else skips the seed
    for r in sorted((x for x in rooms if x.id not in used), key=lambda x: x.id):
        anchors = SMALL_ROOMS.get(r.type)
        if anchors is None:
            return None
        tree = _insert(tree, anchors, rooms_by_id, Leaf(r.id))  # type: ignore[arg-type]
        if tree is None:
            return None
    return tree, list(autos.values())  # type: ignore[return-value]


def seed_variants(rooms: list, level: int, fp_w_mm: float, fp_d_mm: float, road: str, vastu: bool,
                  n_floors: int = 1, unit: str | None = None, seeds: list[Seed] | None = None) -> list:
    """Arrangements from the seed library that fit this floor (``LayoutVariant(tree, "seed:<id>", extra_rooms,
    alternative=True)``): road, floors and plot size within the seed's range (plus 10 %), and the brief's rooms mapped
    onto the seed's roles. The mirror image is added by the caller where it matters (``enumerate_layouts`` with
    ``include_mirrors``; an unpinned floor is mirrored after solving anyway)."""
    from app.planning.topology import LayoutVariant

    if not vastu or level < 0:
        return []
    out: list[LayoutVariant] = []
    for s in (load_seeds() if seeds is None else seeds):
        if not (s.mirror_ok or s.road == road) or n_floors not in s.floors:
            continue
        if not (s.min_front_mm * (1 - RANGE_SLACK) <= fp_w_mm <= s.max_front_mm * (1 + RANGE_SLACK)
                and s.min_depth_mm * (1 - RANGE_SLACK) <= fp_d_mm <= s.max_depth_mm * (1 + RANGE_SLACK)):
            continue
        mapped = map_seed(s, rooms, level, unit)
        if mapped is not None:
            tree, extra = mapped
            out.append(LayoutVariant(tree, f"seed:{s.id}", extra, alternative=True))
    return out
