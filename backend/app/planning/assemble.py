"""Turn sized room cells (world mm) into a complete canonical FloorPlan."""
from __future__ import annotations

import math

from app.domain.geometry import Rect
from app.domain.orientation import zone_of_point
from app.domain.plan import FloorPlan, Opening, PlotGeometry, RoomGeometry, StairGeometry, WallSpec
from app.planning.openings import OpeningPlanner, RoomInfo
from app.planning.walls import OPEN_TYPES, build_walls, clear_rects, exterior_sides
from app.schemas.requirements import RoomInstance

MAX_RISER_MM = 175.0
MAX_FLIGHT_MM = 1200.0
MIN_TREAD_MM = 250.0
STAIR_GAP_MM = 100.0


def stair_geometry(room_id: str, clear: Rect, access_opening: Opening | None, level: int, floors: int,
                   wall: WallSpec) -> StairGeometry:
    axis = "y" if clear.h >= clear.w else "x"
    long_side = clear.h if axis == "y" else clear.w
    short_side = clear.w if axis == "y" else clear.h
    risers = math.ceil(wall.floor_to_floor_mm / MAX_RISER_MM - 1e-9)
    if risers % 2:
        risers += 1
    treads = risers // 2 - 1
    # landing depth equals flight width; shrink the flight (not below 900) so treads keep >= 250 mm
    flight = min(MAX_FLIGHT_MM, (short_side - STAIR_GAP_MM) / 2, long_side - treads * MIN_TREAD_MM)
    flight = max(flight, min(900.0, (short_side - STAIR_GAP_MM) / 2))
    landing = max(flight, 900.0)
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
        connects=[level, level + 1] if level < floors - 1 else [level - 1, level] if level > 0 else [level, level + 1],
        goes_up=level < floors - 1 or floors == 1, goes_down=level > 0,
    )


def build_floor(level: int, name: str, rooms: list[RoomInstance], cells: dict[str, Rect], plot: PlotGeometry,
                wall: WallSpec, *, floors: int, vastu: bool, ventilation: str) -> FloorPlan:
    fp = plot.footprint
    types = {r.id: r.type for r in rooms}
    walls = build_walls(level, cells, types, fp, wall)
    clears = clear_rects(cells, walls)
    infos = [RoomInfo(r.id, r.type, cells[r.id], clears[r.id], r.attached_to) for r in rooms]
    planner = OpeningPlanner(level, infos, walls)
    stair = next((r for r in rooms if r.type == "staircase"), None)
    entrance = None
    start = None
    if level == 0:
        for t in ("living", "lobby", "dining", "family_lounge"):
            e = next((r for r in rooms if r.type == t), None)
            if e:
                entrance = (e.id, plot.road_side)
                break
    else:
        start = stair.id if stair else next((r.id for r in rooms if r.type in ("lobby", "family_lounge", "dining", "living")), None)
    planner.plan_doors(start, entrance, vastu)
    planner.plan_windows(ventilation)

    geoms: list[RoomGeometry] = []
    for r in rooms:
        c = cells[r.id]
        cx, cy = c.center
        geoms.append(RoomGeometry(
            id=r.id, type=r.type, name=r.name, level=level, rect=c.rounded(), clear=clears[r.id].rounded(),
            clear_area_m2=round(clears[r.id].area / 1e6, 3), attached_to=r.attached_to, is_master=r.is_master,
            exterior_sides=[] if r.type in OPEN_TYPES else exterior_sides(c, fp),  # type: ignore[arg-type]
            zone=zone_of_point(cx, cy, plot.width_x_mm, plot.depth_y_mm), is_open=r.type in OPEN_TYPES,
            provenance=r.provenance, spec=r.spec,
        ))
    stair_geom = None
    if stair is not None:
        acc = next((o for o in planner.openings if stair.id in o.rooms and o.kind == "opening"), None)
        stair_geom = stair_geometry(stair.id, clears[stair.id], acc, level, floors, wall)
    entrance_id = entrance[0] if entrance else None
    return FloorPlan(level=level, name=name, rooms=geoms, walls=walls, openings=planner.openings,
                     stair=stair_geom, access=planner.access, entrance_room_id=entrance_id)
