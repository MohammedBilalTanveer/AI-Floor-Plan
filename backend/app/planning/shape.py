"""Houses that follow an irregular plot (an L, T, U or Z house).

The engine plans in the house's outer rectangle. The parts of that rectangle that lie off the plot (its *cuts*,
domain/plot_shape.py) become leaves of their own in each slicing tree, pinned to exactly those cells and taken out
again once the floor is sized: the rooms fill everything else, and where a room meets a cut it gets an outside wall
(walls.build_walls treats a room edge with nothing beyond it as the outside).

A cut leaf is added where the tree can hold it: next to a node whose region reaches the same outer edges as the cut
(as an extra child of a split along the right axis, or splitting that node in two). Which of those works depends on
sizes, so each tree is tried with a few of them, the choice rotating from tree to tree so the search sees them all.
"""
from __future__ import annotations

from app.planning.topology import snapshot
from app.planning.tree import OUTSIDE_PREFIX, Leaf, Node, Split, is_outside, split
from app.schemas.requirements import RoomInstance

CUT_TRIES = 8  # trees tried per arrangement (different places for the cut leaves)

LOW = {"u": "left", "v": "front"}
HIGH = {"u": "right", "v": "rear"}


def cut_cells(cuts_mm: list[tuple[float, float, float, float]], u0: float, v0: float, grid: float,
              W: int, D: int) -> list[tuple[int, int, int, int]]:
    """Cuts (plot frame, mm) as cells of the solver grid, rounded outwards so no room reaches off the plot; a cut that
    meets an outer edge of the house keeps meeting it after the outer rectangle is trimmed to the grid."""
    out = []
    for x, y, w, h in cuts_mm:
        x0, y0 = int((x - u0) // grid), int((y - v0) // grid)
        x1, y1 = -int(-(x + w - u0) // grid), -int(-(y + h - v0) // grid)
        x0, y0, x1, y1 = max(0, x0), max(0, y0), min(W, x1), min(D, y1)
        if x1 >= W - 1:
            x1 = W
        if y1 >= D - 1:
            y1 = D
        if x1 - x0 >= 1 and y1 - y0 >= 1 and (x1 - x0, y1 - y0) != (W, D):
            out.append((x0, y0, x1 - x0, y1 - y0))
    return out


def outside_rooms(cells: list[tuple[int, int, int, int]], grid: float) -> list[RoomInstance]:
    """One leaf per cut: never built (type void: no door, no window), any size (it is pinned)."""
    spec = snapshot("void").model_copy(update={"min_short_mm": 1.0, "min_long_mm": 1.0, "min_area_m2": 0.0,
                                               "max_aspect": 1000.0, "exterior": "none", "priority": "low"})
    out = []
    for i, (x, y, w, h) in enumerate(cells, start=1):
        s = spec.model_copy(update={"target_area_m2": round(w * h * grid * grid / 1e6, 2)})
        out.append(RoomInstance(id=f"{OUTSIDE_PREFIX}{i}", type="void", name="Off the plot", level=0,
                                provenance="inferred", spec=s))
    return out


def cut_sides(cell: tuple[int, int, int, int], W: int, D: int) -> frozenset[str]:
    x, y, w, h = cell
    return frozenset(s for s, on in (("left", x == 0), ("right", x + w == W), ("front", y == 0), ("rear", y + h == D)) if on)


def _hosts(tree: Node, need: frozenset[str]) -> list[tuple[tuple[int, ...], Node, frozenset[str]]]:
    """Nodes (path from the root, node, outer edges its region reaches) reaching every edge in ``need``; deepest
    first."""
    out: list[tuple[tuple[int, ...], Node, frozenset[str], int]] = []

    def walk(n: Node, sides: set[str], path: tuple[int, ...]) -> None:
        if path and need <= sides and not (isinstance(n, Leaf) and is_outside(n.room)):
            out.append((path, n, frozenset(sides), len(path)))
        if isinstance(n, Split):
            k = len(n.children)
            for i, c in enumerate(n.children):
                cs = set(sides)
                if i > 0:
                    cs.discard(LOW[n.axis])
                if i < k - 1:
                    cs.discard(HIGH[n.axis])
                walk(c, cs, path + (i,))

    walk(tree, {"left", "right", "front", "rear"}, ())
    out.sort(key=lambda t: -t[3])
    return [(p, n, s) for p, n, s, _ in out]


def _replace(tree: Node, path: tuple[int, ...], new: Node) -> Node:
    if not path:
        return new
    assert isinstance(tree, Split)
    kids = list(tree.children)
    kids[path[0]] = _replace(kids[path[0]], path[1:], new)
    return Split(tree.axis, tuple(kids))


def placements(tree: Node, out_id: str, need: frozenset[str]) -> list[Node]:
    """Trees with the cut leaf ``out_id`` added next to a node reaching the cut's outer edges ``need``."""
    leaf = Leaf(out_id)
    res: list[Node] = []
    for path, n, sides in _hosts(tree, need):
        for axis in ("u", "v"):
            first, last = LOW[axis] in need, HIGH[axis] in need
            if first == last:  # the cut reaches neither end along this axis (or both: it is no cut)
                continue
            # the leaf spans the node across this axis: it must reach exactly the outer edges the cut reaches
            across = sides - {LOW[axis], HIGH[axis]}
            if across | {LOW[axis] if first else HIGH[axis]} != need:
                continue
            if isinstance(n, Split) and n.axis == axis:  # one more child at that end
                kids = (leaf, *n.children) if first else (*n.children, leaf)
                res.append(_replace(tree, path, Split(axis, kids)))
            else:  # the node split in two: the cut beside it
                res.append(_replace(tree, path, split(axis, [leaf, n] if first else [n, leaf])))
    return res


Cell = tuple[int, int, int, int]


def wing_plan(main: Cell, cuts: list[Cell], W: int, D: int) -> tuple[str, list[list[tuple[str, object]]]] | None:
    """The house as its main rectangle with *wings*: when the main rectangle spans the outer rectangle's whole depth
    (or width), what is beside it on each side is a strip of wings and cuts, one after the other along the strip.

    Returns (axis, [low strip, high strip]): axis "u" = strips left and right of the main rectangle, "v" = in front of
    and behind it; each strip is a list of ("cut", index into ``cuts``) / ("wing", cell) in order along it (empty when
    there is no strip). None when the shape does not decompose that way (a Z house: placed by ``with_cuts``)."""
    mx, my, mw, mh = main
    if my == 0 and my + mh == D:
        axis, lo, hi = "u", (0, mx), (mx + mw, W)
    elif mx == 0 and mx + mw == W:
        axis, lo, hi = "v", (0, my), (my + mh, D)
    else:
        return None
    strips: list[list[tuple[str, object]]] = []
    for a, b in (lo, hi):
        if b - a <= 0:
            strips.append([])
            continue
        # along the strip (y for side strips, x for front / rear ones): its cuts, and wings filling the gaps
        span = D if axis == "u" else W
        mine = []
        for i, (x, y, w, h) in enumerate(cuts):
            c0, c1, along0, along1 = (x, x + w, y, y + h) if axis == "u" else (y, y + h, x, x + w)
            if c0 >= a and c1 <= b:
                if (c0, c1) != (a, b):
                    return None  # a cut that does not fill the strip's width: not a strip of wings
                mine.append((along0, along1, i))
        mine.sort()
        parts: list[tuple[str, object]] = []
        pos = 0
        for s0, s1, i in mine:
            if s0 > pos:
                parts.append(("wing", (a, pos, b - a, s0 - pos) if axis == "u" else (pos, a, s0 - pos, b - a)))
            parts.append(("cut", i))
            pos = s1
        if pos < span:
            parts.append(("wing", (a, pos, b - a, span - pos) if axis == "u" else (pos, a, span - pos, b - a)))
        strips.append(parts)
    if sum(1 for s in strips for p in s if p[0] == "cut") != len(cuts):
        return None
    return axis, strips


def compose(axis: str, main_tree: Node, strips: list[list[Node]]) -> Node:
    """The whole house's tree: the low strip, the main rectangle's tree, the high strip (each strip a split along it)."""
    other = "v" if axis == "u" else "u"
    parts = []
    if strips[0]:
        parts.append(split(other, strips[0]))
    parts.append(main_tree)
    if strips[1]:
        parts.append(split(other, strips[1]))
    return split(axis, parts)


def with_cuts(trees: list[Node], cells: list[tuple[int, int, int, int]], W: int, D: int,
              tries: int = CUT_TRIES) -> list[list[Node]]:
    """For each tree, up to ``tries`` trees holding every cut leaf (``plot_out1``, ``plot_out2`` ...), the choice of
    places rotating with the tree's index so that different trees try different places."""
    out: list[list[Node]] = []
    for i, t in enumerate(trees):
        options = [t]
        for k, cell in enumerate(cells, start=1):
            need = cut_sides(cell, W, D)
            nxt: list[Node] = []
            for o in options:
                nxt += placements(o, f"{OUTSIDE_PREFIX}{k}", need)
            if not nxt:
                options = []
                break
            start = i % len(nxt)
            options = [nxt[(start + j) % len(nxt)] for j in range(min(tries, len(nxt)))]
        out.append(options)
    return out
