"""Turn sized room cells (world mm) into a complete canonical FloorPlan."""
from __future__ import annotations

import math

from app.domain.footprint import COMMON, FootprintSpec, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import dominant_zone_in
from app.domain.plan import CounterPlacement, FloorPlan, Gate, Opening, PlotGeometry, RoomGeometry, StairGeometry, WallSpec
from app.planning.counter import place_counter
from app.planning.openings import OpeningPlanner, RoomInfo
from app.planning.walls import OPEN_TYPES, build_walls, clear_rects, exterior_sides
from app.rules.vastu import door_spot, load_profile, main_door_target, pada_overrides
from app.rules.vastu_detailed import clockwise_first_side
from app.schemas.requirements import RoomInstance

MAX_RISER_MM = 175.0
MAX_FLIGHT_MM = 1200.0
MIN_TREAD_MM = 250.0
STAIR_GAP_MM = 100.0
MIN_STAIR_GAP_MM = 40.0  # a narrow well: the flights almost meet, the railing on the inner edge of each
FLOOR_LANDING_MM = 900.0  # the floor landing at the foot of a dog-leg: where flight 2 arrives and flight 1 starts
MIN_FLOOR_LANDING_MM = 750.0  # rather than none, a floor landing a little short of the full 900
ENTRY_ROOMS = ("living", "lobby", "dining", "family_lounge")  # where a main entrance opens, in order of preference
SIDE_ENTRY_ROOMS = ENTRY_ROOMS + ("kitchen", "utility", "passage")


