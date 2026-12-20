"""CP-SAT sizing of a slicing tree.

Given a topology, find integer room-cell sizes (solver grid units) that:
  * tile the footprint exactly (structural, from the slicing tree)
  * respect clear minimum short/long side, minimum area and max aspect ratio
  * (optionally) keep circulation within caps: lobby area, passage width
    (clear = cell minus the wall material that will be built on each side)
  * give every room a shared boundary of door width with an allowed neighbour
  * keep pinned rooms (e.g. the staircase on upper floors) fixed
and minimise weighted deviation from target clear areas plus a squareness
penalty. Deterministic: single worker, fixed seed, deterministic time limit.
"""
from __future__ import annotations

import math
import time
from collections.abc import Mapping
from dataclasses import dataclass, field

from ortools.sat.python import cp_model

from app.domain.catalog import CATALOG, PRIORITY_WEIGHT
from app.domain.footprint import COMMON, landing_entry, unit_of
from app.domain.plan import WallSpec
from app.planning.metrics import PREFERRED_SHORT_MM
from app.planning.topology import CORE_LOBBY, AccessRequirement

# caps key: the most a core lobby with its staircase right behind it may be deep (front to rear), (None, mm)
CORE_LOBBY_DEPTH_CAP = "core_lobby_depth"
# caps key: (factor for halls, factor for other rooms): no room grows past that many times its target area, so
# spare floor area is shared by every room instead of piling into the living or dining room
ROOM_GROWTH_CAP = "room_growth"
# caps key: (None, width mm): the staircase's short side beyond this costs (a strong preference, not a rule: the well
# stays as narrow as its two flights wherever that costs the plan nothing else)
STAIR_SOFT_WIDTH = "stair_soft_width"
STAIR_SOFT_COST_PER_MM = 4000.0
# caps key: (True, None) on a narrow plot: the staircase's width beyond what its two flights use costs (see _model_tree)
STAIR_WASTE = "stair_waste"
STAIR_FLIGHT_MM = (900.0, 1200.0)  # a flight's width, least and most (assemble.stair_geometry)
STAIR_TREAD_MM = 250.0
STAIR_WELL_GAP_MM = 200.0  # the most a well is wider than its two flights before the width counts as wasted


def stair_treads(floor_to_floor_mm: float) -> int:
    """Treads in one flight of a dog-leg for that floor height (risers of at most 175 mm, an even number)."""
    risers = math.ceil(floor_to_floor_mm / 175.0 - 1e-9)
    risers += risers % 2
    return risers // 2 - 1
GROWTH_HALLS = frozenset({"living", "dining", "family_lounge"})
# a passage a home's front door from the stair lobby opens into: the 1 m door standing open plus 0.9 m to walk past it
# (the validator's DOOR_PASSAGE_CLEAR), as a cell with its walls
ENTRY_PASSAGE_MM = 1000.0 + 900.0 + 150.0
from app.planning.tree import Leaf, Node, Split, is_outside, neighbours_by_side, potential_adjacencies, touching
from app.planning.walls import open_stilt
from app.schemas.requirements import RoomInstance

OPEN_TYPES = frozenset({"parking", "terrace"})
# Soft preference for rooms wide enough for their furniture (PREFERRED_SHORT_MM): a living room that is 3.0 m wide when
# 3.3 m was possible costs this much per grid unit short, relative to the squareness term. Never a constraint: the
# catalogue minimum is the hard limit. 0 switches the term off.
PREFERRED_WIDTH_WEIGHT = 0.7


@dataclass
class SizingResult:
    status: str
    rects: dict[str, tuple[int, int, int, int]] = field(default_factory=dict)  # x, y, w, h in grid units
    objective: float | None = None
    wall_time: float = 0.0
    core: list[tuple[str, str]] = field(default_factory=list)  # explain mode, INFEASIBLE: (family, room) that clash


