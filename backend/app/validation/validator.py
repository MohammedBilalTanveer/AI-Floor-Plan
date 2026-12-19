"""Independent validation of a canonical BuildingPlan.

The validator never trusts the generator: it re-derives every check from the
plan model (and the room specs stored in it). Any ``fail`` finding makes the
plan invalid; preference scores can never override that.

Stair / daylight thresholds are concept-design heuristics, not a jurisdiction
rule pack. Jurisdictional compliance is always reported as ``unverified``.
"""
from __future__ import annotations

from collections import deque
from itertools import combinations

from shapely.ops import unary_union

from app.core.errors import ErrorCode
from app.domain.catalog import CATALOG, HUB_TYPES, PASSAGE_MAX_WIDTH_MM, lobby_cap_m2
from app.domain.findings import Finding, ValidationReport
from app.domain.footprint import COMMON, HOME, front_door_rank, landing_entry, may_enter, unit_of
from app.domain.plan import BuildingPlan, FloorPlan, Opening, WallSegment
from app.domain.units import TOL_MM, format_area, format_length_with_unit
from app.planning.egress import MAX_DEAD_END_M, MAX_TRAVEL_M, analyse_egress

VALIDATOR_VERSION = "1.0.0"
OVERLAP_TOL_MM2 = 100.0
MIN_FLIGHT_MM = 900.0
MIN_TREAD_MM = 250.0
MAX_RISER_MM = 190.0
GLAZING_RATIO = 0.10
WINDOW_HEIGHT_MM = 1200.0



LIFT_HALLS = ("lobby", "passage", "living", "dining", "family_lounge")
DOOR_FOLD_TOL_MM = 260.0  # a hinge this close to a corner: the open leaf rests against the wall (openings.py: 250)
DOOR_WAY_CLEAR_MM = 750.0
DOOR_PASSAGE_CLEAR_MM = 900.0  # a passage a door opens into (openings.py PASSAGE_CLEAR)
TOILET_KITCHEN_FACING_MM = 1500.0  # a toilet door and the kitchen door on opposite walls of a hall, this close along it

def _usable(w: WallSegment, floor: FloorPlan) -> tuple[float, float]:
    lo, hi = w.start, w.end
    for rid in w.rooms:
        r = floor.room(rid)
        if r is None:
            continue
        c = r.clear
        if w.orientation == "h":
            lo, hi = max(lo, c.x), min(hi, c.x1)
        else:
            lo, hi = max(lo, c.y), min(hi, c.y1)
    return lo, hi


def _along(o: Opening) -> float:
    return o.center[0] if o.orientation == "h" else o.center[1]


def porch_side(floor: FloorPlan, plan: BuildingPlan, w: WallSegment) -> str | None:
    """When ``w`` is the wall between a room and a car porch (ground-floor open parking that reaches the footprint's
    edge), the world side that porch opens to: a narrow plot's front door may stand in that wall. Else None."""
    if floor.level != 0 or len(w.rooms) != 2 or w.kind != "exterior":
        return None
    fp = plan.plot.footprint
    for rid in w.rooms:
        r = floor.room(rid)
        if r is None or r.type != "parking":
            continue
        c = r.rect
        for side, (a, b) in (("south", (c.y, fp.y)), ("north", (c.y1, fp.y1)), ("west", (c.x, fp.x)),
                             ("east", (c.x1, fp.x1))):
            if abs(a - b) <= 1.0 and side == plan.plot.road_side:
                return side
        for side, (a, b) in (("south", (c.y, fp.y)), ("north", (c.y1, fp.y1)), ("west", (c.x, fp.x)),
                             ("east", (c.x1, fp.x1))):
            if abs(a - b) <= 1.0:
                return side
    return None


