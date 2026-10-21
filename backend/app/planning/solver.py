"""CP-SAT sizing of a slicing tree.

Given a topology, find integer room-cell sizes (solver grid units) that:
  * tile the footprint exactly (structural, from the slicing tree)
  * respect clear minimum short/long side, minimum area and max aspect ratio
    (clear = cell minus the wall material that will be built on each side)
  * give every room a shared boundary of door width with an allowed neighbour
  * keep pinned rooms (e.g. the staircase on upper floors) fixed
and minimise weighted deviation from target clear areas plus a squareness
penalty. Deterministic: single worker, fixed seed, deterministic time limit.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.domain.catalog import CATALOG, PRIORITY_WEIGHT
from app.domain.plan import WallSpec
from app.planning.topology import AccessRequirement
from app.planning.tree import Leaf, Node, Split, neighbours_by_side, potential_adjacencies, touching
from app.schemas.requirements import RoomInstance

OPEN_TYPES = frozenset({"parking", "terrace"})


@dataclass
class SizingResult:
    status: str
    rects: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)  # x, y, w, h in grid units
    objective: float | None = None
    wall_time: float = 0.0


def side_insets_mm(tree: Node, rooms: dict[str, RoomInstance], wall: WallSpec) -> dict[str, dict[str, float]]:
    """Wall material (mm) expected on each side of each leaf cell."""
    root_sides = touching(tree)
    nb = neighbours_by_side(tree)
    out: dict[str, dict[str, float]] = {}
    for rid, sides in nb.items():
        is_open = rooms[rid].type in OPEN_TYPES
        out[rid] = {}
        for side, neigh in sides.items():
            if side in root_sides[rid]:
                out[rid][side] = 0.0 if is_open else wall.exterior_mm
                continue
            open_neigh = any(rooms[n].type in OPEN_TYPES for n in neigh)
            enclosed_neigh = any(rooms[n].type not in OPEN_TYPES for n in neigh)
            if is_open:
                out[rid][side] = wall.exterior_mm / 2 if enclosed_neigh else 0.0
            else:
                out[rid][side] = wall.exterior_mm / 2 if open_neigh else wall.interior_mm / 2
    return out


def solve_tree(
    tree: Node,
    rooms: dict[str, RoomInstance],
    access: list[AccessRequirement],
    fp_w_units: int,
    fp_d_units: int,
    grid_mm: float,
    wall: WallSpec,
    snap_units: int | None = None,
    fixed: dict[str, tuple[int, int, int, int]] | None = None,
    deterministic_time: float = 2.0,
    max_time: float = 5.0,
    seed: int = 7,
) -> SizingResult:
    t0 = time.perf_counter()
    m = cp_model.CpModel()
    W, D = fp_w_units, fp_d_units
    nodes: dict[int, tuple] = {}

    def mk(n: Node):
        x = m.NewIntVar(0, W, "")
        y = m.NewIntVar(0, D, "")
        w = m.NewIntVar(1, W, "")
        h = m.NewIntVar(1, D, "")
        nodes[id(n)] = (x, y, w, h)
        if isinstance(n, Split):
            for c in n.children:
                mk(c)

    mk(tree)
    rx, ry, rw, rh = nodes[id(tree)]
    m.Add(rx == 0)
    m.Add(ry == 0)
    m.Add(rw == W)
    m.Add(rh == D)

    def link(n: Node):
        if isinstance(n, Leaf):
            return
        x, y, w, h = nodes[id(n)]
        kids = [nodes[id(c)] for c in n.children]
        last = len(kids) - 1
        for i, (cx, cy, cw, ch) in enumerate(kids):
            if n.axis == "u":
                m.Add(cy == y)
                m.Add(ch == h)
                if i == 0:
                    m.Add(cx == x)
                else:
                    px, _, pw, _ = kids[i - 1]
                    m.Add(cx == px + pw)
                if i == last:
                    m.Add(cx + cw == x + w)
                elif snap_units:
                    k = m.NewIntVar(1, W // snap_units + 1, "")
                    m.Add(cw == snap_units * k)
            else:
                m.Add(cx == x)
                m.Add(cw == w)
                if i == 0:
                    m.Add(cy == y)
                else:
                    _, py, _, ph = kids[i - 1]
                    m.Add(cy == py + ph)
                if i == last:
                    m.Add(cy + ch == y + h)
                elif snap_units:
                    k = m.NewIntVar(1, D // snap_units + 1, "")
                    m.Add(ch == snap_units * k)
        for c in n.children:
            link(c)

    link(tree)

    leaf_nodes: dict[str, Leaf] = {}

    def collect(n: Node):
        if isinstance(n, Leaf):
            leaf_nodes[n.room] = n
        else:
            for c in n.children:
                collect(c)

    collect(tree)
    insets = side_insets_mm(tree, rooms, wall)
    g2 = grid_mm * grid_mm
    objective_terms = []
    for rid, leaf in leaf_nodes.items():
        r = rooms[rid]
        cat = CATALOG[r.type]
        x, y, w, h = nodes[id(leaf)]
        ins = insets[rid]
        in_w = (ins["left"] + ins["right"]) / grid_mm
        in_h = (ins["front"] + ins["rear"]) / grid_mm
        in_w_i, in_h_i = math.ceil(in_w - 1e-9), math.ceil(in_h - 1e-9)
        cw = m.NewIntVar(0, W, f"cw_{rid}")
        ch = m.NewIntVar(0, D, f"ch_{rid}")
        m.Add(cw == w - in_w_i)
        m.Add(ch == h - in_h_i)
        ms = math.ceil(r.spec.min_short_mm / grid_mm - 1e-9)
        ml = math.ceil(r.spec.min_long_mm / grid_mm - 1e-9)
        m.Add(cw >= ms)
        m.Add(ch >= ms)
        if ml > ms:
            o = m.NewBoolVar("")
            m.Add(cw >= ml).OnlyEnforceIf(o)
            m.Add(ch >= ml).OnlyEnforceIf(o.Not())
        num = int(round(r.spec.max_aspect * 100))
        m.Add(100 * cw <= num * ch)
        m.Add(100 * ch <= num * cw)
        area = m.NewIntVar(0, W * D, f"a_{rid}")
        m.AddMultiplicationEquality(area, [cw, ch])
        m.Add(area >= math.ceil(r.spec.min_area_m2 * 1e6 / g2 - 1e-9))
        target = max(1, int(round(r.spec.target_area_m2 * 1e6 / g2)))
        # piecewise-linear deviation: small deviations are cheap, large ones get steep,
        # so surplus area spreads over several rooms instead of piling into one.
        o1 = m.NewIntVar(0, max(1, int(0.3 * target)), "")
        o2 = m.NewIntVar(0, W * D, "")
        u1 = m.NewIntVar(0, max(1, int(0.15 * target)), "")
        u2 = m.NewIntVar(0, W * D, "")
        m.Add(area - target == o1 + o2 - u1 - u2)
        prio = PRIORITY_WEIGHT.get(r.spec.priority, 1.0)
        cu = max(1, int(round(1e7 * cat.under_weight * prio / target)))
        co = max(1, int(round(1e7 * cat.over_weight / target)))
        objective_terms += [cu * u1, 3 * cu * u2, co * o1, 4 * co * o2]
        if cat.category in ("habitable", "service", "wet"):
            diff = m.NewIntVar(0, max(W, D), "")
            m.AddAbsEquality(diff, cw - ch)
            shape_w = 0.5 if cat.category == "wet" else 1.0  # gentle for baths: long baths are acceptable
            ca = max(1, int(round(1.2e6 * prio * shape_w / math.sqrt(target))))
            objective_terms.append(ca * diff)

    # access (door-width shared boundaries)
    adj_line: dict[tuple[str, str], str] = {}
    for p in potential_adjacencies(tree):
        adj_line[(p.a, p.b)] = p.line
        adj_line[(p.b, p.a)] = p.line
    # Each room picks an access parent; ranks force the parent links into a tree rooted at
    # the entrance (ground) or staircase (upper floors), which guarantees reachability.
    n_leaves = len(leaf_nodes)
    rank = {rid: m.NewIntVar(0, n_leaves, f"rank_{rid}") for rid in leaf_nodes}
    constrained = {req.room for req in access}
    for rid in leaf_nodes:
        if rid not in constrained:
            m.Add(rank[rid] == 0)  # root / externally accessed (parking)
    for req in access:
        L = math.ceil(req.min_overlap_mm / grid_mm - 1e-9)
        lits = []
        ax, ay, aw, ah = nodes[id(leaf_nodes[req.room])]
        for p in req.partners:
            line = adj_line.get((req.room, p))
            if line is None:
                continue
            b = m.NewBoolVar("")
            m.Add(rank[req.room] >= rank[p] + 1).OnlyEnforceIf(b)
            bx, by, bw, bh = nodes[id(leaf_nodes[p])]
            if line == "v":  # overlap along v (y)
                m.Add(ay + ah - by >= L).OnlyEnforceIf(b)
                m.Add(by + bh - ay >= L).OnlyEnforceIf(b)
                m.Add(ah >= L).OnlyEnforceIf(b)
                m.Add(bh >= L).OnlyEnforceIf(b)
            else:
                m.Add(ax + aw - bx >= L).OnlyEnforceIf(b)
                m.Add(bx + bw - ax >= L).OnlyEnforceIf(b)
                m.Add(aw >= L).OnlyEnforceIf(b)
                m.Add(bw >= L).OnlyEnforceIf(b)
            lits.append(b)
        if not lits:
            return SizingResult("PRUNED", wall_time=time.perf_counter() - t0)
        m.AddBoolOr(lits)

    for rid, (fx, fy, fw, fh) in (fixed or {}).items():
        if rid not in leaf_nodes:
            return SizingResult("PRUNED", wall_time=time.perf_counter() - t0)
        x, y, w, h = nodes[id(leaf_nodes[rid])]
        m.Add(x == fx)
        m.Add(y == fy)
        m.Add(w == fw)
        m.Add(h == fh)

    m.Minimize(sum(objective_terms))
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = deterministic_time
    solver.parameters.max_time_in_seconds = max_time
    status = solver.Solve(m)
    name = solver.StatusName(status)
    res = SizingResult(name, wall_time=time.perf_counter() - t0)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        res.objective = solver.ObjectiveValue()
        for rid, leaf in leaf_nodes.items():
            x, y, w, h = nodes[id(leaf)]
            res.rects[rid] = (solver.Value(x), solver.Value(y), solver.Value(w), solver.Value(h))
    return res
