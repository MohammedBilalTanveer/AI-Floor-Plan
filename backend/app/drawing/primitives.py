"""Canonical plan -> renderer-neutral drawing primitives (world mm, y north).

SVG, PDF and DXF renderers all consume the primitives produced here, so the
three exports are geometrically identical. All dimension text is derived from
geometry; nothing comes from the LLM.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from typing import Literal

from shapely.geometry import MultiPolygon, Polygon, box
from shapely.ops import unary_union

from app.domain.footprint import COMMON
from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan, FloorPlan, Opening, StairGeometry, WallSegment
from app.domain.units import TOL_MM, format_area, format_length

Point = tuple[float, float]
Anchor = Literal["start", "middle", "end"]

LAYERS = ("PLOT", "SETBACK", "ROOMS", "OPEN_PARKING", "OPEN_TERRACE", "FURNITURE", "WALL_EXT", "WALL_INT", "DOOR",
          "WINDOW", "STAIR", "ROOM_LABEL", "DIMENSION", "ENTRANCE", "ANNOTATION", "STRUCTURE")
ZONE_NAMES = (("SW", "S", "SE"), ("W", "C", "E"), ("NW", "N", "NE"))  # rows south -> north, cols west -> east
# outward unit vector of an exterior wall facing each direction (world frame: x east, y north)
OUTWARD = {"south": (0.0, -1.0), "north": (0.0, 1.0), "east": (1.0, 0.0), "west": (-1.0, 0.0)}


@dataclass
class PolygonP:
    layer: str
    rings: list[list[Point]]  # outer ring first, then holes
    style: str
    obj_id: str | None = None


@dataclass
class LineP:
    layer: str
    a: Point
    b: Point
    style: str
    obj_id: str | None = None


@dataclass
class PolylineP:
    layer: str
    points: list[Point]
    style: str
    closed: bool = False


@dataclass
class ArcP:
    layer: str
    center: Point
    radius: float
    start_deg: float
    end_deg: float  # counter-clockwise from start to end
    style: str
    obj_id: str | None = None


@dataclass
class TextP:
    layer: str
    pos: Point
    text: str
    height: float
    style: str
    anchor: Anchor = "middle"
    obj_id: str | None = None
    rotation: float = 0.0


@dataclass
class DimP:
    layer: str
    a: Point
    b: Point
    offset: float  # signed distance along the left-hand normal of a->b
    text: str
    height: float
    style: str = "dim"


Primitive = PolygonP | LineP | PolylineP | ArcP | TextP | DimP


@dataclass
class DrawOptions:
    dimensions: bool = True
    labels: bool = True
    north_arrow: bool = True
    setbacks: bool = True
    room_fills: bool = True
    zone_grid: bool = False
    furniture: bool = True  # indicative furniture in each room (drawing only)
    structure: bool = False  # the indicative column grid (layer STRUCTURE, planning/structure.py); off unless asked for


@dataclass
class Drawing:
    level: int
    title: str
    prims: list[Primitive] = field(default_factory=list)
    bounds: tuple[float, float, float, float] = (0, 0, 0, 0)
    text_base: float = 200.0


def _rect_ring(r: Rect) -> list[Point]:
    return [(r.x, r.y), (r.x1, r.y), (r.x1, r.y1), (r.x, r.y1)]


def _poly_rings(geom) -> list[list[list[Point]]]:
    polys = [geom] if isinstance(geom, Polygon) else list(geom.geoms) if isinstance(geom, MultiPolygon) else []
    out = []
    for p in polys:
        if p.is_empty or p.area < 1.0:
            continue
        rings = [list(p.exterior.coords)[:-1]] + [list(i.coords)[:-1] for i in p.interiors]
        out.append(rings)
    return out


def _opening_cut(o: Opening, walls: dict[str, WallSegment]) -> Rect | None:
    w = walls.get(o.wall_id)
    if w is None:
        return None
    a0, a1 = (o.center[0] if o.orientation == "h" else o.center[1]) - o.width / 2, \
             (o.center[0] if o.orientation == "h" else o.center[1]) + o.width / 2
    if o.orientation == "h":
        return Rect.from_bounds(a0, w.rect.y - 1, a1, w.rect.y1 + 1)
    return Rect.from_bounds(w.rect.x - 1, a0, w.rect.x1 + 1, a1)


def _fit_text(text: str, height: float, max_w: float, min_h: float) -> float:
    est = len(text) * 0.58 * height
    if est <= max_w:
        return height
    return max(min_h, height * max_w / max(est, 1))


def build_drawing(plan: BuildingPlan, floor: FloorPlan, opts: DrawOptions | None = None) -> Drawing:
    opts = opts or DrawOptions()
    unit = plan.display_unit
    plot = plan.plot
    W, H = plot.width_x_mm, plot.depth_y_mm
    fp = plot.footprint
    base = max(150.0, min(320.0, min(W, H) / 40))
    d = Drawing(level=floor.level, title=f"{plan.title} — {floor.name}", text_base=base)
    P = d.prims
    walls = {w.id: w for w in floor.walls}

    # ---------------------------------------------------------------- site
    if plot.outline_mm:  # irregular plot: its real outline; the dashed rectangle is where the house goes
        P.append(PolygonP("PLOT", [[*plot.outline_mm, plot.outline_mm[0]]], "plot"))
    else:
        P.append(PolygonP("PLOT", [_rect_ring(plot.rect)], "plot"))
    if opts.setbacks and (plot.outline_mm or (plot.setbacks_mm and any(v > TOL_MM for v in plot.setbacks_mm.values()))):
        # where the house goes: its rectangle, or the L / T / U / Z shape it takes on an irregular plot
        P.append(PolygonP("SETBACK", [plot.footprint_ring()[:-1]], "setback"))
    if opts.zone_grid:
        # Vastu zones are taken over the house (building footprint), labelled so anyone can read them
        for i in (1, 2):
            P.append(LineP("ANNOTATION", (fp.x + fp.w * i / 3, fp.y), (fp.x + fp.w * i / 3, fp.y1), "zone"))
            P.append(LineP("ANNOTATION", (fp.x, fp.y + fp.h * i / 3), (fp.x1, fp.y + fp.h * i / 3), "zone"))
        zh = base * 1.15
        for row in range(3):
            for col in range(3):
                zx, zy = fp.x + fp.w * (col + 0.5) / 3, fp.y + fp.h * (row + 0.5) / 3
                P.append(TextP("ANNOTATION", (zx, zy + fp.h / 6 - zh * 1.2), ZONE_NAMES[row][col], zh, "zone_text"))

    # road
    road_off = 1300.0
    rs = plot.road_side
    if rs == "south":
        a, b, tp, rot = (0, -road_off), (W, -road_off), (W / 2, -road_off - base * 1.4), 0.0
    elif rs == "north":
        a, b, tp, rot = (0, H + road_off), (W, H + road_off), (W / 2, H + road_off + base * 1.4), 0.0
    elif rs == "east":
        a, b, tp, rot = (W + road_off, 0), (W + road_off, H), (W + road_off + base * 1.4, H / 2), 90.0
    else:
        a, b, tp, rot = (-road_off, 0), (-road_off, H), (-road_off - base * 1.4, H / 2), 90.0
    P.append(LineP("ANNOTATION", a, b, "road"))
    P.append(TextP("ANNOTATION", tp, f"ROAD ({rs.upper()})", base * 0.9, "road_text", rotation=rot))
    _walkway_prims(P, plan, floor, base)

    # ---------------------------------------------------------------- rooms
    if opts.room_fills:
        for r in floor.rooms:
            P.append(PolygonP("ROOMS", [_rect_ring(r.rect)], f"room:{r.type}", obj_id=r.id))

    # ---------------------------------------------------------------- walls
    cuts = [c for o in floor.openings if (c := _opening_cut(o, walls)) is not None]
    cut_union = unary_union([c.to_shapely() for c in cuts]) if cuts else None
    ext = unary_union([w.rect.to_shapely() for w in floor.walls if w.kind != "interior"])
    inter = unary_union([w.rect.to_shapely() for w in floor.walls if w.kind == "interior"])
    if not inter.is_empty and not ext.is_empty:
        inter = inter.difference(ext)
    if cut_union is not None:
        ext = ext.difference(cut_union)
        inter = inter.difference(cut_union)
    for rings in _poly_rings(ext):
        P.append(PolygonP("WALL_EXT", rings, "wall_ext"))
    for rings in _poly_rings(inter):
        P.append(PolygonP("WALL_INT", rings, "wall_int"))
    # open spaces: car parking and open terraces look clearly different (users mistook an upper-floor
    # terrace drawn with the parking hatch for "parking on the first floor")
    below = plan.floor(floor.level - 1) if floor.level > 0 else None
    parking_below = [r.rect for r in below.rooms if r.type == "parking"] if below else []
    for r in floor.rooms:
        if not r.is_open:
            continue
        if r.type == "parking" and floor.level < 0:  # below ground: bays along the walls, a drive aisle, no road
            P.append(PolygonP("OPEN_PARKING", [_rect_ring(r.rect)], "open_parking"))
            if floor.car_lift is not None and r.clear.intersection_area(floor.car_lift) <= 0:
                continue  # beyond the stair core, out of the cars' way: two-wheelers and storage (see its label)
            bays, aisle = basement_bays(r.clear, floor.car_lift)
            for bay in bays:
                P.append(PolylineP("OPEN_PARKING", _rect_ring(bay), "stair_outline", closed=True))
                _car_prims(P, bay, plot.road_side, entry=False)
            if aisle is not None:
                _aisle_prims(P, aisle)
        elif r.type == "parking":
            P.append(PolygonP("OPEN_PARKING", [_rect_ring(r.rect)], "open_parking"))
            if min(r.rect.w, r.rect.h) >= CAR_FITS_MM[0] and max(r.rect.w, r.rect.h) >= CAR_FITS_MM[1]:
                # (an area too small for a car, such as two-wheeler parking beside the stairs, gets no car)
                for bay in car_bays(r.rect, plot.road_side):
                    _car_prims(P, bay, plot.road_side)
        else:
            P.append(PolygonP("OPEN_TERRACE", [_rect_ring(r.rect)], "open_terrace"))
    if floor.car_lift is not None:
        _car_lift_prims(P, floor.car_lift, floor.level, base, plot.road_side)
    for r in floor.rooms:
        if r.type == "lift":  # the car in its shaft and the landing doors
            _lift_prims(P, r.clear, next((o for o in floor.openings if o.kind == "opening" and r.id in o.rooms), None))
        elif r.type in ("void", "shaft"):  # services duct and void over a double-height room: the crossed box
            c = r.clear
            P.append(LineP("STAIR", (c.x, c.y), (c.x1, c.y1), "stair_line"))
            P.append(LineP("STAIR", (c.x, c.y1), (c.x1, c.y), "stair_line"))

    # ---------------------------------------------------------------- openings
    for o in floor.openings:
        w = walls.get(o.wall_id)
        if w is None:
            continue
        along = o.center[0] if o.orientation == "h" else o.center[1]
        a0, a1 = along - o.width / 2, along + o.width / 2

        def pt(al: float, ac: float) -> Point:
            return (al, ac) if o.orientation == "h" else (ac, al)

        lo_face = w.rect.y if o.orientation == "h" else w.rect.x
        hi_face = w.rect.y1 if o.orientation == "h" else w.rect.x1
        if o.kind in ("window", "ventilator"):
            mid = (lo_face + hi_face) / 2
            P.append(PolygonP("WINDOW", [[pt(a0, lo_face), pt(a1, lo_face), pt(a1, hi_face), pt(a0, hi_face)]],
                              "window_frame", obj_id=o.id))
            P.append(LineP("WINDOW", pt(a0, mid - 15), pt(a1, mid - 15), "window_glass", obj_id=o.id))
            P.append(LineP("WINDOW", pt(a0, mid + 15), pt(a1, mid + 15), "window_glass", obj_id=o.id))
            continue
        if o.kind == "opening":
            P.append(LineP("DOOR", pt(a0, lo_face), pt(a0, hi_face), "jamb"))
            P.append(LineP("DOOR", pt(a1, lo_face), pt(a1, hi_face), "jamb"))
            continue
        # door with leaf + swing arc, hinged on the swing-room face
        sign = o.swing_sign or 1
        face = hi_face if sign > 0 else lo_face
        hinge_al = a0 if o.hinge == "start" else a1
        free_al = a1 if o.hinge == "start" else a0
        leaf_end = pt(hinge_al, face + sign * o.width)
        hinge = pt(hinge_al, face)
        # the main door is drawn as every door is (a thin leaf and its swing); the arrow outside marks it
        P.append(LineP("DOOR", hinge, leaf_end, "door", obj_id=o.id))
        porch = next((floor.room(x) for x in o.rooms if floor.room(x) is not None and floor.room(x).type == "parking"),
                     None) if o.kind == "main_door" and not w.exterior_direction else None
        if o.kind in ("main_door", "side_door") and w.exterior_direction:
            # the main entrance, and a side door on a corner plot's other road when one is asked for
            label = "MAIN ENTRANCE" if o.kind == "main_door" else "SIDE ENTRANCE"
            _entrance_prims(P, along, lo_face, hi_face, o.orientation, w.exterior_direction, base, label)
        elif porch is not None and floor.gate is None:
            # a narrow plot's front door from the car porch: the arrow stands in the porch, pointing in
            pc = porch.rect.center
            side = (("north" if pc[1] > w.line else "south") if o.orientation == "h"
                    else ("east" if pc[0] > w.line else "west"))
            _entrance_prims(P, along, lo_face, hi_face, o.orientation, side, base, "MAIN ENTRANCE")
        v1 = (leaf_end[0] - hinge[0], leaf_end[1] - hinge[1])
        free = pt(free_al, face)
        v2 = (free[0] - hinge[0], free[1] - hinge[1])
        ang1 = math.degrees(math.atan2(v1[1], v1[0]))
        ang2 = math.degrees(math.atan2(v2[1], v2[0]))
        # draw the 90 degree arc counter-clockwise between the two directions
        if (ang2 - ang1) % 360 <= 180:
            s, e = ang1, ang2
        else:
            s, e = ang2, ang1
        P.append(ArcP("DOOR", hinge, o.width, s % 360, e % 360, "swing", obj_id=o.id))

    # ---------------------------------------------------------------- plot gate (an open stilt floor's way in)
    if floor.gate is not None:
        _gate_prims(P, floor.gate, base)

    # ---------------------------------------------------------------- stair
    names = {f.level: f.name for f in plan.floors}
    for s in [x for x in [floor.stair, *floor.extra_stairs] if x is not None]:
        _stair_prims(P, s, base, names.get(floor.level + 1), names.get(floor.level - 1))

    # ---------------------------------------------------------------- open kitchen counter
    for r in floor.rooms:
        if r.open_kitchen:
            _counter_prims(P, r, plan.plot.footprint, base)

    # ---------------------------------------------------------------- labels
    # an apartment's flats are named in the hall their front door opens into
    flat_hall: dict[str, str] = {}
    if plan.house_type == "apartment":
        for o in floor.openings:
            pair = [floor.room(x) for x in o.rooms] if o.kind == "door" and len(o.rooms) == 2 else []
            if len(pair) == 2 and all(pair) and (pair[0].unit == COMMON) != (pair[1].unit == COMMON):  # type: ignore[union-attr]
                home = pair[1] if pair[0].unit == COMMON else pair[0]  # type: ignore[union-attr]
                flat_hall.setdefault(home.unit or "", home.id)  # type: ignore[union-attr]
    named = {rid: unit for unit, rid in flat_hall.items()}
    if opts.furniture and not opts.labels:
        _furniture(P, floor, plot.footprint, None)
    if opts.labels:
        for r in floor.rooms:
            c = r.clear
            cx, cy = c.center
            h = min(base, max(110.0, min(c.w, c.h) / 7))
            name_h = _fit_text(r.name.upper(), h, c.w * 0.9, 90.0)
            dims = f"{format_length(c.w, unit)} × {format_length(c.h, unit)}"
            dim_h = _fit_text(dims, h * 0.78, c.w * 0.92, 75.0)
            area_txt = format_area(r.clear_area_m2, unit)
            lines = [(r.name.upper(), name_h, "label")]
            if r.id in named:
                lines.insert(0, (named[r.id].upper(), name_h, "label_note"))
            if r.type == "terrace":
                over = any(r.rect.intersection_area(pk) > 0.25 * r.rect.area for pk in parking_below)
                note = "open to sky · above car parking" if over else "open to sky"
                lines.append((note, _fit_text(note, h * 0.78, c.w * 0.92, 75.0), "label_note"))
            if r.type == "void":
                note = "open to the room below"
                lines.append((note, _fit_text(note, h * 0.78, c.w * 0.92, 75.0), "label_note"))
            above = plan.floor(floor.level + 1)
            if above is not None and any(v.above == r.id for v in above.rooms if v.type == "void"):
                note = "double height"
                lines.append((note, _fit_text(note, h * 0.78, c.w * 0.92, 75.0), "label_note"))
            beyond = floor.level < 0 and floor.car_lift is not None and r.clear.intersection_area(floor.car_lift) <= 0
            n_cars = (0 if beyond else len(basement_bays(r.clear, floor.car_lift)[0])) if floor.level < 0                 else len(car_bays(r.rect, plot.road_side))
            if r.type == "parking" and n_cars > 1:
                note = f"about {n_cars} cars · bays indicative"
                lines.append((note, _fit_text(note, h * 0.78, c.w * 0.92, 75.0), "label_note"))
            if r.type != "staircase" or c.h > 4 * h:
                lines += [(dims, dim_h, "label_sub"), (area_txt, dim_h * 0.92, "label_sub")]
            stair = next((s for s in [floor.stair, *floor.extra_stairs] if s is not None and s.room_id == r.id), None)
            if r.type == "staircase" and stair is not None:
                # the name on the half landing, clear of the flights and their arrows
                from app.drawing.stairs import stair_label

                pos, sh, width, rot = stair_label(stair, base)
                text = r.name.upper()
                P.append(TextP("ROOM_LABEL", pos, text, _fit_text(text, sh, width, 70.0), "label", obj_id=r.id,
                               rotation=rot))
                continue
            if opts.furniture:
                # the furniture first; the label goes where it leaves free floor (a line or two fewer if need be)
                sizes = [(max(len(t) * th * 0.62 for t, th, _ in lines[:k]), sum(th * 1.35 for _, th, _ in lines[:k]))
                         for k in range(len(lines), 0, -1)]
                placed = _furniture(P, floor, plot.footprint, r, sizes)
                if placed is not None and placed.label is not None:
                    cx, cy = placed.label
                    if placed.label_lines is not None:
                        lines = lines[:placed.label_lines]
            total = sum(x[1] * 1.35 for x in lines)
            y = cy + total / 2 - lines[0][1] * 0.7
            for text, th, st in lines:
                P.append(TextP("ROOM_LABEL", (cx, y), text, th, st, obj_id=r.id))
                y -= th * 1.35

    # ---------------------------------------------------------------- dimensions
    if opts.dimensions:
        _dimension_prims(P, plan, floor, base)

    # ---------------------------------------------------------------- indicative columns (off by default)
    if opts.structure:
        from app.planning.structure import COLUMN_MM, floor_structure

        for c in floor_structure(floor).columns:
            h = COLUMN_MM / 2
            P.append(PolygonP("STRUCTURE", [[(c.x - h, c.y - h), (c.x + h, c.y - h), (c.x + h, c.y + h), (c.x - h, c.y + h)]],
                              "column_added" if c.added else "column"))

    # ---------------------------------------------------------------- compass (N, E, S, W)
    extra = 2.6 * base + 1500
    if opts.north_arrow:
        _compass_prims(P, W + extra * 0.75, H + extra * 0.35, base)
    d.bounds = (-extra, -extra, W + extra * 1.25, H + extra * 0.95)
    return d


def _compass_prims(P: list, nx: float, ny: float, base: float) -> None:
    """A compass rose at (nx, ny) in the world frame (y = north): a ring with a tick at each quarter, the north point
    filled and the south point open, and the four letters N, E, S, W outside the ring."""
    r = base * 2.2
    P.append(PolylineP("ANNOTATION", [(nx + r * math.cos(math.radians(a)), ny + r * math.sin(math.radians(a)))
                                      for a in range(0, 360, 10)], "north_ring", closed=True))
    for dx, dy in ((0, 1), (1, 0), (0, -1), (-1, 0)):  # quarter ticks across the ring
        P.append(LineP("ANNOTATION", (nx + dx * r * 0.82, ny + dy * r * 0.82), (nx + dx * r * 1.12, ny + dy * r * 1.12),
                       "north_tick"))
    w = r * 0.3
    P.append(PolygonP("ANNOTATION", [[(nx, ny + r * 0.95), (nx - w, ny), (nx + w, ny)]], "north_arrow"))
    P.append(PolylineP("ANNOTATION", [(nx, ny - r * 0.95), (nx - w, ny), (nx + w, ny)], "north_south", closed=True))
    P.append(LineP("ANNOTATION", (nx - r * 0.7, ny), (nx + r * 0.7, ny), "north_tick"))
    gap = r + base * 0.9
    for text, (dx, dy), size in (("N", (0, 1), 1.2), ("E", (1, 0), 1.0), ("S", (0, -1), 1.0), ("W", (-1, 0), 1.0)):
        P.append(TextP("ANNOTATION", (nx + dx * gap, ny + dy * gap), text, base * size,
                       "north_text" if text == "N" else "compass_text"))


CAR_BAY_MM = (2700.0, 5000.0)  # width along the road, depth


CAR_FITS_MM = (2300.0, 4500.0)  # the least open area a car is drawn in (across, along)


def car_bays(area: Rect, road_side: str) -> list[Rect]:
    """Indicative car spaces in a parking area: side by side along the road, one row behind another when deep
    enough (driveways and turning are not checked). At least one bay, filling the area."""
    along_x = road_side in ("south", "north")
    span, depth = (area.w, area.h) if along_x else (area.h, area.w)
    n = max(1, int(span // CAR_BAY_MM[0]))
    m = max(1, int(depth // CAR_BAY_MM[1]))
    if n * m == 1:
        return [area]
    bw, bd = span / n, depth / m
    out = []
    for i in range(n):
        for j in range(m):
            out.append(Rect(x=area.x + i * bw, y=area.y + j * bd, w=bw, h=bd) if along_x else
                       Rect(x=area.x + j * bd, y=area.y + i * bw, w=bd, h=bw))
    return out


def _car_prims(P: list, r: Rect, road_side: str, entry: bool = True) -> None:
    """A parked-car outline (long side along the bay's long side) and (``entry``) a car-entry arrow from the road."""
    long_x = r.w >= r.h
    L, Wd = (r.w, r.h) if long_x else (r.h, r.w)
    cl, cw = min(4300.0, L * 0.8), min(1800.0, Wd * 0.62)
    cx, cy = r.center
    ch = cl * 0.12  # chamfer at the car's corners

    def pt(a: float, b: float) -> Point:  # a along the car, b across it
        return (cx + a, cy + b) if long_x else (cx + b, cy + a)

    body = [(-cl / 2 + ch, -cw / 2), (cl / 2 - ch, -cw / 2), (cl / 2, -cw / 2 + ch), (cl / 2, cw / 2 - ch),
            (cl / 2 - ch, cw / 2), (-cl / 2 + ch, cw / 2), (-cl / 2, cw / 2 - ch), (-cl / 2, -cw / 2 + ch)]
    P.append(PolylineP("OPEN_PARKING", [pt(a, b) for a, b in body], "car", closed=True))
    for a in (cl * 0.18, -cl * 0.26):  # windscreen and rear window
        P.append(LineP("OPEN_PARKING", pt(a, -cw * 0.38), pt(a, cw * 0.38), "car"))
    if not entry:
        return
    # entry arrow just inside the road-side edge, pointing into the bay
    ox, oy = OUTWARD.get(road_side, (0.0, -1.0))
    if road_side == "south":
        ex, ey = cx, r.y
    elif road_side == "north":
        ex, ey = cx, r.y1
    elif road_side == "east":
        ex, ey = r.x1, cy
    else:
        ex, ey = r.x, cy
    size = min(700.0, min(r.w, r.h) * 0.25)
    tip = (ex - ox * size * 1.6, ey - oy * size * 1.6)
    back = (ex - ox * size * 0.4, ey - oy * size * 0.4)
    nx, ny = -oy, ox
    P.append(PolygonP("OPEN_PARKING", [[tip, (back[0] + nx * size * 0.55, back[1] + ny * size * 0.55),
                                        (back[0] - nx * size * 0.55, back[1] - ny * size * 0.55)]], "car_entry"))


BASEMENT_BAY_MM = (2500.0, 5000.0)  # a parking bay below ground: width, depth
AISLE_MM = 4000.0  # the narrowest drive aisle cars back out of a bay into (a home's basement: one car moving at a time)
NARROW_AISLE_MM = 3500.0  # one way, along bays parked parallel to it


def basement_bays(area: Rect, lift: Rect | None) -> tuple[list[Rect], Rect | None]:
    """Indicative bays in a basement parking area and its drive aisle: bays square to the long wall with a 6 m aisle
    in front of them (two rows either side of it when the area is wide enough), or bays parallel to the wall with a
    3.5 m aisle in a narrow area. No bay on the car lift. (Columns, ramps and turning circles are not checked.)"""
    bw, bd = BASEMENT_BAY_MM
    along_x = area.w >= area.h  # bays line the long side
    span, depth = (area.w, area.h) if along_x else (area.h, area.w)

    def rect(a0: float, a1: float, d0: float, d1: float) -> Rect:
        return (Rect(x=area.x + a0, y=area.y + d0, w=a1 - a0, h=d1 - d0) if along_x
                else Rect(x=area.x + d0, y=area.y + a0, w=d1 - d0, h=a1 - a0))

    rows: list[tuple[float, float, float]] = []  # (from, to across the area, bay length along the wall)
    if depth >= 2 * bd + AISLE_MM:
        rows = [(0.0, bd, bw), (depth - bd, depth, bw)]
        aisle = (bd, depth - bd)
    elif depth >= bd + AISLE_MM:
        rows = [(depth - bd, depth, bw)]
        aisle = (0.0, depth - bd)
    elif depth >= bw + NARROW_AISLE_MM:
        rows = [(depth - bw, depth, bd)]  # parallel: the bay's length along the wall
        aisle = (0.0, depth - bw)
    else:
        return ([area] if not lift or area.intersection_area(lift) < 0.5 * area.area else []), None
    bays = []
    for d0, d1, length in rows:
        n = int(span // length)
        for i in range(n):
            b = rect(i * length, (i + 1) * length, d0, d1)
            if lift is None or b.intersection_area(lift) < 0.2 * b.area:
                bays.append(b)
    return bays, rect(0.0, span, aisle[0], aisle[1])


def _aisle_prims(P: list, a: Rect) -> None:
    """The drive aisle: a dashed centre line with an arrow at each end."""
    along_x = a.w >= a.h
    (x0, y0), (x1, y1) = (((a.x + 600, a.center[1]), (a.x1 - 600, a.center[1])) if along_x
                          else ((a.center[0], a.y + 600), (a.center[0], a.y1 - 600)))
    P.append(LineP("OPEN_PARKING", (x0, y0), (x1, y1), "swing"))
    size = 350.0
    for (tx, ty), (bx, by) in (((x1, y1), (x0, y0)), ((x0, y0), (x1, y1))):
        ux, uy = (tx - bx, ty - by)
        n = max(1.0, (ux * ux + uy * uy) ** 0.5)
        ux, uy = ux / n, uy / n
        back = (tx - ux * size * 1.6, ty - uy * size * 1.6)
        P.append(PolygonP("OPEN_PARKING", [[(tx, ty), (back[0] - uy * size * 0.55, back[1] + ux * size * 0.55),
                                            (back[0] + uy * size * 0.55, back[1] - ux * size * 0.55)]], "car_entry"))


def _car_lift_prims(P: list, c: Rect, level: int, text_h: float, road_side: str) -> None:
    """A car lift's platform: its outline, crossed, labelled with where it goes (near its road end, clear of the
    label of the parking it stands in)."""
    P.append(PolylineP("OPEN_PARKING", _rect_ring(c), "stair_outline", closed=True))
    P.append(LineP("OPEN_PARKING", (c.x, c.y), (c.x1, c.y1), "stair_line"))
    P.append(LineP("OPEN_PARKING", (c.x, c.y1), (c.x1, c.y), "stair_line"))
    cx, cy = c.center
    q = {"south": (0.0, -c.h / 4), "north": (0.0, c.h / 4), "west": (-c.w / 4, 0.0), "east": (c.w / 4, 0.0)}.get(road_side, (0.0, 0.0))
    cx, cy = cx + q[0], cy + q[1]
    th = _fit_text("CAR LIFT", text_h, min(c.w, c.h) * 0.9, 90.0)
    P.append(TextP("ROOM_LABEL", (cx, cy + th * 0.7), "CAR LIFT", th, "label"))
    note = "down to basement" if level >= 0 else "up to ground"
    P.append(TextP("ROOM_LABEL", (cx, cy - th * 0.9), note, _fit_text(note, text_h * 0.78, min(c.w, c.h) * 0.9, 75.0),
                   "label_note"))


LIFT_GAP_MM = 90.0  # running clearance round the car


def _lift_prims(P: list, c: Rect, door: Opening | None) -> None:
    """A lift as drawn on house plans: the car (crossed) centred in its shaft with an even running clearance, and two
    sliding landing-door panels in the doorway. (No counterweight box: inside the shaft it reads as a wall.)"""
    g = LIFT_GAP_MM
    x0, y0, x1, y1 = c.x + g, c.y + g, c.x1 - g, c.y1 - g
    for a, b in (((x0, y0), (x1, y0)), ((x1, y0), (x1, y1)), ((x1, y1), (x0, y1)), ((x0, y1), (x0, y0)),
                 ((x0, y0), (x1, y1)), ((x0, y1), (x1, y0))):
        P.append(LineP("STAIR", a, b, "stair_line"))
    if door is None:
        return
    if door.orientation == "h":
        side = "s" if abs(door.center[1] - c.y) <= abs(door.center[1] - c.y1) else "n"
    else:
        side = "w" if abs(door.center[0] - c.x) <= abs(door.center[0] - c.x1) else "e"
    # landing doors: two panels sliding to either side, drawn just inside the shaft's door wall
    along = door.center[0] if door.orientation == "h" else door.center[1]
    half = door.width / 2
    face = {"s": c.y, "n": c.y1, "w": c.x, "e": c.x1}[side]
    inward = 1 if side in ("s", "w") else -1
    for k, (a0, a1) in enumerate(((along - half, along + 40), (along - 40, along + half))):
        off = face + inward * (30 + k * 45)
        a, b = ((a0, off), (a1, off)) if door.orientation == "h" else ((off, a0), (off, a1))
        P.append(LineP("DOOR", a, b, "door", obj_id=door.id))


def _entrance_prims(P: list, along: float, lo_face: float, hi_face: float, orientation: str, direction: str,
                    base: float, label: str = "MAIN ENTRANCE") -> None:
    """An entrance: a bold arrow from outside pointing in, and a tag (MAIN / SIDE ENTRANCE) beside it."""
    ox, oy = OUTWARD[direction]
    outer = hi_face if (ox > 0 or oy > 0) else lo_face

    def at(a: float, out: float) -> Point:  # a along the wall, out = distance outside the wall face
        return (a, outer + oy * out) if orientation == "h" else (outer + ox * out, a)

    shaft_w, head_w, head_l, length = 160.0, 520.0, 420.0, 1150.0
    tip, start = 70.0, 70.0 + length
    ring = [at(along, tip), at(along + head_w / 2, tip + head_l), at(along + shaft_w / 2, tip + head_l),
            at(along + shaft_w / 2, start), at(along - shaft_w / 2, start), at(along - shaft_w / 2, tip + head_l),
            at(along - head_w / 2, tip + head_l)]
    P.append(PolygonP("ENTRANCE", [ring], "entrance_arrow"))
    th = base * 0.72
    half = len(label) * 0.58 * th / 2
    rot = 0.0 if orientation == "h" else 90.0
    P.append(TextP("ENTRANCE", at(along + head_w / 2 + 220 + half, tip + length * 0.55), label, th, "entrance_text",
                   rotation=rot))


GATE_POST_MM = 230.0  # a gate post, square
WICKET_DRAW_MM = 1000.0  # the leaf people walk in through, drawn swinging in


def _gate_prims(P: list, gate, base: float) -> None:
    """An open stilt floor's plot gate across the road front: a post at each end, the sliding gate for the car, and
    the wicket (the leaf people use) at the entry point, with the main-entrance arrow and a 'MAIN GATE' tag."""
    (x0, y0), (x1, y1) = gate.start, gate.end
    horizontal = abs(y1 - y0) < 1
    line = y0 if horizontal else x0
    lo, hi = (min(x0, x1), max(x0, x1)) if horizontal else (min(y0, y1), max(y0, y1))
    entry = gate.entry[0] if horizontal else gate.entry[1]
    out = 1.0 if gate.side in ("north", "east") else -1.0  # the road side of the line

    def pt(a: float, off: float) -> Point:
        return (a, line + off) if horizontal else (line + off, a)

    half = GATE_POST_MM / 2
    for a in (lo + half, hi - half):  # the posts, inside the plot's edge
        c0, c1 = a - half, a + half
        P.append(PolygonP("ENTRANCE", [[pt(c0, -out * 0), pt(c1, 0), pt(c1, -out * GATE_POST_MM), pt(c0, -out * GATE_POST_MM)]],
                          "wall_ext"))
    w0 = max(lo + GATE_POST_MM, entry - WICKET_DRAW_MM / 2)
    w1 = min(hi - GATE_POST_MM, w0 + WICKET_DRAW_MM)
    inset = -out * half
    for a, b in ((lo + GATE_POST_MM, w0), (w1, hi - GATE_POST_MM)):  # the sliding gate, both sides of the wicket
        if b - a > 50:
            P.append(LineP("ENTRANCE", pt(a, inset - 40), pt(b, inset - 40), "door"))
            P.append(LineP("ENTRANCE", pt(a, inset + 40), pt(b, inset + 40), "door"))
    # the wicket: a leaf swinging into the plot, hinged at its far end
    if w1 - w0 > 300:
        hinge = pt(w0, inset)
        leaf = pt(w0, inset - out * (w1 - w0))
        P.append(LineP("ENTRANCE", hinge, leaf, "door_main"))
        v1 = (leaf[0] - hinge[0], leaf[1] - hinge[1])
        free = pt(w1, inset)
        v2 = (free[0] - hinge[0], free[1] - hinge[1])
        a1 = math.degrees(math.atan2(v1[1], v1[0]))
        a2 = math.degrees(math.atan2(v2[1], v2[0]))
        s, e = (a1, a2) if (a2 - a1) % 360 <= 180 else (a2, a1)
        P.append(ArcP("ENTRANCE", hinge, w1 - w0, s % 360, e % 360, "swing"))
    face = line  # the plot's edge: the arrow comes in from the road
    _entrance_prims(P, (w0 + w1) / 2, face, face, "h" if horizontal else "v", gate.side, base, "MAIN GATE")


def _stair_prims(P: list, s: StairGeometry, base: float, up_to: str | None = None, down_to: str | None = None) -> None:
    """A dog-leg stair filling its well: see ``app.drawing.stairs``."""
    from app.drawing.stairs import stair_prims

    stair_prims(P, s, base, up_to, down_to)


def _fmt(mm: float, unit: str) -> str:
    return format_length(mm, unit)  # type: ignore[arg-type]


def _dimension_prims(P: list, plan: BuildingPlan, floor: FloorPlan, base: float) -> None:
    unit = plan.display_unit
    W, H = plan.plot.width_x_mm, plan.plot.depth_y_mm
    fp = plan.plot.footprint
    th = base * 0.8
    o1, o2 = 900.0, 1700.0  # chain / overall offsets outside the plot

    # overall plot dimensions (south and west sides)
    P.append(DimP("DIMENSION", (W, 0), (0, 0), o2 + 0, _fmt(W, unit), th))
    P.append(DimP("DIMENSION", (0, 0), (0, H), o2, _fmt(H, unit), th))

    # room-cell chains along the footprint's south and west faces (projected to outside the plot)
    xs = sorted({round(v, 1) for r in floor.rooms if abs(r.rect.y - fp.y) <= TOL_MM for v in (r.rect.x, r.rect.x1)})
    ys = sorted({round(v, 1) for r in floor.rooms if abs(r.rect.x - fp.x) <= TOL_MM for v in (r.rect.y, r.rect.y1)})
    for a, b in zip(xs, xs[1:]):
        if b - a > 300:
            P.append(DimP("DIMENSION", (b, 0), (a, 0), o1, _fmt(b - a, unit), th * 0.9))
    for a, b in zip(ys, ys[1:]):
        if b - a > 300:
            P.append(DimP("DIMENSION", (0, a), (0, b), o1, _fmt(b - a, unit), th * 0.9))
    # north / east faces
    xs_n = sorted({round(v, 1) for r in floor.rooms if abs(r.rect.y1 - fp.y1) <= TOL_MM for v in (r.rect.x, r.rect.x1)})
    ys_e = sorted({round(v, 1) for r in floor.rooms if abs(r.rect.x1 - fp.x1) <= TOL_MM for v in (r.rect.y, r.rect.y1)})
    for a, b in zip(xs_n, xs_n[1:]):
        if b - a > 300:
            P.append(DimP("DIMENSION", (a, H), (b, H), o1, _fmt(b - a, unit), th * 0.9))
    for a, b in zip(ys_e, ys_e[1:]):
        if b - a > 300:
            P.append(DimP("DIMENSION", (W, b), (W, a), o1, _fmt(b - a, unit), th * 0.9))

    # setbacks (an irregular plot's offsets to its bounding box are not setbacks, so they are not dimensioned)
    if plan.plot.outline_mm:
        return
    sb = {"south": fp.y, "north": H - fp.y1, "west": fp.x, "east": W - fp.x1}
    for side, val in sb.items():
        if val <= 50:
            continue
        if side == "south":
            P.append(DimP("DIMENSION", (fp.x + fp.w * 0.5, 0), (fp.x + fp.w * 0.5, fp.y), 0, _fmt(val, unit), th * 0.8, "dim_setback"))
        elif side == "north":
            P.append(DimP("DIMENSION", (fp.x + fp.w * 0.5, fp.y1), (fp.x + fp.w * 0.5, H), 0, _fmt(val, unit), th * 0.8, "dim_setback"))
        elif side == "west":
            P.append(DimP("DIMENSION", (0, fp.y + fp.h * 0.5), (fp.x, fp.y + fp.h * 0.5), 0, _fmt(val, unit), th * 0.8, "dim_setback"))
        else:
            P.append(DimP("DIMENSION", (fp.x1, fp.y + fp.h * 0.5), (W, fp.y + fp.h * 0.5), 0, _fmt(val, unit), th * 0.8, "dim_setback"))


def dim_geometry(d: DimP) -> dict:
    """Shared dimension layout: extension lines, dim line, ticks and text anchor."""
    ax, ay = d.a
    bx, by = d.b
    L = math.hypot(bx - ax, by - ay) or 1.0
    ux, uy = (bx - ax) / L, (by - ay) / L
    nx, ny = -uy, ux  # left-hand normal
    pa = (ax + nx * d.offset, ay + ny * d.offset)
    pb = (bx + nx * d.offset, by + ny * d.offset)
    ext_gap = 80.0
    sgn = 1 if d.offset >= 0 else -1
    ext = []
    if abs(d.offset) > 1:
        ext = [((ax + nx * ext_gap * sgn, ay + ny * ext_gap * sgn), (pa[0] + nx * 120 * sgn, pa[1] + ny * 120 * sgn)),
               ((bx + nx * ext_gap * sgn, by + ny * ext_gap * sgn), (pb[0] + nx * 120 * sgn, pb[1] + ny * 120 * sgn))]
    t = 90.0
    ticks = [((p[0] - (ux + nx) * t, p[1] - (uy + ny) * t), (p[0] + (ux + nx) * t, p[1] + (uy + ny) * t)) for p in (pa, pb)]
    mid = ((pa[0] + pb[0]) / 2, (pa[1] + pb[1]) / 2)
    text_pos = (mid[0] + nx * d.height * 0.75, mid[1] + ny * d.height * 0.75)
    angle = math.degrees(math.atan2(uy, ux))
    if angle > 90 or angle <= -90:
        angle += 180
    return {"line": (pa, pb), "ext": ext, "ticks": ticks, "text_pos": text_pos, "angle": ((angle + 180) % 360) - 180}


def all_floor_drawings(plan: BuildingPlan, opts: DrawOptions | None = None) -> list[Drawing]:
    return [build_drawing(plan, f, opts) for f in sorted(plan.floors, key=lambda f: f.level)]


__all__ = ["build_drawing", "all_floor_drawings", "DrawOptions", "Drawing", "dim_geometry", "LAYERS", "box"]


def _counter_prims(P: list, r, footprint: Rect, base: float) -> None:
    """An open kitchen's cooking counter: a worktop along the room's wall nearest the part of the house Vastu prefers
    for cooking (the south-east, else the north-west, where the room reaches it), from that corner of the room."""
    found = counter_box(r, footprint)
    if found is None:
        return
    box, side = found
    P.append(PolylineP("ANNOTATION", _rect_ring(box), "stair_outline", closed=True))
    P.append(TextP("ANNOTATION", (box.x + box.w / 2, box.y + box.h / 2), "KITCHEN COUNTER", base * 0.55, "label",
                   rotation=90 if side in ("left", "right") else 0))


def _furniture(P: list, floor: FloorPlan, footprint: Rect, room=None, sizes=None):
    """Indicative furniture (layer FURNITURE) in ``room``, or in every room of the floor when ``room`` is None.
    Returns the room's furniture (with where its label may go) for a single room."""
    from app.drawing.furniture import furniture_prims, room_furniture

    out = None
    for r in [room] if room is not None else floor.rooms:
        hard = []
        if r.open_kitchen:
            found = counter_box(r, footprint)
            if found is not None:
                hard.append(found[0])
        try:
            got = room_furniture(floor, r, sizes, hard)
        except Exception:  # (furniture is decoration: a room it cannot furnish is drawn without it)
            continue
        P.extend(furniture_prims(got.pieces))
        out = got
    return out


def counter_box(r, footprint: Rect) -> tuple[Rect, str] | None:
    if r.counter is not None:
        return r.counter.rect, r.counter.side
    from app.planning.counter import place_counter

    return place_counter(r, footprint)  # plans saved before the worktop was stored


def _walkway_prims(P: list, plan: BuildingPlan, floor: FloorPlan, base: float) -> None:
    """A main door on a side away from the road, reached by a walkway along that side's setback (a north-east entrance
    on a south or west plot): the walkway's centre line from the road to the door, dashed, and its name."""
    plot = plan.plot
    main = next((e for e in (plot.context.entrances if plot.context else []) if e.role == "main"), None)
    if floor.level != 0 or main is None or main.via != "side_path":
        return
    door = next((o for o in floor.openings if o.kind == "main_door"), None)
    if door is None:
        return
    fp, (dx, dy) = plot.footprint, door.center
    W, H = plot.width_x_mm, plot.depth_y_mm
    # the strip between the house and the plot's edge on that side, from the road's edge to the door
    if main.direction in ("east", "west"):
        x = (fp.x1 + W) / 2 if main.direction == "east" else fp.x / 2
        y0 = 0.0 if plot.road_side == "south" else H
        a, b, rot = (x, y0), (x, dy), 90.0
    else:
        y = (fp.y1 + H) / 2 if main.direction == "north" else fp.y / 2
        x0 = 0.0 if plot.road_side == "west" else W
        a, b, rot = (x0, y), (dx, y), 0.0
    P.append(LineP("ANNOTATION", a, b, "swing"))
    mid = ((a[0] + b[0]) / 2, (a[1] + b[1]) / 2)
    P.append(TextP("ANNOTATION", mid, "WALKWAY", base * 0.7, "road_text", rotation=rot))
