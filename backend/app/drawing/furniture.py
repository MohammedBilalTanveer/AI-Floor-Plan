"""Indicative furniture drawn in each room, the way an architect's plan shows it.

Purely a drawing feature: nothing here is validated or scored. Each room type gets its usual pieces as thin line
symbols (a double bed and a wardrobe in a bedroom, a sofa set in a living room, a table with chairs in a dining
room, a counter with hob and sink in a kitchen, WC / basin / shower in a bathroom, ...), stood against the walls,
clear of every door's swing and of the space in front of a doorway, and clear of the room's label (the label moves
into free floor, and gives up its last lines, before a piece is dropped). Pieces are scaled down within sensible
limits, or left out, when a room is too small.

Placement is deterministic: the same room (its clear rectangle, doors, windows and outside walls) always gets the
same furniture. Sizes follow ``app.planning.furniture`` where that module has them.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from functools import lru_cache

from shapely.geometry import box as _sbox
from shapely.ops import unary_union

from app.domain.geometry import Rect
from app.domain.plan import FloorPlan, RoomGeometry
from app.planning.furniture import FURNITURE_MM

LAYER = "FURNITURE"
Box = tuple[float, float, float, float]  # x0, y0, x1, y1 (world mm)
SIDES = ("S", "E", "N", "W")  # the wall a piece backs onto
SIDE_OF = {"south": "S", "north": "N", "east": "E", "west": "W"}
OPPOSITE = {"S": "N", "N": "S", "E": "W", "W": "E"}
APPROACH_MM = 600.0  # kept clear in front of a doorway on the side its leaf does not swing into
FURNISHED = ("bedroom", "living", "family_lounge", "dining", "kitchen", "bathroom", "study", "pooja", "utility", "store")

BED_MASTER = FURNITURE_MM["master"][0]  # 1500 x 2000
BED_DOUBLE = FURNITURE_MM["bedroom"][0]  # 1350 x 1900
COUNTER_MM = FURNITURE_MM["kitchen"][0][0]  # 600 deep
SOFA_DEPTH = 850.0
WARDROBE_DEPTH = 600.0


@dataclass(frozen=True)
class Piece:
    kind: str
    rect: Rect  # footprint on the floor
    side: str  # the wall behind it ("S", "N", "E", "W"): its front faces the other way
    opts: tuple = ()  # (key, value) pairs the symbol needs

    def opt(self, key: str, default=None):
        return dict(self.opts).get(key, default)


@dataclass(frozen=True)
class RoomFurniture:
    pieces: tuple[Piece, ...] = ()
    label: tuple[float, float] | None = None  # centre of the room's label block, moved clear of the furniture
    label_lines: int | None = None  # how many of the label's lines to keep (None: all)


# ------------------------------------------------------------------------------------------------ geometry helpers
def _hit(a: Box, b: Box, tol: float = 1.0) -> bool:
    return min(a[2], b[2]) - max(a[0], b[0]) > tol and min(a[3], b[3]) - max(a[1], b[1]) > tol


def _grow(b: Box, by: float) -> Box:
    return (b[0] - by, b[1] - by, b[2] + by, b[3] + by)


def _center(b: Box) -> tuple[float, float]:
    return ((b[0] + b[2]) / 2, (b[1] + b[3]) / 2)


def _rect(b: Box) -> Rect:
    return Rect(x=round(b[0], 1), y=round(b[1], 1), w=round(b[2] - b[0], 1), h=round(b[3] - b[1], 1))


def _box(r: Rect) -> Box:
    return (r.x, r.y, r.x1, r.y1)


@dataclass(frozen=True)
class _Door:
    side: str
    a0: float  # along the wall
    a1: float
    box: Box  # the floor it needs: its swing, else the approach in front of it
    swings_in: bool


class _Room:
    """A room's clear rectangle with what stands in the way: door zones (hard), windows (for tall pieces), and the
    pieces placed so far."""

    def __init__(self, c: Box, doors: tuple[_Door, ...], windows: tuple[tuple[str, float, float], ...],
                 ext: tuple[str, ...], hard: tuple[Box, ...]):
        self.c = c
        self.x0, self.y0, self.x1, self.y1 = c
        self.w, self.h = self.x1 - self.x0, self.y1 - self.y0
        self.doors = doors
        self.windows = windows
        self.ext = ext
        self.hard = hard  # e.g. an open kitchen's counter
        self.blocked: list[Box] = [d.box for d in doors] + [_grow(h, 750.0) for h in hard]
        self.placed: list[Box] = []

    def length(self, side: str) -> float:
        return self.w if side in "SN" else self.h

    def depth(self, side: str) -> float:
        return self.h if side in "SN" else self.w

    def span(self, side: str) -> tuple[float, float]:
        return (self.x0, self.x1) if side in "SN" else (self.y0, self.y1)

    def at(self, side: str, t: float, length: float, depth: float) -> Box:
        """A box ``length`` along the wall ``side`` from ``t`` (a world coordinate along it), ``depth`` into the room."""
        if side == "S":
            return (t, self.y0, t + length, self.y0 + depth)
        if side == "N":
            return (t, self.y1 - depth, t + length, self.y1)
        if side == "W":
            return (self.x0, t, self.x0 + depth, t + length)
        return (self.x1 - depth, t, self.x1, t + length)

    def inside(self, b: Box, tol: float = 1.0) -> bool:
        return b[0] >= self.x0 - tol and b[1] >= self.y0 - tol and b[2] <= self.x1 + tol and b[3] <= self.y1 + tol

    def free(self, b: Box, gap: float = 0.0) -> bool:
        if not self.inside(b):
            return False
        if any(_hit(b, k) for k in self.blocked):
            return False
        g = _grow(b, gap) if gap else b
        return not any(_hit(g, k) for k in self.placed)

    def has_door(self, side: str) -> bool:
        return any(d.side == side for d in self.doors)

    def window_overlap(self, side: str, a0: float, a1: float) -> float:
        return sum(max(0.0, min(a1, w1) - max(a0, w0)) for s, w0, w1 in self.windows if s == side)

    def door_point(self) -> tuple[float, float]:
        """Where one comes in: the middle of the (first) doorway, on its wall."""
        if not self.doors:
            return _center(self.c)
        d = self.doors[0]
        m = (d.a0 + d.a1) / 2
        return {"S": (m, self.y0), "N": (m, self.y1), "W": (self.x0, m), "E": (self.x1, m)}[d.side]

    def positions(self, side: str, length: float, step: float = 100.0) -> list[float]:
        lo, hi = self.span(side)
        if hi - lo < length - 1:
            return []
        hi -= length
        ts = {round(lo + i * step, 1) for i in range(int(max(0.0, hi - lo) // step) + 1)}
        ts |= {round(hi, 1), round((lo + hi) / 2, 1)}
        return sorted(ts)

    def spots(self, side: str, length: float, depth: float, *, step: float = 100.0, gap: float = 0.0,
              no_window: bool = False) -> list[tuple[float, Box]]:
        """Free places for a ``length`` x ``depth`` piece along ``side``."""
        out = []
        for t in self.positions(side, length, step):
            b = self.at(side, t, length, depth)
            if self.free(b, gap) and not (no_window and self.window_overlap(side, t, t + length) > 50):
                out.append((t, b))
        return out

    def runs(self, side: str, depth: float, step: float = 50.0) -> list[tuple[float, float]]:
        """The stretches of wall ``side`` a ``depth``-deep run (a counter, shelves) can stand along."""
        lo, hi = self.span(side)
        out: list[tuple[float, float]] = []
        start = None
        n = int(round((hi - lo) / step))
        for i in range(n + 1):
            a, b = lo + i * step, min(hi, lo + (i + 1) * step)
            ok = i < n and b - a > 1 and self.free(self.at(side, a, b - a, depth))
            if ok and start is None:
                start = a
            if not ok and start is not None:
                out.append((start, a))
                start = None
        return out


class Frame:
    """A piece's own axes: ``u`` along the wall behind it, ``v`` from that wall out into the room."""

    def __init__(self, b: Box, side: str):
        x0, y0, x1, y1 = b
        self.o, self.eu, self.ev = {
            "S": ((x0, y0), (1.0, 0.0), (0.0, 1.0)),
            "N": ((x1, y1), (-1.0, 0.0), (0.0, -1.0)),
            "W": ((x0, y1), (0.0, -1.0), (1.0, 0.0)),
            "E": ((x1, y0), (0.0, 1.0), (-1.0, 0.0)),
        }[side]
        self.L, self.D = (x1 - x0, y1 - y0) if side in "SN" else (y1 - y0, x1 - x0)

    def pt(self, u: float, v: float) -> tuple[float, float]:
        return (self.o[0] + self.eu[0] * u + self.ev[0] * v, self.o[1] + self.eu[1] * u + self.ev[1] * v)

    def box(self, u0: float, v0: float, u1: float, v1: float) -> Box:
        (ax, ay), (bx, by) = self.pt(u0, v0), self.pt(u1, v1)
        return (min(ax, bx), min(ay, by), max(ax, bx), max(ay, by))


