"""Wall reconciliation: derive wall segments and clear room rectangles from room cells.

Rules
* A boundary between a room and the outside of the footprint is an exterior
  wall built *inside* the footprint (outer face on the footprint edge).
* A boundary between two enclosed rooms is an interior wall centred on it.
* A boundary between an enclosed room and an open space (parking, terrace) is
  an exterior-grade wall centred on it.
* Open spaces get no wall on the footprint edge.
* A footprint side shared with a neighbour (``party``) or against earth
  (``retaining``) gets a wall of that kind, also behind open spaces (a party
  wall is centred on that edge: half of it is this home's).
* A boundary between rooms of different dwelling units is a party wall.
Walls are split per room pair so every wall knows the rooms it separates.
"""
from __future__ import annotations

from collections import defaultdict
from collections.abc import Mapping

from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.plan import WallSegment, WallSpec
from app.domain.units import TOL_MM

OPEN_TYPES = frozenset({"parking", "terrace"})


def open_stilt(room_types) -> bool:
    """A floor that is only open parking and the staircase (an open stilt behind the plot gate): the staircase's walls
    towards the parking stand under the building, out of the weather, so they are ordinary inner walls (the outer
    walls stay full thickness)."""
    types = set(room_types)
    return "staircase" in types and "parking" in types and types <= {"parking", "staircase"}


def _key(v: float) -> float:
    return round(v, 2)


def build_walls(level: int, cells: dict[str, Rect], room_types: dict[str, str], fp: Rect,
                spec: WallSpec, sides: Mapping[str, str] | None = None,
                units: Mapping[str, str | None] | None = None) -> list[WallSegment]:
    """``sides``: kind of each footprint side by world direction (missing = open); ``units``: room -> unit."""
    sides = sides or {}
    units = units or {}
    walls: list[WallSegment] = []
    n = 0
    sheltered = open_stilt(room_types.values())
    for orient in ("h", "v"):
        edges: dict[float, list[tuple[float, float, str, str]]] = defaultdict(list)
        line_val: dict[float, float] = {}
        for rid, r in cells.items():
            if orient == "h":
                lo_line, hi_line, a, b = r.y, r.y1, r.x, r.x1
            else:
                lo_line, hi_line, a, b = r.x, r.x1, r.y, r.y1
            edges[_key(lo_line)].append((a, b, rid, "high"))  # room lies on the high side of this line
            edges[_key(hi_line)].append((a, b, rid, "low"))
            line_val.setdefault(_key(lo_line), lo_line)
            line_val.setdefault(_key(hi_line), hi_line)
        for k in sorted(edges):
            es = edges[k]
            line = line_val[k]
            pts = sorted({e[0] for e in es} | {e[1] for e in es})
            segs: list[list] = []
            for a, b in zip(pts, pts[1:]):
                if b - a <= TOL_MM:
                    continue
                mid = (a + b) / 2
                low = next((e[2] for e in es if e[3] == "low" and e[0] - TOL_MM <= mid <= e[1] + TOL_MM), None)
                high = next((e[2] for e in es if e[3] == "high" and e[0] - TOL_MM <= mid <= e[1] + TOL_MM), None)
                if low is None and high is None:
                    continue
                if segs and segs[-1][3] == low and segs[-1][4] == high and abs(segs[-1][1] - a) <= TOL_MM:
                    segs[-1][1] = b
                else:
                    segs.append([a, b, line, low, high])
            for a, b, line, low, high in segs:
                if low is None or high is None:
                    rid = low or high
                    if high is not None:  # footprint low boundary (south / west)
                        direction = "south" if orient == "h" else "west"
                    else:
                        direction = "north" if orient == "h" else "east"
                    side = sides.get(direction, "open")
                    if room_types[rid] in OPEN_TYPES and side == "open":
                        continue
                    # (a party side: the shared wall is centred on the footprint edge, so this home holds half of it;
                    # the whole building is rebuilt with that one wall)
                    t = spec.party_mm / 2 if side == "party" else spec.exterior_mm
                    p0, p1 = (line, line + t) if high is not None else (line - t, line)
                    s0, s1 = a, b
                    kind, rooms = ("exterior" if side == "open" else side), [rid]
                else:
                    lo_open = room_types[low] in OPEN_TYPES
                    hi_open = room_types[high] in OPEN_TYPES
                    if lo_open and hi_open:
                        continue
                    ul, uh = unit_of(units.get(low)), unit_of(units.get(high))
                    if ul != uh and COMMON not in (ul, uh):  # between two homes (not a home and the common parts)
                        t, kind = spec.party_mm, "party"
                    else:
                        t = spec.exterior_mm if (lo_open or hi_open) and not sheltered else spec.interior_mm
                        kind = "exterior" if (lo_open or hi_open) else "interior"
                    p0, p1 = line - t / 2, line + t / 2
                    lo_lim, hi_lim = (fp.x, fp.x1) if orient == "h" else (fp.y, fp.y1)
                    s0, s1 = max(lo_lim, a - t / 2), min(hi_lim, b + t / 2)
                    direction, rooms = None, [low, high]
                n += 1
                rect = Rect.from_bounds(s0, p0, s1, p1) if orient == "h" else Rect.from_bounds(p0, s0, p1, s1)
                walls.append(WallSegment(
                    id=f"L{level}-W{n}", kind=kind, orientation=orient, line=line, start=a, end=b, thickness=t,
                    rect=rect, rooms=rooms, exterior_direction=direction,
                ))
    return walls


def clear_rects(cells: dict[str, Rect], walls: list[WallSegment]) -> dict[str, Rect]:
    """Clear internal rectangle of each room: cell minus wall material per side (max per side)."""
    out: dict[str, Rect] = {}
    for rid, r in cells.items():
        ins = {"left": 0.0, "right": 0.0, "bottom": 0.0, "top": 0.0}
        for w in walls:
            if rid not in w.rooms:
                continue
            boundary = len(w.rooms) == 1
            depth = w.thickness if boundary else w.thickness / 2
            if w.orientation == "h":
                if abs(w.line - r.y) <= TOL_MM:
                    ins["bottom"] = max(ins["bottom"], depth)
                elif abs(w.line - r.y1) <= TOL_MM:
                    ins["top"] = max(ins["top"], depth)
            else:
                if abs(w.line - r.x) <= TOL_MM:
                    ins["left"] = max(ins["left"], depth)
                elif abs(w.line - r.x1) <= TOL_MM:
                    ins["right"] = max(ins["right"], depth)
        out[rid] = r.inset(ins["left"], ins["right"], ins["bottom"], ins["top"])
    return out


def exterior_sides(cell: Rect, fp: Rect, sides: Mapping[str, str] | None = None) -> list[str]:
    """World sides where the cell meets an OPEN footprint side (party / retaining sides give no daylight)."""
    sides = sides or {}
    out = []
    if abs(cell.y - fp.y) <= TOL_MM:
        out.append("south")
    if abs(cell.y1 - fp.y1) <= TOL_MM:
        out.append("north")
    if abs(cell.x - fp.x) <= TOL_MM:
        out.append("west")
    if abs(cell.x1 - fp.x1) <= TOL_MM:
        out.append("east")
    return [d for d in out if sides.get(d, "open") == "open"]
