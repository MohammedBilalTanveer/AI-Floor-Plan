"""Coarse free-placement proposer (spox-style): a CP-SAT model places the rooms of one floor anywhere on a coarse grid
with ``AddNoOverlap2D`` and full coverage (the rooms tile the footprint exactly), with doors only between rooms that may
open into each other and every room reachable from the root (the entrance on the road for the ground floor, the
staircase upstairs). On the floors above the ground the staircase stands in the cells the ground floor gave it (a fixed
rectangle the other rooms are placed around). Its solutions are turned into slicing trees (a solution that cannot be cut
with full-width and full-depth lines, a pinwheel, is dropped) which the generator then sizes, validates and grades like
any other arrangement.

Opt-in only: nothing in the default search calls this module (``LayoutGenerator(..., free_place=True)``).

Local road frame as everywhere: ``x`` along the road from the left, ``y`` from the road (front, ``y == 0``) to the rear.
"""
from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.domain.catalog import HUB_TYPES, access_from
from app.domain.footprint import landing_entry, may_enter
from app.domain.plan import WallSpec
from app.planning.tree import Leaf, Node, canonical_signature, leaves, split
from app.schemas.requirements import RoomInstance

FAMILY = "free-place"
CELL_MM = 600  # one grid cell
EXACT_CELL_MM = 150  # ... and in the exact mode (a narrow floor: the stair and the rooms beside it fit by centimetres)
EXACT_BATH_M2 = 8.0
EXACT_GROUND_SOLVES = 4
EXACT_UPPER_SOLVES = 3
EXACT_DET_TIME = 1.5
EXACT_WALL_TIME = 2.5
EXACT_RETRIES = 3  # solves that run out of time without a verdict before the search gives up
MAX_CELLS = 26  # the grid is coarser when the footprint is longer than this many cells
MAX_ROOMS = 13  # rooms (passage included) the model takes; more are not proposed
UNSUPPORTED = frozenset({"lift", "void", "shaft", "terrace"})
SOLVES = 12  # solutions asked for in all (each differs from the ones before in at least one room's zone)
SOLVE_DET_TIME = 2.0  # deterministic solver time per solution
SOLVE_WALL_TIME = 3.0  # safety stop per solution, seconds
MAX_VARIANTS = 12  # slicing trees returned
GROUND_SOLVES = {1: SOLVES, 2: 8, 3: 6}  # ... for a ground floor with this many floors in all (each solution is a staircase position the floors above are then placed round)
UPPER_SOLVES = 3  # solutions asked for on a floor above the ground, per staircase position
UPPER_DET_TIME = 0.4
UPPER_WALL_TIME = 1.6
MAX_FLOORS = 3  # ground floor + two upper floors
AREA_SAFETY = 1.1  # minimum areas on the grid are a little generous: the sizer takes the walls off the cells
BATH_CAP_CELLS = 24  # a bathroom never needs more than this (8 m2 at 0.6 m cells)
PASSAGE_MAX_SHORT = 3  # cells
PASSAGE_MAX_CLEAR_MM = 1500.0  # (exact mode) the widest a passage is made
V_SCALE = 100  # objective: weight x fit x V_SCALE
AREA_SCALE = 500  # objective: a whole target area short costs AREA_SCALE x under_weight x priority
DOOR_COST = 5  # per parent link used
CENTRE_COST = 150
PASSAGE_COST = 60  # a passage takes floor area: only when the rooms need it
FREE_PLACE_SHARE = 0.7  # of the time left, the most the proposer may take (the sizing of its trees needs the rest)
GROUND_SHARE = {1: FREE_PLACE_SHARE, 2: 0.5, 3: 0.4}  # ... for a ground floor with this many floors in all (the floors above need the rest)
UPPER_SHARE = 0.4  # of the time left, the most one floor above the ground, at one staircase position, may take
PRIORITY = {"high": 1.6, "medium": 1.0, "low": 0.6}


@dataclass
class Proposal:
    cells: dict[str, tuple[int, int, int, int]]  # room id -> (x, y, w, h) in grid cells
    tree: Node | None  # its slicing tree (None: a pinwheel)
    objective: float
    seconds: float


@dataclass
class Report:
    """What one call did (for the proof scripts and the job's diagnostics)."""
    grid: tuple[int, int, int] = (0, 0, CELL_MM)
    solves: int = 0
    infeasible: bool = False
    solutions: int = 0
    guillotine: int = 0
    seconds: float = 0.0
    proposals: list[Proposal] = field(default_factory=list)