def side_insets_mm(tree: Node, rooms: dict[str, RoomInstance], wall: WallSpec,
                   sides: Mapping[str, str] | None = None, core_party: bool = False) -> dict[str, dict[str, float]]:
    """Wall material (mm) expected on each side of each leaf cell. ``sides``: kind of each footprint side
    in the road frame (front/rear/left/right; missing = open). Mirrors walls.build_walls. ``core_party``: the shared
    staircase, lift and core lobby stand among shared rooms here but among a home's rooms on the floors above (a storage floor
    under the home): their inner sides get the party wall those floors give them, so the cell sized here still holds
    the stairs there (the floors above are pinned to it)."""
    sides = sides or {}
    root_sides = touching(tree)
    nb = neighbours_by_side(tree)
    out: dict[str, dict[str, float]] = {}
    landing = landing_entry([r for r in rooms.values() if not is_outside(r.id)])
    # (an open stilt floor's staircase: inner walls towards the parking, as walls.build_walls builds them)
    open_wall = wall.interior_mm if open_stilt(r.type for r in rooms.values() if not is_outside(r.id)) else wall.exterior_mm
    for rid, by_side in nb.items():
        is_open = rooms[rid].type in OPEN_TYPES
        out[rid] = {}
        if is_outside(rid):  # a part of the outer rectangle off the plot: no walls of its own
            out[rid] = {side: 0.0 for side in by_side}
            continue
        for side, neigh in by_side.items():
            if neigh and all(is_outside(n) for n in neigh):
                # against the plot's edge where the house steps in: an outside wall, as on the footprint edge
                out[rid][side] = 0.0 if is_open else wall.exterior_mm
                continue
            neigh = [n for n in neigh if not is_outside(n)]
            if side in root_sides[rid]:
                kind = sides.get(side, "open")
                if kind == "open":
                    out[rid][side] = 0.0 if is_open else wall.exterior_mm
                else:
                    # a party side is the line the wall shared with the neighbouring home is centred on (twin homes,
                    # flats): this home has half of it
                    out[rid][side] = wall.party_mm / 2 if kind == "party" else wall.exterior_mm
                continue
            mine = unit_of(rooms[rid].unit)
            if landing:
                party = mine != COMMON and any(unit_of(rooms[n].unit) not in (mine, COMMON) for n in neigh)
            else:
                party = any(unit_of(rooms[n].unit) != mine for n in neigh)
            if party:
                # between two homes: a party wall. (On a floor whose homes open off the stair landing, a home and the
                # common staircase share an ordinary inner wall, as walls.build_walls builds it: every bit of a narrow
                # floor counts there. Elsewhere the allowance stays as it was.)
                out[rid][side] = wall.party_mm / 2
                continue
            open_neigh = any(rooms[n].type in OPEN_TYPES for n in neigh)
            enclosed_neigh = any(rooms[n].type not in OPEN_TYPES for n in neigh)
            if is_open:
                out[rid][side] = open_wall / 2 if enclosed_neigh else 0.0
            else:
                out[rid][side] = open_wall / 2 if open_neigh else wall.interior_mm / 2
            if core_party and mine == COMMON and rooms[rid].type in ("staircase", "lift", "lobby"):
                out[rid][side] = max(out[rid][side], wall.party_mm / 2)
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
    caps: dict[str, tuple[float | None, float | None]] | None = None,
    deterministic_time: float = 2.0,
    max_time: float = 5.0,
    seed: int = 7,
    sides: Mapping[str, str] | None = None,
    contain: dict[str, tuple[int, int, int, int]] | None = None,
    zones: dict[str, tuple[int, int, int, int, int]] | None = None,
    stairs_any_way: bool = False,
    explain: bool = False,
    core_party: bool = False,
) -> SizingResult:
    """``explain``: guard each constraint family of each room with a literal assumed true, and on INFEASIBLE report the
    (family, room) pairs that clash in ``core`` (families: min_short, min_long, min_area, aspect, access, caps, pinned).
    The sizing itself is the same model; only used to word why a floor has no layout.
    ``contain``: rooms that must enclose a rectangle (grid units), e.g. basement parking round a car lift.
    ``zones``: Vastu targets, room -> (x0, y0, x1, y1, cost per grid unit of the room outside that zone)."""
    t0 = time.perf_counter()
    from app.planning.fitbound import fits  # (fitbound builds on this module's tree helpers)

    if not explain and not fits(tree, rooms, fp_w_units, fp_d_units, grid_mm, wall, sides, stairs_any_way, caps):
        # the rooms' minimum sizes alone cannot fit this arrangement: the model would be INFEASIBLE. Most trees the
        # search tries are of that kind, and proving it here costs a fraction of a solve (planning/fitbound.py)
        return SizingResult("INFEASIBLE", wall_time=time.perf_counter() - t0)
    m = cp_model.CpModel()
    lits: dict[tuple[str, str], cp_model.IntVar] | None = {} if explain else None
    built = _model_tree(m, tree, rooms, access, fp_w_units, fp_d_units, grid_mm, wall, snap_units, fixed, caps, sides,
                        contain, zones, stairs_any_way, lits, core_party)
    if built is None:
        return SizingResult("PRUNED", wall_time=time.perf_counter() - t0)
    leaf_vars, objective_terms = built
    m.Minimize(sum(objective_terms))
    if lits:
        m.AddAssumptions(list(lits.values()))
    solver = _solver(deterministic_time, max_time, seed)
    status = solver.Solve(m)
    res = SizingResult(solver.StatusName(status), wall_time=time.perf_counter() - t0)
    if lits and status == cp_model.INFEASIBLE:
        by_index = {v.Index(): k for k, v in lits.items()}
        core = [by_index[i] for i in solver.SufficientAssumptionsForInfeasibility() if i in by_index]
        res.core = _minimal_core(m, lits, core, seed)
    if status in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        res.objective = solver.ObjectiveValue()
        res.rects = {rid: tuple(solver.Value(v) for v in xywh) for rid, xywh in leaf_vars.items()}  # type: ignore[misc]
    return res


