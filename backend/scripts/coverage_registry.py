"""The full-coverage campaign registry: every case, deterministic IDs, built programmatically.

Tiers
  A1  dimension sweep: every integer plot 20..80 ft wide x 20..60 ft deep (2,501 plots) x 4 facings, one-storey
      independent 2BHK, Vastu on with the profile the app's form sends by default
      (vastu-planwright-priority, balanced: anchor-first ranking)
  A2  dimension sweep: every plot once more, with one of seven multi-floor / multi-home configurations assigned by a
      Latin rotation (each configuration covers ~357 plots spread over the whole width x depth range), a rotating
      facing and the same default Vastu profile
  B   feature matrices on representative plots: house type x storeys x lift x parking (factorial), basements and
      parking modes, Vastu profiles x facings, roads, setbacks, room programs, twin / flats programs, the named
      feature interactions, and a pairwise covering array per house type
  C   input / normalization / boundary edge cases
  D   determinism: a sample re-run under a new case id (results compared with the original)
  NA  combinations the current model cannot express (registered, never run, with the reason)
"""
from __future__ import annotations

import itertools

from scripts.coverage_scenarios import building_features, edge_cases, lift_parking, vastu
from scripts.coverage_scenarios.base import make_case, na_case
from scripts.coverage_scenarios.multi_floor import stack

WIDTHS = range(20, 81)
DEPTHS = range(20, 61)
FACINGS = ("north", "east", "south", "west")


def plot_registry() -> list[tuple[int, int]]:
    plots = [(w, d) for w in WIDTHS for d in DEPTHS]
    assert len(plots) == 61 * 41 == 2501 and len(set(plots)) == 2501
    return plots


# A2: the configuration a plot gets (Latin rotation over width and depth so each covers the whole range)
A2_CONFIGS = [
    ("independent", ["2BHK", "U-LOUNGE2"], dict(parking=True, parking_required=False, lift=False)),
    ("duplex", ["2BHK", "U-LOUNGE2"], dict(parking=True, parking_required=False, lift=False)),
    ("triplex", ["3BHK", "U-LOUNGE2", "U-1BED"], dict(parking=False, lift=False)),
    ("stilt", ["STILT-EMPTY", "2BHK", "U-LOUNGE2"], dict(parking=True, parking_required=True, lift=True)),
    ("flats_per_floor", ["2BHK", "1BHK"], dict(parking=False, lift=False)),
    ("twin", ["2BHK"], dict(parking=False, lift=False)),
    ("apartment", ["2BHK"], dict(storeys=4, units_per_floor=2, parking=None, lift=None)),
]


def tier_a() -> list[dict]:
    out = []
    for w, d in plot_registry():
        for fac in FACINGS:
            out.append(make_case("A1", "DIM", w, d, "independent", ["2BHK"], facing=fac, vastu="VPP", parking=False,
                                 lift=False))
    for w, d in plot_registry():
        k = (w + 2 * d) % len(A2_CONFIGS)
        ht, floors, kw = A2_CONFIGS[k]
        out.append(make_case("A2", "DIMX", w, d, ht, floors, facing=FACINGS[(w + d) % 4], vastu="VPP", **kw))
    return out


def setbacks_suite() -> list[dict]:
    out = []
    for sb in ("SB-UNK", "SB-0", "SB-TYP", "SB-LRG", "SB-FR", "SB-LR", "SB-UNCONF"):
        for (w, d) in ((30, 40), (40, 60), (25, 50)):
            for floors in (["2BHK"], ["2BHK", "U-LOUNGE2"]):
                out.append(make_case("B", "SETBK", w, d, "independent", floors, facing="east", setbacks=sb,
                                     vastu="VB", parking=w >= 40))
    out.append(make_case("B", "SETBK", 30, 40, "independent", ["1BHK"], setbacks="SB-LRG", tag="leaves-narrow",
                         patch={"plot": {"setbacks": {"left": 9, "right": 9}}}))
    out.append(make_case("B", "SETBK", 30, 40, "independent", ["1BHK"], tag="leaves-nothing", setbacks="SB-LRG",
                         patch={"plot": {"setbacks": {"left": 14, "right": 14}}},
                         expected=("EXPECTED_INVALID", "setbacks leave < 4 m")))
    return out


