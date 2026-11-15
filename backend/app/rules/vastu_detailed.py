"""The measurements behind the rules of the ``vastu-detailed`` profile that are not "which zone is a room in".

Pure functions (no profile, no outcome objects), shared by the grading in ``rules.vastu`` and by the search's
estimate in ``planning.prerank``, so the estimate and the final grade measure the same thing:

  centre_open_share      share of the centre (Brahmasthan) zone taken up by living / passage / open rooms
  ascent_is_clockwise    does a dog-leg stair turn clockwise (seen from above) as one goes up
  clockwise_first_side   the flight a stair must start on to turn clockwise
  opening_widths         widths of outside openings on north + east walls against south + west walls
  mass_totals            weighted mass of heavy rooms in the south-west half against the north-east half
  open_space_by_side     open plot area beside the house on each world side
"""
from __future__ import annotations

from typing import Iterable

from app.domain.geometry import Rect
from app.domain.orientation import zone_area_shares_in

SW_HALF = ("SW", "S", "W")
NE_HALF = ("NE", "N", "E")
DIRECTION_NAMES = {(0, 1): "north", (0, -1): "south", (1, 0): "east", (-1, 0): "west"}


def centre_open_share(items: Iterable[tuple[str, Rect]], centre: Rect, open_types: Iterable[str]) -> float:
    """Share (0..1) of ``centre`` covered by rooms of ``open_types``; ``items`` are (room type, cell) pairs."""
    kinds = set(open_types)
    return sum(r.intersection_area(centre) for t, r in items if t in kinds) / centre.area if centre.area else 0.0


def graded_credit(value: float, met: float, partly: float) -> float:
    """A smooth 0..1 credit for the search's estimate: 1 from ``met`` up, 0.5 at ``partly``, falling to 0 at zero,
    rising linearly between. (The final grade is the step met / partly / not met; the estimate needs a slope.)"""
    if value >= met:
        return 1.0
    if value >= partly:
        return 0.5 + 0.5 * (value - partly) / (met - partly) if met > partly else 1.0
    return 0.5 * max(0.0, value) / partly if partly > 0 else 0.0


# ---------------------------------------------------------------------------------------------- stair turn
def flight_directions(axis: str, start_end: str, first_side: str) -> tuple[tuple[int, int], tuple[int, int]]:
    """(direction of flight 1, offset from flight 1 to flight 2) in the world frame (x east, y north)."""
    s = 1 if start_end == "low" else -1  # flight 1 climbs toward the high end of the axis when it starts low
    t = 1 if first_side == "low" else -1  # flight 2 lies on the high side of the well when flight 1 is on the low side
    return ((0, s), (t, 0)) if axis == "y" else ((s, 0), (0, t))


def ascent_is_clockwise(axis: str, start_end: str, first_side: str) -> bool:
    """True when going up the stair turns right (clockwise seen from above): the z of cross(d1, o) is negative."""
    (dx, dy), (ox, oy) = flight_directions(axis, start_end, first_side)
    return dx * oy - dy * ox < 0


def clockwise_first_side(axis: str, start_end: str) -> str:
    """The side ("low" / "high" of the cross axis) flight 1 must be on for the stair to turn clockwise."""
    return next(s for s in ("low", "high") if ascent_is_clockwise(axis, start_end, s))


def turn_words(axis: str, start_end: str, first_side: str) -> str:
    """"first flight heads north, then turns right to the east" """
    d1, o = flight_directions(axis, start_end, first_side)
    right = ascent_is_clockwise(axis, start_end, first_side)
    return (f"the first flight climbs toward the {DIRECTION_NAMES[d1]} and the stair turns "
            f"{'right' if right else 'left'}, to the {DIRECTION_NAMES[o]}")


# ---------------------------------------------------------------------------------------------- openings
def opening_widths(plan) -> tuple[float, float]:
    """(north + east, south + west) total width of the openings (windows, ventilators, doors) in outside walls."""
    ne = sw = 0.0
    for fl in plan.floors:
        facing = {w.id: w.exterior_direction for w in fl.walls if w.exterior_direction}
        for o in fl.openings:
            d = facing.get(o.wall_id)
            if d in ("north", "east"):
                ne += o.width
            elif d in ("south", "west"):
                sw += o.width
    return ne, sw


# ---------------------------------------------------------------------------------------------- mass balance
def mass_totals(items: Iterable[tuple[str, Rect]], frame: Rect, heavy: dict[str, float]) -> tuple[float, float]:
    """(mass in the south-west half, mass in the north-east half): each room's weight (``heavy[type]``; rooms of other
    types weigh nothing) times its area in the zones of that half (m2)."""
    sw = ne = 0.0
    for t, rect in items:
        w = heavy.get(t)
        if not w or rect.area <= 0:
            continue
        shares = zone_area_shares_in(rect, frame)
        area = rect.area / 1e6
        sw += w * area * sum(shares.get(z, 0.0) for z in SW_HALF)
        ne += w * area * sum(shares.get(z, 0.0) for z in NE_HALF)
    return sw, ne


# ---------------------------------------------------------------------------------------------- open space
def open_space_by_side(plot) -> dict[str, float] | None:
    """Open plot area (m2) in the strip along each side of the house, by world side: the strip's depth (from the house
    to the plot edge) times the house's length on that side. None when the house is the whole plot, its size is only
    provisional (set-backs not known), or the plot / house is not a rectangle."""
    if plot.footprint_provisional or plot.outline_mm is not None or plot.footprint_cuts:
        return None
    fp = plot.footprint
    out = {"north": max(0.0, plot.depth_y_mm - fp.y1) * fp.w / 1e6, "south": max(0.0, fp.y) * fp.w / 1e6,
           "east": max(0.0, plot.width_x_mm - fp.x1) * fp.h / 1e6, "west": max(0.0, fp.x) * fp.h / 1e6}
    return out if sum(out.values()) > 0 else None
