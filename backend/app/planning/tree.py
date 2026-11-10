"""Slicing-tree topology representation (local road frame).

A layout topology is a guillotine/slicing tree:
  * Split('u', children)  -> children placed side by side along the frontage (u)
  * Split('v', children)  -> children stacked from the road (front) to the rear (v)
  * Leaf(room_id)

Every slicing tree tiles its rectangle exactly, so a sized tree can never have
overlaps or gaps by construction (the validator still checks independently).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal, Union

Side = Literal["left", "right", "front", "rear"]
ALL_SIDES: frozenset[str] = frozenset({"left", "right", "front", "rear"})

# leaves for the parts of the house's outer rectangle that lie off the plot (an L, T, U or Z house): pinned to those
# parts, never built, taken out before the floor is drawn (planning/shape.py)
OUTSIDE_PREFIX = "plot_out"


def is_outside(room_id: str) -> bool:
    return room_id.startswith(OUTSIDE_PREFIX)


@dataclass(frozen=True)
class Leaf:
    room: str


@dataclass(frozen=True)
class Split:
    axis: Literal["u", "v"]
    children: tuple["Node", ...]


Node = Union[Leaf, Split]


def split(axis: Literal["u", "v"], items: list[Node]) -> Node:
    """Build a split, flattening single children and same-axis nesting."""
    flat: list[Node] = []
    for it in items:
        if isinstance(it, Split) and it.axis == axis:
            flat.extend(it.children)
        else:
            flat.append(it)
    if len(flat) == 1:
        return flat[0]
    return Split(axis, tuple(flat))


def leaves(n: Node) -> list[str]:
    if isinstance(n, Leaf):
        return [n.room]
    out: list[str] = []
    for c in n.children:
        out.extend(leaves(c))
    return out


def signature(n: Node) -> str:
    if isinstance(n, Leaf):
        return n.room
    return f"{n.axis}(" + ",".join(signature(c) for c in n.children) + ")"


def mirror(n: Node) -> Node:
    if isinstance(n, Leaf):
        return n
    kids = tuple(mirror(c) for c in n.children)
    if n.axis == "u":
        kids = tuple(reversed(kids))
    return Split(n.axis, kids)


def group_node(n: Node, ids: set[str]) -> Node | None:
    """The smallest subtree whose leaves are exactly ``ids`` (a bedroom with its attached bath), or None."""
    if set(leaves(n)) == ids:
        return n
    if isinstance(n, Leaf):
        return None
    for c in n.children:
        if ids <= set(leaves(c)):
            return group_node(c, ids)
    return None


def swap_nodes(n: Node, a: Node, b: Node) -> Node:
    """The tree with subtrees ``a`` and ``b`` (disjoint, by identity) exchanged."""
    if n is a:
        return b
    if n is b:
        return a
    if isinstance(n, Leaf):
        return n
    return Split(n.axis, tuple(swap_nodes(c, a, b) for c in n.children))


def relabel(n: Node, ids: dict[str, str]) -> Node:
    """The same tree with its rooms renamed (a repeated floor's rooms have their own ids)."""
    if isinstance(n, Leaf):
        return Leaf(ids.get(n.room, n.room))
    return Split(n.axis, tuple(relabel(c, ids) for c in n.children))


def canonical_signature(n: Node) -> str:
    return min(signature(n), signature(mirror(n)))


def touching(n: Node) -> dict[str, set[str]]:
    """For each leaf in ``n``, which sides of ``n``'s rectangle it touches."""
    if isinstance(n, Leaf):
        return {n.room: set(ALL_SIDES)}
    out: dict[str, set[str]] = {}
    last = len(n.children) - 1
    for i, c in enumerate(n.children):
        for leaf, sides in touching(c).items():
            s: set[str] = set()
            if n.axis == "u":
                if "front" in sides:
                    s.add("front")
                if "rear" in sides:
                    s.add("rear")
                if i == 0 and "left" in sides:
                    s.add("left")
                if i == last and "right" in sides:
                    s.add("right")
            else:
                if "left" in sides:
                    s.add("left")
                if "right" in sides:
                    s.add("right")
                if i == 0 and "front" in sides:
                    s.add("front")
                if i == last and "rear" in sides:
                    s.add("rear")
            out[leaf] = s
    return out


@dataclass(frozen=True)
class PotentialAdjacency:
    """Leaves ``a`` and ``b`` may share a boundary line.

    ``line`` is 'v' when the shared boundary is a vertical line (a is left of b,
    overlap measured along v) and 'h' when horizontal (a is in front of b,
    overlap measured along u).
    """

    a: str
    b: str
    line: Literal["v", "h"]


def potential_adjacencies(n: Node) -> list[PotentialAdjacency]:
    out: list[PotentialAdjacency] = []
    if isinstance(n, Leaf):
        return out
    for c in n.children:
        out.extend(potential_adjacencies(c))
    for i in range(len(n.children) - 1):
        ta = touching(n.children[i])
        tb = touching(n.children[i + 1])
        if n.axis == "u":
            la = [k for k, s in ta.items() if "right" in s]
            lb = [k for k, s in tb.items() if "left" in s]
            out.extend(PotentialAdjacency(a, b, "v") for a in la for b in lb)
        else:
            la = [k for k, s in ta.items() if "rear" in s]
            lb = [k for k, s in tb.items() if "front" in s]
            out.extend(PotentialAdjacency(a, b, "h") for a in la for b in lb)
    return out


def neighbours_by_side(n: Node) -> dict[str, dict[str, set[str]]]:
    """leaf -> side -> set of leaves that may touch it on that side."""
    out: dict[str, dict[str, set[str]]] = {k: {s: set() for s in ALL_SIDES} for k in leaves(n)}
    for p in potential_adjacencies(n):
        if p.line == "v":
            out[p.a]["right"].add(p.b)
            out[p.b]["left"].add(p.a)
        else:
            out[p.a]["rear"].add(p.b)
            out[p.b]["front"].add(p.a)
    return out
