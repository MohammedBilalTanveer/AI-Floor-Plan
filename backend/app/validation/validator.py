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
from app.domain.catalog import CATALOG
from app.domain.findings import Finding, ValidationReport
from app.domain.plan import BuildingPlan, FloorPlan, Opening, WallSegment
from app.domain.units import TOL_MM, format_area, format_length_with_unit

VALIDATOR_VERSION = "1.0.0"
OVERLAP_TOL_MM2 = 100.0
MIN_FLIGHT_MM = 900.0
MIN_TREAD_MM = 250.0
MAX_RISER_MM = 190.0
GLAZING_RATIO = 0.10
WINDOW_HEIGHT_MM = 1200.0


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


def validate_plan(plan: BuildingPlan, required_rooms: dict[int, list[str]] | None = None) -> ValidationReport:
    f: list[Finding] = []
    unit = plan.display_unit
    plot = plan.plot
    fp = plot.footprint

    # ------------------------------------------------------------------ site
    if not plot.rect.contains(fp):
        f.append(Finding(code=ErrorCode.ROOM_OUTSIDE_FOOTPRINT.value, severity="fail", category="site",
                         message="The building footprint extends outside the plot.",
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
        for lower, upper in zip(floors, floors[1:]):
            ratio = wall_alignment_ratio(lower, upper)
            f.append(Finding(code="WALL_ALIGNMENT", severity="info", category="multi_floor", level=upper.level,
                             message=(f"{ratio * 100:.0f}% of {upper.name} interior wall length sits on walls below. "
                                      "Visual alignment is not proof of structural adequacy.")))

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
        if o.kind in ("window", "ventilator", "main_door"):
            others = [x for x in w.rooms]
            on_open = len(others) == 2 and any((floor.room(x).type == "terrace") for x in others)  # type: ignore[union-attr]
            if w.kind != "exterior" or (len(w.rooms) != 1 and not on_open):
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
        mains = [o for o in floor.openings if o.kind == "main_door"]
        road = plan.plot.road_side
        good = [o for o in mains if walls.get(o.wall_id) and walls[o.wall_id].exterior_direction == road]
        if not good:
            f.append(Finding(code="NO_MAIN_ENTRANCE", severity="fail", category="circulation", level=lvl,
                             message=f"No main entrance on the road ({road}) side.",
                             suggestion="Place the living room or lobby on the road side."))
        else:
            f.append(Finding(code="MAIN_ENTRANCE_OK", severity="pass", category="circulation", level=lvl,
                             message=f"Main entrance opens from the {road} road side."))

    # connectivity
    op_ids = {o.id: o for o in floor.openings}
    graph: dict[str, set[str]] = {r.id: set() for r in rooms}
    for e in floor.access:
        o = op_ids.get(e.opening_id)
        if o is None or sorted([e.a, e.b]) != sorted(o.rooms):
            f.append(Finding(code=ErrorCode.OPENING_INVALID.value, severity="fail", category="circulation", level=lvl,
                             message=f"Access link {e.a}–{e.b} has no matching opening."))
            continue
        graph.setdefault(e.a, set()).add(e.b)
        graph.setdefault(e.b, set()).add(e.a)
    if lvl == 0:
        start = floor.entrance_room_id
    else:
        start = next((r.id for r in rooms if r.type == "staircase"), None)
    reach: set[str] = set()
    if start:
        dq = deque([start])
        reach.add(start)
        while dq:
            cur = dq.popleft()
            for nb in graph.get(cur, ()):
                if nb not in reach:
                    reach.add(nb)
                    dq.append(nb)
    unreachable = [r for r in rooms if r.id not in reach and r.type != "parking"]
    for r in unreachable:
        f.append(Finding(code="ROOM_UNREACHABLE", severity="fail", category="circulation", level=lvl, object_ids=[r.id],
                         message=f"{r.name} cannot be reached from the {'entrance' if lvl == 0 else 'staircase'}.",
                         suggestion="Rearrange rooms so it shares a wall with a hall, dining or passage."))
    if not unreachable and start:
        f.append(Finding(code="CONNECTIVITY_OK", severity="pass", category="circulation", level=lvl,
                         message=f"{floor.name}: every room is reachable through doors or openings."))
    for r in rooms:
        if r.attached_to:
            nbs = graph.get(r.id, set())
            if nbs and nbs != {r.attached_to}:
                f.append(Finding(code="ATTACHED_BATH_ACCESS", severity="warning", category="circulation", level=lvl,
                                 object_ids=[r.id], message=f"{r.name} is not entered only from its bedroom."))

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

    # staircase
    if floor.stair is not None:
        s = floor.stair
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
    elif n_floors > 1:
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