# ------------------------------------------------------------------------------------------------ the room's context
def _context(floor: FloorPlan, r: RoomGeometry, hard: tuple[Box, ...]) -> tuple:
    """Everything the furniture depends on, as a hashable key: the room, its doorways, windows and outside walls."""
    c = r.clear
    doors: list[tuple] = []
    windows: list[tuple] = []
    for o in floor.openings:
        if r.id not in o.rooms:
            continue
        along = o.center[0] if o.orientation == "h" else o.center[1]
        lo, hi = (c.x, c.x1) if o.orientation == "h" else (c.y, c.y1)
        a0, a1 = max(lo, along - o.width / 2), min(hi, along + o.width / 2)
        if a1 - a0 <= 1:
            continue
        if o.orientation == "h":
            side = "N" if o.center[1] > c.center[1] else "S"
        else:
            side = "E" if o.center[0] > c.center[0] else "W"
        if o.kind in ("window", "ventilator"):
            windows.append((side, round(a0, 1), round(a1, 1)))
            continue
        swings_in = False
        if o.kind != "opening":
            if o.swing_sign is not None:  # the leaf opens towards +y / +x: into this room when it lies that way
                swings_in = (o.swing_sign > 0) == (side in ("S", "W"))
            else:
                swings_in = o.swing_room == r.id
        depth = o.width + 40.0 if swings_in else APPROACH_MM
        pad = 40.0 if swings_in else 0.0
        doors.append((side, round(a0 - pad, 1), round(a1 + pad, 1), round(depth, 1), swings_in))
    ext = tuple(sorted(SIDE_OF[s] for s in r.exterior_sides if s in SIDE_OF))
    return (r.type, bool(r.is_master), (round(c.x, 1), round(c.y, 1), round(c.x1, 1), round(c.y1, 1)),
            tuple(doors), tuple(sorted(windows)), ext, tuple(tuple(round(v, 1) for v in h) for h in hard))


def _room_of(key: tuple) -> _Room:
    _type, _master, c, doors, windows, ext, hard = key
    rm = _Room(c, (), windows, ext, hard)
    ds = []
    for side, a0, a1, depth, swings_in in doors:
        lo, hi = rm.span(side)
        ds.append(_Door(side, a0, a1, rm.at(side, max(lo, a0), min(hi, a1) - max(lo, a0), depth), swings_in))
    return _Room(c, tuple(ds), windows, ext, hard)


# ------------------------------------------------------------------------------------------------ layouts per room
def _piece(kind: str, b: Box, side: str, **opts) -> Piece:
    return Piece(kind, _rect(b), side, tuple(sorted(opts.items())))