CORE_DROP_ORDER = {"aspect": 0, "caps": 1, "access": 2, "min_long": 3, "min_area": 4, "pinned": 5, "min_short": 6}


def _minimal_core(m: cp_model.CpModel, lits: dict[tuple[str, str], cp_model.IntVar], core: list[tuple[str, str]],
                  seed: int, budget_s: float = 1.0) -> list[tuple[str, str]]:
    """The solver's core is sufficient but far from minimal (nearly every constraint of the floor). Dropping one literal at
    a time and keeping it only when the rest turn feasible leaves a core where every member matters. The least telling
    families are tried for dropping first, so the width and area limits are what remains. Feasibility solves, no objective;
    a solve that cannot decide in time keeps its literal."""
    end = time.perf_counter() + budget_s
    m.ClearObjective()
    keep = sorted(core, key=lambda k: (CORE_DROP_ORDER.get(k[0], 9), k[1]))
    for key in list(keep):
        if time.perf_counter() > end:
            break
        rest = [k for k in keep if k != key]
        m.ClearAssumptions()
        m.AddAssumptions([lits[k] for k in rest])
        solver = _solver(0.2, min(0.2, max(0.01, end - time.perf_counter())), seed)
        if solver.Solve(m) == cp_model.INFEASIBLE:
            by_index = {lits[k].Index(): k for k in rest}
            smaller = [by_index[i] for i in solver.SufficientAssumptionsForInfeasibility() if i in by_index]
            keep = [k for k in keep if k in smaller] if smaller else rest
    return keep


@dataclass
class JointPart:
    """One floor of a joint solve: its tree, rooms, access rules, the rooms that must coincide across floors
    (staircase, later lift; matched by position in the tuple) and circulation caps."""
    tree: Node
    rooms: dict[str, RoomInstance]
    access: list[AccessRequirement]
    shared: tuple[str, ...]
    caps: dict[str, tuple[float | None, float | None]] | None = None


def solve_joint(parts: list[JointPart], fp_w_units: int, fp_d_units: int, grid_mm: float, wall: WallSpec,
                deterministic_time: float = 0.5, max_time: float = 5.0, seed: int = 7,
                sides: Mapping[str, str] | None = None) -> list[SizingResult] | None:
    """Size several floors in ONE model whose staircases must occupy the same cell — for compact plots
    where each floor alone prefers a different staircase position and no shared one is ever found."""
    t0 = time.perf_counter()
    m = cp_model.CpModel()
    built = []
    for part in parts:
        b = _model_tree(m, part.tree, part.rooms, part.access, fp_w_units, fp_d_units, grid_mm, wall, None, None,
                        part.caps, sides)
        if b is None or any(s not in b[0] for s in part.shared) or len(part.shared) != len(parts[0].shared):
            return None
        built.append(b)
    first = built[0][0]
    for part, (leaf_vars, _terms) in zip(parts[1:], built[1:]):
        for sa, sb in zip(parts[0].shared, part.shared):
            for a, b in zip(first[sa], leaf_vars[sb]):
                m.Add(a == b)
    m.Minimize(sum(t for _, terms in built for t in terms))
    solver = _solver(deterministic_time, max_time, seed)
    status = solver.Solve(m)
    name = solver.StatusName(status)
    if status not in (cp_model.OPTIMAL, cp_model.FEASIBLE):
        return [SizingResult(name, wall_time=time.perf_counter() - t0) for _ in parts]
    out = []
    for leaf_vars, terms in built:
        r = SizingResult(name, wall_time=time.perf_counter() - t0, objective=float(sum(solver.Value(t) for t in terms)))
        r.rects = {rid: tuple(solver.Value(v) for v in xywh) for rid, xywh in leaf_vars.items()}  # type: ignore[misc]
        out.append(r)
    return out


