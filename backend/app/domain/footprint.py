"""What lies beyond each side of the building footprint, and where people come in.

Today's houses have four sides open to the outside and one main entrance on the road. Later house types
change that, and the planner reads it all from here instead of growing special cases:

* a twin house shares one side with its neighbour: a **party** wall (no windows, no doors);
* a basement is against earth: a **retaining** wall (no windows, no doors);
* a flat in an apartment building meets the common **corridor** on one side: its front door, no windows;
* a corner plot can add a **secondary** entrance on the side road;
* flats on one floor each need their own entrance (``unit``).

Rooms belong to a dwelling ``unit`` (``None`` = the one home). Walls between rooms of different units are
party walls, and no door is ever placed through one.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.domain.orientation import Direction

SideKind = Literal["open", "party", "retaining", "corridor"]
HOME = "home"  # the unit of a single-dwelling house
COMMON = "common"  # shared parts of a building with several homes (stairs, lift, common lobby)
CIRCULATION = ("lobby", "passage")


def may_enter(frm_unit: str | None, frm_type: str, to_unit: str | None, to_type: str, hub_types,
              landing_entry: bool = False) -> bool:
    """Whether a door may lead from one room to another: within one home, or a home's front door from a
    common lobby / passage into the home's hall. Never between two homes, never from a home into the
    common parts (the stairs are reached through the common lobby). ``landing_entry``: a floor whose homes open
    straight off the shared staircase's landing (no stair lobby: a narrow plot, see ``landing_entry``)."""
    a, b = unit_of(frm_unit), unit_of(to_unit)
    if a == b:
        return True
    circulation = CIRCULATION + ("staircase",) if landing_entry else CIRCULATION
    return a == COMMON and frm_type in circulation and b != COMMON and to_type in hub_types


def landing_entry(rooms) -> bool:
    """A floor whose shared staircase has no common lobby beside it: the homes' front doors open off the stair landing
    (the narrow-plot fallback; every other floor of separate homes has its stair lobby)."""
    return (any(r.type == "staircase" and unit_of(r.unit) == COMMON for r in rooms)
            and not any(r.type == "lobby" and unit_of(r.unit) == COMMON for r in rooms))


# which of a home's halls its one front door (off a common lobby) opens into, most preferred first: the living room,
# or a foyer passage leading to it when nothing better meets the lobby
FRONT_DOOR_HALLS: tuple[str, ...] = ("living", "family_lounge", "lobby", "dining", "passage")


def front_door_rank(room_type: str) -> int:
    return FRONT_DOOR_HALLS.index(room_type) if room_type in FRONT_DOOR_HALLS else len(FRONT_DOOR_HALLS)


VERTICAL_TYPES: tuple[str, ...] = ("staircase", "lift")  # rooms that stack at the same position on every floor


def unit_of(unit: str | None) -> str:
    return unit or HOME


SIDE_PATH_MIN_MM = 900.0  # the narrowest walkway that reaches a side door


class Entrance(BaseModel):
    direction: Direction
    role: Literal["main", "secondary"] = "main"
    unit: str = HOME
    # "side_path": the door is on a side away from the road, reached by a walkway along that side's setback (at least
    # SIDE_PATH_MIN_MM wide) from the road gate (a Vastu entrance on a south or west plot)
    via: Literal["road", "side_path"] = "road"


class FootprintSpec(BaseModel):
    """Side kinds by world direction (sides not listed are open) and the entrances, main one first."""
    sides: dict[Direction, SideKind] = Field(default_factory=dict)
    entrances: list[Entrance] = Field(default_factory=list, min_length=1)

    @classmethod
    def default(cls, road_side: Direction) -> FootprintSpec:
        return cls(entrances=[Entrance(direction=road_side)])

    def kind(self, direction: str | None) -> SideKind:
        return self.sides.get(direction, "open") if direction else "open"  # type: ignore[call-overload]

    def is_default_for(self, road_side: Direction) -> bool:
        return self == FootprintSpec.default(road_side)