def _bedroom(rm: _Room, master: bool) -> list[list[Piece]]:
    first = BED_MASTER if master else BED_DOUBLE
    sizes = [first] + [s for s in ((1350.0, 1900.0), (1200.0, 1900.0), (1000.0, 1900.0)) if s[0] < first[0]]
    door_lanes = [rm.at(d.side, d.a0, d.a1 - d.a0, 1500.0) for d in rm.doors]  # a bed is not stood across a door
    beds: list[tuple[float, str, float, Box, float, float]] = []
    for bw, bl in sizes:
        for side in SIDES:
            if rm.depth(side) < bl + 250:
                continue
            lo, hi = rm.span(side)
            for t, b in rm.spots(side, bw, bl):
                gl, gr = t - lo, hi - t - bw
                s = bw / 100 + (30 if not rm.has_door(side) else 0)
                s -= min(15.0, rm.window_overlap(side, t, t + bw) / 100)
                if min(gl, gr) >= 600:
                    s += 30 - abs(gl - gr) / 300
                elif min(gl, gr) < 100 and max(gl, gr) >= 700:
                    s += 22
                elif max(gl, gr) >= 600:
                    s += 10
                foot = rm.depth(side) - bl
                s += 12 if foot >= 900 else 8 if foot >= 600 else 3 if foot >= 400 else 0
                s -= 12 * sum(1 for k in door_lanes if _hit(b, k))
                beds.append((s, side, t, b, bw, bl))
        if beds:
            break  # the room takes this size of bed: do not try a smaller one
    beds.sort(key=lambda x: (-x[0], SIDES.index(x[1]), x[2]))
    layouts: list[tuple[float, list[Piece]]] = []
    for s, side, t, b, bw, bl in beds[:10]:
        rm.placed = [b]
        pieces = [_piece("bed", b, side)]
        ward = _wardrobe(rm, b, side)
        if ward is not None:
            pieces.append(ward)
            rm.placed.append(_box(ward.rect))
            s += 25 + max(ward.rect.w, ward.rect.h) / 150
        for t0 in (t - 450.0, t + bw):  # bedside tables, where there is room beside the head
            tb = rm.at(side, t0, 450.0, 400.0)
            if rm.free(tb):
                pieces.append(_piece("side_table", tb, side))
                rm.placed.append(tb)
                s += 3
        layouts.append((s, pieces))
    rm.placed = []
    layouts.sort(key=lambda x: -x[0])
    return [p for _, p in layouts[:4]]


def _wardrobe(rm: _Room, bed: Box, bed_side: str) -> Piece | None:
    """A wardrobe along a wall with no window behind it, with room to open it (not hard against the bed)."""
    for length in (2100.0, 1800.0, 1500.0, 1200.0, 900.0):
        best = None
        for side in SIDES:
            if rm.length(side) < length or rm.depth(side) < WARDROBE_DEPTH + 500:
                continue
            lo, hi = rm.span(side)
            for t, b in rm.spots(side, length, WARDROBE_DEPTH, no_window=True):
                front = rm.at(side, t, length, WARDROBE_DEPTH + 450.0)
                if _hit(front, bed) or any(_hit(front, k) for k in rm.blocked):
                    continue
                s = (10 if t - lo < 1 or hi - t - length < 1 else 0) + (3 if side != bed_side else 0)
                s += (2 if not rm.has_door(side) else 0) + (2 if side not in rm.ext else 0)
                if best is None or s > best[0]:
                    best = (s, side, b)
        if best is not None:
            return _piece("wardrobe", best[2], best[1])
    return None


def _living(rm: _Room) -> list[list[Piece]]:
    """A sofa against a wall, a centre table in front of it, a TV unit on the wall it faces and, in a big room, a
    two-seater at right angles."""
    layouts: list[tuple[float, list[Piece]]] = []
    for sofa in (2100.0, 1800.0, 1500.0):
        table = (1000.0, 500.0) if sofa > 1500 else (800.0, 450.0)
        for side in SIDES:
            depth = rm.depth(side)
            if depth < SOFA_DEPTH + 350 + table[1] + 450 or rm.length(side) < sofa:
                continue
            lo, hi = rm.span(side)
            for t, b in rm.spots(side, sofa, SOFA_DEPTH, step=200.0):
                fr = Frame(b, side)
                s = sofa / 100 + (10 if not rm.has_door(side) else 0) - abs((t + sofa / 2) - (lo + hi) / 2) / 250
                s += 20 if 2700 <= depth <= 5200 else 0
                rm.placed = [b]
                pieces = [_piece("sofa", b, side)]
                tb = fr.box(sofa / 2 - table[0] / 2, SOFA_DEPTH + 350, sofa / 2 + table[0] / 2, SOFA_DEPTH + 350 + table[1])
                if rm.free(tb):
                    pieces.append(_piece("centre_table", tb, side))
                    rm.placed.append(tb)
                    s += 15
                if 2700 <= depth <= 5600:  # the TV on the facing wall, opposite the sofa (slid a little if it must)
                    tv_len = min(1500.0, sofa)
                    opp = OPPOSITE[side]
                    for off in (0.0, -200.0, 200.0, -400.0, 400.0, -600.0, 600.0):
                        t0 = t + sofa / 2 - tv_len / 2 + off
                        tv = rm.at(opp, t0, tv_len, 400.0)
                        if rm.free(tv) and rm.window_overlap(opp, t0, t0 + tv_len) <= 50:
                            pieces.append(_piece("tv_unit", tv, opp))
                            rm.placed.append(tv)
                            s += 25 - abs(off) / 100
                            break
                if min(rm.w, rm.h) >= 3300 and sofa >= 1800 and depth >= SOFA_DEPTH + 100 + 1500 + 300:
                    # a two-seater at one end of the table, its back to the side: (its wall side, u from, u to)
                    low, high = {"S": ("W", "E"), "N": ("E", "W"), "W": ("N", "S"), "E": ("S", "N")}[side]
                    u_l, u_r = sofa / 2 - table[0] / 2 - 300, sofa / 2 + table[0] / 2 + 300
                    for back, u0, u1 in ((low, u_l - SOFA_DEPTH, u_l), (high, u_r, u_r + SOFA_DEPTH)):
                        lb = fr.box(u0, SOFA_DEPTH + 100, u1, SOFA_DEPTH + 100 + 1500)
                        if rm.free(lb):
                            pieces.append(_piece("sofa", lb, back))
                            rm.placed.append(lb)
                            s += 10
                            break
                layouts.append((s, pieces))
        if layouts:
            break
    rm.placed = []
    layouts.sort(key=lambda x: -x[0])
    return [p for _, p in layouts[:4]]