def validate_plan(plan: BuildingPlan, required_rooms: dict[int, list[str]] | None = None) -> ValidationReport:
    f: list[Finding] = []
    unit = plan.display_unit
    plot = plan.plot
    fp = plot.footprint

    # ------------------------------------------------------------------ site
    off_plot = []
    if plot.outline_mm:
        # an irregular plot: every room within its real outline (an L, T, U or Z house steps in with the plot)
        from shapely.geometry import Polygon, box

        outline = Polygon(plot.outline_mm).buffer(5.0)
        off_plot = [r.name for fl in plan.floors for r in fl.rooms
                    if not outline.contains(box(r.rect.x, r.rect.y, r.rect.x1, r.rect.y1))]
    if not plot.rect.contains(fp) or off_plot:
        f.append(Finding(code=ErrorCode.ROOM_OUTSIDE_FOOTPRINT.value, severity="fail", category="site",
                         message="The building footprint extends outside the plot"
                                 + (f" ({', '.join(sorted(set(off_plot))[:4])})." if off_plot else "."),
                         suggestion="Reduce the footprint or correct the setbacks."))
    else:
        f.append(Finding(code="FOOTPRINT_IN_PLOT", severity="pass", category="site",
                         message="Building footprint lies within the plot boundary."))
    if plot.footprint_provisional:
        f.append(Finding(code="FOOTPRINT_PROVISIONAL", severity="unverified", category="site",
                         message="Footprint is provisional: setbacks were not confirmed against local rules.",
                         suggestion="Confirm setbacks with the local authority or an architect."))
    if plot.north_rotation_deg == 0:
        f.append(Finding(code="ORIENTATION_ASSUMED", severity="info", category="site",
                         message="Plot edges are assumed to align with true north/south/east/west."))

    floors = sorted(plan.floors, key=lambda x: x.level)
    if not floors:
        f.append(Finding(code="NO_FLOORS", severity="fail", category="geometry", message="The plan has no floors."))
    for floor in floors:
        f.extend(_validate_floor(plan, floor, len(floors), required_rooms))

    # ------------------------------------------------------------ multi floor
    if len(floors) > 1:
        stairs = [(fl.level, next((r for r in fl.rooms if r.type == "staircase"), None)) for fl in floors]
        missing = [lvl for lvl, s in stairs if s is None]
        if missing:
            f.append(Finding(code=ErrorCode.MULTI_FLOOR_ALIGNMENT_FAILED.value, severity="fail", category="multi_floor",
                             message=f"Staircase missing on floor level(s) {missing}.",
                             suggestion="Every floor of a multi-storey house needs the staircase."))
        else:
            base = stairs[0][1].rect  # type: ignore[union-attr]
            misaligned = [lvl for lvl, s in stairs[1:]
                          if abs(s.rect.x - base.x) > 1 or abs(s.rect.y - base.y) > 1  # type: ignore[union-attr]
                          or abs(s.rect.w - base.w) > 1 or abs(s.rect.h - base.h) > 1]  # type: ignore[union-attr]
            if misaligned:
                f.append(Finding(code=ErrorCode.MULTI_FLOOR_ALIGNMENT_FAILED.value, severity="fail", category="multi_floor",
                                 message=f"Staircase on level(s) {misaligned} does not align with the ground floor stair.",
                                 object_ids=[s.id for _, s in stairs if s]))  # type: ignore[union-attr]
            else:
                f.append(Finding(code="STAIR_ALIGNED", severity="pass", category="multi_floor",
                                 message="Staircase occupies the same position on every floor."))
        # a basement car lift: the same platform in the basement and in the ground-floor parking above it
        base_fl, ground_fl = next((x for x in floors if x.level == -1), None), next((x for x in floors if x.level == 0), None)
        if base_fl is not None and ground_fl is not None and (base_fl.car_lift is not None or ground_fl.car_lift is not None):
            a, b = base_fl.car_lift, ground_fl.car_lift
            if a is None or b is None or max(abs(a.x - b.x), abs(a.y - b.y), abs(a.w - b.w), abs(a.h - b.h)) > 1:
                f.append(Finding(code="CAR_LIFT_MISALIGNED", severity="fail", category="multi_floor",
                                 message="The car lift is not at the same place in the basement and in the ground-floor "
                                         "parking.",
                                 suggestion="Regenerate the plan; the car lift must stand over the basement parking."))
        for lower, upper in zip(floors, floors[1:]):
            for v in [r for r in upper.rooms if r.type == "void"]:
                below = lower.room(v.above) if v.above else None
                if below is None or below.rect != v.rect:
                    f.append(Finding(code="VOID_MISALIGNED", severity="fail", category="multi_floor", level=upper.level,
                                     object_ids=[v.id], message=f"{v.name} is not exactly over the room it opens onto."))
            ratio = wall_alignment_ratio(lower, upper)
            f.append(Finding(code="WALL_ALIGNMENT", severity="info", category="multi_floor", level=upper.level,
                             message=(f"{ratio * 100:.0f}% of {upper.name} interior wall length sits on walls below. "
                                      "Visual alignment is not proof of structural adequacy.")))

    # ------------------------------------------------------------ escape routes (a warning, never a fail)
    eg = analyse_egress(plan)
    for r in eg.flagged:
        f.append(Finding(code="LONG_EGRESS", severity="warning", category="circulation", level=r.level, object_ids=[r.room_id],
                         message=f"{r.name} is {r.travel_m:.1f} m from the way out with only one way out "
                                 f"(guide: {MAX_TRAVEL_M:.0f} m).",
                         suggestion="Shorten the route, add a second way out, or have an architect review the escape routes."))
    for d in eg.dead_ends:
        f.append(Finding(code="LONG_EGRESS", severity="warning", category="circulation", level=d.level, object_ids=[d.room_id],
                         message=f"{d.name} is a dead-end passage {d.length_m:.1f} m long (guide: {MAX_DEAD_END_M:.0f} m).",
                         suggestion="Shorten the passage or give it a second way out."))

    # ------------------------------------------------------------ professional
    for code, msg in (
        ("STRUCTURE_UNVERIFIED", "Structural design (columns, beams, foundations) has not been assessed."),
        ("BYELAWS_UNVERIFIED", "Local building bye-laws (FAR/FSI, coverage, height, setbacks) have not been checked."),
        ("FIRE_MEP_UNVERIFIED", "Fire safety, plumbing, electrical and drainage design have not been assessed."),
    ):
        f.append(Finding(code=code, severity="unverified", category="professional", message=msg,
                         suggestion="A qualified architect/engineer must review before construction or submission."))

    valid = not any(x.severity == "fail" for x in f)
    return ValidationReport(valid=valid, validator_version=VALIDATOR_VERSION, findings=f)


