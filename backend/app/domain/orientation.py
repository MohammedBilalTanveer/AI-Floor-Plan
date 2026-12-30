"""Coordinate conventions and orientation transforms.

World frame (canonical, stored in every plan):
    origin = south-west corner of the plot, x increases EAST, y increases NORTH,
    units = mm. Plot edges are assumed aligned to the cardinal directions
    (true-north rotation is not supported in this build and is reported).

Local "road" frame (used only inside the layout generator):
    viewer stands on the road looking into the plot.
    u increases to the viewer's RIGHT along the frontage, v increases AWAY from
    the road (depth). The road edge is v = 0.

    road side | world x        | world y        | world size (x, y)
    ----------+----------------+----------------+------------------
    south     | u              | v              | (F, D)
    north     | F - u          | D - v          | (F, D)
    east      | D - v          | u              | (D, F)
    west      | v              | F - u          | (D, F)
    (F = frontage, D = depth)
"""
from __future__ import annotations

from typing import Literal

from app.domain.geometry import Rect

Direction = Literal["north", "south", "east", "west"]
LocalSide = Literal["front", "rear", "left", "right"]
Zone = Literal["NW", "N", "NE", "W", "C", "E", "SW", "S", "SE"]

DIRECTIONS: tuple[Direction, ...] = ("north", "south", "east", "west")
OPPOSITE: dict[str, str] = {"north": "south", "south": "north", "east": "west", "west": "east"}

_LOCAL_TO_WORLD: dict[str, dict[str, Direction]] = {
    "south": {"front": "south", "rear": "north", "left": "west", "right": "east"},
    "north": {"front": "north", "rear": "south", "left": "east", "right": "west"},
    "east": {"front": "east", "rear": "west", "left": "south", "right": "north"},
    "west": {"front": "west", "rear": "east", "left": "north", "right": "south"},
}


class LocalFrame:
    def __init__(self, road_side: Direction, frontage_mm: float, depth_mm: float) -> None:
        if road_side not in _LOCAL_TO_WORLD:
            raise ValueError(f"Unsupported road side {road_side}")
        self.road_side = road_side
        self.F = frontage_mm
        self.D = depth_mm

    @property
    def world_size(self) -> tuple[float, float]:
        if self.road_side in ("south", "north"):
            return (self.F, self.D)
        return (self.D, self.F)

    def to_world_point(self, u: float, v: float) -> tuple[float, float]:
        rs = self.road_side
        if rs == "south":
            return (u, v)
        if rs == "north":
            return (self.F - u, self.D - v)
        if rs == "east":
            return (self.D - v, u)
        return (v, self.F - u)  # west

    def to_world_rect(self, r: Rect) -> Rect:
        x0, y0 = self.to_world_point(r.x, r.y)
        x1, y1 = self.to_world_point(r.x1, r.y1)
        return Rect.from_bounds(x0, y0, x1, y1)

    def world_direction(self, side: LocalSide) -> Direction:
        return _LOCAL_TO_WORLD[self.road_side][side]


ZONE_GRID: tuple[tuple[Zone, Zone, Zone], ...] = (("SW", "S", "SE"), ("W", "C", "E"), ("NW", "N", "NE"))  # rows S->N, cols W->E


def zone_of_point_in(frame: Rect, x: float, y: float) -> Zone:
    """Zone of a world point inside ``frame`` (the plot, or the house footprint)."""
    fx, fy = x - frame.x, y - frame.y
    col = 0 if fx < frame.w / 3 else (1 if fx < 2 * frame.w / 3 else 2)
    row = 0 if fy < frame.h / 3 else (1 if fy < 2 * frame.h / 3 else 2)
    return ZONE_GRID[row][col]


def zone_rects_in(frame: Rect) -> dict[str, Rect]:
    out: dict[str, Rect] = {}
    for row in range(3):
        for col in range(3):
            out[ZONE_GRID[row][col]] = Rect(x=frame.x + col * frame.w / 3, y=frame.y + row * frame.h / 3,
                                            w=frame.w / 3, h=frame.h / 3)
    return out


