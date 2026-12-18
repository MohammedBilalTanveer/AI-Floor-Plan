"""Phase 6-7: parking modes and basements, alone and with lifts."""
from __future__ import annotations

from .base import make_case
from .multi_floor import stack

BASEMENTS = [
    None,
    {"level": "below", "use": "storage", "program": "BSMT-THEATRE"},
    {"level": "below", "use": "storage", "program": "BSMT-STORE2"},
    {"level": "below", "use": "parking", "program": ""},
    {"level": "ground", "use": "storage", "program": "BSMT-STORE2"},
    {"level": "ground", "use": "parking", "program": ""},
]


def cases() -> list[dict]:
    out = []
    configs = [("independent", 2), ("independent", 1), ("duplex", 2), ("triplex", 3), ("stilt", 3)]
    for (w, d, fac) in ((30, 50, "north"), (40, 60, "east")):
        for ht, st in configs:
            for b in BASEMENTS:
                for lift in (True, False):
                    if st == 1 and lift:
                        continue
                    bb = dict(b) if b else None
                    if bb and not bb["program"]:
                        bb.pop("program")
                    out.append(make_case("B", "BSMT", w, d, ht, stack(ht, st, w >= 40), facing=fac, lift=lift,
                                         parking=bool(b and b["use"] == "parking") or None, basement=bb, vastu="VB"))
    # basement with habitable rooms (daylight warning), basement on narrow / small plots, flats and twins with basements
    out.append(make_case("B", "BSMT", 40, 60, "independent", ["2BHK", "U-LOUNGE2"], facing="east", lift=True,
                         basement={"level": "below", "use": "storage", "program": "BSMT-BED"}, tag="habitable"))
    out.append(make_case("B", "BSMT", 20, 40, "independent", ["2BHK", "U-LOUNGE2"], facing="east", lift=False,
                         basement={"level": "below", "use": "parking"}, parking=True, tag="narrow"))
    out.append(make_case("B", "BSMT", 25, 30, "independent", ["1BHK"], facing="east", lift=False,
                         basement={"level": "below", "use": "storage", "program": "BSMT-STORE2"}, tag="small"))
    for ht, st in (("flats_per_floor", 2), ("twin", 1)):
        out.append(make_case("B", "BSMT", 50, 60, ht, stack(ht, st, True), facing="east", lift=False,
                             basement={"level": "below", "use": "storage", "program": "BSMT-STORE2"},
                             expected=("EITHER", "basement under this type: support not documented"), tag="type"))
    out.append(make_case("B", "BSMT", 60, 60, "apartment", ["2BHK"], storeys=4, units_per_floor=4, facing="east",
                         lift=True, parking=None, basement={"level": "below", "use": "parking"}, tag="apt"))
    # basement without its rooms: the engine must ask
    out.append(make_case("B", "BSMT", 40, 60, "independent", ["2BHK", "U-LOUNGE2"], facing="east",
                         basement={"level": "below", "use": "storage"}, tag="norooms",
                         expected=("NEEDS_CLARIFICATION", "basement rooms not given")))
    # parking modes on narrow / wide plots (car bay fit), optional vs required
    for (w, d) in ((20, 50), (22, 40), (25, 40), (30, 30), (60, 30), (80, 25)):
        for req in (True, False):
            out.append(make_case("B", "PARK", w, d, "independent", ["2BHK"], facing="east", parking=True,
                                 parking_required=req, vastu="VB"))
            out.append(make_case("B", "PARK", w, d, "stilt", ["STILT-STORE", "2BHK"], facing="north", parking=True,
                                 parking_required=req, lift=True, vastu="VB"))
    return out