def _cell_mm(fp_w_mm: float, fp_d_mm: float) -> int:
    """0.6 m cells, coarser (a whole number of 100 mm) when the footprint is longer than MAX_CELLS of them."""
    longest = max(fp_w_mm, fp_d_mm)
    if longest / CELL_MM <= MAX_CELLS:
        return CELL_MM
    return int(math.ceil(longest / MAX_CELLS / 100.0) * 100)


def slicing_tree(cells: dict[str, tuple[int, int, int, int]], W: int, D: int) -> Node | None:
    """The slicing tree of a tiling, or None when some region has no full cut (a pinwheel). A split takes every full
    cut of its region at once, so the tree is flat per axis."""
    def rec(ids: list[str], x0: int, y0: int, x1: int, y1: int) -> Node | None:
        if len(ids) == 1:
            return Leaf(ids[0])
        for axis in ("u", "v"):
            pos = 0 if axis == "u" else 1
            size = 2 + pos
            lo, hi = (x0, x1) if axis == "u" else (y0, y1)
            cuts = sorted({cells[i][pos] for i in ids if lo < cells[i][pos] < hi
                           and all(cells[q][pos] + cells[q][size] <= cells[i][pos] or cells[q][pos] >= cells[i][pos]
                                   for q in ids)})
            if not cuts:
                continue
            edges = [lo, *cuts, hi]
            kids: list[Node] = []
            for a, b in zip(edges, edges[1:]):
                group = [i for i in ids if a <= cells[i][pos] < b]
                if not group:
                    return None
                sub = rec(group, *((a, y0, b, y1) if axis == "u" else (x0, a, x1, b)))
                if sub is None:
                    return None
                kids.append(sub)
            return split(axis, kids)  # type: ignore[arg-type]
        return None
    return rec(sorted(cells), 0, 0, W, D)


def _allowed(r: RoomInstance, rooms: list[RoomInstance], level: int = 0) -> set[str]:
    """The rooms ``r`` may be entered from (the rule ``topology.access_requirements`` applies: upstairs the halls also
    open off the staircase)."""
    kitchen_ids = {x.id for x in rooms if x.type == "kitchen"}
    if r.attached_to:
        allowed = {r.attached_to}
    elif r.type == "utility" and kitchen_ids:
        allowed = kitchen_ids | {x.id for x in rooms if x.type in ("passage", "dining")}
    elif r.type in HUB_TYPES:
        allowed = {x.id for x in rooms if x.type in HUB_TYPES and x.id != r.id}
        if level != 0:
            allowed |= {x.id for x in rooms if x.type == "staircase"}
    else:
        types = set(access_from(r.type, r.id))
        allowed = {x.id for x in rooms if x.type in types and x.id != r.id}
    by_id = {x.id: x for x in rooms}
    landing = level > 0 and landing_entry(rooms)  # a floor whose homes open off the stair landing (no stair lobby)
    return {x for x in allowed if may_enter(by_id[x].unit, by_id[x].type, r.unit, r.type, HUB_TYPES, landing)}


def stilt_floor(rooms: list[RoomInstance]) -> bool:
    """An open stilt floor behind the plot gate: parking and the staircase only (no hall, no lobby): the staircase is
    entered from the parking in front of it, at the back of the plot."""
    types = {r.type for r in rooms}
    return types == {"parking", "staircase"} and sum(1 for r in rooms if r.type == "staircase") == 1


def supported(rooms: list[RoomInstance]) -> bool:
    return (not any(r.type in UNSUPPORTED for r in rooms) and 3 <= len(rooms) <= MAX_ROOMS - 1
            and (any(r.type in HUB_TYPES for r in rooms) or stilt_floor(rooms)))


