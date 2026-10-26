"""House types and building features the requirements can describe, and which of them the planner draws today.

The contract accepts every type so a description is never lost; validation answers the ones that are not
built yet with UNSUPPORTED_FEATURE and a plain "what you can do now" suggestion instead of planning
something else silently.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Literal

HouseType = Literal["independent", "duplex", "triplex", "stilt", "flats_per_floor", "twin", "apartment"]
FloorUse = Literal["home", "parking", "flat"]

MAX_STOREYS = 60  # the contract can describe tall buildings; validation caps what is drawn today
MAX_APARTMENT_STOREYS = 40  # G+39: one typical floor stands for every floor above the stilt floor
MAX_FLATS_PER_FLOOR = 8
STOREY_HEIGHT_M = 3.0  # rough floor-to-floor height for the height rules below
SECOND_STAIR_ABOVE_M = 15.0  # taller buildings get a second (fire escape) staircase
LIFT_FROM_STOREYS = 5  # G+4 and taller always get a lift
FLATS_PER_LIFT = 40


@dataclass(frozen=True)
class HouseTypeInfo:
    label: str
    summary: str
    available: bool
    floors: int | None = None  # storeys implied by the type (duplex = 2, triplex = 3)
    instead: str = ""  # what to do today when the type is not available yet


# House types whose upper floors are entered from a staircase outside the home (a common core with a lobby on
# every floor), not from inside the ground-floor home: only a duplex or triplex (and each half of a twin house,
# itself a duplex) is one home whose floors are joined by an inside staircase.
SEPARATE_ENTRY_TYPES = ("independent", "stilt")


def separate_entry(house_type: str, floors: int | None) -> bool:
    """Whether the floors of this house are reached from a common staircase outside the homes."""
    return house_type in SEPARATE_ENTRY_TYPES and (floors or 1) > 1


HOUSE_TYPES: dict[str, HouseTypeInfo] = {
    "independent": HouseTypeInfo(
        "Independent house", "A standalone house with one main entrance. With more than one floor, the main door "
                             "opens into an entrance lobby with the staircase (and lift), and each floor's home is "
                             "entered from its landing (family or rental floors). For one home over two or three "
                             "floors with an inside staircase, choose a duplex or triplex.", True),
    "duplex": HouseTypeInfo("Duplex", "One home spread over two floors, joined by an inside staircase.", True, floors=2),
    "triplex": HouseTypeInfo("Triplex", "One home spread over three floors, joined by an inside staircase.", True,
                             floors=3),
    "stilt": HouseTypeInfo(
        "Stilt parking + home above", "An open parking floor at ground level with the home on the floors above.", True),
    "flats_per_floor": HouseTypeInfo(
        "Separate flat on each floor", "Each floor is its own flat with its own kitchen and front door "
                                       "(builder floors, rental floors).", True,
        instead="For several flats on one floor, choose an apartment building."),
    "twin": HouseTypeInfo("Twin / semi-detached houses", "Two homes side by side sharing one wall.", True),
    "apartment": HouseTypeInfo(
        "Apartment building", "Several flats on each floor around a common staircase and lift, over stilt parking "
                              "(a concept: one typical floor plan).", True),
}

def apartment_core(storeys: int, flats_per_floor: int, lift: bool | None) -> tuple[int, int, list[str]]:
    """(lifts, stairs, notes) for an apartment building, by its height, as concept rules of thumb."""
    notes = []
    stairs = 2 if storeys * STOREY_HEIGHT_M > SECOND_STAIR_ABOVE_M else 1
    if stairs == 2:
        notes.append("Taller than 15 m: a second staircase is planned as the fire escape.")
    if storeys < LIFT_FROM_STOREYS and not lift:
        return 0, stairs, notes
    flats = flats_per_floor * (storeys - 1)
    lifts = min(4, max(1, math.ceil(flats / FLATS_PER_LIFT), 2 if storeys > 10 else 1))
    if storeys >= LIFT_FROM_STOREYS and lift is False:
        notes.append("A lift is needed from G+4 upwards, so one is planned although it was turned off.")
    notes.append(f"{lifts} lift{'s' if lifts > 1 else ''} for {flats} flats (about one per {FLATS_PER_LIFT} flats, "
                 "and two from G+10).")
    return lifts, stairs, notes


# Building features that can be described but are not drawn yet: id -> (label, what to do today)
FEATURES_COMING: dict[str, tuple[str, str]] = {
    "external_stair": ("Outside staircase", "Use the inside staircase for now."),
}
