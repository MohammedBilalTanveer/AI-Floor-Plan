"""Phase 8-9: Vastu configurations x facings x plots x programs, multi-home Vastu, and road / orientation cases."""
from __future__ import annotations

from .base import make_case
from .multi_floor import stack

FACINGS = ("north", "east", "south", "west")
VCONF = ("V0", "VB", "VH", "VL", "VDB", "VPP", "VF", "VG")


def cases() -> list[dict]:
    out = []
    for (w, d) in ((30, 40), (40, 60), (30, 50), (60, 40)):
        for prog in ("2BHK", "3BHK+PSS"):
            for v in VCONF:
                for fac in FACINGS:
                    out.append(make_case("B", "VASTU", w, d, "independent", [prog], facing=fac, vastu=v,
                                         parking=prog == "3BHK+PSS" and w >= 40 or False))
    # multi-floor / multi-home Vastu frames, strict and off
    multi = [("duplex", 2, 30, 50), ("triplex", 3, 40, 60), ("stilt", 3, 40, 60), ("flats_per_floor", 3, 40, 60),
             ("twin", 1, 50, 60), ("twin", 2, 60, 60), ("apartment", 4, 60, 60), ("independent", 3, 40, 60)]
    for ht, st, w, d in multi:
        for v in ("V0", "VH", "VPP"):
            for fac in FACINGS:
                out.append(make_case("B", "VMULTI", w, d, ht, stack(ht, st, True), storeys=st, facing=fac, vastu=v,
                                     units_per_floor=4 if ht == "apartment" else None, lift=ht == "apartment" or None,
                                     parking=None if ht == "apartment" else True))
    # roads: corner plots, opposite roads, three roads, facing left to the engine, side door on / off
    corners = (["north", "east"], ["north", "west"], ["south", "east"], ["south", "west"])
    for rs in corners:
        for side in (None, False):
            for (w, d) in ((40, 50), (30, 40)):
                out.append(make_case("B", "ROAD", w, d, "independent", ["3BHK"], facing=rs[0], road_sides=rs,
                                     side_entrance=side, vastu="VB"))
        out.append(make_case("B", "ROAD", 30, 40, "independent", ["2BHK", "U-LOUNGE2"], facing=None, road_sides=rs,
                             vastu="VH", tag="facing-free"))
    for rs in (["north", "south"], ["east", "west"], ["north", "east", "south"], ["north", "east", "south", "west"]):
        out.append(make_case("B", "ROAD", 40, 60, "independent", ["3BHK"], facing=rs[0], road_sides=rs, vastu="VB"))
    # the road on one side, facing given as another (a contradiction the engine must settle or ask about)
    out.append(make_case("B", "ROAD", 30, 40, "independent", ["2BHK"], facing="north", road_sides=["east"],
                         vastu="VB", tag="facing-not-road", expected=("EITHER", "facing differs from the road side")))
    # twin / flats on a corner plot with Vastu
    out.append(make_case("B", "ROAD", 50, 60, "twin", ["2BHK"], facing="north", road_sides=["north", "east"], vastu="VB"))
    out.append(make_case("B", "ROAD", 40, 60, "flats_per_floor", ["2BHK", "1BHK"], facing="east",
                         road_sides=["east", "south"], vastu="VB"))
    return out