def _dining(rm: _Room) -> list[list[Piece]]:
    """A table with its chairs tucked in, in the middle of the room where the doors allow."""
    cx, cy = _center(rm.c)
    for length, seats, tw in ((1800.0, 6, 900.0), (1200.0, 4, 900.0), (800.0, 2, 750.0)):
        deep = tw + 2 * 330.0  # the chairs stand 330 out from the table's edge
        for clear in (500.0, 300.0):
            found: list[tuple[float, list[Piece]]] = []
            for along_x in ((True, False) if rm.w >= rm.h else (False, True)):
                w, h = (length, deep) if along_x else (deep, length)
                if w + 2 * clear > rm.w or h + 2 * clear > rm.h:
                    continue
                fr_ = (0.5, 0.35, 0.65, 0.2, 0.8, 0.0, 1.0)
                for fx in fr_:
                    for fy in fr_:
                        x = rm.x0 + clear + (rm.w - 2 * clear - w) * fx
                        y = rm.y0 + clear + (rm.h - 2 * clear - h) * fy
                        b = (x, y, x + w, y + h)
                        if rm.free(b):
                            dist = math.hypot(x + w / 2 - cx, y + h / 2 - cy)
                            found.append((dist, [_piece("dining", b, "S" if along_x else "W", seats=seats)]))
                if found:
                    break
            if found:
                found.sort(key=lambda x: x[0])
                return [p for _, p in found[:8]]
    return []


