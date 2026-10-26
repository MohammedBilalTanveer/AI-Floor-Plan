"""Irregular plots: from the plot's corner points to the rectangle the house is planned in.

Coordinates are the plot's own frame, in mm: x along the road frontage (left to right as seen from the road),
y away from the road (y = 0 is the road side). Steps:

1. the outline is shifted so its lowest x and y are 0 (its bounding box is then 0..W x 0..D);
2. setbacks are taken off: the side and rear setbacks all round the shape, the front setback from the road;
3. the largest axis-aligned rectangle inside what is left (on a fine grid; ties go to the one nearest the
   road) is where the house goes. The rest of the plot stays open (garden, parking apron, setbacks).

Limits: the road must run along the bottom (y = 0) of the shape, and the house is one rectangle (no L-shaped
houses yet).
"""
from __future__ import annotations

from dataclasses import dataclass

from shapely.geometry import LineString, Polygon, box

from app.domain.geometry import Rect

MAX_GRID_CELLS = 260  # per side; the grid step grows with the plot so the search stays fast


@dataclass
class ShapeFit:
    outline: list[tuple[float, float]]  # mm, shifted so min x / min y are 0
    width: float  # bounding box, mm
    depth: float
    area_m2: float
    house: Rect | None  # where the house is planned (mm, plot frame)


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


def fit_plot(points_mm: list[tuple[float, float]], setbacks_mm: dict[str, float] | None) -> ShapeFit | None:
    shaped = outline_polygon(points_mm)
    if shaped is None:
        return None
    poly, pts = shaped
    minx, miny, maxx, maxy = poly.bounds
    house = largest_rectangle(buildable(poly, maxx, maxy, setbacks_mm))
    return ShapeFit(outline=pts, width=maxx, depth=maxy, area_m2=poly.area / 1e6, house=house)
