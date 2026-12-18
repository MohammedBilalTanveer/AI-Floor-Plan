"""Phase 20: input and normalization edge cases, repeated floors, invalid combinations, boundaries."""
from __future__ import annotations

from .base import DELETE, make_case
from .house_programs import R

E = "C"


def cases() -> list[dict]:
    out = []
    add = out.append
    # ---- missing / malformed plot input
    add(make_case(E, "INPUT", 30, 40, tag="no-width", patch={"plot": {"width": None}},
                  expected=("NEEDS_CLARIFICATION", "width missing")))
    add(make_case(E, "INPUT", 30, 40, tag="no-length", patch={"plot": {"length": None}},
                  expected=("NEEDS_CLARIFICATION", "length missing")))
    add(make_case(E, "INPUT", 30, 40, tag="no-unit", patch={"plot": {"unit": None}},
                  expected=("NEEDS_CLARIFICATION", "unit missing")))
    add(make_case(E, "INPUT", 30, 40, facing=None, road_sides=[], tag="no-orientation",
                  expected=("NEEDS_CLARIFICATION", "facing / road missing")))
    add(make_case(E, "INPUT", 30, 40, tag="no-floors", patch={"building": {"floors": None}, "floors": []},
                  expected=("NEEDS_CLARIFICATION", "floors and rooms missing")))
    add(make_case(E, "INPUT", 30, 40, tag="neg-width", patch={"plot": {"width": -30}},
                  expected=("EXPECTED_INVALID", "schema: width must be > 0")))
    add(make_case(E, "INPUT", 30, 40, tag="huge-width", patch={"plot": {"width": 5000}},
                  expected=("EXPECTED_INVALID", "schema: width <= 2000")))
    add(make_case(E, "INPUT", 30, 40, tag="bad-unit", patch={"plot": {"unit": "yards"}},
                  expected=("EXPECTED_INVALID", "schema: unknown unit")))
    add(make_case(E, "INPUT", 30, 40, tag="bad-room-type", patch={"floors": [{"level": 0, "rooms": [{"type": "garage"}]}]},
                  expected=("EXPECTED_INVALID", "schema: unknown room type")))
    add(make_case(E, "INPUT", 30, 40, tag="room-count-0",
                  patch={"floors": [{"level": 0, "rooms": [R("living"), R("bedroom", count=0)]}]},
                  expected=("EXPECTED_INVALID", "schema: count >= 1")))
    add(make_case(E, "INPUT", 30, 40, tag="room-count-9",
                  patch={"floors": [{"level": 0, "rooms": [R("living"), R("bedroom", count=9)]}]},
                  expected=("EXPECTED_INVALID", "schema: count <= 8")))
    add(make_case(E, "INPUT", 30, 40, tag="extra-field", patch={"building": {"garage": True}},
                  expected=("EXPECTED_INVALID", "schema: unknown field")))
    add(make_case(E, "INPUT", 30, 40, tag="area-mismatch", patch={"plot": {"stated_area": 2000}},
                  expected=("INVALID_OR_CLARIFY", "stated area does not match dimensions")))
    add(make_case(E, "INPUT", 30, 40, tag="area-match", patch={"plot": {"stated_area": 1200}}))
    add(make_case(E, "INPUT", 30, 40, tag="unconfirmed", confirm_provisional=False))
    add(make_case(E, "INPUT", 30, 40, setbacks="SB-UNCONF", tag="sb-unconfirmed"))
    # units: the same plot in metres and in feet must plan alike (9.144 x 12.192 m = 30 x 40 ft)
    add(make_case(E, "UNIT", 30, 40, tag="ft"))
    add(make_case(E, "UNIT", 30, 40, tag="m", patch={"plot": {"width": 9.144, "length": 12.192, "unit": "m"}}))
    add(make_case(E, "UNIT", 30, 40, tag="m-swapped", patch={"plot": {"width": 30, "length": 40, "unit": "m"}},
                  expected=("EITHER", "30 x 40 m: a large plot (UNIT_SUSPICIOUS warning expected)")))
    # ---- floors: conflicts, duplicates, repetition
    add(make_case(E, "FLOORS", 30, 40, floors=["2BHK", "U-LOUNGE2"], storeys=1, tag="rooms-above-count",
                  expected=("EXPECTED_INVALID", "rooms on a floor above the floor count")))
    add(make_case(E, "FLOORS", 30, 40, floors=["2BHK"], tag="dup-floor-diff",
                  patch={"floors": [{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]},
                                    {"level": 0, "rooms": [R("living"), R("bedroom")]}]},
                  expected=("EXPECTED_INVALID", "the ground floor given twice, differently")))
    add(make_case(E, "FLOORS", 30, 40, floors=["2BHK"], tag="dup-floor-same",
                  patch={"floors": [{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]},
                                    {"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]}]}))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", "U-LOUNGE2", ""], tag="same-as",
                  floor_extra={2: {"same_as": 1}}))
    add(make_case(E, "FLOORS", 40, 60, "independent", ["3BHK", "U-LOUNGE2", "", ""], tag="same-as-chain",
                  floor_extra={2: {"same_as": 1}, 3: {"same_as": 2}}, lift=True))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", "", ""], tag="same-as-cycle",
                  floor_extra={1: {"same_as": 2}, 2: {"same_as": 1}},
                  expected=("NEEDS_CLARIFICATION", "cyclic same_as: no rooms resolvable")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", ""], tag="same-as-self",
                  floor_extra={1: {"same_as": 1}}, expected=("NEEDS_CLARIFICATION", "same_as itself")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", ""], tag="same-as-missing",
                  floor_extra={1: {"same_as": 5}}, expected=("NEEDS_CLARIFICATION", "same_as a floor not given")))
    add(make_case(E, "FLOORS", 40, 60, "flats_per_floor", ["2BHK", "", ""], tag="flats-same-as",
                  floor_extra={1: {"same_as": 0}, 2: {"same_as": 1}}))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", ""], tag="empty-upper",
                  expected=("NEEDS_CLARIFICATION", "no rooms for the first floor")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK"] * 7, tag="g+6",
                  expected=("EXPECTED_INVALID", "houses up to G+5")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK"], tag="parking-upper",
                  patch={"floors": [{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]},
                                    {"level": 1, "rooms": [R("family_lounge"), R("parking")]}],
                         "building": {"floors": 2}},
                  expected=("EXPECTED_INVALID", "parking above the ground floor")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK", "U-LOUNGE2"], tag="stilt-use-upper",
                  floor_extra={1: {"use": "parking"}}, expected=("EXPECTED_INVALID", "only the ground floor is a stilt")))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["STILT-EMPTY", "2BHK"], tag="stilt-by-use",
                  floor_extra={0: {"use": "parking"}}))
    add(make_case(E, "FLOORS", 40, 60, "independent", ["2BHK"] * 1, tag="lift-single", lift=True))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK"], tag="external-stair", stair_type="external"))
    add(make_case(E, "FLOORS", 30, 40, "independent", ["2BHK"], tag="units-per-floor-2", units_per_floor=2))
    # ---- house-type conflicts
    add(make_case(E, "TYPE", 30, 40, "duplex", ["2BHK"], tag="duplex-1"))
    add(make_case(E, "TYPE", 30, 40, "duplex", ["2BHK", "U-LOUNGE2", "U-1BED"], tag="duplex-3"))
    add(make_case(E, "TYPE", 40, 60, "triplex", ["3BHK", "U-LOUNGE2"], tag="triplex-2"))
    add(make_case(E, "TYPE", 40, 60, "triplex", ["3BHK", "U-LOUNGE2", "U-1BED", "U-1BED"], tag="triplex-4"))
    add(make_case(E, "TYPE", 30, 40, "duplex", ["2BHK", "U-LOUNGE2"], tag="duplex-floors-none",
                  patch={"building": {"floors": None}}))
    add(make_case(E, "TYPE", 30, 40, "stilt", ["STILT-EMPTY"], tag="stilt-1"))
    add(make_case(E, "TYPE", 30, 40, "stilt", ["STILT-BAD-BED", "2BHK"], tag="stilt-bedroom"))
    add(make_case(E, "TYPE", 30, 40, "stilt", ["STILT-STORE-BATH", "2BHK"], tag="stilt-store-bath"))
    add(make_case(E, "TYPE", 30, 40, "flats_per_floor", ["2BHK"], tag="flats-1"))
    add(make_case(E, "TYPE", 30, 60, "twin", ["2BHK"], tag="twin-narrow"))
    add(make_case(E, "TYPE", 60, 60, "apartment", ["2BHK"], storeys=4, units_per_floor=None, tag="apt-no-flats"))
    add(make_case(E, "TYPE", 60, 60, "apartment", ["2BHK"], storeys=4, units_per_floor=1, tag="apt-1-flat"))
    add(make_case(E, "TYPE", 60, 60, "apartment", ["2BHK"], storeys=4, units_per_floor=9, tag="apt-9-flats",
                  expected=("EXPECTED_INVALID", "schema allows 12, rules allow 8")))
    add(make_case(E, "TYPE", 60, 60, "apartment", ["2BHK"], storeys=1, units_per_floor=4, tag="apt-g"))
    add(make_case(E, "TYPE", 30, 40, "apartment", ["2BHK"], storeys=4, units_per_floor=4, tag="apt-too-small"))
    add(make_case(E, "TYPE", 60, 60, "apartment", [""], storeys=4, units_per_floor=4, tag="apt-no-rooms",
                  expected=("NEEDS_CLARIFICATION", "no flat rooms given")))
    add(make_case(E, "TYPE", 80, 60, "apartment", ["3BHK"], storeys=6, units_per_floor=2, tag="apt-g5-3bhk", lift=False))
    # ---- twin homes with their own programs
    tw = lambda a, b, sa=None, sb=None: [{"id": "a", "_prog": a, "floors": [{"level": 0, "rooms": _p(a)}], "share_pct": sa},  # noqa: E731
                                          {"id": "b", "_prog": b, "floors": [{"level": 0, "rooms": _p(b)}], "share_pct": sb}]
    add(make_case(E, "TWIN", 50, 60, "twin", ["2BHK"], twin_units=tw("2BHK", "2BHK", 30, 30), tag="share-sum-60",
                  expected=("EXPECTED_INVALID", "shares add up to 60%")))
    add(make_case(E, "TWIN", 50, 60, "twin", ["2BHK"], twin_units=tw("2BHK", "1BHK", 20, None), tag="share-20",
                  expected=("EXPECTED_INVALID", "share below 25% (schema)")))
    add(make_case(E, "TWIN", 50, 60, "twin", ["2BHK"], twin_units=[{"id": "a", "_prog": "2BHK",
                  "floors": [{"level": 0, "rooms": _p("2BHK")}]}], tag="one-unit",
                  expected=("EXPECTED_INVALID", "a twin needs homes A and B")))
    add(make_case(E, "TWIN", 50, 60, "independent", ["2BHK"], twin_units=tw("2BHK", "1BHK"), tag="units-not-twin"))
    # ---- unknown Vastu profile, focus on a room not asked for
    add(make_case(E, "VASTU", 30, 40, tag="bad-profile", patch={"preferences": {"vastu_profile": "vastu-unknown"}},
                  expected=("EXPECTED_INVALID", "unknown Vastu profile")))
    add(make_case(E, "VASTU", 30, 40, tag="focus-pooja-absent", vastu="VB",
                  patch={"preferences": {"vastu_focus": ["pooja", "staircase"]}}))
    # ---- tight but plausible plots
    add(make_case(E, "SMALL", 20, 20, floors=["1BHK"], tag="tiny-1bhk"))
    add(make_case(E, "SMALL", 20, 20, floors=["3BHK+PSS"], tag="tiny-3bhk"))
    add(make_case(E, "SMALL", 80, 60, floors=["1BHK"], tag="huge-1bhk"))
    add(make_case(E, "SMALL", 13, 40, floors=["1BHK"], tag="13ft", expected=("EXPECTED_INVALID", "footprint side < 4 m")))
    return out


def _p(pid):
    from .house_programs import program
    return program(pid)
