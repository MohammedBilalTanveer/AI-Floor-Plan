"""Circulation alternatives: a passage cut across the whole house is one option, never the default.

The topology families build trees such as ``v(front row, passage, back row)``. There the passage is a slicing-tree
leaf that spans the whole footprint, so its length is fixed by construction and only its depth is sized. For every
such tree, the same rooms are also offered with:

  connector  the passage spanning only the private wing it serves (bedrooms, their baths, a study), at the front-row
             side, while the other back-row rooms (kitchen, lounge) open straight off the front row's halls;
  shared     no passage at all: the back-row rooms open off the front row's halls (the living room or lobby serves as
             the circulation), when the access rules allow it.

All of them are solved and ranked together: a full-width corridor is kept only when it scores best, and the
access requirements (``topology.access_requirements``) prune any alternative whose rooms cannot get a door.
"""
from __future__ import annotations

from app.planning.tree import Leaf, Node, Split, leaves, split
from app.schemas.requirements import RoomInstance

WING_TYPES = frozenset({"bedroom", "bathroom", "study"})  # rooms a private connector serves


def _runs(flags: list[bool]) -> list[tuple[int, int]]:
    """Maximal [a, b) runs of True."""
    out, a = [], None
    for i, f in enumerate(flags + [False]):
        if f and a is None:
            a = i
        elif not f and a is not None:
            out.append((a, i))
            a = None
    return out


def corridor_alternatives(tree: Node, rooms: dict[str, RoomInstance]) -> list[tuple[Node, str, str | None]]:
    """(tree, kind, passage id dropped or None) for each alternative to a passage cut across the whole house."""
    if not isinstance(tree, Split):
        return []
    kids = list(tree.children)
    out: list[tuple[Node, str, str | None]] = []
    for i, k in enumerate(kids):
        if not (isinstance(k, Leaf) and k.room in rooms and rooms[k.room].type == "passage"):
            continue
        for j in (i + 1, i - 1):  # the row on either side of the passage
            if not 0 <= j < len(kids):
                continue
            band = kids[j]
            if not isinstance(band, Split) or band.axis == tree.axis:
                continue
            parts = list(band.children)
            wing = [all(rooms[x].type in WING_TYPES for x in leaves(p) if x in rooms) for p in parts]
            for a, b in _runs(wing):
                if b - a == len(parts) or not any(rooms[x].type == "bedroom" for p in parts[a:b] for x in leaves(p) if x in rooms):
                    continue  # the whole row is the wing (the passage already serves only it), or no bedroom
                block = split(band.axis, parts[a:b])
                inner = split(tree.axis, [k, block] if j > i else [block, k])  # the passage on the side facing the hall
                new_kids = list(kids)
                new_kids[j] = split(band.axis, parts[:a] + [inner] + parts[b:])
                del new_kids[i]
                out.append((split(tree.axis, new_kids), "connector", None))
        out.append((split(tree.axis, kids[:i] + kids[i + 1:]), "shared", k.room))
    return out
