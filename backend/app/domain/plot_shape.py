"""Irregular plots: from the plot's corner points to the shape the house is planned in.

Coordinates are the plot's own frame, in mm: x along the road frontage (left to right as seen from the road),
y away from the road (y = 0 is the road side). Steps:

1. the outline is shifted so its lowest x and y are 0 (its bounding box is then 0..W x 0..D);
2. setbacks are taken off: the side and rear setbacks all round the shape, the front setback from the road;
3. the house follows what is left: an outer rectangle with up to two rectangular parts cut out of its corners or
   edges (an L, T, U or Z house). A plot with straight-across edges (L, T, U, Z, stepped) is covered exactly; on a
   slanted plot (triangle, trapezoid) the house is the largest rectangle with a wing on one side, since rooms are
   rectangles. Where following the shape gains little, the house is the largest single rectangle.

Limits: the road must run along the bottom (y = 0) of the shape; rooms are rectangles, so a slanted edge leaves a
triangle of open ground beside it.
"""
from __future__ import annotations

from dataclasses import dataclass, field

from shapely.geometry import LineString, Polygon, box

from app.domain.geometry import Rect

MAX_GRID_CELLS = 260  # per side; the grid step grows with the plot so the search stays fast
MAX_CUTS = 2  # parts cut out of the house's outer rectangle
MIN_CUT_MM = 900.0  # a cut narrower than this would leave a sliver of a room beside it: not followed
MIN_WING_MM = 2400.0  # a wing narrower than this holds no room
MIN_GAIN = 0.06  # follow the shape when it adds at least this share to the single rectangle ...
MIN_GAIN_M2 = 5.0  # ... and at least this much floor


@dataclass
class ShapeFit:
    outline: list[tuple[float, float]]  # mm, shifted so min x / min y are 0
    width: float  # bounding box, mm
    depth: float
    area_m2: float
    house: Rect | None  # the house's outer rectangle (mm, plot frame)
    cuts: list[Rect] = field(default_factory=list)  # parts of that rectangle outside the house (corners / notches)
    rect: Rect | None = None  # the largest single rectangle: the house when the shape cannot be followed

    @property
    def house_area_m2(self) -> float:
        if self.house is None:
            return 0.0
        return (self.house.area - sum(c.area for c in self.cuts)) / 1e6


def outline_polygon(points: list[tuple[float, float]]) -> tuple[Polygon, list[tuple[float, float]]] | None:
    """A valid polygon from corner points (any order of winding), shifted to start at 0,0; None if invalid."""
    if len(points) < 3:
        return None
    x0, y0 = min(p[0] for p in points), min(p[1] for p in points)
    pts = [(x - x0, y - y0) for x, y in points]
    poly = Polygon(pts)
    if not poly.is_valid or poly.area <= 0:
        return None
    return poly, pts


def buildable(poly: Polygon, width: float, depth: float, setbacks: dict[str, float] | None):
    """The part of the plot a house may cover: side/rear setbacks all round, front setback from the road."""
    if not setbacks:
        return poly
    ring = min(setbacks.get("left", 0.0), setbacks.get("right", 0.0), setbacks.get("rear", 0.0))
    region = poly.buffer(-ring, join_style=2) if ring > 0 else poly
    limits = box(setbacks.get("left", 0.0), setbacks.get("front", 0.0),
                 width - setbacks.get("right", 0.0), depth - setbacks.get("rear", 0.0))
    return region.intersection(limits)


def _inside_spans(region, y: float, x0: float, x1: float) -> list[tuple[float, float]]:
    """x-intervals where the horizontal line at ``y`` runs inside ``region``."""
    cut = region.intersection(LineString([(x0 - 1.0, y), (x1 + 1.0, y)]))
    parts = getattr(cut, "geoms", [cut])
    out = []
    for p in parts:
        if p.is_empty or p.length <= 0:
            continue
        xs = [c[0] for c in p.coords]
        out.append((min(xs), max(xs)))
    return out


def _covered(spans: list[tuple[float, float]], a: float, b: float) -> bool:
    return any(lo <= a + 1e-6 and b <= hi + 1e-6 for lo, hi in spans)


