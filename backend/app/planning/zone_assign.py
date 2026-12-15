"""A geometry-aware Vastu-zone family: a small CP-SAT model puts every room group in one of the nine zones of the
house, knowing how wide each column and how deep each row can be, and the best few assignments become row and column
arrangements the sizer then lays out.

The older ``vastu-grid`` family (``topology._vastu_grid_family``) assigns greedily (heaviest rule first, best free
zone) and never checks that what it stacks in a column fits the column's width or depth, so on a narrow plot its
arrangements are mostly unbuildable. Here the column widths and row depths are decision variables (sum = the
footprint), so an assignment is only proposed when its rooms can fit.

Local road frame as everywhere: cell ``(pos, side)`` with ``pos`` front / mid / rear (road side first) and ``side``
left / mid / right as seen from the road; ``ZoneSeeds.zone`` turns a cell into the world zone.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.domain.plan import WallSpec
from app.planning.tree import Leaf, Node, canonical_signature, leaves, split
from app.schemas.requirements import RoomInstance

ZONE_ASSIGN_MAX = 12  # arrangements of this family solved on top of the usual ones
ZONE_KEEP = 4  # distinct assignments kept per passage mode (no-good cuts)
ZONE_MAX_ITEMS = 12  # floors with more groups are skipped
UNIT_MM = 100  # column widths and row depths are whole multiples of this
SOLVE_DET_TIME = 0.2  # deterministic solver time per assignment (a few ms for these models)
SOLVE_WALL_TIME = 2.0  # safety stop
SCALE = 10  # objective: weight * fit * SCALE
EXTRA_NONSMALL_COST = 10  # per room beyond the first sharing a zone
EXTRA_SMALL_COST = 3
CENTRE_COST = 25  # a bath / stair / kitchen in the middle cell (the Brahmasthan rule)
KITCHEN_DINING_BONUS = 12
PASSAGE_COST = 6  # a passage costs floor area: only when the rooms need it
FAMILY = "vastu-zones"
AREA_SAFETY = 115  # percent: rooms rarely fit their minimum areas exactly (aspect limits, doors)
WALL_UNITS = 2  # the walls the aspect limits do not count, per dimension (UNIT_MM units)
_DEBUG = False
ZONE_FAMILY_ENABLED = True  # the family is tried on a home's ground floor (see ``zone_assign_family``)
_CACHE: dict = {}


@dataclass
class Item:
    key: str  # id of the first room (the grid-item key)
    tup: tuple  # (key, group or room id, rule, front only, small): the vastu-grid item shape
    hub: bool
    small: bool
    hard_exterior: bool
    front_only: bool
    rule: dict | None
    weight: float
    # (orientation, min width, min depth in UNIT_MM units, lowest and highest depth per 1000 of width: the aspect limits,
    #  rooms stacked along the depth: each costs a wall)
    opts: list[tuple[str, int, int, int, int, int]]
    area: int  # minimum area in UNIT_MM units squared
    centre_blocked: bool = False
    entry: bool = False
    rtype: str = ""
    optional: bool = False  # the planner's own passage: placed only when it earns its place


@dataclass
class Assignment:
    score: int
    axis: str  # "rows": the bands are rows (cells left to right); "cols": the bands are columns (cells front to rear)
    cells: dict[str, tuple[int, int]]  # item key -> (band, cell in band)
    orient: dict[str, str]
    nb: int  # bands in use
    cells_per_band: list[int]
    thickness: list[int]  # band thicknesses, mm (rows: depths, columns: widths)
    lengths: list[list[int]]  # cell lengths along the band, mm
    placed: dict[str, tuple[int, int]] = field(default_factory=dict)  # item key -> (min width, min depth) used, in mm


def _units(mm: float) -> int:
    return int(math.ceil(mm / UNIT_MM - 1e-9))


def build_items(rooms: list[RoomInstance], level: int, wall: WallSpec, seeds: tuple[str, str, str],
                entry_hub: str | None) -> tuple[list[Item], dict]:
    """Every group, hub and parking of the floor as a model item, plus context (zone seeds, entrance rule, centre
    rule). The tuples have the shape the vastu-grid builders use."""
    from app.planning import topology as T
    from app.rules.vastu import load_profile, rule_targets

    rmap = {r.id: r for r in rooms}
    zs = T.ZoneSeeds(*seeds, rmap)
    prof = load_profile(seeds[2])
    rules = [r for r in prof["rules"] if r["applies_to"] not in ("main_entrance", "centre")]
    entrance = next((r for r in prof["rules"] if r["applies_to"] == "main_entrance"), None)
    centre = next((r for r in prof["rules"] if r["applies_to"] == "centre"), None)
    blocked = set(centre.get("blocked_types", [])) if centre else set()
    grading = prof.get("grading", {})

    def rule_of(r: RoomInstance) -> dict | None:
        return next((x for x in rules if rule_targets(x, r.type, r.is_master)), None)

    allow = wall.exterior_mm + wall.interior_mm / 2
    interior = wall.interior_mm
    core = T.stair_lobby(rooms)
    items: list[Item] = []

    for g in T._groups(rooms, set(), wall):
        members = [rmap[i] for i in g.ids]
        first = members[0]
        front = level == 0 and g.kind == "lobbycore" and core is not None and entry_hub == core.id
        small = first.type in T.SMALL_TYPES and g.kind == "single"
        rule = rule_of(first)
        asp = [m.spec.max_aspect for m in members]
        if g.kind in ("bed", "kit"):  # stacked: the depths add up
            lo, hi = sum(1000 / a for a in asp), sum(1000 * a for a in asp)
        else:  # (stair cores: a lenient bound)
            lo, hi = min(1000 / a for a in asp), sum(1000 * a for a in asp)
        opts = [("v", _units(g.min_w), _units(g.min_depth), int(lo), int(hi), len(members) if g.kind in ("bed", "kit") else 1)]
        if g.kind == "bed":
            shorts = [m.spec.min_short_mm for m in members]
            # side by side: the widths add up, the depth is shared
            opts.append(("u", _units(sum(shorts) + allow + interior), _units(max(shorts) + interior),
                         int(1000 / sum(asp)), int(1000 / sum(1 / a for a in asp)), 1))
        area = sum(m.spec.min_area_m2 for m in members)
        items.append(Item(first.id, (first.id, g, rule, front, small), False, small,
                          any(m.spec.exterior == "hard" for m in members), front, rule,
                          rule["weight"] if rule else 0.5, opts, int(round(area * 1e6 / UNIT_MM ** 2)),
                          first.type in blocked, False, first.type))
    for r in rooms:
        if r.type == "parking":
            rule = rule_of(r)
            items.append(Item(r.id, (r.id, r.id, rule, level == 0, False), False, False, False, level == 0, rule,
                              rule["weight"] if rule else 0.5,
                              [("v", _units(r.spec.min_short_mm + interior), _units(r.spec.min_short_mm + interior),
                                int(1000 / r.spec.max_aspect), int(1000 * r.spec.max_aspect), 1)],
                              int(round(r.spec.min_area_m2 * 1e6 / UNIT_MM ** 2)), False, False, r.type))
    hubs = [r for r in rooms if r.type in T.HUB_TYPES and (core is None or r.id != core.id)]
    for h in hubs:
        is_entry = level == 0 and entry_hub == h.id
        rule = rule_of(h)
        w = _units(h.spec.min_short_mm + interior)
        items.append(Item(h.id, (h.id, h.id, rule if h.type == "living" else None, is_entry and h.type == "living", False),
                          True, False, False, is_entry and h.type == "living", rule,
                          rule["weight"] if rule else 0.5,
                          [("v", w, w, int(1000 / h.spec.max_aspect), int(1000 * h.spec.max_aspect), 1)],
                          int(round(h.spec.min_area_m2 * 1e6 / UNIT_MM ** 2)), False, is_entry, h.type))
    passage = T.auto_room(level, "passage", "Passage", T.floor_unit(rooms))
    pw = _units(passage.spec.min_short_mm + interior)
    items.append(Item(passage.id, (passage.id, passage.id, None, False, False), True, False, False, False, None, 0.5,
                      [("v", pw, pw, int(1000 / passage.spec.max_aspect), int(1000 * passage.spec.max_aspect), 1)], 0,
                      False, False, "passage", True))
    ctx = {"zs": zs, "entrance": entrance, "rmap": rmap, "grading": grading, "passage": passage}
    return items, ctx




# The house is read as bands of cells. ``axis="rows"``: bands are rows (front first), each split into cells left to right
# (every row its own number of cells; the rooms of a cell are stacked front to rear). ``axis="cols"``: bands are
# columns (left first), each split into cells front to rear (one room each). 1 to 3 bands, each 1 to 3 cells (4 in a
# column), every band and cell holding a room. The Vastu zones are the thirds of the footprint, so a cell's zones depend
# on how many bands and cells share the house: with two, the first covers its own third and half of the middle one. A
# cell's credit is the share-weighted mean of the zone fits (across and along).
SIDES = SIDE3 = ("left", "mid", "right")
POS = ("front", "mid", "rear")
Slot = tuple[int, int]  # (band, cell in band)


def _shares(n: int, k: int) -> tuple[float, float, float]:
    """The share of cell ``k`` of ``n`` equal cells that lies in each third of the footprint."""
    lo, hi = k / n, (k + 1) / n
    return tuple(max(0.0, min(hi, (a + 1) / 3) - max(lo, a / 3)) * n for a in range(3))  # type: ignore[return-value]


def _spread(n: int, k: int, labels: tuple) -> str:
    """Label of cell k of n along an axis (first / middle / last)."""
    first, mid, last = labels
    if n == 1:
        return mid
    return first if k == 0 else last if k == n - 1 else mid


def _cell_shares(axis: str, nb: int, m: int, c: Slot) -> tuple[tuple, tuple]:
    """(share across the house's width, share along its depth) of a cell: rows axis: the band gives the depth share and
    the cell the width share; columns axis: the other way round."""
    if axis == "rows":
        return _shares(m, c[1]), _shares(nb, c[0])
    return _shares(nb, c[0]), _shares(m, c[1])


def _cell_fit(zs, rule: dict, sw: tuple, sd: tuple) -> float:
    return sum(sw[a] * sd[b] * zs.fit(rule, zs.zone(SIDES[a], POS[b])) for a in range(3) for b in range(3) if sw[a] and sd[b])


def _entrance_fit(zs, rule: dict, sw: tuple) -> float:
    """The door goes anywhere along the hall's road-side wall: the best zone fit among the thirds that wall covers."""
    return max(zs.fit(rule, zs.zone(SIDES[a], "front")) for a in range(3) if sw[a])


def assign(items: list[Item], ctx: dict, fp_w_mm: float, fp_d_mm: float, wall: WallSpec, axis: str = "rows",
           keep: int = ZONE_KEEP, stair_factor: float = 1.0) -> list[Assignment]:
    """The ``keep`` best distinct assignments of the items to cells. Band thicknesses and cell lengths are variables,
    so a cell's rooms must fit. Deterministic: one worker, fixed seed, a deterministic time limit."""
    zs = ctx["zs"]
    W, D = int(fp_w_mm // UNIT_MM), int(fp_d_mm // UNIT_MM)
    L1, L2 = (D, W) if axis == "rows" else (W, D)  # across the bands, along them
    KMAX = 3 if axis == "rows" else 4
    n = len(items)
    m = cp_model.CpModel()
    ns = {nb: m.NewBoolVar(f"ns{nb}") for nb in (1, 2, 3)}
    m.AddExactlyOne(ns.values())
    mb = [{k: m.NewBoolVar(f"mb{b}_{k}") for k in range(1, KMAX + 1)} for b in range(3)]
    for b in range(3):
        m.AddExactlyOne(mb[b].values())

    def band_used(b: int):
        return sum(ns[nb] for nb in (1, 2, 3) if nb > b)

    def cell_used(b: int, k: int):
        return band_used(b) if k == 0 else sum(mb[b][mm] for mm in range(1, KMAX + 1) if mm > k)

    T = [m.NewIntVar(0, L1, f"T{b}") for b in range(3)]
    E = [[m.NewIntVar(0, L2, f"E{b}_{k}") for k in range(KMAX)] for b in range(3)]
    m.Add(sum(T) == L1)
    for b in range(3):
        m.Add(T[b] <= L1 * band_used(b))
        m.Add(sum(E[b]) == L2 * band_used(b))
        for k in range(KMAX):
            m.Add(E[b][k] <= L2 * cell_used(b, k))
    slots = [(b, k) for b in range(3) for k in range(KMAX)]
    z: dict[tuple[int, Slot, int], cp_model.IntVar] = {}
    xc: dict[tuple[int, Slot], cp_model.IntVar] = {}
    used: dict[int, cp_model.IntVar] = {}  # an optional item: placed or not
    for i, it in enumerate(items):
        for c in slots:
            if it.front_only and ((axis == "rows" and c[0] != 0) or (axis == "cols" and c[1] != 0)):
                continue
            if it.optional and axis == "rows" and c[0] == 0:
                continue  # (the passage is not on the road)
            ovars = []
            for o, (_orient, w, d, _lo, _hi, _n) in enumerate(it.opts):
                v = m.NewBoolVar(f"z{i}_{c[0]}{c[1]}_{o}")
                z[i, c, o] = v
                ovars.append(v)
                if axis == "rows":
                    m.Add(E[c[0]][c[1]] >= w).OnlyEnforceIf(v)
                else:
                    m.Add(E[c[0]][c[1]] >= d).OnlyEnforceIf(v)
                    m.Add(T[c[0]] >= w).OnlyEnforceIf(v)
            xv = m.NewBoolVar(f"x{i}_{c[0]}{c[1]}")
            m.Add(sum(ovars) == xv)
            m.Add(xv <= band_used(c[0]))
            m.Add(xv <= cell_used(c[0], c[1]))
            if it.hard_exterior and c[0] == 1 and 0 < c[1]:  # (a middle band's middle cell has no outside wall)
                for mm in range(c[1] + 2, KMAX + 1):
                    m.Add(xv + ns[3] + mb[1][mm] <= 2)
            xc[i, c] = xv
        if it.optional:
            used[i] = m.NewBoolVar(f"used{i}")
            m.Add(sum(xc[i, c] for c in slots if (i, c) in xc) == used[i])
        else:
            m.AddExactlyOne(xc[i, c] for c in slots if (i, c) in xc)
    for b in range(3):  # every band and cell in use holds a room
        for k in range(KMAX):
            m.Add(sum(v for (i, c), v in xc.items() if c == (b, k)) >= cell_used(b, k))

    def cell_items(c: Slot) -> list[int]:
        return [i for i in range(n) if (i, c) in xc]

    for c in slots:
        idx = cell_items(c)
        if not idx:
            continue
        b, k = c
        if axis == "rows":  # stacked front to rear: the band must be deep enough for everything in the cell
            m.Add(T[b] >= sum(z[i, c, o] * items[i].opts[o][2] for i in idx for o in range(len(items[i].opts))))
            m.Add(sum(xc[i, c] for i in idx) <= 3)
            m.Add(sum(xc[i, c] for i in idx if not items[i].small) <= 2)
            # stacked in one column, only the rooms next to a hall in the stack can open off it
            others = sum(xc[i, c] for i in idx if not items[i].hub)
            for i in idx:
                if items[i].hub:
                    m.Add(others <= (1 if items[i].front_only else 2)).OnlyEnforceIf(xc[i, c])
        else:
            m.Add(sum(xc[i, c] for i in idx) <= 1)
        # the aspect limits: what stands in the cell must be neither too long nor too thin for the cell's own size (the
        # depth of the rooms of a row's cell is the row's thickness, the width is the cell's length; in a column the
        # width is the band's thickness and the depth the cell's length)
        lo_e = m.NewIntVar(0, 20000, f"lo{b}_{k}")
        hi_e = m.NewIntVar(0, 80000, f"hi{b}_{k}")
        m.Add(lo_e == sum(z[i, c, o] * items[i].opts[o][3] for i in idx for o in range(len(items[i].opts))))
        m.Add(hi_e == sum(z[i, c, o] * items[i].opts[o][4] for i in idx for o in range(len(items[i].opts))))
        wide, deep = (E[b][k], T[b]) if axis == "rows" else (T[b], E[b][k])  # (width, depth) of the cell
        # (the limits are on the clear sizes, a wall's thickness less)
        wide_c = m.NewIntVar(-WALL_UNITS, L2 + L1, f"wc{b}_{k}")
        m.Add(wide_c == wide - WALL_UNITS)
        p_lo = m.NewIntVar(-WALL_UNITS * 80000, 20000 * 400, f"plo{b}_{k}")
        p_hi = m.NewIntVar(-WALL_UNITS * 80000, 80000 * 400, f"phi{b}_{k}")
        m.AddMultiplicationEquality(p_lo, [wide_c, lo_e])
        m.AddMultiplicationEquality(p_hi, [wide_c, hi_e])
        filled = m.NewBoolVar(f"fill{b}_{k}")
        m.AddMaxEquality(filled, [xc[i, c] for i in idx])
        walls = sum(z[i, c, o] * items[i].opts[o][5] for i in idx for o in range(len(items[i].opts)))
        # the clear area (the cell less its walls) must hold the rooms' minimum areas
        ec = m.NewIntVar(-WALL_UNITS, L2, f"ec{b}_{k}")
        tc = m.NewIntVar(-4 * WALL_UNITS, L1, f"tc{b}_{k}")
        m.Add(ec == (E[b][k] if axis == "rows" else T[b]) - WALL_UNITS)
        m.Add(tc == (T[b] if axis == "rows" else E[b][k]) - WALL_UNITS * walls)
        clear = m.NewIntVar(-4 * WALL_UNITS * L2, W * D, f"cl{b}_{k}")
        m.AddMultiplicationEquality(clear, [ec, tc])
        m.Add(100 * clear >= AREA_SAFETY * sum(xc[i, c] * items[i].area for i in idx)).OnlyEnforceIf(filled)
        m.Add(1000 * (deep - WALL_UNITS * walls) >= p_lo).OnlyEnforceIf(filled)
        m.Add(1000 * (deep - WALL_UNITS * walls) <= p_hi).OnlyEnforceIf(filled)

    # access. A room opens off a hall that stands in its own cell (the cell order puts the hall beside it in the stack), or
    # in the next cell of its band (for rows: when one of the two cells holds its room or hall alone, which then runs the
    # whole depth of the row and meets whatever stands beside it), or in a cell of the next band when the two cells are
    # alone and one of the two bands is a single cell (it spans the other band's whole length)
    one: dict[Slot, cp_model.IntVar] = {}
    for c in slots:
        o = m.NewBoolVar(f"one{c[0]}{c[1]}")
        cnt = sum(xc[i, c] for i in cell_items(c))
        m.Add(cnt == 1).OnlyEnforceIf(o)
        m.Add(cnt != 1).OnlyEnforceIf(o.Not())
        one[c] = o
    single = [mb[b][1] for b in range(3)]  # a band of one cell
    hub_idx = [i for i in range(n) if items[i].hub]

    def hall_in(skip_optional: bool) -> dict[Slot, cp_model.IntVar]:
        out_: dict[Slot, cp_model.IntVar] = {}
        for c in slots:
            bv = m.NewBoolVar(f"hall{int(skip_optional)}{c[0]}{c[1]}")
            hs = [xc[i, c] for i in hub_idx if (i, c) in xc and not (skip_optional and items[i].optional)]
            if hs:
                m.AddMaxEquality(bv, hs)
            else:
                m.Add(bv == 0)
            out_[c] = bv
        return out_

    def reach(c: Slot, halls: dict[Slot, cp_model.IntVar], tag: str) -> list:
        opts = [halls[c]]
        b, k = c
        for c2 in [(b, k - 1), (b, k + 1)]:
            if 0 <= c2[1] < KMAX:
                ok = m.NewBoolVar(f"ok{tag}{b}{k}_{c2[0]}{c2[1]}")
                m.Add(ok <= halls[c2])
                if axis == "rows":
                    m.Add(ok <= one[c] + one[c2])
                opts.append(ok)
        for b2 in (b - 1, b + 1):
            if 0 <= b2 < 3:
                for k2 in range(KMAX):
                    c2 = (b2, k2)
                    ok = m.NewBoolVar(f"ok{tag}{b}{k}_{b2}{k2}")
                    m.Add(ok <= halls[c2])
                    m.Add(ok <= one[c])
                    m.Add(ok <= one[c2])
                    m.Add(ok <= single[b] + single[b2])
                    opts.append(ok)
        return opts
    halls_all, halls_main = hall_in(False), hall_in(True)
    for i, it in enumerate(items):
        if it.hub and not it.optional:
            continue
        for c in slots:
            if (i, c) in xc:
                halls, tag = (halls_main, "m") if it.optional else (halls_all, "a")
                m.Add(sum(reach(c, halls, f"{tag}{i}")) >= 1).OnlyEnforceIf(xc[i, c])
    # the halls open into each other: every hall meets another hall, the entrance hall first of all (the entrance is
    # where the doors of the house start: it must lead on to another hall, when there is one)
    for i, it in enumerate(items):
        if not it.hub or it.optional or len(hub_idx) < 2:
            continue
        others = {}
        for c in slots:
            hs = [xc[j, c] for j in hub_idx if j != i and (j, c) in xc]
            bv = m.NewBoolVar(f"oth{i}_{c[0]}{c[1]}")
            if hs:
                m.AddMaxEquality(bv, hs)
            else:
                m.Add(bv == 0)
            others[c] = bv
        for c in slots:
            if (i, c) in xc:
                m.Add(sum(reach(c, others, f"h{i}")) >= 1).OnlyEnforceIf(xc[i, c])

    # objective: zone credits of the shape the assignment turns out to have
    terms = []
    for i, it in enumerate(items):
        w = (it.rule["weight"] * (stair_factor if it.rtype == "staircase" else 1.0)) if it.rule else 0.0
        for c in slots:
            if (i, c) not in xc:
                continue
            for nb in (1, 2, 3):
                if c[0] >= nb:
                    continue
                for mm in range(c[1] + 1, KMAX + 1):
                    sw, sd = _cell_shares(axis, nb, mm, c)
                    coef = 0.0
                    if it.rule is not None:
                        coef += w * _cell_fit(zs, it.rule, sw, sd)
                    if it.entry and ctx["entrance"] is not None and it.front_only:
                        coef += ctx["entrance"]["weight"] * _entrance_fit(zs, ctx["entrance"], sw)
                    if it.centre_blocked:
                        coef -= CENTRE_COST / SCALE * sw[1] * sd[1]
                    kk = int(round(coef * SCALE))
                    if kk:
                        y = m.NewBoolVar(f"y{i}_{c[0]}{c[1]}_{nb}{mm}")
                        m.Add(y <= xc[i, c])
                        m.Add(y <= ns[nb])
                        m.Add(y <= mb[c[0]][mm])
                        m.Add(y >= xc[i, c] + ns[nb] + mb[c[0]][mm] - 2)
                        terms.append(kk * y)
    for c in slots:
        idx = cell_items(c)
        if len(idx) < 2:
            continue
        nsm = [xc[i, c] for i in idx if not items[i].small]
        sm = [xc[i, c] for i in idx if items[i].small]
        e_ns = m.NewIntVar(0, 3, f"ens{c[0]}{c[1]}")
        m.Add(e_ns >= sum(nsm) - 1)
        terms.append(-EXTRA_NONSMALL_COST * e_ns)
        e_all = m.NewIntVar(0, 3, f"eall{c[0]}{c[1]}")
        m.Add(e_all >= sum(nsm) + sum(sm) - 1)
        terms.append(-EXTRA_SMALL_COST * e_all)
    for i, v in used.items():
        terms.append(-PASSAGE_COST * v)
    kit = next((i for i, it in enumerate(items) if it.rtype == "kitchen"), None)
    din = next((i for i, it in enumerate(items) if it.rtype == "dining"), None)
    if kit is not None and din is not None:
        adj = m.NewBoolVar("kit_dining")
        for c in slots:
            if (kit, c) in xc:
                beside = [(c[0], c[1] + dk) for dk in (-1, 0, 1)]
                m.Add(adj <= 1 - xc[kit, c] + sum(xc[din, c2] for c2 in beside if (din, c2) in xc))
        terms.append(KITCHEN_DINING_BONUS * adj)
    m.Maximize(sum(terms))

    out: list[Assignment] = []
    for _ in range(keep):
        s = cp_model.CpSolver()
        s.parameters.num_workers = 1
        s.parameters.random_seed = 1
        s.parameters.max_deterministic_time = SOLVE_DET_TIME
        s.parameters.max_time_in_seconds = SOLVE_WALL_TIME
        status = s.Solve(m)
        ctx.setdefault("solver_runs", []).append({
            "axis": axis, "status": s.StatusName(status), "seconds": s.WallTime(),
            "branches": s.NumBranches(), "conflicts": s.NumConflicts(),
            "objective": s.ObjectiveValue() if status in (cp_model.FEASIBLE, cp_model.OPTIMAL) else None,
            "bound": s.BestObjectiveBound(),
        })
        if _DEBUG:
            print("zone assign", ctx["solver_runs"][-1])
        if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
            break
        cells: dict[str, Slot] = {}
        orient: dict[str, str] = {}
        placed: dict[str, tuple[int, int]] = {}
        sol_x = []
        for i, it in enumerate(items):
            for c in slots:
                if (i, c) in xc and s.Value(xc[i, c]):
                    cells[it.key] = c
                    sol_x.append(xc[i, c])
                    for o, (orient_o, w, d, _lo, _hi, _n) in enumerate(it.opts):
                        if s.Value(z[i, c, o]):
                            orient[it.key] = orient_o
                            placed[it.key] = (w * UNIT_MM, d * UNIT_MM)
        nb = next(v for v in (1, 2, 3) if s.Value(ns[v]))
        cnt = [next(v for v in range(1, KMAX + 1) if s.Value(mb[b][v])) for b in range(nb)]
        out.append(Assignment(int(s.ObjectiveValue()), axis, cells, orient, nb, cnt,
                              [s.Value(T[b]) * UNIT_MM for b in range(nb)],
                              [[s.Value(E[b][k]) * UNIT_MM for k in range(cnt[b])] for b in range(nb)], placed))
        lits = sol_x + [used[i].Not() for i in used if items[i].key not in cells]
        m.Add(sum(lits) <= len(lits) - 1)  # no-good cut: the next solution differs in at least one cell
    return out


def _cell_order(entries: list[Item], pos: str, side: str, zs) -> list[Item]:
    """Front to rear order of the items stacked in one cell: what must face the road first; a hall with the rooms that
    open off it on either side of it; the rest by where Vastu wants them (a bath in a front cell stands in front of
    its neighbour, in a rear cell behind it)."""
    p = POS.index(pos)
    front_zone = zs.zone(side, POS[max(p - 1, 0)])
    rear_zone = zs.zone(side, POS[min(p + 1, 2)])

    def lean(it: Item) -> tuple:
        toward = 0
        if it.rule is not None:
            toward = zs.fit(it.rule, rear_zone) - zs.fit(it.rule, front_zone)  # > 0: wants the rear
        small_rank = (0 if it.small else 1) if pos == "front" else (1 if it.small else 0) if pos == "rear" else 0
        return (toward, small_rank)
    firsts = [it for it in entries if it.front_only]
    rest = sorted((it for it in entries if not it.front_only), key=lean)
    hubs = [it for it in rest if it.hub]
    if firsts or not hubs:
        return firsts + rest
    others = [it for it in rest if not it.hub]
    if len(others) == 2:
        return [others[0], *hubs, others[1]]
    if len(others) == 1 and lean(others[0])[0] < 0:
        return [others[0], *hubs]
    return hubs + others


def _labels(a: Assignment, c: Slot) -> tuple[str, str]:
    """(position, side) of a cell for the node builders: where it stands front to rear and left to right."""
    m = a.cells_per_band[c[0]]
    if a.axis == "rows":
        return _spread(a.nb, c[0], POS), _spread(m, c[1], SIDE3)
    return _spread(m, c[1], POS), _spread(a.nb, c[0], SIDE3)



def zone_assign_family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float, wall: WallSpec,
                       seeds: tuple[str, str, str] | None, entry_hub: str | None,
                       n_floors: int = 1, diagnostics: list | None = None) -> list:
    """The family's trees: the best zone assignments of the rooms to bands of cells, each as the rows or columns tree it
    describes."""
    if not ZONE_FAMILY_ENABLED or seeds is None or level != 0:
        return []
    key = (tuple(r.model_dump_json() for r in rooms), level, round(fp_w_mm), round(fp_d_mm), wall.model_dump_json(), seeds,
           entry_hub, n_floors)
    cached = _CACHE.get(key)
    if cached is None:
        runs = []
        variants = _family(rooms, level, fp_w_mm, fp_d_mm, wall, seeds, entry_hub, n_floors, runs)
        cached = variants, runs
        if len(_CACHE) >= 64:
            _CACHE.clear()
        _CACHE[key] = cached
    if diagnostics is not None:
        diagnostics.extend(dict(run) for run in cached[1])
    return list(cached[0])


def _family(rooms: list[RoomInstance], level: int, fp_w_mm: float, fp_d_mm: float, wall: WallSpec,
            seeds: tuple[str, str, str], entry_hub: str | None, n_floors: int, diagnostics: list) -> list:
    from app.planning import topology as T

    items, ctx = build_items(rooms, level, wall, seeds, entry_hub)
    ctx["solver_runs"] = diagnostics
    if len(items) > ZONE_MAX_ITEMS + 1 or len(items) < 4:  # (the optional passage is one of them)
        return []
    zs = ctx["zs"]
    stair_factor = ctx["grading"].get("stair_multi_storey_factor", 1.0) * max(1, n_floors - 1) if n_floors > 1 else 1.0
    by_key = {it.key: it for it in items}
    has_core = any(isinstance(it.tup[1], T.Group) and it.tup[1].kind == "lobbycore" and len(it.tup[1].ids) == 2
                   for it in items)
    core_modes = ("v", "lobby_left", "lobby_right") if has_core else ("v",)
    passage = ctx["passage"]

    out: list = []
    seen: set[str] = set()
    for axis in ("rows", "cols"):
        for a in assign(items, ctx, fp_w_mm, fp_d_mm, wall, axis, stair_factor=stair_factor):
            grid: dict[Slot, list[Item]] = {}
            for key, c in a.cells.items():
                grid.setdefault(c, []).append(by_key[key])
            for core_mode in core_modes:
                def make(it, pos, side, _a=a, _cm=core_mode):
                    return T._grid_node(it, pos, side, _a.orient.get(it[0], "v"), _cm)
                bands: list[Node] = []
                for b in range(a.nb):
                    cells: list[Node] = []
                    for k in range(a.cells_per_band[b]):
                        pos, side = _labels(a, (b, k))
                        its = _cell_order(grid.get((b, k), []), pos, side, zs)
                        nodes = [make(it.tup, pos, side) for it in its]
                        if nodes:
                            cells.append(split("v" if axis == "rows" else "u", nodes) if len(nodes) > 1 else nodes[0])
                    if cells:
                        # (rows: a band is a row of cells side by side; columns: a band is a column of cells front to rear)
                        bands.append((split("u" if axis == "rows" else "v", cells) if len(cells) > 1 else cells[0]))
                if len(bands) < 2 and not any(isinstance(x, T.Split) for x in bands):
                    continue
                tree = split("v" if axis == "rows" else "u", bands) if len(bands) > 1 else bands[0]
                sig = canonical_signature(tree)
                if sig not in seen:
                    seen.add(sig)
                    out.append(T.LayoutVariant(tree, FAMILY, [passage] if passage.id in leaves(tree) else []))
    return out