def _kitchen(rm: _Room) -> list[list[Piece]]:
    """A counter along a wall (an outside wall where there is one), turning the corner into an L where the next
    wall is free, with a hob on it and a sink (under a window when it can be)."""
    D = COUNTER_MM
    runs = {side: rm.runs(side, D) for side in SIDES if rm.depth(side) >= D + 750}
    best = None
    for side in SIDES:
        lo, hi = rm.span(side)
        for a, b in runs.get(side, []):
            if b - a < 1200:
                continue
            main = (a, min(b, a + 3600.0)) if (a - lo < 1 or hi - b >= 1) else (max(a, b - 3600.0), b)
            score = (main[1] - main[0]) / 100 + (8 if side in rm.ext else 0) + (2 if not rm.has_door(side) else 0)
            leg = None
            if main[1] - main[0] >= 1500:
                low_adj, high_adj = (("W", "E") if side in "SN" else ("S", "N"))
                for adj, at_corner in ((low_adj, main[0] - lo < 1), (high_adj, hi - main[1] < 1)):
                    if not at_corner or adj not in runs:
                        continue
                    alo, ahi = rm.span(adj)
                    for ra, rb in runs[adj]:
                        # the leg starts in the corner it shares with the main run
                        if side in ("S", "W") and ra - alo < 1 and rb - ra >= 1300:
                            cand = (adj, ra, min(rb, ra + 2400.0))
                        elif side in ("N", "E") and ahi - rb < 1 and rb - ra >= 1300:
                            cand = (adj, max(ra, rb - 2400.0), rb)
                        else:
                            continue
                        ls = (cand[2] - cand[1]) / 150 + (5 if adj in rm.ext else 0)
                        if leg is None or ls > leg[0]:
                            leg = (ls, cand)
            total = score + (leg[0] if leg else 0)
            if best is None or total > best[0]:
                best = (total, side, main, leg[1] if leg else None)
    if best is None:
        return []
    _, side, (a, b), leg = best
    mb = rm.at(side, a, b - a, D)
    pieces: list[Piece] = []
    lb = rm.at(leg[0], leg[1], leg[2] - leg[1], D) if leg else None
    outline = unary_union([_sbox(*mb)] + ([_sbox(*lb)] if lb else []))
    ring = tuple((round(x, 1), round(y, 1)) for x, y in list(outline.exterior.coords)[:-1])
    pieces.append(_piece("counter", mb, side, ring=ring))
    if lb:
        pieces.append(_piece("counter_leg", lb, leg[0]))

    def usable(sd: str, lo_: float, hi_: float, other: Box | None) -> tuple[float, float]:
        """The part of a run clear of the corner it shares with the other one."""
        if other is None:
            return lo_, hi_
        o0, o1 = (other[0], other[2]) if sd in "SN" else (other[1], other[3])
        if o0 <= lo_ + 1:
            lo_ = max(lo_, o1)
        if o1 >= hi_ - 1:
            hi_ = min(hi_, o0)
        return lo_, hi_

    def fitting(sd: str, lo_: float, hi_: float, length: float, deep: float, under_window: bool) -> Box | None:
        if hi_ - lo_ < length + 100:
            return None
        ts = [lo_ + 50 + i * 50.0 for i in range(int((hi_ - lo_ - length - 100) // 50) + 1)]
        mid = (lo_ + hi_ - length) / 2

        def key(t: float) -> tuple[float, float]:
            win = rm.window_overlap(sd, t, t + length)
            return (-win if under_window else win, abs(t - mid))

        t = min(ts, key=key)
        bx = rm.at(sd, t, length, D)
        f = Frame(bx, sd)
        return f.box(0, (D - deep) / 2, length, (D + deep) / 2)

    m0, m1 = usable(side, a, b, lb)
    if lb is not None:  # an L: the hob on the main run, the sink on the leg
        hob = fitting(side, m0, m1, 600.0, 460.0, False)
        l0, l1 = usable(leg[0], leg[1], leg[2], mb)
        sink = fitting(leg[0], l0, l1, 560.0, 420.0, True)
        sink_side = leg[0]
    elif m1 - m0 >= 1700:  # a straight run: the sink in the half with the window, the hob in the other
        mid = (m0 + m1) / 2
        low_win = rm.window_overlap(side, m0, mid) >= rm.window_overlap(side, mid, m1)
        s0, s1, h0, h1 = (m0, mid, mid, m1) if low_win else (mid, m1, m0, mid)
        hob = fitting(side, h0, h1, 600.0, 460.0, False)
        sink = fitting(side, s0, s1, 560.0, 420.0, True)
        sink_side = side
    else:
        hob, sink, sink_side = fitting(side, m0, m1, 600.0, 460.0, False), None, side
    if hob:
        pieces.append(_piece("hob", hob, side))
    if sink:
        pieces.append(_piece("sink", sink, sink_side))
    return [pieces]


def _bathroom(rm: _Room) -> list[list[Piece]]:
    """The shower in the corner farthest from the door, the WC against a wall away from the door, the basin near
    the door."""
    dx, dy = rm.door_point()
    long_x = rm.w >= rm.h
    short, long = min(rm.w, rm.h), max(rm.w, rm.h)
    pieces: list[Piece] = []
    rm.placed = []
    shower = None
    if short >= 850 and long >= 1700:
        across = short if short <= 1350 else 900.0
        along = 900.0 if long >= 2100 else 750.0
        sw, sh = (along, across) if long_x else (across, along)
        corners = [(x, y) for x in (rm.x0, rm.x1 - sw) for y in (rm.y0, rm.y1 - sh)]
        cands = []
        for x, y in corners:
            b = (x, y, x + sw, y + sh)
            if rm.free(b):
                cxx, cyy = _center(b)
                cands.append((-math.hypot(cxx - dx, cyy - dy), x, y, b))
        if cands:
            shower = min(cands)[3]
            rm.placed.append(shower)
    wc = None
    best = None
    for side in SIDES:
        if rm.depth(side) < 650 + 380:
            continue
        for t, b in rm.spots(side, 640.0, 650.0, step=50.0):
            cxx, cyy = _center(b)
            s = math.hypot(cxx - dx, cyy - dy) + (150 if side in rm.ext else 0)
            s += 250 if rm.length(side) >= rm.depth(side) else 0  # along a long wall, leaving the way past it
            if best is None or s > best[0] + 1e-6:
                best = (s, side, t, b)
    if best is not None:
        _, side, t, slot = best
        wc = _piece("wc", rm.at(side, t + 120.0, 400.0, 650.0), side)
        rm.placed.append(slot)
    basin = None
    best = None
    for side in SIDES:
        if rm.depth(side) < 400 + 450:
            continue
        for t, b in rm.spots(side, 560.0, 420.0, step=50.0):
            cxx, cyy = _center(b)
            s = -math.hypot(cxx - dx, cyy - dy) + (150 if wc is not None and side == wc.side else 0)
            if best is None or s > best[0] + 1e-6:
                best = (s, side, t, b)
    if best is not None:
        _, side, t, slot = best
        basin = _piece("basin", rm.at(side, t + 30.0, 500.0, 400.0), side)
        rm.placed.append(slot)
    if wc:
        pieces.append(wc)
    if basin:
        pieces.append(basin)
    if shower:
        open_edges = tuple(e for e, on_wall in (("S", shower[1] - rm.y0 < 1), ("N", rm.y1 - shower[3] < 1),
                                                ("W", shower[0] - rm.x0 < 1), ("E", rm.x1 - shower[2] < 1)) if not on_wall)
        # the shower head: in the room's corner the tray stands in, farthest from the door
        hx = shower[0] + 200 if abs(shower[0] - rm.x0) < 1 else shower[2] - 200
        hy = shower[1] + 200 if abs(shower[1] - rm.y0) < 1 else shower[3] - 200
        if abs(shower[0] - rm.x0) < 1 and abs(shower[2] - rm.x1) < 1:
            hx = (shower[0] + shower[2]) / 2
        if abs(shower[1] - rm.y0) < 1 and abs(shower[3] - rm.y1) < 1:
            hy = (shower[1] + shower[3]) / 2
        pieces.append(_piece("shower", shower, "S", open=open_edges, head=(round(hx, 1), round(hy, 1))))
    rm.placed = []
    return [pieces] if pieces else []


def _best_spot(rm: _Room, length: float, depth: float, score, *, sides=SIDES, step: float = 100.0, gap: float = 0.0,
               no_window: bool = False) -> tuple[str, float, Box] | None:
    best = None
    for side in sides:
        if rm.depth(side) < depth or rm.length(side) < length:
            continue
        for t, b in rm.spots(side, length, depth, step=step, gap=gap, no_window=no_window):
            s = score(side, t, b)
            if best is None or s > best[0] + 1e-6:
                best = (s, side, t, b)
    return (best[1], best[2], best[3]) if best else None


def _corner(rm: _Room, side: str, t: float, length: float) -> bool:
    lo, hi = rm.span(side)
    return t - lo < 1 or hi - t - length < 1


def _study(rm: _Room) -> list[list[Piece]]:
    """A desk under the window (else against a wall without the door) with its chair, and a bookshelf."""
    pieces: list[Piece] = []
    rm.placed = []
    for length in (1200.0, 1000.0):
        got = _best_spot(rm, length, 1100.0, lambda side, t, b: min(10.0, rm.window_overlap(side, t, t + length) / 80)
                         + (5 if not rm.has_door(side) else 0) + (2 if _corner(rm, side, t, length) else 0))
        if got:
            side, t, b = got
            pieces.append(_piece("desk", b, side))
            rm.placed.append(b)
            break
    for length in (1500.0, 1200.0, 900.0):
        got = _best_spot(rm, length, 320.0, lambda side, t, b: (6 if _corner(rm, side, t, length) else 0)
                         + (3 if not rm.has_door(side) else 0), no_window=True, gap=250.0)
        if got:
            pieces.append(_piece("shelf", got[2], got[0]))
            break
    rm.placed = []
    return [pieces] if pieces else []


def _pooja(rm: _Room) -> list[list[Piece]]:
    """A small altar, on the east wall where it can be (one prays facing east), else north, west, south; not on the
    wall with the door when another will do."""
    order = {"E": 4, "N": 3, "W": 2, "S": 1}
    for length, depth in ((900.0, 450.0), (750.0, 400.0), (600.0, 350.0)):
        if min(rm.w, rm.h) < depth + 450:
            continue

        def score(side: str, t: float, b: Box, length=length) -> float:
            lo, hi = rm.span(side)
            return order[side] * 2 + (20 if not rm.has_door(side) else 0) - abs(t + length / 2 - (lo + hi) / 2) / 200

        got = _best_spot(rm, length, depth, score, step=50.0)
        if got:
            return [[_piece("altar", got[2], got[0])]]
    return []


def _utility(rm: _Room) -> list[list[Piece]]:
    """A washing machine in a corner (on an outside wall where there is one) and a wash sink beside it."""
    dx, dy = rm.door_point()
    rm.placed = []

    def score(side: str, t: float, b: Box) -> float:
        cx, cy = _center(b)
        return (8 if side in rm.ext else 0) + (6 if _corner(rm, side, t, 600.0) else 0) + math.hypot(cx - dx, cy - dy) / 500

    got = _best_spot(rm, 600.0, 600.0, score, step=50.0)
    if not got:
        return []
    side, t, b = got
    pieces = [_piece("washer", b, side)]
    rm.placed.append(b)
    for t0 in (t + 650.0, t - 650.0):
        sb = rm.at(side, t0, 600.0, 500.0)
        if rm.free(sb):
            pieces.append(_piece("sink", Frame(sb, side).box(20, 40, 580, 460), side))
            break
    rm.placed = []
    return [pieces]


def _store(rm: _Room) -> list[list[Piece]]:
    """Shelves along the longest free wall, and along a second wall where the room is wide enough to walk between."""
    depth = 400.0 if min(rm.w, rm.h) >= 1500 else 300.0
    pieces: list[Piece] = []
    rm.placed = []
    for _ in range(2):
        best = None
        for side in SIDES:
            if rm.depth(side) < depth + 700 + (depth if pieces and pieces[0].side == OPPOSITE[side] else 0):
                continue
            for a, b in rm.runs(side, depth):
                if b - a >= 900 and (best is None or b - a > best[0] + 1e-6):
                    best = (b - a, side, a, b)
        if best is None:
            break
        _, side, a, b = best
        bx = rm.at(side, a, b - a, depth)
        pieces.append(_piece("shelf", bx, side))
        rm.placed.append(_grow(bx, 1.0))
    rm.placed = []
    return [pieces] if pieces else []


def _layouts(kind: str, master: bool, rm: _Room) -> list[list[Piece]]:
    if kind == "bedroom":
        return _bedroom(rm, master)
    if kind in ("living", "family_lounge"):
        return _living(rm)
    if kind == "dining":
        return _dining(rm)
    if kind == "kitchen":
        return _kitchen(rm)
    if kind == "bathroom":
        return _bathroom(rm)
    if kind == "study":
        return _study(rm)
    if kind == "pooja":
        return _pooja(rm)
    if kind == "utility":
        return _utility(rm)
    if kind == "store":
        return _store(rm)
    return []


# ------------------------------------------------------------------------------------------------ the room's label
def _label_spot(rm: _Room, size: tuple[float, float], pieces: list[Piece], soft_ok: bool) -> tuple[float, float] | None:
    """Where the label block (``size``) can stand clear of the furniture: the free place nearest the room's centre,
    off the door swings too unless ``soft_ok``."""
    w, h = size
    m = 40.0
    cx, cy = _center(rm.c)
    occupied = [_grow(_box(p.rect), 35.0) for p in pieces] + list(rm.hard)
    doors = [d.box for d in rm.doors]

    def axis(lo: float, hi: float, half: float, mid: float) -> list[float]:
        a, b = lo + half + m, hi - half - m
        if b <= a:
            return [mid]
        n = int((b - a) // 100)
        return sorted({mid} | {a + i * 100.0 for i in range(n + 1)} | {b})

    spots = sorted(((x, y) for x in axis(rm.x0, rm.x1, w / 2, cx) for y in axis(rm.y0, rm.y1, h / 2, cy)),
                   key=lambda p: ((p[0] - cx) ** 2 + (p[1] - cy) ** 2, p[1], p[0]))
    for x, y in spots:
        b = (x - w / 2, y - h / 2, x + w / 2, y + h / 2)
        if any(_hit(b, k) for k in occupied):
            continue
        if soft_ok or not any(_hit(b, k) for k in doors):
            return (round(x, 1), round(y, 1))
    return None


@lru_cache(maxsize=4096)
def _furnish(key: tuple, labels: tuple[tuple[float, float], ...]) -> RoomFurniture:
    kind, master = key[0], key[1]
    rm = _room_of(key)
    layouts = _layouts(kind, master, rm)
    if not layouts:
        return RoomFurniture()
    if not labels:
        return RoomFurniture(tuple(layouts[0]))
    n = len(labels)
    # the whole label clear of everything; then a shorter label; then the label over a door's swing (as it may be
    # in a room without furniture); only then fewer pieces
    for soft_ok in (False, True):
        for i, size in enumerate(labels):
            for pieces in layouts:
                spot = _label_spot(rm, size, pieces, soft_ok)
                if spot is not None:
                    return RoomFurniture(tuple(pieces), spot, None if i == 0 else n - i)
    pieces = list(layouts[0])
    while pieces:
        pieces.pop()
        spot = _label_spot(rm, labels[-1], pieces, True)
        if spot is not None:
            return RoomFurniture(tuple(pieces), spot, None if n == 1 else 1)
    return RoomFurniture()


def room_furniture(floor: FloorPlan, r: RoomGeometry, labels: list[tuple[float, float]] | None = None,
                   hard: list[Rect] | None = None) -> RoomFurniture:
    """The furniture for room ``r`` and where its label goes.

    ``labels``: the size (width, height) of the room's label block, then of shorter versions of it (one line fewer
    each time); None when labels are not drawn. ``hard``: floor already taken in the room (an open kitchen's
    counter)."""
    if r.type not in FURNISHED or r.is_open or r.clear.w < 600 or r.clear.h < 600:
        return RoomFurniture()
    key = _context(floor, r, tuple(_box(h) for h in (hard or [])))
    return _furnish(key, tuple((round(w, 1), round(h, 1)) for w, h in (labels or [])))


# ------------------------------------------------------------------------------------------------ symbols
def _circle(cx: float, cy: float, rx: float, ry: float | None = None, n: int = 24) -> list[tuple[float, float]]:
    ry = rx if ry is None else ry
    return [(cx + rx * math.cos(2 * math.pi * i / n), cy + ry * math.sin(2 * math.pi * i / n)) for i in range(n)]


class _Pen:
    """Draws a piece's symbol in its own frame."""

    def __init__(self, P: list, fr: Frame):
        from app.drawing.primitives import LineP, PolygonP, PolylineP

        self.P, self.fr = P, fr
        self._line, self._polygon, self._polyline = LineP, PolygonP, PolylineP

    def box(self, u0: float, v0: float, u1: float, v1: float, r: float = 0.0) -> None:
        """A filled outline; ``r`` rounds its corners."""
        r = min(r, abs(u1 - u0) / 2, abs(v1 - v0) / 2)
        if r <= 1:
            pts = [(u0, v0), (u1, v0), (u1, v1), (u0, v1)]
        else:
            pts = []
            for (cu, cv), a0 in (((u1 - r, v1 - r), 0), ((u0 + r, v1 - r), 90), ((u0 + r, v0 + r), 180), ((u1 - r, v0 + r), 270)):
                pts += [(cu + r * math.cos(math.radians(a0 + k * 22.5)), cv + r * math.sin(math.radians(a0 + k * 22.5)))
                        for k in range(5)]
        self.P.append(self._polygon(LAYER, [[self.fr.pt(u, v) for u, v in pts]], "furn"))

    def line(self, u0: float, v0: float, u1: float, v1: float, style: str = "furn_line") -> None:
        self.P.append(self._line(LAYER, self.fr.pt(u0, v0), self.fr.pt(u1, v1), style))

    def path(self, pts: list[tuple[float, float]], closed: bool = False, style: str = "furn_line") -> None:
        self.P.append(self._polyline(LAYER, [self.fr.pt(u, v) for u, v in pts], style, closed=closed))

    def oval(self, u: float, v: float, ru: float, rv: float | None = None, fill: bool = False) -> None:
        pts = _circle(u, v, ru, rv)
        if fill:
            self.P.append(self._polygon(LAYER, [[self.fr.pt(a, b) for a, b in pts]], "furn"))
        else:
            self.path(pts, closed=True)


def _draw_bed(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    n = 2 if L >= 1200 else 1
    gap = 110.0
    pw = (L - gap * (n + 1)) / n
    for i in range(n):
        u0 = gap + i * (pw + gap)
        pen.box(u0, 110, u0 + pw, 420, r=70)
    fold = 620.0
    pen.line(0, fold, L, fold)  # the turned-down sheet
    pen.line(L * 0.52, fold, L, fold + L * 0.3)


def _draw_side_table(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    pen.oval(L / 2, D / 2, min(L, D) * 0.24)


def _draw_wardrobe(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    pen.line(70, D / 2, L - 70, D / 2)  # the hanging rail, and clothes on it
    n = max(2, int((L - 240) // 170))
    for i in range(n + 1):
        u = 120 + (L - 240) * i / n
        lean = 45 if i % 2 == 0 else -45
        pen.line(u - lean, D * 0.2, u + lean, D * 0.8)


def _draw_sofa(pen: _Pen, L: float, D: float) -> None:
    arm, back = min(170.0, L * 0.12), min(220.0, D * 0.3)
    pen.box(0, 0, L, D, r=90)
    pen.line(arm, back, L - arm, back)  # the back cushion
    pen.line(arm, back, arm, D)
    pen.line(L - arm, back, L - arm, D)
    seats = max(1, round((L - 2 * arm) / 620))
    for i in range(1, seats):
        u = arm + (L - 2 * arm) * i / seats
        pen.line(u, back, u, D)


def _draw_centre_table(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D, r=70)
    pen.path([(70, 70), (L - 70, 70), (L - 70, D - 70), (70, D - 70)], closed=True)


def _draw_tv_unit(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    pen.box(L * 0.2, D * 0.42, L * 0.8, D * 0.42 + 60)  # the screen


def _draw_dining(pen: _Pen, L: float, D: float, seats: int) -> None:
    per_side = max(1, seats // 2)
    cw, cd = min(440.0, L / per_side - 60), 420.0
    for i in range(per_side):
        u = L * (i + 0.5) / per_side
        for v0, v1, back in ((0.0, cd, 60.0), (D - cd, D, D - 60.0)):
            pen.box(u - cw / 2, v0, u + cw / 2, v1, r=70)
            pen.line(u - cw / 2 + 50, back, u + cw / 2 - 50, back)  # the chair's back
    pen.box(0, 330, L, D - 330, r=60)  # the table, over the tucked-in chairs


def _draw_counter(pen: _Pen, piece: Piece) -> None:
    ring = piece.opt("ring")
    pen.P.append(pen._polygon(LAYER, [[tuple(p) for p in ring]], "furn"))


def _draw_hob(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D, r=30)
    r = min(L / 4, D / 4) * 0.62
    for u in (L * 0.27, L * 0.73):
        for v in (D * 0.28, D * 0.72):
            pen.oval(u, v, r)
            pen.oval(u, v, r * 0.4)


def _draw_sink(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D, r=30)
    pen.path([(55 + 40, 95), (L - 95, 95), (L - 55, 135), (L - 55, D - 85), (L - 95, D - 45), (95, D - 45),
              (55, D - 85), (55, 135)], closed=True)  # the bowl
    pen.oval(L / 2, (95 + D - 45) / 2, 28)  # the waste
    pen.line(L / 2, 25, L / 2, 120)  # the tap


def _draw_wc(pen: _Pen, L: float, D: float) -> None:
    tank = min(180.0, D * 0.28)
    pen.box(0, 0, L, tank, r=25)
    cv, rv = tank + (D - tank) / 2, (D - tank) / 2
    pen.oval(L / 2, cv, L / 2 - 20, rv, fill=True)
    pen.oval(L / 2, cv + rv * 0.08, (L / 2 - 20) * 0.66, rv * 0.7)


def _draw_basin(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D, r=70)
    pen.oval(L / 2, D * 0.56, L / 2 - 75, D * 0.3)
    pen.oval(L / 2, 55, 22)  # the tap


def _draw_shower(P: list, piece: Piece) -> None:
    from app.drawing.primitives import LineP, PolylineP

    r = piece.rect
    edges = {"S": ((r.x, r.y), (r.x1, r.y)), "N": ((r.x, r.y1), (r.x1, r.y1)),
             "W": ((r.x, r.y), (r.x, r.y1)), "E": ((r.x1, r.y), (r.x1, r.y1))}
    for e in piece.opt("open", ()):
        P.append(LineP(LAYER, edges[e][0], edges[e][1], "furn_dash"))
    hx, hy = piece.opt("head")
    P.append(PolylineP(LAYER, _circle(hx, hy, 95), "furn_line", closed=True))
    P.append(PolylineP(LAYER, _circle(hx, hy, 30), "furn_line", closed=True))
    for k in range(8):  # the spray
        a = math.pi * k / 4
        P.append(LineP(LAYER, (hx + 125 * math.cos(a), hy + 125 * math.sin(a)),
                       (hx + 175 * math.cos(a), hy + 175 * math.sin(a)), "furn_line"))


def _draw_desk(pen: _Pen, L: float, D: float) -> None:
    desk = 550.0
    pen.box(0, 0, L, desk)
    cu, c0 = L / 2, desk + 70
    pen.box(cu - 230, c0, cu + 230, c0 + 450, r=90)  # the chair, facing the desk
    pen.line(cu - 180, c0 + 390, cu + 180, c0 + 390)


def _draw_shelf(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    n = max(1, round(L / 500))
    for i in range(1, n):
        pen.line(L * i / n, 0, L * i / n, D)
    pen.line(0, D * 0.5, L, D * 0.5)


def _draw_altar(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D)
    pen.box(L * 0.2, 0, L * 0.8, D * 0.62)  # the raised platform for the idols
    pen.oval(L / 2, D * 0.31, min(L * 0.12, D * 0.2))
    pen.oval(L / 2, D * 0.82, 35)  # the lamp


def _draw_washer(pen: _Pen, L: float, D: float) -> None:
    pen.box(0, 0, L, D, r=40)
    pen.line(40, 110, L - 40, 110)  # the controls
    pen.oval(L / 2, (110 + D) / 2, min(L, D - 110) * 0.36)
    pen.oval(L / 2, (110 + D) / 2, min(L, D - 110) * 0.22)


def furniture_prims(pieces) -> list:
    """Drawing primitives (layer FURNITURE) for a room's pieces."""
    P: list = []
    for p in pieces:
        fr = Frame(_box(p.rect), p.side)
        pen = _Pen(P, fr)
        L, D = fr.L, fr.D
        if p.kind == "bed":
            _draw_bed(pen, L, D)
        elif p.kind == "side_table":
            _draw_side_table(pen, L, D)
        elif p.kind == "wardrobe":
            _draw_wardrobe(pen, L, D)
        elif p.kind == "sofa":
            _draw_sofa(pen, L, D)
        elif p.kind == "centre_table":
            _draw_centre_table(pen, L, D)
        elif p.kind == "tv_unit":
            _draw_tv_unit(pen, L, D)
        elif p.kind == "dining":
            _draw_dining(pen, L, D, p.opt("seats", 4))
        elif p.kind == "counter":
            _draw_counter(pen, p)
        elif p.kind == "hob":
            _draw_hob(pen, L, D)
        elif p.kind == "sink":
            _draw_sink(pen, L, D)
        elif p.kind == "wc":
            _draw_wc(pen, L, D)
        elif p.kind == "basin":
            _draw_basin(pen, L, D)
        elif p.kind == "shower":
            _draw_shower(P, p)
        elif p.kind == "desk":
            _draw_desk(pen, L, D)
        elif p.kind == "shelf":
            _draw_shelf(pen, L, D)
        elif p.kind == "altar":
            _draw_altar(pen, L, D)
        elif p.kind == "washer":
            _draw_washer(pen, L, D)
    return P


__all__ = ["LAYER", "FURNISHED", "Piece", "RoomFurniture", "room_furniture", "furniture_prims"]