def largest_rectangle(region, step: float | None = None) -> Rect | None:
    """Largest axis-aligned rectangle inside ``region`` on a grid of ``step`` mm (ties: nearest the road)."""
    if region.is_empty:
        return None
    minx, miny, maxx, maxy = region.bounds
    step = step or max(50.0, max(maxx - minx, maxy - miny) / MAX_GRID_CELLS)
    nx, ny = int((maxx - minx) // step), int((maxy - miny) // step)
    if nx < 1 or ny < 1:
        return None
    # heights[i]: how many cells upward from the current row are inside, per column (largest rectangle in
    # a histogram, row by row from the road side)
    heights = [0] * nx
    best: tuple[float, float, Rect] | None = None
    for j in range(ny - 1, -1, -1):  # top row first, so heights count cells going away from the road
        y = miny + j * step
        # a cell is inside when its bottom and top edges both lie inside the region (straight-edged plots)
        lo = _inside_spans(region, y + 1.0, minx, maxx)
        hi = _inside_spans(region, y + step - 1.0, minx, maxx)
        for i in range(nx):
            x = minx + i * step
            ok = _covered(lo, x, x + step) and _covered(hi, x, x + step)
            heights[i] = heights[i] + 1 if ok else 0
        stack: list[int] = []
        for i in range(nx + 1):
            h = heights[i] if i < nx else 0
            while stack and heights[stack[-1]] >= h:
                top = stack.pop()
                left = stack[-1] + 1 if stack else 0
                w_cells = i - left
                area = w_cells * heights[top]
                key = (area, -y)
                if area and (best is None or key > best[:2]):
                    best = (area, -y, Rect(x=minx + left * step, y=y, w=w_cells * step, h=heights[top] * step))
            stack.append(i)
    return best[2] if best else None


def _rect_cuts(outer: Rect, house) -> list[Rect] | None:
    """The parts of ``outer`` outside the ``house`` shape, when each is a rectangle reaching the outer edge and wide
    enough not to leave a sliver; None otherwise (or with more than MAX_CUTS of them)."""
    diff = box(outer.x, outer.y, outer.x1, outer.y1).difference(house)
    parts = [p for p in getattr(diff, "geoms", [diff]) if not p.is_empty and p.area > 1e4]  # (over 0.01 m²)
    cuts: list[Rect] = []
    for p in parts:
        r = Rect.from_bounds(*p.bounds)
        if abs(p.area - r.area) > 1e4 or min(r.w, r.h) < MIN_CUT_MM:
            return None
        if not (r.x <= outer.x + 1 or r.x1 >= outer.x1 - 1 or r.y <= outer.y + 1 or r.y1 >= outer.y1 - 1):
            return None  # a hole inside the house
        cuts.append(r)
    return cuts if len(cuts) <= MAX_CUTS else None


def _wings(region, a: Rect) -> list[Rect]:
    """Rectangles inside ``region`` standing against one side of ``a`` (a wing for an L or T house): on each side, the
    largest one there, and the same kept within ``a``'s own span (no overhang past its corners)."""
    minx, miny, maxx, maxy = region.bounds
    out: list[Rect] = []
    strips = {"rear": (minx, a.y1, maxx, maxy), "front": (minx, miny, maxx, a.y),
              "left": (minx, miny, a.x, maxy), "right": (a.x1, miny, maxx, maxy)}
    for side, (x0, y0, x1, y1) in strips.items():
        if x1 - x0 < MIN_WING_MM or y1 - y0 < MIN_WING_MM:
            continue
        for clamp in (False, True):
            bx = (a.x, y0, a.x1, y1) if clamp and side in ("rear", "front") else \
                (x0, a.y, x1, a.y1) if clamp else (x0, y0, x1, y1)
            part = region.intersection(box(*bx))
            if part.is_empty:
                continue
            w = largest_rectangle(part)
            if w is None or min(w.w, w.h) < MIN_WING_MM:
                continue
            touch = {"rear": abs(w.y - a.y1), "front": abs(w.y1 - a.y), "left": abs(w.x1 - a.x), "right": abs(w.x - a.x1)}
            along = (min(w.x1, a.x1) - max(w.x, a.x)) if side in ("rear", "front") else (min(w.y1, a.y1) - max(w.y, a.y))
            if touch[side] <= 60.0 and along >= MIN_WING_MM:
                out.append(w)
    return out


def follow_shape(region, a: Rect) -> tuple[Rect, list[Rect]]:
    """The house's outer rectangle and the parts cut out of it: the buildable region itself when it is a rectangle
    with up to MAX_CUTS rectangular bites out of its edges (L, T, U, Z, stepped plots); else the largest rectangle
    with a wing on one side; else the largest rectangle alone. The largest that gains enough over ``a`` wins."""
    best: tuple[float, Rect, list[Rect]] = (a.area, a, [])
    cands: list[tuple[Rect, object]] = []
    if region.geom_type == "Polygon":
        cands.append((Rect.from_bounds(*region.bounds), region))
    for w in _wings(region, a):
        union = box(a.x, a.y, a.x1, a.y1).union(box(w.x, w.y, w.x1, w.y1))
        cands.append((Rect.from_bounds(*union.bounds), union))
    for outer, shape in cands:
        if outer.y > a.y + 60.0:  # the house keeps its front on the road side
            continue
        cuts = _rect_cuts(outer, shape)
        if cuts is None:
            continue
        area = outer.area - sum(c.area for c in cuts)
        if area > best[0] + 1.0:
            best = (area, outer, cuts)
    area, outer, cuts = best
    if outer is not a and (area - a.area < MIN_GAIN * a.area or area - a.area < MIN_GAIN_M2 * 1e6):
        return a, []
    return outer, cuts


def fit_plot(points_mm: list[tuple[float, float]], setbacks_mm: dict[str, float] | None) -> ShapeFit | None:
    shaped = outline_polygon(points_mm)
    if shaped is None:
        return None
    poly, pts = shaped
    minx, miny, maxx, maxy = poly.bounds
    region = buildable(poly, maxx, maxy, setbacks_mm)
    rect = largest_rectangle(region)
    house, cuts = follow_shape(region, rect) if rect is not None else (None, [])
    return ShapeFit(outline=pts, width=maxx, depth=maxy, area_m2=poly.area / 1e6, house=house, cuts=cuts, rect=rect)
