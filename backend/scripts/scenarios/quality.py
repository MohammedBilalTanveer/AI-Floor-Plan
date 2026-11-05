"""Plan-quality scenarios added with the engine-quality work: Vastu steering, lobby size, compact plots, option count.

Expectations describe the *target* behaviour, so before the corresponding fix a row may show as unexpected.
"""
from __future__ import annotations

from .common import FACINGS, P2, P3, U_BED_ONLY, U_LOUNGE2, R, plot, req

GROUND_2BHK_PARKING = [R("living"), R("kitchen"), R("dining"), R("bedroom", is_master=True, attached_bathroom=True), R("bathroom")]


def scenarios() -> list[dict]:
    s: list[dict] = []
    # ---- Vastu on, every facing: the steering must place key rooms well (checked by the yardstick metric)
    for f in FACINGS:
        s.append(req(f"VASTU | G | 30x40 ft {f} | 2BHK", "works", plot(30, 40, facing=f), [P2], vastu=True,
                     checks=["max_4_options"]))
        s.append(req(f"VASTU | G+1 | 30x40 ft {f} | 2BHK + parking / lounge + 2 en-suites", "works", plot(30, 40, facing=f),
                     [GROUND_2BHK_PARKING, U_LOUNGE2], parking=True, vastu=True, checks=["max_4_options", "stair_not_ne"]))
    s.append(req("VASTU | G | 40x60 ft south | 3BHK, strength high", "works", plot(40, 60, facing="south"), [P3],
                 vastu=True, strength="high", checks=["max_4_options", "vastu_best"]))
    # ---- strict Vastu on identical floors (each floor its own 2BHK): the search must reach the best house it can build
    for f, size in (("east", (30, 40)), ("west", (40, 60))):
        s.append(req(f"VASTU STRICT | G+2 identical floors | {size[0]}x{size[1]} ft {f} | 2BHK each", "works",
                     plot(*size, facing=f), [P2, P2, P2], vastu=True, strength="high",
                     checks=["max_4_options", "vastu_best", "shared_stair"]))
    # ---- small upper floors must not produce a huge lobby
    s.append(req("LOBBY | G+1 | 30x40 ft east | 2BHK + parking / 1 en-suite bedroom only", "works", plot(30, 40),
                 [P2, U_BED_ONLY], parking=True, parking_required=True, checks=["circulation_capped"]))
    s.append(req("LOBBY | G+1 | 40x60 ft north | 3BHK / 1 en-suite bedroom only", "works", plot(40, 60, facing="north"),
                 [P3, U_BED_ONLY], checks=["circulation_capped"]))
    s.append(req("LOBBY | G+2 | 30x50 ft west | 2BHK / lounge + 2 en-suites / 1 en-suite", "works",
                 plot(30, 50, facing="west"), [P2, U_LOUNGE2, U_BED_ONLY], checks=["circulation_capped"]))
    # ---- compact footprint after setbacks (the user's case)
    s.append(req("COMPACT | G+1 | 30x40 ft east, setbacks 5/3/3/3 | ground 5 rooms + parking if fits / lounge + 2 en-suites",
                 "works", plot(30, 40, setbacks=(5, 3, 3, 3)), [GROUND_2BHK_PARKING, U_LOUNGE2], parking=True, vastu=True,
                 checks=["max_4_options"]))
    # 2BHK with dining + staircase on a 24x32 ft ground floor is below comfortable minimum room sizes
    s.append(req("COMPACT | G+1 | 30x40 ft north, setbacks 5/3/3/3 | 2BHK / lounge + 2 en-suites", "either",
                 plot(30, 40, facing="north", setbacks=(5, 3, 3, 3)), [P2, U_LOUNGE2], checks=["max_4_options"]))
    return s
