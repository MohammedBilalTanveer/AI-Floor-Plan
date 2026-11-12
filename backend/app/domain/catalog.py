"""Room type catalogue with *configurable design defaults*.

These numbers are concept-design defaults chosen to produce usable rooms.
They are NOT a jurisdictional rule pack and the application never claims
regulatory compliance from them. All clear (internal) dimensions, in mm/m2.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

RoomType = Literal[
    "living",
    "dining",
    "kitchen",
    "bedroom",
    "bathroom",
    "staircase",
    "parking",
    "pooja",
    "utility",
    "study",
    "store",
    "family_lounge",
    "lobby",
    "passage",
    "terrace",
    "lift",
    "void",
    "shaft",
]

USER_ROOM_TYPES: tuple[str, ...] = (
    "living",
    "dining",
    "kitchen",
    "bedroom",
    "bathroom",
    "staircase",
    "parking",
    "pooja",
    "utility",
    "study",
    "store",
    "family_lounge",
)

ExteriorNeed = Literal["hard", "soft", "none"]
Category = Literal["habitable", "service", "wet", "circulation", "open"]


@dataclass(frozen=True)
class RoomTypeSpec:
    type: str
    label: str
    category: Category
    min_short_mm: float
    min_long_mm: float
    min_area_m2: float
    target_area_m2: float
    max_aspect: float
    exterior: ExteriorNeed
    door_width_mm: float
    is_hub: bool = False
    # cost multipliers used by the sizing objective
    under_weight: float = 2.0
    over_weight: float = 1.0
    privacy_rank: int = 3


CATALOG: dict[str, RoomTypeSpec] = {
    "living": RoomTypeSpec("living", "Living Room", "habitable", 3000, 3300, 12.0, 16.0, 2.0, "soft", 1200, True, 3.0, 0.25, 0),
    "dining": RoomTypeSpec("dining", "Dining", "habitable", 2400, 2700, 7.5, 10.0, 2.3, "soft", 1200, True, 2.5, 0.35, 1),
    "family_lounge": RoomTypeSpec("family_lounge", "Family Lounge", "habitable", 2700, 3000, 9.0, 12.0, 2.3, "soft", 1200, True, 2.5, 0.35, 1),
    "lobby": RoomTypeSpec("lobby", "Lobby", "circulation", 1200, 1500, 2.0, 4.0, 4.0, "none", 1000, True, 1.0, 1.2, 1),
    "passage": RoomTypeSpec("passage", "Passage", "circulation", 1000, 1000, 1.0, 2.5, 12.0, "none", 1000, True, 0.5, 3.0, 2),
    "kitchen": RoomTypeSpec("kitchen", "Kitchen", "service", 1800, 2400, 5.0, 8.0, 2.3, "soft", 900, False, 2.5, 0.9, 2),
    "bedroom": RoomTypeSpec("bedroom", "Bedroom", "habitable", 2700, 3000, 9.5, 11.5, 1.8, "hard", 900, False, 3.0, 0.6, 4),
    # long toilet-baths (about 4 x 10 ft: WC + shower zones) are common, so up to 3:1 is allowed;
    # the solver still prefers squarer baths when space permits
    "bathroom": RoomTypeSpec("bathroom", "Bathroom", "wet", 1200, 1800, 2.8, 3.6, 3.0, "soft", 750, False, 2.0, 2.5, 3),
    # long enough for a floor landing at its foot, two flights of eight 250 mm treads and the turning landing
    "staircase": RoomTypeSpec("staircase", "Staircase", "circulation", 2000, 3800, 7.6, 8.5, 2.2, "none", 1000, False, 2.0, 3.0, 1),
    "parking": RoomTypeSpec("parking", "Car Parking", "open", 2700, 5000, 13.5, 15.0, 2.6, "none", 2400, False, 2.0, 1.5, 0),
    "pooja": RoomTypeSpec("pooja", "Pooja", "service", 1200, 1200, 1.5, 2.5, 2.2, "none", 750, False, 1.5, 2.0, 2),
    "utility": RoomTypeSpec("utility", "Utility", "service", 1200, 1500, 2.0, 3.0, 2.6, "soft", 750, False, 1.5, 2.0, 2),
    "study": RoomTypeSpec("study", "Study", "habitable", 2400, 2700, 7.0, 9.0, 1.8, "hard", 900, False, 2.5, 0.8, 3),
    "store": RoomTypeSpec("store", "Store", "service", 1200, 1500, 2.0, 3.0, 2.6, "none", 750, False, 1.5, 2.0, 2),
    "terrace": RoomTypeSpec("terrace", "Open Terrace", "open", 1200, 1200, 1.5, 6.0, 30.0, "none", 900, False, 0.3, 0.05, 5),
    # a small home lift (about 1.5 x 1.5 m inside the shaft), always beside the staircase
    "lift": RoomTypeSpec("lift", "Lift", "circulation", 1500, 1500, 2.25, 2.6, 2.0, "none", 900, False, 2.0, 3.0, 1),
    # the open space over a double-height room (no floor; same outline as the room below)
    "void": RoomTypeSpec("void", "Void", "open", 1200, 1200, 2.0, 12.0, 6.0, "none", 900, False, 0.3, 0.3, 5),
    # services duct in an apartment core (pipes, cables): no door, no floor area to use
    "shaft": RoomTypeSpec("shaft", "Duct", "service", 500, 500, 0.25, 6.0, 20.0, "none", 600, False, 0.3, 0.3, 5),
}

HUB_TYPES = frozenset(t for t, s in CATALOG.items() if s.is_hub)

# Which rooms a room may be entered from (first = preferred).
# a stilt floor's open areas (ids start with this); kept for storage, they open off the lobby, the stairs or each other
STILT_OPEN_PREFIX = "f0_park"
STILT_STORAGE_FROM = ("lobby", "staircase", "store")


BASEMENT_PREFIX = "f-1_"  # ids of a basement's rooms
BASEMENT_PARKING_ID = "f-1_park1"
BASEMENT_PARKING_FROM = ("lobby", "staircase", "passage", "family_lounge", "living", "dining")
CAR_LIFT_MM = (2800.0, 5800.0)  # a car lift's platform with its guides (across, along the car)


def access_from(room_type: str, room_id: str) -> tuple[str, ...]:
    """The room types ``room_type`` may be entered from (first = preferred)."""
    if room_type == "store" and room_id.startswith(STILT_OPEN_PREFIX):
        return STILT_STORAGE_FROM
    if room_type == "parking" and room_id.startswith(BASEMENT_PREFIX):
        return BASEMENT_PARKING_FROM
    if room_type == "lobby" and room_id.startswith(BASEMENT_PREFIX):
        return (*ACCESS_FROM["lobby"], "parking")  # a basement's hall may open off its parking
    return ACCESS_FROM.get(room_type, ())


ACCESS_FROM: dict[str, tuple[str, ...]] = {
    "bedroom": ("passage", "lobby", "family_lounge", "dining", "living"),
    "bathroom": ("passage", "lobby", "family_lounge", "living", "dining"),
    "kitchen": ("dining", "passage", "living", "lobby", "family_lounge"),
    "utility": ("kitchen", "passage", "dining"),
    "store": ("kitchen", "passage", "dining", "lobby"),
    "staircase": ("living", "dining", "lobby", "passage", "family_lounge"),
    "pooja": ("living", "dining", "passage", "lobby", "family_lounge"),
    "study": ("passage", "lobby", "family_lounge", "living", "dining"),
    "terrace": ("family_lounge", "lobby", "passage", "dining", "living"),
    "dining": ("living", "passage", "lobby", "family_lounge"),
    "family_lounge": ("lobby", "passage", "dining", "living"),
    "passage": ("living", "dining", "lobby", "family_lounge"),
    "lobby": ("living", "dining", "passage", "family_lounge"),
    "living": ("dining", "passage", "lobby", "family_lounge"),
    # a lift's doors open onto a hall (the stair lobby, a passage, the living room), never into the staircase
    "lift": ("lobby", "passage", "family_lounge", "dining", "living"),
}

# Hub-to-hub links are wide openings (no door leaf).
OPEN_LINK_TYPES = frozenset({"living", "dining", "family_lounge", "lobby", "passage", "staircase"})

PRIORITY_WEIGHT = {"high": 1.6, "medium": 1.0, "low": 0.6}

# Circulation must not swallow floor area: an upper floor with a single bedroom once came out with a 50 m2
# "lobby", because every square metre of the footprint has to belong to some room. Lobbies are capped, and
# passages kept corridor-width; spare space goes to open terraces or living rooms instead.
PASSAGE_MAX_WIDTH_MM = 1500.0
# a bathroom never needs more than this (about 86 sq ft); upstairs spare space goes to terraces instead
BATH_CAP_M2 = 8.0


def lobby_cap_m2(footprint_m2: float) -> float:
    return max(8.0, 0.06 * footprint_m2)
