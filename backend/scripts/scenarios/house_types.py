"""House-type scenarios (Phase 2). Every type is drawn today; what a type cannot hold (too small a plot, a
feature not built yet) must be answered plainly (invalid / fails) rather than planned as something else."""
from __future__ import annotations

from .common import P2, P3, U_LOUNGE2, R, plot, req


def typed(name, expect, house_type, floors, building=None, plot_=None, extra_floors=None, **kw):
    """req() plus a house type, building fields and per-floor extras such as {2: {"same_as": 1}}."""
    s = req(name, expect, plot_ or plot(30, 40), floors, **kw)
    s["data"]["building"].update({"house_type": house_type, **(building or {})})
    for lvl, extra in (extra_floors or {}).items():
        s["data"]["floors"][lvl].update(extra)
    return s


def scenarios() -> list[dict]:
    two = [P2, U_LOUNGE2]
    return [
        typed("TYPE | duplex | 30x40 ft east | 2BHK / lounge + 2 en-suites", "works", "duplex", two),
        typed("TYPE | triplex | 30x50 ft north | 3BHK / lounge + 2 en-suites / 1 en-suite", "works", "triplex",
              [P3, U_LOUNGE2, [R("family_lounge"), R("bedroom", attached_bathroom=True)]],
              plot_=plot(30, 50, facing="north")),
        typed("TYPE | duplex but 3 floors entered", "clarify", "duplex", [P2, U_LOUNGE2, U_LOUNGE2]),
        typed("TYPE | G+2 with the second floor repeating the first", "works", "independent",
              [P2, U_LOUNGE2, []], extra_floors={2: {"same_as": 1}}),
        typed("DOUBLE | double-height living, single floor (no floor above) | 40x60 ft east | 3BHK", "works",
              "independent", [[R("living", double_height=True)] + P3[1:]], plot_=plot(40, 60)),
        typed("DOUBLE | G+1 30x50 ft north, double-height living", "works", "independent",
              [[R("living", double_height=True)] + P2[1:], U_LOUNGE2], plot_=plot(30, 50, facing="north")),
        typed("DOUBLE | G+1 40x60 ft east, double-height living, Vastu", "works", "independent",
              [[R("living", double_height=True)] + P3[1:], U_LOUNGE2], plot_=plot(40, 60), vastu=True),
        typed("STILT | S+2 30x50 ft east | 2BHK / lounge + 2 en-suites", "works", "stilt", [[], P2, U_LOUNGE2],
              plot_=plot(30, 50)),
        typed("STILT | S+3 30x40 ft north, lift + store | 2BHK / 2 x lounge + 2 en-suites", "works", "stilt",
              [[R("store")], P2, U_LOUNGE2, U_LOUNGE2], building={"lift": True}, plot_=plot(30, 40, facing="north")),
        typed("STILT | bedroom on the stilt floor", "invalid", "stilt", [[R("bedroom")], P2]),
        typed("FLATS | builder floors G+2 30x40 ft east | 2BHK each", "works", "flats_per_floor", [P2, P2, P2]),
        typed("FLATS | builder floors G+3 40x60 ft north, lift | 3BHK each", "works", "flats_per_floor", [P3] * 4,
              building={"lift": True}, plot_=plot(40, 60, facing="north")),
        typed("FLATS | two flats on one floor (apartment)", "invalid", "flats_per_floor", [P2, P2],
              building={"units_per_floor": 2}),
        typed("TWIN | 40x60 ft east G+1 | 2BHK / lounge + 2 en-suites (per home)", "works", "twin",
              [[R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")],
               U_LOUNGE2], plot_=plot(40, 60), vastu=True),
        typed("TWIN | 50x40 ft north | 2BHK (per home)", "works", "twin", [P2], plot_=plot(50, 40, facing="north")),
        typed("TWIN | 30 ft plot is too narrow for two homes", "invalid", "twin", [P2], plot_=plot(30, 60)),
        typed("TYPE | apartment building G+30, 4 flats per floor", "works", "apartment", [P2],
              building={"floors": 31, "units_per_floor": 4}, plot_=plot(100, 120)),
        typed("APARTMENT | G+3 40x60 ft north, 2 flats per floor | 2BHK", "works", "apartment", [P2],
              building={"floors": 4, "units_per_floor": 2}, plot_=plot(40, 60, facing="north")),
        typed("APARTMENT | G+4 60x80 ft east, 4 flats per floor | 2BHK", "works", "apartment", [P2],
              building={"floors": 5, "units_per_floor": 4}, plot_=plot(60, 80)),
        typed("APARTMENT | G+9 100x80 ft south, 6 flats per floor, Vastu | 2BHK", "works", "apartment", [P2],
              building={"floors": 10, "units_per_floor": 6}, plot_=plot(100, 80, facing="south"), vastu=True),
        # (120 ft wide fits since each flat keeps half of a shared wall, not a whole one: 110 ft does not)
        typed("APARTMENT | G+19 110x100 ft west, 8 flats per floor (rear flats too narrow) | 2BHK", "fails",
              "apartment", [P2], building={"floors": 20, "units_per_floor": 8}, plot_=plot(110, 100, facing="west")),
        typed("APARTMENT | G+19 120x100 ft west, 8 flats per floor | 2BHK", "works",
              "apartment", [P2], building={"floors": 20, "units_per_floor": 8}, plot_=plot(120, 100, facing="west")),
        typed("APARTMENT | 4 flats per floor on 30x40 ft", "invalid", "apartment", [P2],
              building={"floors": 4, "units_per_floor": 4}),
        typed("APARTMENT | flats per floor not given", "clarify", "apartment", [P2], building={"floors": 6},
              plot_=plot(60, 80)),
        typed("BASEMENT | without its rooms", "clarify", "independent", two, building={"basement": True}),
        typed("BASEMENT | 40x50 ft east, home theatre + store | 2BHK", "works", "independent",
              [[R("family_lounge", label="Home Theatre"), R("store")], P2], building={"basement": True, "floors": 1},
              plot_=plot(40, 50), extra_floors={0: {"level": -1}, 1: {"level": 0}}),
        typed("BASEMENT | G+1 30x50 ft north with a lift | stores / 2BHK / lounge", "works", "independent",
              [[R("store", count=2)], P2, U_LOUNGE2], building={"basement": True, "lift": True, "floors": 2},
              plot_=plot(30, 50, facing="north"), extra_floors={0: {"level": -1}, 1: {"level": 0}, 2: {"level": 1}}),
        typed("TALL | G+1 with a lift | 30x40 ft east", "works", "independent", two, building={"lift": True}),
        typed("TALL | G+3 with a lift | 30x50 ft east | 2BHK / 3 x lounge + 2 en-suites", "works", "independent",
              [P2] + [U_LOUNGE2] * 3, building={"lift": True}, plot_=plot(30, 50)),
        typed("TALL | G+5 with a lift | 30x50 ft north | 2BHK / 5 x lounge + 2 en-suites", "works", "independent",
              [P2] + [U_LOUNGE2] * 5, building={"lift": True}, plot_=plot(30, 50, facing="north")),
        typed("TALL | G+3 without a lift | 30x40 ft west", "works", "independent", [P2] + [U_LOUNGE2] * 3,
              plot_=plot(30, 40, facing="west")),
        typed("TALL | G+4 different floors | 40x60 ft south | 3BHK / 2 en-suites + study / ...", "works", "independent",
              [P3, U_LOUNGE2, [R("family_lounge"), R("study"), R("bedroom", attached_bathroom=True)], U_LOUNGE2,
               [R("family_lounge"), R("bedroom", attached_bathroom=True)]],
              building={"lift": True}, plot_=plot(40, 60, facing="south")),
        typed("CORNER | 40x50 ft, roads east + north | 3BHK", "works", "independent", [P3],
              plot_=plot(40, 50, road_sides=["east", "north"]), checks=["one_entrance"]),
        typed("CORNER | 30x40 ft G+1, roads south + west, Vastu picks the main road", "works", "independent", two,
              plot_=plot(30, 40, facing=None, road_sides=["south", "west"]), vastu=True, checks=["one_entrance"]),
        typed("CORNER | side door turned off", "works", "independent", [P3],
              building={"side_entrance": False}, plot_=plot(40, 50, road_sides=["east", "north"])),
        typed("TYPE | outside staircase", "invalid", "independent", two, building={"stair_type": "external"}),
        typed("ODD | irregular plot without its corners", "clarify", "independent", [P2],
              plot_=plot(40, 60, shape="irregular")),
        typed("ODD | L-shaped 40x60 ft (notch 15x25), setbacks 5/3/3/3 | 2BHK", "works", "independent", [P2],
              plot_=plot(None, None, shape="irregular", outline=[[0, 0], [40, 0], [40, 35], [25, 35], [25, 60], [0, 60]],
                         setbacks=(5, 3, 3, 3))),
        typed("ODD | trapezoid, 30 ft front, 40 ft back, 50 ft deep, north | G+1", "works", "independent", two,
              plot_=plot(None, None, facing="north", shape="irregular", outline=[[0, 0], [30, 0], [40, 50], [0, 50]])),
    ]
