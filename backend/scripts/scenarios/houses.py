"""Independent houses G..G+2: plot size x program x floors, parking, setbacks, and input problems."""
from __future__ import annotations

from .common import (FACINGS, G_SMALL, P1, P2, P2X, P3, P3X, R, U_1BED, U_FLAT, U_FLAT_FULL, U_LOUNGE2, U_STUDY, plot,
                     req)


def scenarios() -> list[dict]:
    s: list[dict] = []
    # ---- single floor: plot size x program
    single = [
        # (label, plot, {program: expectation})
        ("20x30 ft", plot(20, 30), {"1BHK": "works", "2BHK": "fails", "3BHK": "fails"}),
        ("25x40 ft", plot(25, 40), {"1BHK": "works", "2BHK": "works", "3BHK": "either", "3BHK+pooja/study/store": "either"}),
        ("30x40 ft", plot(30, 40), {"1BHK": "works", "2BHK": "works", "3BHK": "works", "2BHK+pooja/utility": "works", "3BHK+pooja/study/store": "either"}),
        ("30x50 ft", plot(30, 50), {"2BHK": "works", "3BHK": "works", "3BHK+pooja/study/store": "works"}),
        ("40x60 ft", plot(40, 60), {"2BHK": "works", "3BHK": "works", "3BHK+pooja/study/store": "works"}),
        ("9x12 m", plot(9, 12, "m"), {"1BHK": "works", "2BHK": "works", "3BHK": "works"}),
        ("12x15 m", plot(12, 15, "m"), {"2BHK": "works", "3BHK+pooja/study/store": "works"}),
    ]
    progs = {"1BHK": P1, "2BHK": P2, "3BHK": P3, "2BHK+pooja/utility": P2X, "3BHK+pooja/study/store": P3X}
    k = 0
    for label, pl, combos in single:
        for prog, exp in combos.items():
            f = FACINGS[k % 4]
            k += 1
            s.append(req(f"G | {label} {f} | {prog}", exp, {**pl, "facing": f}, [progs[prog]], vastu=k % 2 == 0))

    # ---- single floor with parking
    s += [
        req("G | 30x40 ft north | 2BHK + parking required", "works", plot(30, 40, facing="north"), [P2], parking=True, parking_required=True),
        req("G | 30x40 ft south | 3BHK + parking if it fits", "works", plot(30, 40, facing="south"), [P3], parking=True),
        req("G | 25x40 ft east | 2BHK + parking required", "either", plot(25, 40), [P2], parking=True, parking_required=True),
        req("G | 20x30 ft west | 1BHK + parking if it fits", "works", plot(20, 30, facing="west"), [P1], parking=True),
        req("G | 20x30 ft west | 2BHK + parking required", "fails", plot(20, 30, facing="west"), [P2], parking=True, parking_required=True),
        req("G | 40x60 ft west | 3BHK+extras + parking required + Vastu", "works", plot(40, 60, facing="west"), [P3X], parking=True, parking_required=True, vastu=True),
    ]
    # ---- setbacks
    s += [
        req("G | 30x40 ft east, setbacks 5/3/3/3 | 2BHK", "works", plot(30, 40, setbacks=(5, 3, 3, 3)), [P2]),
        req("G | 30x40 ft east, setbacks 5/3/3/3 | 3BHK+extras", "fails", plot(30, 40, setbacks=(5, 3, 3, 3)), [P3X]),
        req("G | 12x15 m north, setbacks 2/1.5/1/1 | 2BHK+pooja/utility", "works", plot(12, 15, "m", "north", setbacks=(2, 1.5, 1, 1)), [P2X]),
        req("G | 40x60 ft south, setbacks 10/5/5/5 | 3BHK + parking", "works", plot(40, 60, facing="south", setbacks=(10, 5, 5, 5)), [P3], parking=True),
    ]
    # ---- G+1
    g1 = [
        ("30x40 ft", plot(30, 40), P2, U_LOUNGE2, "works"),
        ("30x40 ft", plot(30, 40), P2, U_FLAT, "works"),
        ("30x40 ft", plot(30, 40), P1, U_STUDY, "works"),
        ("30x40 ft", plot(30, 40), P3, U_LOUNGE2, "either"),
        ("25x40 ft", plot(25, 40), P1, U_LOUNGE2, "works"),
        ("25x40 ft", plot(25, 40), P1, U_FLAT, "either"),
        ("30x50 ft", plot(30, 50), P3, U_FLAT_FULL, "works"),
        # 20 ft frontage: a bedroom + kitchen + common bath + stair side by side need > 5.6 m clear width
        ("20x30 ft", plot(20, 30), G_SMALL, U_1BED, "either"),
        ("9x12 m", plot(9, 12, "m"), P2, U_LOUNGE2, "works"),
        ("40x60 ft", plot(40, 60), P3X, U_FLAT_FULL, "works"),
    ]
    for i, (label, pl, g, u, exp) in enumerate(g1):
        f = FACINGS[i % 4]
        park = i % 3 != 2
        s.append(req(f"G+1 | {label} {f} | ground {len(g)} rooms, upper {len(u)} rooms{' + parking if fits' if park else ''}",
                     exp, {**pl, "facing": f}, [g, u], parking=park, vastu=i % 2 == 1))
    # ---- G+2
    g2 = [
        ("30x40 ft", plot(30, 40), G_SMALL, U_FLAT, U_FLAT, True, True, "works"),  # the user's case
        ("30x40 ft", plot(30, 40), P2, U_LOUNGE2, U_1BED, True, False, "works"),
        ("30x40 ft", plot(30, 40), P2, U_FLAT_FULL, U_FLAT_FULL, True, True, "either"),
        ("25x40 ft", plot(25, 40), P1, U_LOUNGE2, U_1BED, True, False, "works"),
        ("30x50 ft", plot(30, 50), P3, U_FLAT, U_FLAT, True, True, "works"),
        ("9x12 m", plot(9, 12, "m"), P1, U_STUDY, U_1BED, False, False, "works"),
        ("40x60 ft", plot(40, 60), P3, U_FLAT_FULL, U_LOUNGE2, True, True, "works"),
        ("20x30 ft", plot(20, 30), G_SMALL, U_1BED, U_1BED, False, False, "either"),
    ]
    for i, (label, pl, g, u1, u2, park, req_park, exp) in enumerate(g2):
        f = FACINGS[(i + 1) % 4]
        s.append(req(f"G+2 | {label} {f} | {len(g)}/{len(u1)}/{len(u2)} rooms{' + parking' if park else ''}{' (required)' if req_park else ''}",
                     exp, {**pl, "facing": f}, [g, u1, u2], parking=park, parking_required=req_park, vastu=i % 2 == 0))
    # 20 ft frontage: lounge + TWO en-suite bedrooms + stair upstairs needs ~9.8 m depth (9.1 m available)
    s.append(req("G+1 | 20x30 ft south | duplex: living/kitchen/bath below, lounge + 2 en-suites above", "fails",
                 plot(20, 30, facing="south"), [[R("living"), R("kitchen"), R("bathroom")], U_LOUNGE2]))
    # lounge + 10.5 m2 master + bedroom + stair upstairs is right at the limit of a 20 ft frontage
    s.append(req("G+1 | 20x30 ft east | duplex: lounge + 1 en-suite + 1 bedroom above", "either", plot(20, 30),
                 [[R("living"), R("kitchen"), R("bathroom")], [R("family_lounge"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom")]]))
    s.append(req("G+1 | 20x30 ft north | duplex + parking if it fits", "works", plot(20, 30, facing="north"),
                 [[R("living"), R("kitchen"), R("bathroom")], [R("bedroom", is_master=True, attached_bathroom=True), R("bedroom")]],
                 parking=True))
    s.append(req("G+2 | 20x30 ft east | 3BHK every floor + parking required", "fails", plot(20, 30), [P3, P3, P3],
                 parking=True, parking_required=True))

    # ---- input problems (must be stopped before generation)
    s += [
        req("INPUT | missing unit", "clarify", {"width": 30, "length": 40, "facing": "east"}, [P2]),
        req("INPUT | missing facing / road", "clarify", {"width": 30, "length": 40, "unit": "ft"}, [P2]),
        req("INPUT | missing plot size", "clarify", {"unit": "ft", "facing": "east"}, [P2]),
        req("INPUT | stated area 1500 vs 30x40", "clarify", plot(30, 40, stated_area=1500), [P2]),
        req("INPUT | facing east but road north", "clarify", plot(30, 40, road_sides=["north"]), [P2]),
        req("INPUT | provisional footprint not confirmed", "clarify", plot(30, 40), [P2], confirm=False),
        req("INPUT | G+1 with no upper-floor rooms", "clarify", plot(30, 40), [P2, []]),
        req("INPUT | setbacks leave no space", "invalid", plot(30, 40, setbacks=(20, 15, 3, 3)), [P2]),
        req("INPUT | parking on an upper floor", "invalid", plot(30, 40), [P1, [R("parking"), R("bedroom")]]),
        req("INPUT | 7 floors (max is 6, G+5)", "invalid", plot(30, 40), [P1] + [U_1BED] * 6),
    ]
    return s