def _home_entry(floor: FloorPlan, rooms: list, graph: dict[str, set[str]]) -> list[Finding]:
    """A home is entered through one front door (off the common lobby, or from outside), and every room of it is
    reached from that door inside the home, never by going back out through the common lobby or stairs."""
    out: list[Finding] = []
    unit = {r.id: unit_of(r.unit) for r in rooms}
    if COMMON not in unit.values():
        return out
    for u in sorted({x for x in unit.values() if x != COMMON}):
        members = {rid for rid, x in unit.items() if x == u}
        home = "The home" if u == HOME else f"The {u.lower()}"
        fronts = [e for e in floor.access if {unit.get(e.a), unit.get(e.b)} == {COMMON, u}]
        doors = sorted({e.a if e.a in members else e.b for e in fronts})
        if len(fronts) > 1:
            names = ", ".join(floor.room(d).name for d in doors)
            out.append(Finding(code="HOME_ENTERED_TWICE", severity="fail", category="circulation", level=floor.level,
                               object_ids=doors, message=f"{home} has {len(fronts)} doors from the common lobby ({names}); "
                                                         "a home has one front door."))
        # the front door is the one into the home's best hall (its living room); rooms reached only by another door
        # from the lobby stand outside the home
        front = min(doors, key=lambda d: (front_door_rank(floor.room(d).type), d)) if doors else None
        entries = ({front} if front else set()) | {o.rooms[0] for o in floor.openings
                                                   if o.kind in ("main_door", "side_door") and o.rooms[0] in members}
        if not entries:
            continue  # nothing of this home is reached at all: ROOM_UNREACHABLE says so
        seen, todo = set(entries), sorted(entries)
        while todo:
            cur = todo.pop()
            for nb in graph.get(cur, ()):
                if nb in members and nb not in seen:
                    seen.add(nb)
                    todo.append(nb)
        for r in rooms:
            if r.id in members and r.id not in seen and r.type not in ("parking", "void", "shaft"):
                out.append(Finding(code="ROOM_OUTSIDE_HOME", severity="fail", category="circulation", level=floor.level,
                                   object_ids=[r.id], message=f"{r.name} is reached from the common lobby, not from inside "
                                                              f"the home: {home.lower()}'s rooms must open off its own halls."))
    return out


def validate_floor(plan: BuildingPlan, floor: FloorPlan, n_floors: int) -> list[Finding]:
    """Floor-only checks (used by the generator to discard candidates early)."""
    return _validate_floor(plan, floor, n_floors, None)


