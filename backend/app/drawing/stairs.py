"""A dog-leg staircase as an architect draws it on plan, filling its well.

Two flights side by side, each half the well's clear width less the small gap between them; the half landing across
the far end; the floor landing (when the well is long enough for one) across the entry end; evenly spaced treads;
the break line across the flight that goes up from this floor; arrows marked UP / DN from the floor landing.

The well (``rect``), the way the flights run (``axis``, ``start_end``, ``first_flight_side``), the landing depth and
the treads come from the plan's ``StairGeometry``. The flights are drawn the full half-width of the well whatever
``flight_width`` says: a narrower figure would leave a blank strip between them that no one would build.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from app.domain.plan import StairGeometry

STAIR_WELL_GAP_MM = 100.0  # between the two flights (the handrail)
BREAK_AT = 0.58  # how far up the first flight the break line is drawn


@dataclass(frozen=True)
class StairLayout:
    """Where everything in the well goes. ``along`` runs the way the flights travel, ``cross`` across them."""
    axis: str
    direction: int  # +1: flight 1 climbs towards the high end of the axis, -1 towards the low end
    start: float  # the entry end of the well (the wall the floor landing is against)
    far: float  # the far end (the wall the half landing is against)
    foot: float  # the first riser: where the floor landing ends and the flights begin
    edge: float  # the last riser: where the flights end and the half landing begins
    cross_lo: float
    cross_hi: float
    flight_1: tuple[float, float]  # across the well: the flight going up from this floor
    flight_2: tuple[float, float]  # the return flight, arriving back over the floor landing
    treads: int  # per flight
    going: float  # one tread, along

    @property
    def flight_width(self) -> float:
        return self.flight_1[1] - self.flight_1[0]

    @property
    def floor_landing(self) -> float:
        return abs(self.foot - self.start)

    @property
    def half_landing(self) -> float:
        return abs(self.far - self.edge)

    @property
    def run(self) -> float:
        return abs(self.edge - self.foot)

    def risers(self) -> list[float]:
        """Every riser line of a flight, along the axis: the first at the foot, the last at the half landing."""
        return [self.foot + self.direction * i * self.going for i in range(self.treads + 1)]

    def pt(self, along: float, cross: float) -> tuple[float, float]:
        return (cross, along) if self.axis == "y" else (along, cross)


def stair_layout(s: StairGeometry) -> StairLayout:
    c = s.rect
    along_lo, along_hi = (c.y, c.y1) if s.axis == "y" else (c.x, c.x1)
    cross_lo, cross_hi = (c.x, c.x1) if s.axis == "y" else (c.y, c.y1)
    long_side, cross = along_hi - along_lo, cross_hi - cross_lo
    gap = min(STAIR_WELL_GAP_MM, cross * 0.08)
    fw = (cross - gap) / 2
    low, high = (cross_lo, cross_lo + fw), (cross_hi - fw, cross_hi)
    f1, f2 = (low, high) if s.first_flight_side == "low" else (high, low)
    d = 1 if s.start_end == "low" else -1
    start, far = (along_lo, along_hi) if d > 0 else (along_hi, along_lo)
    n = max(0, s.treads_per_flight)
    landing = min(max(s.landing_depth, 0.0), long_side)
    run = min(n * s.tread_mm, long_side - landing) if n else 0.0
    if long_side - landing - run < 20.0 and n:  # no floor landing to speak of: the flights start at the wall
        run = long_side - landing
    edge = far - d * landing
    return StairLayout(axis=s.axis, direction=d, start=start, far=far, foot=edge - d * run, edge=edge,
                       cross_lo=cross_lo, cross_hi=cross_hi, flight_1=f1, flight_2=f2, treads=n,
                       going=run / n if n else 0.0)


def _label_slots(lay: StairLayout, with_note: bool) -> tuple[float, float]:
    """Along the axis: where the room's name and the 'to ... Floor' note sit on the half landing (clear of the
    arrow, which turns close to the flights)."""
    d, L = lay.direction, lay.half_landing
    if not with_note:
        return lay.edge + d * L * 0.62, lay.edge + d * L * 0.62
    a, b = lay.edge + d * L * 0.50, lay.edge + d * L * 0.80
    # the name first, the way the text reads: top to bottom (flights along y), left to right when turned (along x)
    name_first_high = lay.axis == "y"
    if (a > b) != name_first_high:
        a, b = b, a
    return a, b


def stair_label(s: StairGeometry, base: float) -> tuple[tuple[float, float], float, float, float]:
    """The staircase room's name on the half landing: position, the tallest text that fits, the width it may take,
    rotation (turned to read along a landing that runs north-south)."""
    lay = stair_layout(s)
    note = s.goes_up != s.goes_down
    al, _ = _label_slots(lay, note)
    mid = (lay.cross_lo + lay.cross_hi) / 2
    height = max(80.0, min(base, lay.half_landing * (0.2 if note else 0.26)))
    return lay.pt(al, mid), height, (lay.cross_hi - lay.cross_lo) * 0.88, 90.0 if s.axis == "x" else 0.0


def stair_prims(P: list, s: StairGeometry, base: float, up_to: str | None = None, down_to: str | None = None) -> None:
    from app.drawing.primitives import LineP, PolygonP, PolylineP, TextP, _fit_text

    lay = stair_layout(s)
    d, pt = lay.direction, lay.pt
    f1, f2 = lay.flight_1, lay.flight_2
    lo, hi = min(lay.foot, lay.edge), max(lay.foot, lay.edge)
    # the two flights, and the landings' edges across the whole well
    if lay.treads and hi - lo > 1:
        for a, b in (f1, f2):
            P.append(PolygonP("STAIR", [[pt(lo, a), pt(hi, a), pt(hi, b), pt(lo, b)]], "stair_outline"))
    P.append(LineP("STAIR", pt(lay.edge, lay.cross_lo), pt(lay.edge, lay.cross_hi), "stair_line"))
    if lay.floor_landing > 1:
        P.append(LineP("STAIR", pt(lay.foot, lay.cross_lo), pt(lay.foot, lay.cross_hi), "stair_line"))
    for al in lay.risers()[1:-1]:
        for a, b in (f1, f2):
            P.append(LineP("STAIR", pt(al, a), pt(al, b), "tread"))
    m1, m2 = (f1[0] + f1[1]) / 2, (f2[0] + f2[1]) / 2
    fw = lay.flight_width

    # UP / DN stand at the foot of their flight: on the floor landing, else on the first tread
    on_landing = lay.floor_landing >= 320.0
    room = lay.floor_landing if on_landing else lay.going
    th = max(70.0, min(base * 0.85, fw * 0.4, room * (0.5 if s.axis == "y" else 0.42)))
    label_al = (lay.start + lay.foot) / 2 if on_landing else lay.foot + d * lay.going / 2
    tail = lay.foot + d * (min(60.0, lay.going * 0.2) if on_landing else lay.going * 1.12)  # where an arrow starts
    turn = lay.edge + d * min(lay.half_landing * 0.24, 260.0)  # the arrow crosses the half landing near the flights
    top = lay.foot + d * min(80.0, lay.going * 0.3)  # the head of a flight, just short of the floor landing
    hl = min(base * 0.9, fw * 0.3)

    def arrow(points: list[tuple[float, float]]) -> None:
        pts = [pt(al, cr) for al, cr in points]
        P.append(PolylineP("STAIR", pts, "stair_arrow"))
        (x0, y0), (x1, y1) = pts[-2], pts[-1]
        ang = math.atan2(y1 - y0, x1 - x0)
        P.append(PolygonP("STAIR", [[(x1, y1), (x1 - hl * math.cos(ang - 0.4), y1 - hl * math.sin(ang - 0.4)),
                                     (x1 - hl * math.cos(ang + 0.4), y1 - hl * math.sin(ang + 0.4))]], "stair_head"))

    def word(text: str, cross: float) -> None:
        P.append(TextP("STAIR", pt(label_al, cross), text, th, "stair_text"))

    brk = lay.foot + d * lay.run * BREAK_AT
    if lay.treads and lay.run > 1:
        if s.goes_up and s.goes_down:  # a middle floor: up the first flight to the break line, down the other
            arrow([(tail, m1), (brk - d * lay.going * 0.9, m1)])
            arrow([(tail, m2), (lay.edge - d * min(80.0, lay.going * 0.3), m2)])
            word("UP", m1)
            word("DN", m2)
        elif s.goes_down:  # the top floor: down the flight that arrives here, round the landing, down the other
            arrow([(tail, m2), (turn, m2), (turn, m1), (top, m1)])
            word("DN", m2)
        else:  # the lowest floor: up the first flight, round the landing, up the second
            arrow([(tail, m1), (turn, m1), (turn, m2), (top, m2)])
            word("UP", m1)
        if s.goes_up:  # the break line: the first flight is cut there, what is beyond it is above eye level
            k, z = lay.going * 0.55, lay.going * 0.38
            w = f1[1] - f1[0]

            def on(t: float, off: float = 0.0) -> tuple[float, float]:
                return pt(brk + d * (-k + 2 * k * t + off), f1[0] + w * t)

            P.append(PolylineP("STAIR", [on(0.0), on(0.2), on(0.2, z), on(0.32, -z), on(0.32), on(1.0)], "stair_break"))

    # where the stairs lead, written on the half landing under the room's name
    note = (f"to {up_to}" if up_to else "") if s.goes_up and not s.goes_down else \
        (f"to {down_to}" if down_to else "") if s.goes_down and not s.goes_up else ""
    if note:
        _, al = _label_slots(lay, True)
        width = (lay.cross_hi - lay.cross_lo) * 0.88
        nh = _fit_text(note, min(base * 0.5, max(70.0, lay.half_landing * 0.14)), width, 60.0)
        P.append(TextP("STAIR", pt(al, (lay.cross_lo + lay.cross_hi) / 2), note, nh, "stair_note",
                       rotation=90.0 if s.axis == "x" else 0.0))


__all__ = ["StairLayout", "stair_layout", "stair_label", "stair_prims", "STAIR_WELL_GAP_MM"]