def propose(rooms: list[RoomInstance], entrance: RoomInstance | None, passage: RoomInstance, fp_w_mm: float,
            fp_d_mm: float, wall: WallSpec, zs, rules: dict, deadline: float | None = None,
            solves: int | None = None, det_time: float | None = None, level: int = 0,
            fixed: dict[str, tuple[int, int, int, int]] | None = None, wall_time: float | None = None,
            grid_mm: float | None = None) -> Report:
    """Place ``rooms`` (plus the planner's optional ``passage``) on the footprint; up to ``solves`` distinct solutions,
    best first. ``entrance``: the room everything is entered through (the ground floor's way in, on the road; upstairs
    the staircase). ``fixed``: rooms already in their cells, ``{room id: (x, y, w, h)}`` (the staircase upstairs). ``zs``: ``topology.ZoneSeeds`` (world zones of the grid thirds); ``rules``: ``{"rule_of": f(room) ->
    rule | None, "entrance": rule | None, "centre": rule | None}`` from the Vastu profile. Deterministic: one worker,
    fixed seeds, deterministic solver time (the wall time per solution is only a safety stop). ``grid_mm``: the
    sizer's grid; given, the cells are about 150 mm (a whole number of grid units) and every room's clear size is
    worked out as the sizer will (the outside walls on the sides on the footprint's edge, half an inner wall elsewhere)
    instead of the coarse estimate: for floors too narrow for a coarse grid."""
    t0 = time.monotonic()
    solves = SOLVES if solves is None else solves
    det_time = SOLVE_DET_TIME if det_time is None else det_time
    wall_time = SOLVE_WALL_TIME if wall_time is None else wall_time
    rep = Report()
    fixed = fixed or {}
    if entrance is None or not supported(rooms):
        return rep
    exact = grid_mm is not None
    SC = 10 if exact else 1  # (objective weights: finer cells need finer integer weights)
    c = max(1, round(EXACT_CELL_MM / grid_mm)) * grid_mm if exact else _cell_mm(fp_w_mm, fp_d_mm)
    W, D = max(1, round(fp_w_mm / c)), max(1, round(fp_d_mm / c))
    rep.grid = (W, D, c)
    if any(i not in {r.id for r in rooms} for i in fixed):
        return rep
    items = list(rooms) + [passage]
    n = len(items)
    pidx = n - 1
    ids = [r.id for r in items]
    index = {rid: i for i, rid in enumerate(ids)}
    m = cp_model.CpModel()

    def cells(mm: float, extra: float = 0.0) -> int:
        return max(1, int(math.ceil((mm + extra) / c - 1e-9)))

    X, Y, Wd, Hd, A, EX, EY = [], [], [], [], [], [], []
    ivx, ivy = [], []
    pres = [None] * n
    pres[pidx] = m.NewBoolVar("pass_used")
    k_units = max(1, round(c / grid_mm)) if exact else 0
    ext_mm, int_mm = wall.exterior_mm, wall.interior_mm

    def inset_units(a_edge: bool, b_edge: bool, edge: float) -> int:
        """The sizer's wall allowance across a room (grid units, rounded up) for the sides on the footprint's edge
        (``edge``: the wall there, none for an open parking bay)."""
        return int(math.ceil(((edge if a_edge else int_mm / 2) + (edge if b_edge else int_mm / 2)) / grid_mm - 1e-9))

    def clear_size(i: int, lo, size, total: int, name: str, edge: float):
        """Exact mode: a room's clear size along one axis in grid units, ``k * size - walls`` (walls: the outside wall on
        a side on the footprint's edge, half an inner wall on the others)."""
        e0, e1 = m.NewBoolVar(f"e0{name}{i}"), m.NewBoolVar(f"e1{name}{i}")
        m.Add(lo == 0).OnlyEnforceIf(e0)
        m.Add(lo >= 1).OnlyEnforceIf(e0.Not())
        m.Add(lo + size == total).OnlyEnforceIf(e1)
        m.Add(lo + size <= total - 1).OnlyEnforceIf(e1.Not())
        both = m.NewBoolVar(f"e01{name}{i}")
        m.AddBoolAnd([e0, e1]).OnlyEnforceIf(both)
        m.AddBoolOr([e0.Not(), e1.Not()]).OnlyEnforceIf(both.Not())
        u = {(a, b): inset_units(a, b, edge) for a in (False, True) for b in (False, True)}
        ins = (u[False, False] + (u[True, False] - u[False, False]) * e0 + (u[False, True] - u[False, False]) * e1
               + (u[True, True] - u[True, False] - u[False, True] + u[False, False]) * both)
        cl = m.NewIntVar(-200, W * k_units + D * k_units, f"cl{name}{i}")
        m.Add(cl == k_units * size - ins)
        return cl

    for i, r in enumerate(items):
        s = r.spec
        smin = cells(s.min_short_mm, wall.interior_mm)
        lmin = max(smin, cells(s.min_long_mm, wall.interior_mm))
        amin = max(smin * smin, int(math.ceil(s.min_area_m2 * 1e6 * AREA_SAFETY / c ** 2)))
        x, y = m.NewIntVar(0, W, f"x{i}"), m.NewIntVar(0, D, f"y{i}")
        w, h = m.NewIntVar(0, W, f"w{i}"), m.NewIntVar(0, D, f"h{i}")
        if r.id in fixed:
            for var, val in zip((x, y, w, h), fixed[r.id]):
                m.Add(var == val)
        a = m.NewIntVar(0, W * D, f"a{i}")
        m.AddMultiplicationEquality(a, [w, h])
        ex, ey = m.NewIntVar(0, W, f"ex{i}"), m.NewIntVar(0, D, f"ey{i}")
        m.Add(ex == x + w)
        m.Add(ey == y + h)
        EX.append(ex), EY.append(ey)
        on = pres[i]
        if i == pidx:
            for v in (w, h, x, y):
                m.Add(v == 0).OnlyEnforceIf(on.Not())
            enf = [on]
            m.Add(w >= 2).OnlyEnforceIf(on)
            m.Add(h >= 2).OnlyEnforceIf(on)
            short = m.NewIntVar(0, max(W, D), "pshort")
            m.AddMinEquality(short, [w, h])
            m.Add(short <= (cells(PASSAGE_MAX_CLEAR_MM, wall.interior_mm) if exact else PASSAGE_MAX_SHORT)).OnlyEnforceIf(on)
            ivx.append(m.NewOptionalIntervalVar(x, w, ex, on, f"ix{i}"))
            ivy.append(m.NewOptionalIntervalVar(y, h, ey, on, f"iy{i}"))
        else:
            enf = []
            ivx.append(m.NewIntervalVar(x, w, ex, f"ix{i}"))
            ivy.append(m.NewIntervalVar(y, h, ey, f"iy{i}"))
            if r.id in fixed:  # (the cells the ground floor's staircase has: whatever size they are)
                X.append(x), Y.append(y), Wd.append(w), Hd.append(h), A.append(a)
                continue
        if exact:
            # the sizer's own limits, on the room's clear size (grid units)
            ms_u = int(math.ceil(s.min_short_mm / grid_mm - 1e-9))
            ml_u = int(math.ceil(s.min_long_mm / grid_mm - 1e-9))
            edge = 0.0 if r.type == "parking" else ext_mm
            cw, ch = clear_size(i, x, w, W, "w", edge), clear_size(i, y, h, D, "h", edge)
            g2 = grid_mm * grid_mm
            ca = m.NewIntVar(-W * D * k_units * k_units, W * D * k_units * k_units * 4, f"ca{i}")
            cwp, chp = m.NewIntVar(0, W * k_units, f"cwp{i}"), m.NewIntVar(0, D * k_units, f"chp{i}")
            if enf:
                m.Add(cwp == cw).OnlyEnforceIf(on)
                m.Add(chp == ch).OnlyEnforceIf(on)
                m.Add(cwp == 0).OnlyEnforceIf(on.Not())
                m.Add(chp == 0).OnlyEnforceIf(on.Not())
            else:
                m.Add(cwp == cw)
                m.Add(chp == ch)
            m.AddMultiplicationEquality(ca, [cwp, chp])
            lng = m.NewIntVar(0, max(W * k_units, D * k_units), f"long{i}")
            m.AddMaxEquality(lng, [cwp, chp])
            for con in (m.Add(cwp >= ms_u), m.Add(chp >= ms_u), m.Add(lng >= ml_u),
                        m.Add(ca >= int(math.ceil(s.min_area_m2 * 1e6 / g2 - 1e-9))),
                        m.Add(100 * cwp <= int(round(s.max_aspect * 100)) * chp),
                        m.Add(100 * chp <= int(round(s.max_aspect * 100)) * cwp)):
                if enf:
                    con.OnlyEnforceIf(enf)
            if r.type == "bathroom":
                m.Add(ca <= int(EXACT_BATH_M2 * 1e6 / g2))
            X.append(x), Y.append(y), Wd.append(w), Hd.append(h), A.append(a)
            continue
        if i != pidx:
            m.Add(w >= smin)
            m.Add(h >= smin)
            lng = m.NewIntVar(0, max(W, D), f"long{i}")
            m.AddMaxEquality(lng, [w, h])
            m.Add(lng >= lmin)
        asp = int(round(s.max_aspect * 10))
        (m.Add(10 * w <= asp * h).OnlyEnforceIf(enf) if enf else m.Add(10 * w <= asp * h))
        (m.Add(10 * h <= asp * w).OnlyEnforceIf(enf) if enf else m.Add(10 * h <= asp * w))
        (m.Add(a >= amin).OnlyEnforceIf(enf) if enf else m.Add(a >= amin))
        if r.type == "bathroom":
            m.Add(a <= BATH_CAP_CELLS)
        X.append(x), Y.append(y), Wd.append(w), Hd.append(h), A.append(a)
    m.AddNoOverlap2D(ivx, ivy)
    m.Add(sum(A) == W * D)

    stilt = stilt_floor(rooms) and level == 0
    first_park = next((i for i, r in enumerate(items[:-1]) if r.type == "parking"), -1)
    # structure: hard-exterior rooms touch an open side; the entrance room and the parking are on the road
    for i, r in enumerate(items[:-1]):
        if r.spec.exterior == "hard":
            sides = []
            for name, expr, val in (("l", X[i], 0), ("r", X[i] + Wd[i], W), ("f", Y[i], 0), ("b", Y[i] + Hd[i], D)):
                b = m.NewBoolVar(f"ext{i}{name}")
                m.Add(expr == val).OnlyEnforceIf(b)
                sides.append(b)
            m.AddBoolOr(sides)
        if r.type == "parking" and not (stilt and i != first_park):
            m.Add(Y[i] == 0)  # (the bay in front; a stilt floor's second bay may stand beside the stair at the back)
        elif r.id == entrance.id and level == 0 and not stilt:
            m.Add(Y[i] == 0)

    # doors: a link between two rooms is a shared boundary of at least L cells; every room but the entrance picks one
    # allowed room as its parent, and ranks fall toward the entrance, so every room can be walked to from the door
    adj: dict[tuple[int, int], cp_model.IntVar] = {}
    overlap: dict[tuple[int, int], int] = {}
    from app.planning.topology import door_overlap_mm
    for i, r in enumerate(items):
        if r.id == entrance.id or (r.type == "parking"):
            continue
        for j_id in sorted(_allowed(r, items, level)):
            j = index[j_id]
            key = (min(i, j), max(i, j))
            need = max(2, int(round(door_overlap_mm(r.type, wall) / c)))
            overlap[key] = max(overlap.get(key, 0), need)
    stilt_keys = []
    if stilt:  # the staircase is entered from a bay of the parking it stands against (the door in the wall between)
        sidx = index[entrance.id]
        for j, r in enumerate(items[:-1]):
            if j == first_park:  # (the bay on the road: the porch the staircase's door opens from)
                key = (min(sidx, j), max(sidx, j))
                overlap[key] = max(2, int(math.ceil(1000.0 / c)))
                stilt_keys.append(key)
    for (i, j), ov in sorted(overlap.items()):
        dirs = []
        for k, (a, b) in enumerate(((i, j), (j, i))):
            d = m.NewBoolVar(f"hd{i}_{j}_{k}")  # a stands left of b
            m.Add(X[a] + Wd[a] == X[b]).OnlyEnforceIf(d)
            m.Add(Y[a] + ov <= Y[b] + Hd[b]).OnlyEnforceIf(d)
            m.Add(Y[b] + ov <= Y[a] + Hd[a]).OnlyEnforceIf(d)
            dirs.append(d)
            e = m.NewBoolVar(f"vd{i}_{j}_{k}")  # a stands in front of b
            m.Add(Y[a] + Hd[a] == Y[b]).OnlyEnforceIf(e)
            m.Add(X[a] + ov <= X[b] + Wd[b]).OnlyEnforceIf(e)
            m.Add(X[b] + ov <= X[a] + Wd[a]).OnlyEnforceIf(e)
            dirs.append(e)
        link = m.NewBoolVar(f"adj{i}_{j}")
        m.AddBoolOr(dirs).OnlyEnforceIf(link)
        for p in (i, j):
            if pres[p] is not None:
                m.AddImplication(link, pres[p])
        adj[i, j] = link
    if stilt:
        m.AddBoolOr([adj[k] for k in stilt_keys])
        m.Add(pres[pidx] == 0)
    pass_use: list = []
    rank = [m.NewIntVar(0, n, f"rank{i}") for i in range(n)]
    root = index[entrance.id]
    m.Add(rank[root] == 0)
    door_terms = []
    for i, r in enumerate(items):
        if r.id == entrance.id or r.type == "parking" or (stilt and i == pidx):
            continue
        opts = []
        for j_id in sorted(_allowed(r, items, level)):
            j = index[j_id]
            par = m.NewBoolVar(f"par{i}_{j}")
            if j == pidx:
                pass_use.append(par)
            m.AddImplication(par, adj[min(i, j), max(i, j)])
            m.Add(rank[i] >= rank[j] + 1).OnlyEnforceIf(par)
            opts.append(par)
            door_terms.append(-DOOR_COST * SC * par)
        if not opts:
            return rep  # no room it may be entered from: no arrangement
        if i == pidx:
            m.Add(sum(opts) == 1).OnlyEnforceIf(pres[i])
            m.Add(sum(opts) == 0).OnlyEnforceIf(pres[i].Not())
        else:
            m.AddExactlyOne(opts)
    # a passage nothing opens off is no use: when it is placed, at least two rooms are entered from it
    if pass_use:
        m.Add(sum(pass_use) >= 2).OnlyEnforceIf(pres[pidx])
    else:
        m.Add(pres[pidx] == 0)

    # Vastu: the zone (third of the footprint each way) of every room's centre, graded as the rules grade it
    colv, rowv, zv = [], [], []
    for i in range(n):
        cx2 = m.NewIntVar(0, 2 * W, f"cx{i}")
        cy2 = m.NewIntVar(0, 2 * D, f"cy{i}")
        m.Add(cx2 == 2 * X[i] + Wd[i])
        m.Add(cy2 == 2 * Y[i] + Hd[i])
        cl = [m.NewBoolVar(f"c{i}_{k}") for k in range(3)]
        rw = [m.NewBoolVar(f"r{i}_{k}") for k in range(3)]
        m.AddExactlyOne(cl)
        m.AddExactlyOne(rw)
        for ctr, tot, bs in ((cx2, W, cl), (cy2, D, rw)):
            m.Add(3 * ctr <= 2 * tot - 1).OnlyEnforceIf(bs[0])
            m.Add(3 * ctr >= 2 * tot).OnlyEnforceIf(bs[1])
            m.Add(3 * ctr <= 4 * tot - 1).OnlyEnforceIf(bs[1])
            m.Add(3 * ctr >= 4 * tot).OnlyEnforceIf(bs[2])
        z = {}
        for a in range(3):
            for b in range(3):
                v = m.NewBoolVar(f"z{i}_{a}{b}")
                m.AddBoolAnd([cl[a], rw[b]]).OnlyEnforceIf(v)
                m.AddBoolOr([cl[a].Not(), rw[b].Not()]).OnlyEnforceIf(v.Not())
                z[a, b] = v
        colv.append(cl), rowv.append(rw), zv.append(z)
    sides, poss = ("left", "mid", "right"), ("front", "mid", "rear")
    terms = list(door_terms)
    blocked = set(rules["centre"].get("blocked_types", [])) if rules.get("centre") else set()
    for i, r in enumerate(items[:-1]):
        rule = rules["rule_of"](r)
        if rule is not None:
            for a in range(3):
                for b in range(3):
                    k = int(round(SC * V_SCALE * rule["weight"] * zs.fit(rule, zs.zone(sides[a], poss[b]))))
                    if k:
                        terms.append(k * zv[i][a, b])
        if r.id == entrance.id and level == 0 and rules.get("entrance") and not stilt:
            ent = rules["entrance"]
            for a in range(3):
                k = int(round(SC * V_SCALE * ent["weight"] * zs.fit(ent, zs.zone(sides[a], "front"))))
                if k:
                    terms.append(k * colv[i][a])
        if r.type in blocked and rules.get("centre"):
            terms.append(-int(round(SC * V_SCALE * rules["centre"]["weight"])) * zv[i][1, 1])
    # areas: every room near its target, short costs more than long
    for i, r in enumerate(items):
        s = r.spec
        tgt = max(1, int(round(s.target_area_m2 * 1e6 / c ** 2)))
        under = m.NewIntVar(0, W * D, f"under{i}")
        over = m.NewIntVar(0, W * D, f"over{i}")
        if i == pidx:
            m.Add(under == 0)
            m.Add(over >= A[i] - tgt)
        else:
            m.Add(under >= tgt - A[i])
            m.Add(over >= A[i] - tgt)
        pw = PRIORITY.get(s.priority, 1.0)
        cu = int(round(SC * AREA_SCALE * _under_weight(r) * pw / tgt))
        co = int(round(SC * AREA_SCALE * _over_weight(r) / tgt))
        terms.append(-cu * under)
        terms.append(-co * over)
    terms.append(-PASSAGE_COST * SC * pres[pidx])
    m.Maximize(sum(terms))

    gave_up = 0
    for k in range(solves):
        if deadline is not None and time.monotonic() >= deadline:
            break
        s = cp_model.CpSolver()
        s.parameters.num_workers = 1
        s.parameters.random_seed = 1 + k
        s.parameters.max_deterministic_time = det_time
        left = wall_time if deadline is None else min(wall_time, max(0.2, deadline - time.monotonic()))
        left = max(left, 0.2)
        s.parameters.max_time_in_seconds = left
        t1 = time.monotonic()
        status = s.Solve(m)
        rep.solves += 1
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            if exact and status == cp_model.UNKNOWN and gave_up < EXACT_RETRIES:
                # not proved infeasible, only not solved in time (the fine cells make some searches slow): another seed,
                # given a little longer
                gave_up += 1
                det_time, wall_time = det_time * 1.6, wall_time * 1.6
                continue
            if k == 0 or gave_up:
                rep.infeasible = status == cp_model.INFEASIBLE and not rep.solutions
            break
        rep.solutions += 1
        sol = {ids[i]: (s.Value(X[i]), s.Value(Y[i]), s.Value(Wd[i]), s.Value(Hd[i]))
               for i in range(n) if i != pidx or s.Value(pres[pidx])}
        tree = slicing_tree(sol, W, D)
        if tree is not None:
            rep.guillotine += 1
        rep.proposals.append(Proposal(sol, tree, s.ObjectiveValue(), time.monotonic() - t1))
        # a later solution puts at least one room in another zone
        same = []
        for i in range(n):
            a = next(a for a in range(3) if s.Value(colv[i][a]))
            b = next(b for b in range(3) if s.Value(rowv[i][b]))
            same.append(zv[i][a, b])
        m.Add(sum(same) <= n - 1)
    rep.seconds = time.monotonic() - t0
    return rep