def _validate_floor(plan: BuildingPlan, floor: FloorPlan, n_floors: int,
                    required_rooms: dict[int, list[str]] | None) -> list[Finding]:
    f: list[Finding] = []
    lvl = floor.level
    unit = plan.display_unit
    fp = plan.plot.footprint
    rooms = floor.rooms
    ids = {r.id for r in rooms}

    if len(ids) != len(rooms):
        f.append(Finding(code="DUPLICATE_ROOM_ID", severity="fail", category="geometry", level=lvl,
                         message="Duplicate room identifiers."))

    # required rooms present
    for rid in (required_rooms or {}).get(lvl, []):
        if rid not in ids:
            f.append(Finding(code="REQUIRED_ROOM_MISSING", severity="fail", category="program", level=lvl,
                             object_ids=[rid], message=f"Required room {rid} is missing on {floor.name}."))

    # containment
    outside = [r.id for r in rooms if not fp.contains(r.rect)]
    for rid in outside:
        f.append(Finding(code=ErrorCode.ROOM_OUTSIDE_FOOTPRINT.value, severity="fail", category="geometry", level=lvl,
                         object_ids=[rid], message=f"{floor.room(rid).name} extends outside the building footprint.",  # type: ignore[union-attr]
                         suggestion="Move or shrink the room."))
    degenerate = [r for r in rooms if r.rect.w <= TOL_MM or r.rect.h <= TOL_MM]
    for r in degenerate:
        f.append(Finding(code="DEGENERATE_ROOM", severity="fail", category="geometry", level=lvl, object_ids=[r.id],
                         message=f"{r.name} has zero width or depth."))

    # overlap
    overlaps = 0
    for a, b in combinations(rooms, 2):
        if a.rect.intersection_area(b.rect) > OVERLAP_TOL_MM2:
            overlaps += 1
            f.append(Finding(code=ErrorCode.GEOMETRY_OVERLAP.value, severity="fail", category="geometry", level=lvl,
                             object_ids=[a.id, b.id], message=f"{a.name} overlaps {b.name}.",
                             suggestion="Rooms may share walls but must not overlap."))
    if not outside and not overlaps:
        f.append(Finding(code="ROOMS_CONTAINED", severity="pass", category="geometry", level=lvl,
                         message=f"{floor.name}: all rooms inside the footprint, no overlaps."))
    if rooms:
        gap = fp.to_shapely().difference(unary_union([r.rect.to_shapely() for r in rooms])).area
        if gap > 0.05e6:
            f.append(Finding(code="UNASSIGNED_SPACE", severity="warning", category="geometry", level=lvl,
                             message=f"{floor.name}: {gap / 1e6:.1f} m² of the footprint is not assigned to any room."))

    # dimensions
    dim_fail = 0
    lobby_cap = lobby_cap_m2(fp.area / 1e6)
    shared = plan.house_type == "apartment"  # an apartment's corridor and lobbies serve the whole floor
    for r in rooms:
        s = r.spec
        c = r.clear
        cat = CATALOG.get(r.type)
        label = r.name
        if c.short_side + 1.0 < s.min_short_mm or c.long_side + 1.0 < s.min_long_mm:
            dim_fail += 1
            f.append(Finding(code="MIN_DIMENSION", severity="fail", category="dimensions", level=lvl, object_ids=[r.id],
                             message=(f"{label} clear size {format_length_with_unit(c.w, unit)} × "
                                      f"{format_length_with_unit(c.h, unit)} is below the minimum "
                                      f"{format_length_with_unit(s.min_short_mm, unit)} × "
                                      f"{format_length_with_unit(s.min_long_mm, unit)}."),
                             suggestion="Enlarge the room or reduce the program."))
        if r.clear_area_m2 + 1e-3 < s.min_area_m2:
            dim_fail += 1
            f.append(Finding(code="MIN_AREA", severity="fail", category="dimensions", level=lvl, object_ids=[r.id],
                             message=(f"{label} clear area {format_area(r.clear_area_m2, unit)} is below the minimum "
                                      f"{format_area(s.min_area_m2, unit)}.")))
        if c.short_side > 0 and c.long_side / c.short_side > s.max_aspect * 1.02:
            f.append(Finding(code="ASPECT_RATIO", severity="warning", category="dimensions", level=lvl, object_ids=[r.id],
                             message=f"{label} is elongated (ratio {c.long_side / c.short_side:.1f}:1)."))
        if r.type == "lobby" and r.clear_area_m2 > lobby_cap * 1.05 and not shared:
            f.append(Finding(code="CIRCULATION_OVERSIZED", severity="warning", category="dimensions", level=lvl,
                             object_ids=[r.id],
                             message=(f"{floor.name}: the {label.lower()} is larger than needed "
                                      f"({format_area(r.clear_area_m2, unit)}; about {format_area(lobby_cap, unit)} is enough) "
                                      "— this arrangement could not use the space better."),
                             suggestion="Add a room or an open terrace on this floor, or choose another option."))
        if r.type == "passage" and c.short_side > PASSAGE_MAX_WIDTH_MM * 1.02:
            f.append(Finding(code="CIRCULATION_OVERSIZED", severity="warning", category="dimensions", level=lvl,
                             object_ids=[r.id],
                             message=(f"{floor.name}: the {label.lower()} is {format_length_with_unit(c.short_side, unit)} "
                                      "wide — wider than a corridor needs to be.")))
        if cat and cat.category not in ("open", "circulation") and r.clear_area_m2 > s.target_area_m2 * 1.35:
            f.append(Finding(code="ROOM_OVERSIZED", severity="info", category="dimensions", level=lvl, object_ids=[r.id],
                             message=(f"{label} is {r.clear_area_m2 / s.target_area_m2 * 100 - 100:.0f}% larger than "
                                      f"its target ({format_area(s.target_area_m2, unit)}).")))
    if not dim_fail:
        f.append(Finding(code="MIN_DIMENSIONS_OK", severity="pass", category="dimensions", level=lvl,
                         message=f"{floor.name}: every room meets its configured minimum clear size and area."))

    # openings
    walls = {w.id: w for w in floor.walls}
    op_fail = 0
    for o in floor.openings:
        w = walls.get(o.wall_id)
        if w is None or sorted(o.rooms) != sorted(w.rooms):
            op_fail += 1
            f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="openings", level=lvl,
                             object_ids=[o.id], message=f"Opening {o.id} is not on a valid wall segment."))
            continue
        lo, hi = _usable(w, floor)
        a = _along(o)
        if a - o.width / 2 < lo - TOL_MM or a + o.width / 2 > hi + TOL_MM:
            op_fail += 1
            f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="openings", level=lvl,
                             object_ids=[o.id, *o.rooms], message=f"{o.kind.replace('_', ' ').title()} {o.id} does not fit its wall."))
        if o.kind in ("door", "opening") and w.kind == "party":
            op_fail += 1
            f.append(Finding(code="DOOR_THROUGH_PARTY_WALL", severity="fail", category="openings", level=lvl,
                             object_ids=[o.id, *o.rooms],
                             message=f"{o.kind.title()} {o.id} goes through a wall shared with another home."))
        if o.kind in ("window", "ventilator", "main_door", "side_door"):
            others = [x for x in w.rooms]
            on_open = len(others) == 2 and any((floor.room(x).type == "terrace") for x in others)  # type: ignore[union-attr]
            # a narrow plot's front door from the car porch (open parking on the road side)
            on_open = on_open or (o.kind == "main_door" and porch_side(floor, plan, w) is not None)
            outer = ("exterior", "corridor") if o.kind in ("main_door", "side_door") else ("exterior",)
            if w.kind not in outer or (len(w.rooms) != 1 and not on_open):
                op_fail += 1
                f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="openings", level=lvl,
                                 object_ids=[o.id], message=f"{o.kind} {o.id} is not on an exterior wall."))
    by_line: dict[tuple, list[Opening]] = {}
    for o in floor.openings:
        w = walls.get(o.wall_id)
        if w is None:
            continue
        by_line.setdefault((w.orientation, round(w.line, 0)), []).append(o)
    for ops in by_line.values():
        ops.sort(key=_along)
        for a, b in zip(ops, ops[1:]):
            if _along(a) + a.width / 2 > _along(b) - b.width / 2 + TOL_MM:
                op_fail += 1
                f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="openings", level=lvl,
                                 object_ids=[a.id, b.id], message=f"Openings {a.id} and {b.id} collide."))
    if not op_fail:
        f.append(Finding(code="OPENINGS_OK", severity="pass", category="openings", level=lvl,
                         message=f"{floor.name}: all doors and windows sit on valid wall segments without collisions."))

    # entrance
    if lvl == 0:
        road = plan.plot.road_side
        for e in plan.plot.footprint_spec().entrances:
            kind = "main_door" if e.role == "main" else "side_door"
            # a staircase's own entrance (an independent house whose stairs stand outside the home) may open
            # from any side its lobby meets
            any_side = e.role == "secondary" and e.unit == COMMON
            good = [o for o in floor.openings if o.kind == kind and walls.get(o.wall_id)
                    and (any_side or walls[o.wall_id].exterior_direction == e.direction
                         or (kind == "main_door" and porch_side(floor, plan, walls[o.wall_id]) == e.direction))
                    and unit_of(getattr(floor.room(o.rooms[0]), "unit", None)) == e.unit]
            if any_side:
                if good:
                    side = walls[good[0].wall_id].exterior_direction
                    f.append(Finding(code="STAIR_ENTRANCE_OK", severity="pass", category="circulation", level=lvl,
                                     message=f"The staircase has its own entrance from the {side} side, outside the home."))
                else:
                    f.append(Finding(code="NO_STAIR_ENTRANCE", severity="fail", category="circulation", level=lvl,
                                     message="The staircase lobby has no entrance from outside.",
                                     suggestion="Place the staircase against an outside wall."))
                continue
            where = f"road ({road})" if e.direction == road else e.direction
            if e.role == "main" and not good:
                f.append(Finding(code="NO_MAIN_ENTRANCE", severity="fail", category="circulation", level=lvl,
                                 message=f"No main entrance on the {where} side.",
                                 suggestion="Place the living room or lobby on the road side."))
            elif e.role == "main":
                f.append(Finding(code="MAIN_ENTRANCE_OK", severity="pass", category="circulation", level=lvl,
                                 message=f"Main entrance opens from the {where} side."))
            elif not good:
                f.append(Finding(code="NO_SECONDARY_ENTRANCE", severity="warning", category="circulation", level=lvl,
                                 message=f"No second entrance could be placed on the {e.direction} side."))

    # connectivity
    landing = lvl > 0 and landing_entry(rooms)
    op_ids = {o.id: o for o in floor.openings}
    graph: dict[str, set[str]] = {r.id: set() for r in rooms}
    for e in floor.access:
        o = op_ids.get(e.opening_id)
        if o is None or sorted([e.a, e.b]) != sorted(o.rooms):
            f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="circulation", level=lvl,
                             message=f"Access link {e.a}–{e.b} has no matching opening."))
            continue
        ua, ub = unit_of(getattr(floor.room(e.a), "unit", None)), unit_of(getattr(floor.room(e.b), "unit", None))
        ra, rb = floor.room(e.a), floor.room(e.b)
        if ua != ub and COMMON in (ua, ub) and ra is not None and rb is not None and not (
                may_enter(ra.unit, ra.type, rb.unit, rb.type, HUB_TYPES, landing)
                or may_enter(rb.unit, rb.type, ra.unit, ra.type, HUB_TYPES, landing)):
            f.append(Finding(code="FLAT_ENTRY_INVALID", severity="fail", category="circulation", level=lvl,
                             object_ids=[e.a, e.b],
                             message="A home must be entered through its front door from the common lobby."))
        if ua != ub and COMMON not in (ua, ub):
            f.append(Finding(code="HOMES_CONNECTED", severity="fail", category="circulation", level=lvl,
                             object_ids=[e.a, e.b], message="Two separate homes are connected by a door."))
        graph.setdefault(e.a, set()).add(e.b)
        graph.setdefault(e.b, set()).add(e.a)
    if lvl == 0:
        start = floor.entrance_room_id
    else:
        start = next((r.id for r in rooms if r.type == "staircase"), None)
    starts = {start} if start else set()
    if lvl != 0:  # upstairs every home is reached from its own staircase
        starts |= {r.id for r in rooms if r.type == "staircase"}
    if lvl == 0:  # every home on the floor is entered through its own door
        starts |= {o.rooms[0] for o in floor.openings if o.kind in ("main_door", "side_door")}
    reach: set[str] = set()
    if starts:
        dq = deque(sorted(starts))
        reach |= starts
        while dq:
            cur = dq.popleft()
            for nb in graph.get(cur, ()):
                if nb not in reach:
                    reach.add(nb)
                    dq.append(nb)
    unreachable = [r for r in rooms if r.id not in reach and r.type not in ("parking", "void", "shaft")]
    for r in unreachable:
        f.append(Finding(code="ROOM_UNREACHABLE", severity="fail", category="circulation", level=lvl, object_ids=[r.id],
                         message=f"{r.name} cannot be reached from the {'entrance' if lvl == 0 else 'staircase'}.",
                         suggestion="Rearrange rooms so it shares a wall with a hall, dining or passage."))
    f += _home_entry(floor, rooms, graph)
    for r in rooms:
        # a lift's doors open onto a hall where people wait for it, never only into the staircase
        halls = [n for n in graph.get(r.id, ()) if getattr(floor.room(n), "type", None) in LIFT_HALLS]
        if r.type == "lift" and not halls:
            f.append(Finding(code="LIFT_NO_HALL", severity="fail", category="circulation", level=lvl, object_ids=[r.id],
                             message=f"{floor.name}: the lift does not open onto a lobby or hall.",
                             suggestion="Place the lift beside the stair lobby so its doors open onto it."))
    if not unreachable and start:
        f.append(Finding(code="CONNECTIVITY_OK", severity="pass", category="circulation", level=lvl,
                         message=f"{floor.name}: every room is reachable through doors or openings."))
    for r in rooms:
        if r.attached_to:
            nbs = graph.get(r.id, set())
            if nbs and nbs != {r.attached_to}:
                f.append(Finding(code="ATTACHED_BATH_ACCESS", severity="warning", category="circulation", level=lvl,
                                 object_ids=[r.id], message=f"{r.name} is not entered only from its bedroom."))

    # a door must not stand open across a hall: hinged at a corner its leaf folds against the wall, or the hall
    # leaves room to walk past the open leaf
    for o in floor.openings:
        into = floor.room(o.swing_room) if o.swing_room else None
        if o.kind not in ("door", "main_door", "side_door") or into is None or into.type not in HUB_TYPES:
            continue
        c = into.clear
        lo, hi, depth = (c.x, c.x + c.w, c.h) if o.orientation == "h" else (c.y, c.y + c.h, c.w)
        a = _along(o)
        hinge_at = a - o.width / 2 if o.hinge != "end" else a + o.width / 2
        rests = min(abs(hinge_at - lo), abs(hi - hinge_at)) <= DOOR_FOLD_TOL_MM
        # a passage must leave the way past the open door wherever it is hung; another hall unless the leaf
        # rests against a wall there
        need = DOOR_PASSAGE_CLEAR_MM if into.type == "passage" else DOOR_WAY_CLEAR_MM
        if (into.type == "passage" or not rests) and depth - o.width < need:
            f.append(Finding(code="DOOR_BLOCKS_WAY", severity="warning", category="circulation", level=lvl,
                             object_ids=[o.id, into.id],
                             message=f"The door into the {into.name.lower()} stands open across it, leaving under "
                                     f"{need / 10:.0f} cm to walk past.",
                             suggestion="Widen the passage, or open the door into the room."))

    # a toilet door and the kitchen door facing each other across a passage or hall (a preference, never a failure)
    walls_by_id = {w.id: w for w in floor.walls}
    doors_of: dict[str, dict[str, list[tuple[float, float]]]] = {}  # hall -> {"bathroom"|"kitchen": [(wall line, along)]}
    for o in floor.openings:
        if o.kind != "door" or len(o.rooms) != 2 or (w := walls_by_id.get(o.wall_id)) is None:
            continue
        types = [(rm.type if (rm := floor.room(x)) is not None else "") for x in o.rooms]
        for i, hall_id in enumerate(o.rooms):
            if types[i] in HUB_TYPES and types[1 - i] in ("bathroom", "kitchen"):
                doors_of.setdefault(hall_id, {}).setdefault(types[1 - i], []).append((w.line, _along(o)))
    for hall_id, by_type in sorted(doors_of.items()):
        if any(abs(a[0] - b[0]) > TOL_MM and abs(a[1] - b[1]) <= TOILET_KITCHEN_FACING_MM
               for a in by_type.get("bathroom", []) for b in by_type.get("kitchen", [])):
            hall = floor.room(hall_id)
            f.append(Finding(code="TOILET_FACES_KITCHEN", severity="warning", category="circulation", level=lvl,
                             object_ids=[hall_id], message=f"A toilet door faces the kitchen door across the "
                                                           f"{hall.name.lower() if hall else 'hall'}.",
                             suggestion="Move one of the doors along the wall, or open the toilet off another hall."))

    # daylight / ventilation (heuristics)
    windows: dict[str, float] = {}
    for o in floor.openings:
        if o.kind in ("window", "ventilator"):
            host = next((x for x in o.rooms if (rm := floor.room(x)) is not None and rm.type != "terrace"), o.rooms[0])
            windows[host] = windows.get(host, 0) + o.width
    for r in rooms:
        if r.is_open or r.type in ("lobby", "passage"):
            continue
        has = windows.get(r.id, 0)
        if r.spec.exterior == "hard" and has == 0:
            f.append(Finding(code="HABITABLE_NO_WINDOW", severity="fail", category="daylight", level=lvl, object_ids=[r.id],
                             message=f"{r.name} has no window to the outside.",
                             suggestion="Place the room against an exterior wall."))
        elif r.type == "bathroom" and has == 0:
            f.append(Finding(code="BATH_NO_VENT", severity="warning", category="daylight", level=lvl, object_ids=[r.id],
                             message=f"{r.name} has no external ventilator; a duct / exhaust fan is required."))
        elif r.spec.exterior == "soft" and has == 0:
            f.append(Finding(code="NO_WINDOW", severity="warning", category="daylight", level=lvl, object_ids=[r.id],
                             message=f"{r.name} has no external window."))
        elif CATALOG[r.type].category == "habitable" and has * WINDOW_HEIGHT_MM < GLAZING_RATIO * r.clear.area:
            f.append(Finding(code="LOW_GLAZING", severity="warning", category="daylight", level=lvl, object_ids=[r.id],
                             message=f"{r.name}: window area is below 1/10 of floor area (design heuristic)."))

    # staircase(s)
    for s in [x for x in [floor.stair, *floor.extra_stairs] if x is not None]:
        problems = []
        if s.flight_width + 1 < MIN_FLIGHT_MM:
            problems.append(f"flight width {s.flight_width:.0f} mm < {MIN_FLIGHT_MM:.0f} mm")
        if s.tread_mm + 1 < MIN_TREAD_MM:
            problems.append(f"tread {s.tread_mm:.0f} mm < {MIN_TREAD_MM:.0f} mm")
        if s.riser_mm > MAX_RISER_MM:
            problems.append(f"riser {s.riser_mm:.0f} mm > {MAX_RISER_MM:.0f} mm")
        if problems:
            f.append(Finding(code="STAIR_GEOMETRY", severity="fail", category="circulation", level=lvl,
                             object_ids=[s.room_id], message="Staircase geometry: " + "; ".join(problems) + ".",
                             suggestion="Enlarge the stair well."))
        else:
            f.append(Finding(code="STAIR_GEOMETRY_OK", severity="pass", category="circulation", level=lvl,
                             object_ids=[s.room_id],
                             message=(f"Dog-leg stair: {s.risers} risers of {s.riser_mm:.0f} mm, treads {s.tread_mm:.0f} mm, "
                                      f"flights {s.flight_width:.0f} mm wide (design heuristics).")))
    if floor.stair is None and n_floors > 1:
        f.append(Finding(code="STAIR_MISSING", severity="fail", category="circulation", level=lvl,
                         message=f"{floor.name} has no staircase."))
    return f


def wall_alignment_ratio(lower: FloorPlan, upper: FloorPlan) -> float:
    total = 0.0
    aligned = 0.0
    for w in upper.walls:
        if w.kind != "interior":
            continue
        length = w.end - w.start
        total += length
        for lw in lower.walls:
            if lw.orientation != w.orientation or abs(lw.line - w.line) > max(lw.thickness, w.thickness) / 2:
                continue
            ov = min(lw.end, w.end) - max(lw.start, w.start)
            if ov > 0:
                aligned += ov
    return min(1.0, aligned / total) if total else 1.0