def _solver(deterministic_time: float, max_time: float, seed: int) -> cp_model.CpSolver:
    solver = cp_model.CpSolver()
    solver.parameters.num_workers = 1
    solver.parameters.random_seed = seed
    solver.parameters.max_deterministic_time = deterministic_time
    solver.parameters.max_time_in_seconds = max_time
    return solver


def stairs_beside_lobby(tree: Node) -> set[str]:
    """Staircases standing right beside their core lobby in a row along the road (a Vastu arrangement): the flights run
    along the road, so the lobby meets their short end."""
    out: set[str] = set()

    def walk(n: Node) -> None:
        if isinstance(n, Leaf):
            return
        if n.axis == "u":
            for a, b in zip(n.children, n.children[1:]):
                for s, lob in ((a, b), (b, a)):
                    if isinstance(s, Leaf) and "stair" in s.room and isinstance(lob, Leaf) and lob.room.endswith(CORE_LOBBY):
                        out.add(s.room)
        for c in n.children:
            walk(c)

    walk(tree)
    return out


def stairs_behind_lobby(tree: Node) -> set[str]:
    """Staircases standing right behind their core lobby (in front of them in a front-to-rear split)."""
    out: set[str] = set()

    def has_lobby(n: Node) -> bool:
        return (n.room.endswith(CORE_LOBBY) if isinstance(n, Leaf)
                else n.axis == "u" and any(isinstance(c, Leaf) and c.room.endswith(CORE_LOBBY) for c in n.children))

    def walk(n: Node) -> None:
        if isinstance(n, Leaf):
            return
        if n.axis == "v":
            for a, b in zip(n.children, n.children[1:]):
                if isinstance(b, Leaf) and "stair" in b.room and has_lobby(a):
                    out.add(b.room)
        for c in n.children:
            walk(c)

    walk(tree)
    return out


def lobbies_before_stairs(tree: Node) -> set[str]:
    """Core lobbies with their staircase right behind them (in front of it in a front-to-rear split)."""
    out: set[str] = set()

    def walk(n: Node) -> None:
        if isinstance(n, Leaf):
            return
        if n.axis == "v":
            for a, b in zip(n.children, n.children[1:]):
                if isinstance(a, Leaf) and a.room.endswith(CORE_LOBBY) and isinstance(b, Leaf) and "stair" in b.room:
                    out.add(a.room)
        for c in n.children:
            walk(c)

    walk(tree)
    return out


