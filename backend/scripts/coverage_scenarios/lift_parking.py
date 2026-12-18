"""Phase 4-6: house type x storeys x lift x parking, full factorial on two representative plots per type."""
from __future__ import annotations

from .base import make_case
from .multi_floor import STOREYS, stack

LIFTS = (True, False, None)
PARKINGS = ((True, True), (True, False), (False, False), (None, False))
PLOTS = {  # (width, depth, facing) per house type
    "independent": [(30, 40, "east"), (40, 60, "north")],
    "duplex": [(30, 40, "east"), (40, 60, "north")],
    "triplex": [(30, 50, "east"), (40, 60, "north")],
    "stilt": [(30, 40, "east"), (40, 60, "north")],
    "flats_per_floor": [(30, 40, "east"), (40, 60, "north")],
    "twin": [(40, 60, "east"), (50, 40, "north")],
}
APT_PLOTS = [(40, 60, "north"), (60, 60, "east"), (80, 60, "south")]
APT_FLATS = (2, 3, 4, 6, 8)


def cases() -> list[dict]:
    out = []
    for ht, plots in PLOTS.items():
        for (w, d, fac) in plots:
            big = w * d >= 2400
            for st in STOREYS[ht]:
                for lift in LIFTS:
                    for pk, req in PARKINGS:
                        out.append(make_case("B", "LP", w, d, ht, stack(ht, st, big), facing=fac, lift=lift,
                                             parking=pk, parking_required=req, vastu="VB"))
    # apartments: storeys x flats per floor x lift (their parking is the stilt floor itself)
    for (w, d, fac) in APT_PLOTS:
        for st in STOREYS["apartment"]:
            for n in APT_FLATS:
                for lift in LIFTS:
                    out.append(make_case("B", "LP", w, d, "apartment", ["2BHK"], storeys=st, units_per_floor=n,
                                         facing=fac, lift=lift, parking=None, vastu="VB"))
    # G+5 boundary: the tallest house drawn (and the apartment height where a second stair appears is G+5 at 3 m/floor)
    for ht in ("independent", "stilt", "flats_per_floor"):
        for lift in (True, False):
            out.append(make_case("B", "G5", 40, 60, ht, stack(ht, 6, True), facing="east", lift=lift, parking=True,
                                 vastu="VB", tag="boundary"))
    for lift in (True, False):
        for st in (5, 6, 7):
            out.append(make_case("B", "G5", 60, 60, "apartment", ["2BHK"], storeys=st, units_per_floor=4, facing="east",
                                 lift=lift, parking=None, vastu="VB", tag="boundary"))
    return out