def programs_suite() -> list[dict]:
    out = []
    progs = ["1BHK", "2BHK", "3BHK", "2BHK+PU", "3BHK+PSS", "3BHK-ATT", "2BHK-OPENK", "2BHK-OPT", "2BHK-SIZED",
             "2BHK-LOUNGE"]
    for (w, d, fac) in ((30, 40, "east"), (40, 60, "north"), (25, 45, "south")):
        for p in progs:
            out.append(make_case("B", "PROG", w, d, "independent", [p], facing=fac, vastu="VB"))
    for (w, d, fac) in ((30, 50, "north"), (40, 60, "east")):
        out.append(make_case("B", "PROG", w, d, "duplex", ["2BHK-DH", "U-LOUNGE2"], facing=fac, vastu="VB", tag="dh"))
        out.append(make_case("B", "PROG", w, d, "independent", ["2BHK-DH"], facing=fac, vastu="VB", tag="dh-single"))
        out.append(make_case("B", "PROG", w, d, "duplex", ["2BHK-OPENK", "U-STUDY"], facing=fac, vastu="VB", tag="openk"))
        out.append(make_case("B", "PROG", w, d, "triplex", ["2BHK+PU", "U-STUDY", "U-1BED"], facing=fac, vastu="VB"))
    return out


def _twin(a: str, b: str, floors_a=None, floors_b=None, sa=None, sb=None):
    from scripts.coverage_scenarios.house_programs import program
    fa = floors_a or [a]
    fb = floors_b or [b]
    return [{"id": "a", "_prog": "/".join(fa), "share_pct": sa, "floors": [{"level": i, "rooms": program(p)} for i, p in enumerate(fa)]},
            {"id": "b", "_prog": "/".join(fb), "share_pct": sb, "floors": [{"level": i, "rooms": program(p)} for i, p in enumerate(fb)]}]


def twins_suite() -> list[dict]:
    out = []
    pairs = [("2BHK", "1BHK"), ("2BHK", "2BHK"), ("3BHK", "1BHK"), ("3BHK-ATT", "2BHK"), ("1BHK", "1BHK")]
    for (w, d, fac) in ((40, 60, "east"), (50, 40, "north"), (60, 50, "west"), (35, 50, "south")):
        for a, b in pairs:
            out.append(make_case("B", "TWINU", w, d, "twin", [a], facing=fac, vastu="VB", twin_units=_twin(a, b),
                                 tag=f"{a}+{b}"))
        out.append(make_case("B", "TWINU", w, d, "twin", ["2BHK"], facing=fac, vastu="VB", tag="share60",
                             twin_units=_twin("3BHK", "1BHK", sa=60)))
        out.append(make_case("B", "TWINU", w, d, "twin", ["2BHK", "U-LOUNGE2"], facing=fac, vastu="VB", tag="g1-diff",
                             twin_units=_twin("", "", ["2BHK", "U-LOUNGE2"], ["1BHK", "U-1BED"])))
    return out