def _under_weight(r: RoomInstance) -> float:
    from app.domain.catalog import CATALOG
    return CATALOG[r.type].under_weight if r.type in CATALOG else 2.0


def _over_weight(r: RoomInstance) -> float:
    from app.domain.catalog import CATALOG
    return CATALOG[r.type].over_weight if r.type in CATALOG else 1.0


def fixed_cells(gen, fixed: dict[str, tuple[int, int, int, int]], c: int, W: int, D: int) -> dict[str, tuple[int, int, int, int]]:
    """The generator's pinned rectangles (grid units of its sizer, final frame) on the proposer's cells: a rectangle
    that touches a footprint side keeps touching it, one that does not stays off it (the sizer's ``_pinned_mismatch``
    asks for exactly the same contact)."""
    g = gen.grid
    out = {}
    for rid, (x, y, w, h) in fixed.items():
        cell = []
        for lo, size, total_g, total_c in ((x, w, gen.W, W), (y, h, gen.D, D)):
            a = 0 if lo == 0 else max(1, round(lo * g / c))
            b = total_c if lo + size == total_g else min(total_c - 1, round((lo + size) * g / c))
            b = max(b, a + 1)
            cell += [a, b - a]
        out[rid] = (cell[0], cell[2], cell[1], cell[3])
    return out