def _model_tree(m: cp_model.CpModel, tree: Node, rooms: dict[str, RoomInstance], access: list[AccessRequirement],
                W: int, D: int, grid_mm: float, wall: WallSpec, snap_units: int | None,
                fixed: dict[str, tuple[int, int, int, int]] | None,
                caps: dict[str, tuple[float | None, float | None]] | None,
                sides: Mapping[str, str] | None = None,
                contain: dict[str, tuple[int, int, int, int]] | None = None,
                zones: dict[str, tuple[int, int, int, int, int]] | None = None,
                stairs_any_way: bool = False,
                fam_lits: dict[tuple[str, str], cp_model.IntVar] | None = None, core_party: bool = False):
    """Add one floor's sizing model to ``m``. Returns (leaf variables x/y/w/h per room, objective terms),
    or None when the arrangement can never work (a room has no possible door partner, a pinned room is absent).
    ``fam_lits`` (explain mode): filled with one literal per (constraint family, room); the guarded constraints only hold
    while their literal is true. Left None, the model is exactly the plain one."""
    def guard(constraint, family: str, rid: str, *also):
        """Explain mode: make ``constraint`` hold only while the (family, room) literal does (and ``also``)."""
        if fam_lits is not None:
            lit = fam_lits.get((family, rid))
            if lit is None:
                lit = fam_lits[(family, rid)] = m.NewBoolVar(f"{family}:{rid}")
            constraint.OnlyEnforceIf([lit, *also])
        elif also:
            constraint.OnlyEnforceIf(list(also))
        return constraint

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
    runs_back = stairs_behind_lobby(tree)
    # ``stairs_any_way``: a narrow stilt floor's stair beside its lobby may run front to back, the lobby along it
    runs_along = set() if stairs_any_way else stairs_beside_lobby(tree)
    # a stair core's lobby with its staircase right behind it is kept shallow, so the stairs start just inside the door
    lobby_depth = (caps or {}).get(CORE_LOBBY_DEPTH_CAP, (None, None))[1]
    shallow_lobbies = lobbies_before_stairs(tree) if lobby_depth else set()
    insets = side_insets_mm(tree, rooms, wall, sides, core_party)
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
        guard(m.Add(cw >= ms), "min_short", rid)
        guard(m.Add(ch >= ms), "min_short", rid)
        if rid in shallow_lobbies:
            guard(m.Add(ch <= max(ms, int(math.floor(lobby_depth / grid_mm)))), "caps", rid)
        if rid in runs_back:
            # a staircase behind its core lobby runs away from it: the lobby meets the short end, where the
            # flights start and arrive, and is the floor landing on every storey
            guard(m.Add(ch >= ml), "min_long", rid)
            guard(m.Add(ch >= cw), "min_long", rid)
        elif rid in runs_along:
            # beside its lobby along the road: the flights run along the road, the lobby at their short end
            guard(m.Add(cw >= ml), "min_long", rid)
            guard(m.Add(cw >= ch), "min_long", rid)
        elif ml > ms:
            o = m.NewBoolVar("")
            guard(m.Add(cw >= ml), "min_long", rid, o)
            guard(m.Add(ch >= ml), "min_long", rid, o.Not())
        num = int(round(r.spec.max_aspect * 100))
        guard(m.Add(100 * cw <= num * ch), "aspect", rid)
        guard(m.Add(100 * ch <= num * cw), "aspect", rid)
        area = m.NewIntVar(0, W * D, f"a_{rid}")
        m.AddMultiplicationEquality(area, [cw, ch])
        guard(m.Add(area >= math.ceil(r.spec.min_area_m2 * 1e6 / g2 - 1e-9)), "min_area", rid)
        soft = (caps or {}).get(STAIR_SOFT_WIDTH)
        if soft and r.type == "staircase":
            xs = max(ms, int(math.floor(soft[1] / grid_mm)))
            short_s = m.NewIntVar(0, max(W, D), "")
            m.AddMinEquality(short_s, [cw, ch])
            excess = m.NewIntVar(0, max(W, D), "")
            m.Add(excess >= short_s - xs)
            objective_terms.append(int(round(STAIR_SOFT_COST_PER_MM * grid_mm)) * excess)
        if r.type == "staircase" and rid not in (fixed or {}) and (caps or {}).get(STAIR_WASTE):
            # a narrow plot: a well wider than its two flights can use is wasted floor. The flights are as wide as the
            # well's length leaves for them (assemble.stair_geometry: its length less the treads and the floor landing,
            # 0.9 to 1.2 m), so any width past two such flights and the gap between them costs
            short_s = m.NewIntVar(0, max(W, D), "")
            m.AddMinEquality(short_s, [cw, ch])
            cost = int(round(STAIR_SOFT_COST_PER_MM * grid_mm))
            long_s = m.NewIntVar(0, max(W, D), "")
            m.AddMaxEquality(long_s, [cw, ch])
            lo_f, hi_f = math.ceil(STAIR_FLIGHT_MM[0] / grid_mm - 1e-9), int(math.floor(STAIR_FLIGHT_MM[1] / grid_mm))
            going = math.ceil((stair_treads(wall.floor_to_floor_mm) * STAIR_TREAD_MM + STAIR_FLIGHT_MM[0]) / grid_mm - 1e-9)
            room_f = m.NewIntVar(-max(W, D), max(W, D), "")
            m.AddMaxEquality(room_f, [long_s - going, m.NewConstant(lo_f)])
            flight = m.NewIntVar(lo_f, hi_f, "")
            m.Add(flight <= room_f)
            waste = m.NewIntVar(0, max(W, D), "")
            m.Add(waste >= short_s - 2 * flight - int(math.floor(STAIR_WELL_GAP_MM / grid_mm)))
            objective_terms.append(cost * waste)
        growth = (caps or {}).get(ROOM_GROWTH_CAP)
        if growth and (cat.category in ("habitable", "service", "wet") or r.type == "parking"):
            factor = growth[0] if r.type in GROWTH_HALLS else growth[1]
            guard(m.Add(area <= max(math.ceil(r.spec.min_area_m2 * 1e6 / g2),
                                    int(math.floor(factor * r.spec.target_area_m2 * 1e6 / g2)))), "caps", rid)
        if caps and r.type in caps:  # upper bounds for circulation (max clear area, max short side)
            max_area, max_short = caps[r.type]
            if max_area is not None:
                guard(m.Add(area <= max(1, int(math.floor(max_area * 1e6 / g2)))), "caps", rid)
            if max_short is not None:
                xs = max(ms, int(math.floor(max_short / grid_mm)))
                narrow_w = m.NewBoolVar("")
                guard(m.Add(cw <= xs), "caps", rid, narrow_w)
                guard(m.Add(ch <= xs), "caps", rid, narrow_w.Not())
        target = max(1, int(round(r.spec.target_area_m2 * 1e6 / g2)))
        # piecewise-linear deviation: small deviations are cheap, large ones get steep,
        # so surplus area spreads over several rooms instead of piling into one.
        o1 = m.NewIntVar(0, max(1, int(0.3 * target)), "")
        o2 = m.NewIntVar(0, W * D, "")
        u1 = m.NewIntVar(0, max(1, int(0.15 * target)), "")
        u2 = m.NewIntVar(0, max(W * D, target), "")  # (a target larger than the floor is a shortfall, never infeasible)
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
            pref = PREFERRED_SHORT_MM.get(r.type)
            if PREFERRED_WIDTH_WEIGHT > 0 and pref is not None and pref > r.spec.min_short_mm:
                # the room's short side, and how far it falls short of the width its furniture likes
                p_units = math.ceil(pref / grid_mm - 1e-9)
                short = m.NewIntVar(0, max(W, D), "")
                m.AddMinEquality(short, [cw, ch])
                gap = m.NewIntVar(0, p_units, "")
                m.Add(gap >= p_units - short)
                objective_terms.append(max(1, int(round(PREFERRED_WIDTH_WEIGHT * 1.2e6 * prio * shape_w / math.sqrt(target)))) * gap)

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
            if rooms[req.room].type == "passage" and p.endswith(CORE_LOBBY):
                # a home's front door from the stair lobby opens into this passage: deep enough, across that door, to
                # walk past it standing open (its leaf has no room in the lobby, where the main door swings)
                deep = math.ceil(ENTRY_PASSAGE_MM / grid_mm - 1e-9)
                m.Add((aw if line == "v" else ah) >= deep).OnlyEnforceIf(b)
            lits.append(b)
        if not lits:
            return None
        guard(m.AddBoolOr(lits), "access", req.room)

    for rid, (fx, fy, fw, fh) in (fixed or {}).items():
        if rid not in leaf_nodes:
            return None
        x, y, w, h = nodes[id(leaf_nodes[rid])]
        guard(m.Add(x == fx), "pinned", rid)
        guard(m.Add(y == fy), "pinned", rid)
        guard(m.Add(w == fw), "pinned", rid)
        guard(m.Add(h == fh), "pinned", rid)
    for rid, (cx, cy, cw, ch) in (contain or {}).items():
        if rid not in leaf_nodes:
            return None
        x, y, w, h = nodes[id(leaf_nodes[rid])]
        guard(m.Add(x <= cx), "pinned", rid)
        guard(m.Add(y <= cy), "pinned", rid)
        guard(m.Add(x + w >= cx + cw), "pinned", rid)
        guard(m.Add(y + h >= cy + ch), "pinned", rid)

    # Vastu: each room is pulled towards its target zone (a fixed rectangle): the length of the room outside the zone, along
    # each axis, costs (overlap may go negative when the room stands clear of the zone, so the pull reaches it there too)
    for rid, (zx0, zy0, zx1, zy1, k) in (zones or {}).items():
        leaf = leaf_nodes.get(rid)
        if leaf is None or k <= 0:
            continue
        x, y, w, h = nodes[id(leaf)]
        ox = m.NewIntVar(-W, zx1 - zx0, "")
        oy = m.NewIntVar(-D, zy1 - zy0, "")
        m.Add(ox <= w)
        m.Add(ox <= zx1 - x)
        m.Add(ox <= x + w - zx0)
        m.Add(oy <= h)
        m.Add(oy <= zy1 - y)
        m.Add(oy <= y + h - zy0)
        objective_terms.append(k * (w - ox + h - oy))

    return {rid: nodes[id(leaf)] for rid, leaf in leaf_nodes.items()}, objective_terms