def stair_min_long_mm(floor_to_floor_mm: float) -> float:
    """The shortest well a dog-leg stair needs for that floor height: two flights of the narrowest permitted treads
    (risers of at most MAX_RISER_MM), the half landing as deep as a 900 flight is wide, the shortest floor landing."""
    risers = math.ceil(floor_to_floor_mm / MAX_RISER_MM - 1e-9)
    risers += risers % 2
    return (risers // 2 - 1) * MIN_TREAD_MM + 900.0 + MIN_FLOOR_LANDING_MM


def stair_geometry(room_id: str, clear: Rect, access_opening: Opening | None, level: int, floors: int,
                   wall: WallSpec, lowest: int = 0, turn_clockwise: bool = False) -> StairGeometry:
    """``floors``: storeys above ground; ``lowest``: -1 when there is a basement. ``turn_clockwise`` (Vastu): the flight
    that starts the climb is the one that makes the stair turn clockwise going up, instead of the one nearest the way
    in. The floor landing at the foot spans the whole width of the well, so either flight is reached from the door
    (measured: doors almost always stand in the outer thirds of the well's width, so a rule for the middle third alone
    never applied); the door is never moved."""
    axis = "y" if clear.h >= clear.w else "x"
    long_side = clear.h if axis == "y" else clear.w
    short_side = clear.w if axis == "y" else clear.h
    risers = math.ceil(wall.floor_to_floor_mm / MAX_RISER_MM - 1e-9)
    if risers % 2:
        risers += 1
    treads = risers // 2 - 1
    # landing depth equals flight width; shrink the flight (not below 900) so treads keep >= 250 mm
    # (the turning landing is as deep as a flight is wide: the flights give way to the floor landing, down to 900)
    flight = min(MAX_FLIGHT_MM, (short_side - STAIR_GAP_MM) / 2, long_side - treads * MIN_TREAD_MM - FLOOR_LANDING_MM)
    flight = max(flight, min(900.0, (short_side - MIN_STAIR_GAP_MM) / 2))
    landing = max(flight, 900.0)
    # a floor landing at the foot (the end the stair is entered from): flight 1 starts from it, flight 2 arrives on
    # it, and it joins both to the opening. Only a well too short for it starts the flights at the wall.
    going = long_side - landing - FLOOR_LANDING_MM
    if treads > 0 and going < treads * MIN_TREAD_MM <= long_side - landing - MIN_FLOOR_LANDING_MM:
        going = treads * MIN_TREAD_MM  # the shortest treads, and what is left (at least 750) for the floor landing
    elif treads <= 0 or going < treads * MIN_TREAD_MM:
        going = long_side - landing
    tread = min(300.0, going / treads) if treads > 0 else 0.0
    start_end, first_side = "low", "low"
    if access_opening is not None:
        cx, cy = access_opening.center
        along, cross = (cy, cx) if axis == "y" else (cx, cy)
        lo, hi = (clear.y, clear.y1) if axis == "y" else (clear.x, clear.x1)
        clo, chi = (clear.x, clear.x1) if axis == "y" else (clear.y, clear.y1)
        start_end = "low" if abs(along - lo) <= abs(along - hi) else "high"
        first_side = "low" if abs(cross - clo) <= abs(cross - chi) else "high"
    if turn_clockwise:
        first_side = clockwise_first_side(axis, start_end)
    return StairGeometry(
        room_id=room_id, rect=clear, axis=axis, flight_width=round(flight, 1), landing_depth=round(landing, 1),
        risers=risers, riser_mm=round(wall.floor_to_floor_mm / risers, 1), tread_mm=round(tread, 1),
        treads_per_flight=treads, start_end=start_end, first_flight_side=first_side,
        connects=[level, level + 1] if level < floors - 1 else [level - 1, level] if level > lowest else [level, level + 1],
        goes_up=level < floors - 1 or (floors == 1 and lowest == 0), goes_down=level > lowest,
    )


LANDING_TOL_MM = 60.0
WALL_REACH_MM = 150.0  # a doorway's reference line to the face of its wall, about
PERSON_MM = 700.0  # of a doorway onto a stair landing, at least this much must open onto the landing


def floor_landing(st: StairGeometry) -> Rect:
    """The stair's foot: the floor-level landing across the whole well, from its ``start_end`` wall to where the first
    tread starts (where a well is too short for one, the first stretch of the flight, entered straight from the door).
    A doorway into the stair is usable only onto it (elsewhere it opens onto the flights, behind their railing, or
    onto the half landing half a storey up)."""
    r = st.rect
    long_side = r.h if st.axis == "y" else r.w
    depth = max(PERSON_MM, long_side - st.landing_depth - st.treads_per_flight * st.tread_mm)
    if st.axis == "y":
        return Rect(x=r.x, y=r.y if st.start_end == "low" else r.y1 - depth, w=r.w, h=depth)
    return Rect(x=r.x if st.start_end == "low" else r.x1 - depth, y=r.y, w=depth, h=r.h)


def off_landing(fl: FloorPlan) -> list[Opening]:
    """Doorways into a staircase that do not open onto its floor landing (see ``floor_landing``): the doorway must
    stand against the landing and overlap it by at least a person's width (a doorway a little wider than the landing
    may run past it beside the first step)."""
    out: list[Opening] = []
    for st in [fl.stair, *fl.extra_stairs]:
        if st is None:
            continue
        zone = floor_landing(st)
        for o in fl.openings:
            if st.room_id not in o.rooms or o.kind in ("window", "ventilator"):
                continue
            x, y = o.center
            along, line = (x, y) if o.orientation == "h" else (y, x)
            zlo, zhi = (zone.x, zone.x1) if o.orientation == "h" else (zone.y, zone.y1)
            plo, phi = (zone.y, zone.y1) if o.orientation == "h" else (zone.x, zone.x1)
            overlap = min(along + o.width / 2, zhi) - max(along - o.width / 2, zlo)
            beside = plo - WALL_REACH_MM - LANDING_TOL_MM <= line <= phi + WALL_REACH_MM + LANDING_TOL_MM
            if not beside or overlap < min(PERSON_MM, o.width) - LANDING_TOL_MM:
                out.append(o)
    return out


def _meets(cell: Rect, fp: Rect, direction: str) -> bool:
    """The cell reaches the footprint's edge on that world side (whatever lies beyond it)."""
    edge = {"south": (cell.y, fp.y), "north": (cell.y1, fp.y1), "west": (cell.x, fp.x), "east": (cell.x1, fp.x1)}
    a, b = edge[direction]
    return abs(a - b) <= 1.0


PORCH_DOOR_MM = 1000.0  # a front door from the car porch needs this much shared wall


def shared_edge(a: Rect, b: Rect) -> float:
    """Length of the boundary two cells share (0 when they only meet at a corner or not at all)."""
    if abs(a.x1 - b.x) <= 1.0 or abs(b.x1 - a.x) <= 1.0:
        return max(0.0, min(a.y1, b.y1) - max(a.y, b.y))
    if abs(a.y1 - b.y) <= 1.0 or abs(b.y1 - a.y) <= 1.0:
        return max(0.0, min(a.x1, b.x1) - max(a.x, b.x))
    return 0.0


def entrances_for(rooms: list[RoomInstance], cells: dict[str, Rect], fp: Rect,
                  spec: FootprintSpec) -> list[tuple[str, str, str]]:
    """(room, world direction, door kind) for each ground-floor entrance, main first. A main entrance opens
    into the unit's hall (the search keeps that room on the road side); a secondary one into the first
    suitable room of the unit that has an open wall on that side."""
    out: list[tuple[str, str, str]] = []
    for e in spec.entrances:
        mine = [r for r in rooms if unit_of(r.unit) == e.unit]
        if e.role == "main":
            # the hall on that side (the search keeps one there); a passage when a flat is entered from its corridor
            # ... or, on a narrow plot, the hall beside the car porch (the front door in the wall between them)
            porches = [cells[r.id] for r in rooms if r.type == "parking" and _meets(cells[r.id], fp, e.direction)]
            room = next((r for t in ENTRY_ROOMS + ("passage",) for r in mine
                         if r.type == t and _meets(cells[r.id], fp, e.direction)), None) \
                or next((r for t in ENTRY_ROOMS for r in mine if r.type == t
                         and any(shared_edge(cells[r.id], p) >= PORCH_DOOR_MM for p in porches)), None) \
                or next((r for t in ENTRY_ROOMS for r in mine if r.type == t), None)
            if room is None and not any(r.type in ENTRY_ROOMS + ("passage",) for r in rooms):
                # an open stilt floor behind the plot gate: the staircase, entered from the parking in front of it
                room = next((r for r in rooms if r.type == "staircase"
                             and any(shared_edge(cells[r.id], p) >= PORCH_DOOR_MM for p in porches)), None)
            if room is not None:
                out.append((room.id, e.direction, "main_door"))
            continue
        # a secondary door: on that side; a staircase's own entrance on any open side its lobby meets, the
        # road side first
        dirs = [e.direction] + ([d for d in ("north", "east", "south", "west") if d != e.direction and spec.kind(d) == "open"]
                                if e.unit == COMMON else [])
        for d in dirs:
            room = next((r for t in SIDE_ENTRY_ROOMS for r in mine
                         if r.type == t and d in exterior_sides(cells[r.id], fp, spec.sides)), None)
            if room is not None:
                out.append((room.id, d, "side_door"))
                break
    return out


def build_floor(level: int, name: str, rooms: list[RoomInstance], cells: dict[str, Rect], plot: PlotGeometry,
                wall: WallSpec, *, floors: int, vastu: bool, ventilation: str, lowest: int = 0,
                steer: frozenset[str] = frozenset(), vastu_profile: str = "vastu-common") -> FloorPlan:
    """``steer``: the vastu-detailed rules (``rules.vastu.steered_rules``) the openings and stairs should try to meet.
    ``vastu_profile``: the active profile; the main door and the plot gate are aimed by its rules (its own entrance
    zones and pada table), never by a fixed profile."""
    fp = plot.footprint
    spec = plot.footprint_spec(level)
    types = {r.id: r.type for r in rooms}
    walls = build_walls(level, cells, types, fp, wall, spec.sides, {r.id: r.unit for r in rooms})
    clears = clear_rects(cells, walls)
    infos = [RoomInfo(r.id, r.type, cells[r.id], clears[r.id], r.attached_to, r.unit) for r in rooms]
    planner = OpeningPlanner(level, infos, walls)
    stairs = [r for r in rooms if r.type == "staircase"]
    entrances: list[tuple[str, str, str]] = []
    starts: list[str] = []
    if level == 0:
        entrances = entrances_for(rooms, cells, fp, spec)
    else:  # upstairs (and below ground) each home is entered from its own staircase
        hub = next((r.id for r in rooms if r.type in ("lobby", "family_lounge", "dining", "living")), None)
        starts = [s.id for s in stairs] or ([hub] if hub else [])
    aim = (lambda w, lo, hi: main_door_target(fp, w, lo, hi, profile_id=vastu_profile)) if vastu and entrances else None
    good = (lambda w, lo, hi: main_door_target(fp, w, lo, hi, profile_id=vastu_profile, good_only=True)) \
        if vastu and entrances and pada_overrides(load_profile(vastu_profile)) else None
    def foot(stair_id: str, first: Opening) -> Rect:  # the floor landing the stair's first opening gives it
        return floor_landing(stair_geometry(stair_id, clears[stair_id], first, level, floors, wall, lowest))
    planner.plan_doors(starts, entrances, vastu, door_target=aim, stair_foot=foot, road=plot.road_side, good_door=good)
    planner.plan_windows(ventilation, prefer_ne="openings_ne" in steer)

    geoms: list[RoomGeometry] = []
    for r in rooms:
        c = cells[r.id]
        geoms.append(RoomGeometry(
            id=r.id, type=r.type, name=r.name, level=level, rect=c.rounded(), clear=clears[r.id].rounded(),
            clear_area_m2=round(clears[r.id].area / 1e6, 3), attached_to=r.attached_to, is_master=r.is_master,
            exterior_sides=[] if r.type in OPEN_TYPES else exterior_sides(c, fp, spec.sides),  # type: ignore[arg-type]
            zone=dominant_zone_in(c, plot.footprint), is_open=r.type in OPEN_TYPES,
            provenance=r.provenance, spec=r.spec, unit=r.unit, above=r.above, open_kitchen=r.open_kitchen,
        ))
    for room in geoms:
        if room.open_kitchen:
            frame = fp
            if room.unit and unit_of(room.unit) != COMMON:
                own = [r.rect for r in geoms if r.unit == room.unit]
                frame = Rect.from_bounds(min(r.x for r in own), min(r.y for r in own),
                                         max(r.x1 for r in own), max(r.y1 for r in own))
            placed = place_counter(room, frame)
            if placed:
                room.counter = CounterPlacement(rect=placed[0], side=placed[1])
    geometries = []
    for s in stairs:
        ways = [o for o in planner.openings if s.id in o.rooms and o.kind in ("opening", "door", "main_door")]
        acc = next((o for o in ways if o.kind == "opening"), ways[0] if ways else None)
        geometries.append(stair_geometry(s.id, clears[s.id], acc, level, floors, wall, lowest,
                                         turn_clockwise="stair_turn" in steer))
    entrance_id = entrances[0][0] if entrances else None
    gate = None
    if entrance_id is not None and types.get(entrance_id) == "staircase":
        gate = plot_gate(cells, types, fp, plot.road_side, vastu, vastu_profile)
    return FloorPlan(level=level, name=name, rooms=geoms, walls=walls, openings=planner.openings,
                     stair=geometries[0] if geometries else None, extra_stairs=geometries[1:],
                     access=planner.access, entrance_room_id=entrance_id, gate=gate)


GATE_END_MM = 300.0  # a gate post's width at each end of the open front
WICKET_MM = 1000.0  # the leaf people walk in through


def plot_gate(cells: dict[str, Rect], types: dict[str, str], fp: Rect, road: str, vastu: bool,
              vastu_profile: str = "vastu-common") -> Gate | None:
    """The gate across an open stilt floor's road front: the whole open (parking) frontage, with the point people
    walk in at on the best Vastu pada that front reaches (else its middle)."""
    along_x = road in ("north", "south")
    line = {"north": fp.y1, "south": fp.y, "east": fp.x1, "west": fp.x}[road]
    spans = [((c.x, c.x1) if along_x else (c.y, c.y1)) for rid, c in cells.items()
             if types[rid] == "parking" and _meets(c, fp, road)]
    if not spans:
        return None
    lo, hi = min(s[0] for s in spans), max(s[1] for s in spans)
    at = (lo + hi) / 2
    if vastu and hi - lo >= WICKET_MM + 2 * GATE_END_MM:
        spot = door_spot(fp, road, "h" if along_x else "v", line, lo + GATE_END_MM, hi - GATE_END_MM, WICKET_MM,  # type: ignore[arg-type]
                         profile_id=vastu_profile)
        if spot is not None:
            at = spot[1]
    pt = (lambda v: (round(v, 1), line)) if along_x else (lambda v: (line, round(v, 1)))
    return Gate(side=road, start=pt(lo), end=pt(hi), entry=pt(at))  # type: ignore[arg-type]