def flats_suite() -> list[dict]:
    out = []
    stacks = [["2BHK", "1BHK"], ["1BHK", "2BHK"], ["3BHK", "2BHK"], ["2BHK", "1BHK", "3BHK"], ["1BHK", "1BHK", "2BHK", "2BHK"],
              ["2BHK", "2BHK", "2BHK", "2BHK", "2BHK"]]
    for (w, d, fac) in ((30, 50, "east"), (40, 60, "north"), (25, 60, "south")):
        for s in stacks:
            out.append(make_case("B", "FLATS", w, d, "flats_per_floor", s, facing=fac, vastu="VB", lift=len(s) >= 4))
        out.append(make_case("B", "FLATS", w, d, "flats_per_floor", ["STILT-EMPTY", "2BHK", "1BHK"], facing=fac,
                             vastu="VB", floor_extra={0: {"use": "parking"}}, tag="stilt-below", parking=True))
        out.append(make_case("B", "FLATS", w, d, "flats_per_floor", ["2BHK", "", ""], facing=fac, vastu="VB",
                             floor_extra={1: {"same_as": 0}, 2: {"same_as": 1}}, tag="same-as-chain"))
    return out


def interactions_suite() -> list[dict]:
    """The Phase-13 named interactions, each on the plot sizes where it bites."""
    I = []
    a = I.append
    a(make_case("B", "INTER", 30, 50, "independent", ["2BHK", "U-LOUNGE2", "U-LOUNGE2", "U-1BED"], lift=True,
                parking=True, parking_required=True, tag="lift+parking+g3"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK", "U-LOUNGE2", "U-LOUNGE2", "U-1BED", "U-1BED"], lift=True,
                parking=True, tag="lift+g4"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK", "U-LOUNGE2", "U-LOUNGE2", "U-1BED", "U-1BED"], lift=False,
                parking=True, tag="nolift+g4"))
    a(make_case("B", "INTER", 30, 50, "independent", ["2BHK", "U-LOUNGE2"], lift=True,
                basement={"level": "below", "use": "storage", "program": "BSMT-STORE2"}, tag="lift+basement"))
    a(make_case("B", "INTER", 40, 60, "independent", ["2BHK", "U-LOUNGE2"], lift=True, parking=True,
                basement={"level": "below", "use": "parking"}, tag="basement+lift+carlift"))
    a(make_case("B", "INTER", 30, 40, "stilt", ["STILT-STORE", "2BHK", "U-LOUNGE2", "U-1BED"], lift=True, tag="lift+stilt"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK"], parking=True, parking_required=True, vastu="VH",
                tag="parking+vastu"))
    a(make_case("B", "INTER", 40, 60, "independent", ["2BHK", "U-LOUNGE2"], parking=True,
                basement={"level": "below", "use": "parking"}, tag="parking+basement"))
    a(make_case("B", "INTER", 40, 50, "independent", ["3BHK"], facing="north", road_sides=["north", "east"],
                vastu="VH", tag="corner+side+vastu"))
    a(make_case("B", "INTER", 50, 60, "twin", ["2BHK"], twin_units=_twin("3BHK", "1BHK"), vastu="VH", tag="twin-diff+vastu"))
    a(make_case("B", "INTER", 60, 60, "apartment", ["2BHK"], storeys=5, units_per_floor=6, lift=True, tag="apt+lift+6"))
    a(make_case("B", "INTER", 60, 60, "apartment", ["2BHK"], storeys=5, units_per_floor=4, lift=False,
                tag="apt+liftoff+g4"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK", "U-LOUNGE2", "U-STUDY"], vastu="VH", tag="multi+vastu"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK", "U-LOUNGE2"], tag="master+att",
                patch={"floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                         {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                                         {"type": "bathroom"}]},
                                       {"level": 1, "rooms": [{"type": "bedroom"}, {"type": "bedroom"},
                                                              {"type": "bathroom"}, {"type": "family_lounge"}]}]}))
    a(make_case("B", "INTER", 40, 60, "duplex", ["2BHK-DH", "U-LOUNGE2"], vastu="VB", tag="dh+upper"))
    a(make_case("B", "INTER", 40, 60, "independent", ["2BHK-OPENK"], vastu="VH", tag="openk+anchor"))
    a(make_case("B", "INTER", 40, 60, "independent", ["3BHK"], facing="south", road_sides=["south", "west", "north"],
                vastu="VH", tag="multiroad+entrance"))
    a(make_case("B", "INTER", 20, 50, "independent", ["2BHK"], parking=True, parking_required=True, tag="parking+narrow"))
    a(make_case("B", "INTER", 20, 50, "independent", ["2BHK", "U-LOUNGE2"], lift=True, tag="lift+narrow"))
    a(make_case("B", "INTER", 30, 40, "independent", ["2BHK", "U-LOUNGE2", "U-LOUNGE2", "U-1BED", "U-1BED"], lift=False,
                tag="nolift+tall"))
    a(make_case("B", "INTER", 40, 60, "flats_per_floor", ["3BHK", "2BHK", "1BHK"], lift=True, vastu="VH",
                tag="flats-diff+vastu+lift"))
    a(make_case("B", "INTER", 60, 60, "apartment", ["3BHK"], storeys=3, units_per_floor=4, vastu="VH", tag="apt+vastu"))
    a(make_case("B", "INTER", 30, 50, "stilt", ["STILT-STORE-BATH", "2BHK", "U-LOUNGE2", "U-LOUNGE2"], lift=True,
                parking_required=True, parking=True, vastu="VH", tag="stilt+multi+vastu"))
    a(make_case("B", "INTER", 40, 60, "triplex", ["3BHK", "U-LOUNGE2", "U-1BED"], lift=True, parking=True,
                basement={"level": "below", "use": "storage", "program": "BSMT-THEATRE"}, vastu="VB",
                tag="triplex+lift+parking+basement"))
    return I