def zone_area_shares_in(r: Rect, frame: Rect) -> dict[str, float]:
    """Share (0..1) of ``r``'s area in each zone of ``frame`` (zones it does not touch are omitted)."""
    total = r.area or 1.0
    out: dict[str, float] = {}
    for z, zr in zone_rects_in(frame).items():
        a = zr.intersection_area(r)
        if a > 0:
            out[z] = a / total
    return out


def dominant_zone_in(r: Rect, frame: Rect) -> Zone:
    """Zone holding the largest part of ``r`` (ties broken by the zone of its centre)."""
    shares = zone_area_shares_in(r, frame)
    centre = zone_of_point_in(frame, *r.center)
    if not shares:
        return centre
    best = max(shares.values())
    return centre if shares.get(centre, 0.0) >= best - 1e-9 else max(shares, key=shares.get)  # type: ignore[return-value]


def point_zone_on_edge_in(frame: Rect, x: float, y: float) -> Zone:
    """Zone of a point on/near the edge of ``frame`` (used for the entrance position)."""
    return zone_of_point_in(frame, min(max(x, frame.x), frame.x + frame.w - 1e-6),
                            min(max(y, frame.y), frame.y + frame.h - 1e-6))


def edge_of_point_in(frame: Rect, x: float, y: float) -> Direction:
    """The side of ``frame`` nearest to a point on its boundary (a main door's side of the house)."""
    gaps: dict[Direction, float] = {"south": abs(y - frame.y), "north": abs(frame.y1 - y),
                                    "west": abs(x - frame.x), "east": abs(frame.x1 - x)}
    return min(gaps, key=gaps.get)  # type: ignore[arg-type]


def pada_of_point(frame: Rect, x: float, y: float, side: Direction, count: int = 8) -> int:
    """Which of the ``count`` equal entrance segments (padas) of that side a point is in, 1-based, counted
    clockwise round the house from the north-east corner, as the traditional pada grid is: the east side north to
    south, the south side east to west, the west side south to north, the north side west to east."""
    t = {"east": (frame.y1 - y) / frame.h, "south": (frame.x1 - x) / frame.w,
         "west": (y - frame.y) / frame.h, "north": (x - frame.x) / frame.w}[side]
    return min(count, max(1, int(t * count) + 1))


def pada_from_corner(frame: Rect, x: float, y: float, side: Direction, count_from: str, count: int = 9) -> int:
    """Which of the ``count`` equal entrance segments (padas) of that side a point is in, 1-based, counted from the
    side's ``count_from`` corner (``NE``, ``NW``, ``SE`` or ``SW``: one of that side's two ends). The nine-pada
    convention counts each side on its own (a south side from the south-east, a west side from the north-west ...),
    unlike ``pada_of_point``'s clockwise 32-pada count; the two numberings are never mixed."""
    if side in ("north", "south"):
        start = frame.x1 if "E" in count_from else frame.x
        t = abs(x - start) / frame.w if frame.w > 0 else 0.0
    else:
        start = frame.y1 if count_from.startswith("N") else frame.y
        t = abs(y - start) / frame.h if frame.h > 0 else 0.0
    return min(count, max(1, int(t * count) + 1))


# plot-based wrappers (kept for callers that use the whole plot as the frame)
def zone_of_point(x: float, y: float, plot_w: float, plot_h: float) -> Zone:
    return zone_of_point_in(Rect(x=0, y=0, w=plot_w, h=plot_h), x, y)


def zone_rects(plot_w: float, plot_h: float) -> dict[str, Rect]:
    return zone_rects_in(Rect(x=0, y=0, w=plot_w, h=plot_h))


def zone_area_shares(r: Rect, plot_w: float, plot_h: float) -> dict[str, float]:
    return zone_area_shares_in(r, Rect(x=0, y=0, w=plot_w, h=plot_h))


def direction_of_point_on_edge(x: float, y: float, plot_w: float, plot_h: float) -> Zone:
    """Zone of a point on/near the plot boundary (used for entrance position)."""
    return point_zone_on_edge_in(Rect(x=0, y=0, w=plot_w, h=plot_h), x, y)
