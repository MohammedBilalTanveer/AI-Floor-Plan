"""Turn sized room cells (world mm) into a complete canonical FloorPlan."""
from __future__ import annotations

import math

from app.domain.footprint import COMMON, FootprintSpec, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import dominant_zone_in
from app.domain.plan import FloorPlan, Opening, PlotGeometry, RoomGeometry, StairGeometry, WallSpec
from app.planning.openings import OpeningPlanner, RoomInfo
from app.planning.walls import OPEN_TYPES, build_walls, clear_rects, exterior_sides
from app.schemas.requirements import RoomInstance

MAX_RISER_MM = 175.0
MAX_FLIGHT_MM = 1200.0
MIN_TREAD_MM = 250.0
STAIR_GAP_MM = 100.0
FLOOR_LANDING_MM = 900.0  # the floor landing at the foot of a dog-leg: where flight 2 arrives and flight 1 starts
MIN_FLOOR_LANDING_MM = 750.0  # rather than none, a floor landing a little short of the full 900
ENTRY_ROOMS = ("living", "lobby", "dining", "family_lounge")  # where a main entrance opens, in order of preference
SIDE_ENTRY_ROOMS = ENTRY_ROOMS + ("kitchen", "utility", "passage")


def stair_geometry(room_id: str, clear: Rect, access_opening: Opening | None, level: int, floors: int,
                   wall: WallSpec, lowest: int = 0) -> StairGeometry:
    """``floors``: storeys above ground; ``lowest``: -1 when there is a basement."""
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
    flight = max(flight, min(900.0, (short_side - STAIR_GAP_MM) / 2))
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
    return StairGeometry(
        room_id=room_id, rect=clear, axis=axis, flight_width=round(flight, 1), landing_depth=round(landing, 1),
        risers=risers, riser_mm=round(wall.floor_to_floor_mm / risers, 1), tread_mm=round(tread, 1),
        treads_per_flight=treads, start_end=start_end, first_flight_side=first_side,
        connects=[level, level + 1] if level < floors - 1 else [level - 1, level] if level > lowest else [level, level + 1],
        goes_up=level < floors - 1 or (floors == 1 and lowest == 0), goes_down=level > lowest,
    )


def _meets(cell: Rect, fp: Rect, direction: str) -> bool:
    """The cell reaches the footprint's edge on that world side (whatever lies beyond it)."""
    edge = {"south": (cell.y, fp.y), "north": (cell.y1, fp.y1), "west": (cell.x, fp.x), "east": (cell.x1, fp.x1)}
    a, b = edge[direction]
    return abs(a - b) <= 1.0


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
            room = next((r for t in ENTRY_ROOMS + ("passage",) for r in mine
                         if r.type == t and _meets(cells[r.id], fp, e.direction)), None)                 or next((r for t in ENTRY_ROOMS for r in mine if r.type == t), None)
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
                wall: WallSpec, *, floors: int, vastu: bool, ventilation: str, lowest: int = 0) -> FloorPlan:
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
    planner.plan_doors(starts, entrances, vastu)
    planner.plan_windows(ventilation)

    geoms: list[RoomGeometry] = []
    for r in rooms:
        c = cells[r.id]
        geoms.append(RoomGeometry(
            id=r.id, type=r.type, name=r.name, level=level, rect=c.rounded(), clear=clears[r.id].rounded(),
            clear_area_m2=round(clears[r.id].area / 1e6, 3), attached_to=r.attached_to, is_master=r.is_master,
            exterior_sides=[] if r.type in OPEN_TYPES else exterior_sides(c, fp, spec.sides),  # type: ignore[arg-type]
            zone=dominant_zone_in(c, plot.footprint), is_open=r.type in OPEN_TYPES,
            provenance=r.provenance, spec=r.spec, unit=r.unit, above=r.above,
        ))
    geometries = []
    for s in stairs:
        acc = next((o for o in planner.openings if s.id in o.rooms and o.kind == "opening"), None)
        geometries.append(stair_geometry(s.id, clears[s.id], acc, level, floors, wall, lowest))
    entrance_id = entrances[0][0] if entrances else None
    return FloorPlan(level=level, name=name, rooms=geoms, walls=walls, openings=planner.openings,
                     stair=geometries[0] if geometries else None, extra_stairs=geometries[1:],
                     access=planner.access, entrance_room_id=entrance_id)
