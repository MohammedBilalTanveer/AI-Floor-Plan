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

from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan, FloorPlan, Opening, WallSegment
from app.domain.units import TOL_MM, format_area, format_length

Point = tuple[float, float]
Anchor = Literal["start", "middle", "end"]

LAYERS = ("PLOT", "SETBACK", "ROOMS", "WALL_EXT", "WALL_INT", "DOOR", "WINDOW", "STAIR",
          "ROOM_LABEL", "DIMENSION", "ANNOTATION")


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
    P.append(PolygonP("PLOT", [_rect_ring(plot.rect)], "plot"))
    if opts.setbacks and (plot.setbacks_mm and any(v > TOL_MM for v in plot.setbacks_mm.values())):
        P.append(PolygonP("SETBACK", [_rect_ring(fp)], "setback"))
    if opts.zone_grid:
        for i in (1, 2):
            P.append(LineP("ANNOTATION", (W * i / 3, 0), (W * i / 3, H), "zone"))
            P.append(LineP("ANNOTATION", (0, H * i / 3), (W, H * i / 3), "zone"))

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

    # ---------------------------------------------------------------- rooms
    if opts.room_fills:
        for r in floor.rooms:
            P.append(PolygonP("ROOMS", [_rect_ring(r.rect)], f"room:{r.type}", obj_id=r.id))

    # ---------------------------------------------------------------- walls
    cuts = [c for o in floor.openings if (c := _opening_cut(o, walls)) is not None]
    cut_union = unary_union([c.to_shapely() for c in cuts]) if cuts else None
    ext = unary_union([w.rect.to_shapely() for w in floor.walls if w.kind == "exterior"])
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
    # open edges (parking / terrace) shown dashed
    for r in floor.rooms:
        if r.is_open:
            P.append(PolygonP("ROOMS", [_rect_ring(r.rect)], "open_edge"))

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
        style = "door_main" if o.kind == "main_door" else "door"
        P.append(LineP("DOOR", hinge, leaf_end, style, obj_id=o.id))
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

    # ---------------------------------------------------------------- stair
    if floor.stair is not None:
        _stair_prims(P, floor, base)

    # ---------------------------------------------------------------- labels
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
            if r.type != "staircase" or c.h > 4 * h:
                lines += [(dims, dim_h, "label_sub"), (area_txt, dim_h * 0.92, "label_sub")]
            total = sum(x[1] * 1.35 for x in lines)
            y = cy + total / 2 - lines[0][1] * 0.7
            if r.type == "staircase" and floor.stair:
                y = cy  # keep stair label clear of the treads' arrow text
                lines = lines[:1]
            for text, th, st in lines:
                P.append(TextP("ROOM_LABEL", (cx, y), text, th, st, obj_id=r.id))
                y -= th * 1.35

    # ---------------------------------------------------------------- dimensions
    if opts.dimensions:
        _dimension_prims(P, plan, floor, base)

    # ---------------------------------------------------------------- north arrow
    extra = 2.6 * base + 1500
    if opts.north_arrow:
        nx, ny = W + extra * 0.75, H + extra * 0.35
        r = base * 2.2
        P.append(PolylineP("ANNOTATION", [(nx + r * math.cos(math.radians(a)), ny + r * math.sin(math.radians(a)))
                                          for a in range(0, 360, 10)], "north_ring", closed=True))
        P.append(PolygonP("ANNOTATION", [[(nx, ny + r * 0.95), (nx - r * 0.38, ny - r * 0.7), (nx, ny - r * 0.35),
                                          (nx + r * 0.38, ny - r * 0.7)]], "north_arrow"))
        P.append(TextP("ANNOTATION", (nx, ny + r + base * 0.9), "N", base * 1.2, "north_text"))
    d.bounds = (-extra, -extra, W + extra * 1.25, H + extra * 0.95)
    return d


def _stair_prims(P: list, floor: FloorPlan, base: float) -> None:
    s = floor.stair
    assert s is not None
    c = s.rect
    along_lo, along_hi = (c.y, c.y1) if s.axis == "y" else (c.x, c.x1)
    cross_lo, cross_hi = (c.x, c.x1) if s.axis == "y" else (c.y, c.y1)

    def pt(al: float, cr: float) -> Point:
        return (cr, al) if s.axis == "y" else (al, cr)

    gap_mid = (cross_lo + cross_hi) / 2
    f1 = (cross_lo, cross_lo + s.flight_width) if s.first_flight_side == "low" else (cross_hi - s.flight_width, cross_hi)
    f2 = (cross_hi - s.flight_width, cross_hi) if s.first_flight_side == "low" else (cross_lo, cross_lo + s.flight_width)
    landing_at_hi = s.start_end == "low"
    if landing_at_hi:
        flight_lo, flight_hi = along_lo, along_hi - s.landing_depth
        land = (along_hi - s.landing_depth, along_hi)
    else:
        flight_lo, flight_hi = along_lo + s.landing_depth, along_hi
        land = (along_lo, along_lo + s.landing_depth)
    # outline of flights + landing line
    for lo, hi in (f1, f2):
        P.append(PolygonP("STAIR", [[pt(flight_lo, lo), pt(flight_hi, lo), pt(flight_hi, hi), pt(flight_lo, hi)]], "stair_outline"))
    edge = land[0] if landing_at_hi else land[1]
    P.append(LineP("STAIR", pt(edge, cross_lo), pt(edge, cross_hi), "stair_line"))
    # treads
    n = s.treads_per_flight
    for lo, hi in (f1, f2):
        for i in range(1, n + 1):
            al = (flight_hi - i * s.tread_mm) if landing_at_hi else (flight_lo + i * s.tread_mm)
            if flight_lo < al < flight_hi:
                P.append(LineP("STAIR", pt(al, lo), pt(al, hi), "tread"))
    # direction arrow: up flight 1 to landing, across, down flight 2
    m1 = (f1[0] + f1[1]) / 2
    m2 = (f2[0] + f2[1]) / 2
    start_al = (flight_lo + 150) if landing_at_hi else (flight_hi - 150)
    land_mid = (land[0] + land[1]) / 2
    end_al = (flight_lo + 150) if landing_at_hi else (flight_hi - 150)
    pts = [pt(start_al, m1), pt(land_mid, m1), pt(land_mid, m2), pt(end_al, m2)]
    P.append(PolylineP("STAIR", pts, "stair_arrow"))
    tail = pts[-1]
    prev = pts[-2]
    ang = math.atan2(tail[1] - prev[1], tail[0] - prev[0])
    hl = base * 0.9
    P.append(PolygonP("STAIR", [[tail, (tail[0] - hl * math.cos(ang - 0.4), tail[1] - hl * math.sin(ang - 0.4)),
                                 (tail[0] - hl * math.cos(ang + 0.4), tail[1] - hl * math.sin(ang + 0.4))]], "stair_head"))
    label = "UP" if s.goes_up and not s.goes_down else "DN" if s.goes_down and not s.goes_up else "UP / DN"
    P.append(TextP("STAIR", pt(start_al + (-1 if not landing_at_hi else 1) * base * 1.6, m1), label, base * 0.85,
                   "stair_text"))
    del gap_mid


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

    # setbacks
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