def free_place_variants(gen, rooms: list[RoomInstance], level: int, deadline: float | None = None,
                        solves: int | None = None, fixed: dict[str, tuple[int, int, int, int]] | None = None,
                        det_time: float | None = None, wall_time: float | None = None) -> tuple[list, Report]:
    """The slicing trees of the proposer's solutions for the floor ``rooms`` of ``gen`` (a ``LayoutGenerator``) as
    ``LayoutVariant`` (family ``free-place``, ``alternative=True``), best first, with the report of the call. The ground
    floor is entered from the road; a floor above it (``level`` > 0) from its staircase, which stands where ``fixed`` puts
    it (the generator's pinned rectangle, grid units of its sizer)."""
    from app.planning import topology as T
    from app.rules.vastu import load_profile, rule_targets

    if gen.entry_side != "front" or (level != 0 and not fixed):
        return [], Report()
    prefs = gen.req.preferences
    prof = load_profile(prefs.vastu_profile if prefs.vastu_enabled else "vastu-common")
    rmap = {r.id: r for r in rooms}
    zs = T.ZoneSeeds(gen.frame.world_direction("front"), gen.frame.world_direction("left"), prof["profile_id"], rmap)
    vrules = [r for r in prof["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
    use_vastu = prefs.vastu_enabled

    def rule_of(r: RoomInstance):
        return next((x for x in vrules if rule_targets(x, r.type, r.is_master)), None) if use_vastu else None
    rules = {"rule_of": rule_of,
             "entrance": next((r for r in prof["rules"] if r["applies_to"] == "main_entrance"), None) if use_vastu else None,
             "centre": next((r for r in prof["rules"] if r["applies_to"] == "centre"), None) if use_vastu else None}
    passage = T.auto_room(level, "passage", "Passage", T.floor_unit(rooms))
    root = T.entrance_room(rooms) if level == 0 else next((r for r in rooms if r.type == "staircase"), None)
    cells = None
    exact = exact_mode(gen)
    if exact:  # (the fine cells make each solution slower: fewer, and sooner given up)
        solves = min(SOLVES if solves is None else solves, EXACT_GROUND_SOLVES if level == 0 else EXACT_UPPER_SOLVES)
        det_time = min(SOLVE_DET_TIME if det_time is None else det_time, EXACT_DET_TIME)
        wall_time = min(SOLVE_WALL_TIME if wall_time is None else wall_time, EXACT_WALL_TIME)
    if fixed:
        cmm = (max(1, round(EXACT_CELL_MM / gen.grid)) * gen.grid) if exact else _cell_mm(gen.wfp, gen.dfp)
        cells = fixed_cells(gen, fixed, cmm, max(1, round(gen.wfp / cmm)), max(1, round(gen.dfp / cmm)))
    rep = propose(rooms, root, passage, gen.wfp, gen.dfp, gen.wall, zs, rules, deadline, solves, det_time, level, cells,
                  wall_time, gen.grid if exact else None)
    # (family names the sizer reads: a stilt floor's stair stands behind the car; on a narrow floor the stair beside its lobby
    # may run front to back, as the proposer placed it. ``narrow_free`` and the job give the plans the name FAMILY back.)
    family = T.STILT_PORCH if stilt_floor(rooms) and level == 0 else (T.REAR_CORE if exact else FAMILY)
    out, seen = [], set()
    for p in sorted(rep.proposals, key=lambda p: -p.objective):
        if p.tree is None:
            continue
        sig = canonical_signature(p.tree)
        if sig in seen:
            continue
        seen.add(sig)
        out.append(T.LayoutVariant(p.tree, family,
                                   [passage] if passage.id in leaves(p.tree) else [], alternative=True))
        if len(out) >= MAX_VARIANTS:
            break
    return out, rep


NARROW_NOTE_ID = "free_narrow"  # the assumption a narrow-plot fallback's requirements carry (see services/narrow_free.py)


def exact_mode(gen) -> bool:
    """Whether the proposer works with the sizer's exact clear sizes (fine cells): the narrow-plot fallback."""
    return any(a.id == NARROW_NOTE_ID for a in gen.req.assumptions)


def free_place_unsupported(gen) -> str | None:
    """Why free placement cannot plan this brief (None when it can): a home, or separate homes one to a floor, on a plain
    rectangular plot, up to a ground floor and two floors above it, a home floor on the ground, the main door on the road."""
    req = gen.req
    if req.house_type == "twin" or req.apartment is not None or gen.cuts or gen.wings:
        return "Free placement plans a house on a plain rectangular plot; this brief is a different kind of building."
    if gen.lowest < 0 or gen.entry_side != "front" or any(
            f.use != "home" and not (f.level == 0 and f.use == "parking" and stilt_floor(list(f.rooms))) for f in req.floors):
        return "Free placement plans a house on the plot with a home or an open stilt parking floor on the ground; this brief has a basement or another kind of floor."
    floors = [f for f in req.floors if f.level >= 0]
    if len(floors) > MAX_FLOORS:
        return (f"Free placement plans a ground floor and up to {MAX_FLOORS - 1} floors above it; this brief has "
                f"{len(floors) - 1}.")
    if gen.has_lift:
        return "Free placement does not handle a lift."
    for f in floors:
        rooms = list(f.rooms)
        if not supported(rooms):
            return "Free placement does not handle this room list (an open terrace, a double-height room or too many rooms)."
        if len(floors) > 1 and sum(1 for r in rooms if r.type == "staircase") != 1:
            return "Free placement needs one staircase on every floor."
        if f.level == 0 and not stilt_floor(rooms) and any(r.type == "staircase" and r.unit == "common" for r in rooms) and not any(
                r.type == "lobby" and r.unit == "common" for r in rooms):
            return "Free placement does not handle a ground floor whose staircase has no entrance lobby."
    return None