# ---------------------------------------------------------------- pairwise covering array
PW_PLOTS = [(20, 40), (25, 50), (30, 40), (30, 60), (40, 30), (40, 60), (50, 50), (60, 40), (80, 60), (80, 30),
            (20, 60), (35, 35)]
PW_FACTORS = {
    "plot": list(range(len(PW_PLOTS))),
    "facing": list(FACINGS),
    "lift": [True, False, None],
    "parking": [(True, True), (True, False), (False, False), (None, False)],
    "vastu": ["V0", "VB", "VH", "VDB", "VPP"],
    "setbacks": ["SB-UNK", "SB-TYP", "SB-FR"],
    "storeys": [0, 1, 2],  # index into the type's storey list
    "program": ["2BHK", "3BHK", "2BHK+PU"],
}
PW_STOREYS = {"independent": [1, 2, 4], "duplex": [2, 2, 2], "triplex": [3, 3, 3], "stilt": [2, 3, 4],
              "flats_per_floor": [2, 3, 4], "twin": [1, 2, 1], "apartment": [2, 3, 5]}


def pairwise(factors: dict[str, list], seed: int = 0) -> list[dict]:
    """Deterministic greedy all-pairs covering array (every value pair of every two factors appears at least once)."""
    names = list(factors)
    uncovered = {(a, va, b, vb) for a, b in itertools.combinations(names, 2) for va in range(len(factors[a]))
                 for vb in range(len(factors[b]))}
    rows = []
    while uncovered:
        best, gain = None, -1
        # candidate rows: start from each uncovered pair, fill greedily
        for (a, va, b, vb) in sorted(uncovered)[:60]:
            row = {a: va, b: vb}
            for n in names:
                if n in row:
                    continue
                row[n] = max(range(len(factors[n])), key=lambda v: (
                    sum(1 for m in row if ((m, row[m], n, v) in uncovered or (n, v, m, row[m]) in uncovered)), -v))
            g = sum(1 for x, y in itertools.combinations(names, 2) if (x, row[x], y, row[y]) in uncovered)
            if g > gain:
                best, gain = row, g
        rows.append(best)
        for x, y in itertools.combinations(names, 2):
            uncovered.discard((x, best[x], y, best[y]))
    return [{n: factors[n][r[n]] for n in names} for r in rows]


def pairwise_suite() -> list[dict]:
    out = []
    for ht in ("independent", "duplex", "triplex", "stilt", "flats_per_floor", "twin", "apartment"):
        for i, row in enumerate(pairwise(PW_FACTORS)):
            w, d = PW_PLOTS[row["plot"]]
            st = PW_STOREYS[ht][row["storeys"]]
            floors = stack(ht, st, w * d >= 2400)
            if ht in ("independent", "twin") and floors:
                floors = [row["program"]] + floors[1:]
            pk, req = row["parking"]
            kw = dict(units_per_floor=2 + (i % 3) * 2) if ht == "apartment" else {}
            out.append(make_case("B", "PW", w, d, ht, floors, storeys=st, facing=row["facing"], lift=row["lift"],
                                 parking=None if ht == "apartment" else pk, parking_required=req, vastu=row["vastu"],
                                 setbacks=row["setbacks"], tag=f"r{i:02d}", **kw))
    return out


def tier_d(registry: list[dict]) -> list[dict]:
    """Determinism: every 97th executable B case and every 499th A case again, under a -DET id."""
    import copy

    picks = [c for c in registry if c["tier"] == "B" and c.get("input")][::97] + \
            [c for c in registry if c["tier"].startswith("A")][::499]
    out = []
    for c in picks:
        d = copy.deepcopy(c)
        d["case_id"] = "D-" + c["case_id"] + "-DET"
        d["tier"], d["suite"], d["determinism_of"] = "D", "DET", c["case_id"]
        out.append(d)
    return out


def not_applicable() -> list[dict]:
    rows = [
        ("true-north", "Plot rotation relative to true north is not modelled (edges are taken as cardinal; "
                       "VastuReport.orientation_assumed)."),
        ("house-multi-lift", "A house gets at most one lift (the input has a lift on/off switch, not a count); "
                             "multiple lifts exist only in apartment cores (tested there)."),
        ("car-lift-no-basement", "A car lift is planned only for basement parking below ground; it cannot be requested "
                                 "on its own."),
        ("apartment-parking-flags", "Apartment parking is always the stilt floor: building.parking / parking_required "
                                    "are not read for apartments (lift x parking factorial runs apartments without them)."),
        ("apartment-different-flats", "All flats of an apartment floor share one program (one typical flat); "
                                      "different flats per floor cannot be expressed."),
        ("apartment-repeated-floors", "An apartment has one typical floor standing for every floor (repeats); "
                                      "floor-by-floor programs cannot be expressed."),
        ("three-flats-flats-per-floor", "Several flats on one floor are an apartment building, not 'flats per floor' "
                                        "(tested as an invalid request)."),
        ("ai-llm-strategy", "AI-guided Vastu with an external LLM is not exercised (no external requests allowed); the "
                            "offline rules strategy and an accepted strategy (zone guidance) are tested instead."),
        ("irregular-in-sweep", "Irregular plots are outside the rectangular 2,501-plot sweep; they are covered by the "
                               "repository's own scenario matrix (ODD rows) and tests."),
        ("external-stair-geometry", "Outside staircases are not drawn (UNSUPPORTED_FEATURE); only the rejection is "
                                    "tested."),
        ("fire-escape-house", "A second (fire-escape) staircase is planned only for apartments taller than 15 m; houses "
                              "stop at G+5 with one stair."),
    ]
    return [na_case("NA", "MODEL", n, r) for n, r in rows]


def build_registry() -> list[dict]:
    reg = tier_a()
    reg += lift_parking.cases() + building_features.cases() + vastu.cases() + setbacks_suite() + programs_suite()
    reg += twins_suite() + flats_suite() + interactions_suite() + pairwise_suite()
    reg += edge_cases.cases()
    reg += tier_d(reg)
    reg += not_applicable()
    seen = {}
    for c in reg:
        if c["case_id"] in seen:
            raise ValueError(f"duplicate case id {c['case_id']}")
        seen[c["case_id"]] = c
    return reg
