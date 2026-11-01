"""Layout-quality measurements of a finished plan: where the floor area goes, how well the circulation
earns its space, how usable the rooms are, how the entrance and the staircase work.

These are *measurements*, computed by ``app.planning.metrics`` from the canonical plan alone. They feed the
candidate score and are shown with each option, so a ranking can always be explained. They do not change
the plan and they are not a compliance check.

Area vocabulary (all m2; every enclosed room's clear internal area belongs to exactly one bucket):
  gross        the building footprint of the floor
  net          clear internal area of the enclosed rooms (walls are not part of it)
  habitable    living, dining, bedrooms, study, family lounge
  service      kitchen, bathrooms, utility, store, pooja
  circulation  passages and lobbies
  core         staircase, lift, duct
  open         parking, terrace (no walls of their own; reported beside net, not inside it)
  walls        wall material (the cells' area minus their clear area)
``residual`` is a *view* over net, not a bucket: circulation beyond what its function justifies, plus the
area of rooms whose proportions are poor.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


class FloorAreas(BaseModel):
    level: int
    name: str
    gross_m2: float
    net_m2: float
    open_m2: float
    walls_m2: float
    habitable_m2: float
    service_m2: float
    circulation_m2: float
    core_m2: float
    required_m2: float  # required habitable + service rooms (circulation and core are counted in their own buckets)
    residual_m2: float
    required_efficiency: float  # required_m2 / net_m2 (0..1)
    circulation_ratio: float  # circulation_m2 / net_m2 (0..1)


Purpose = Literal["entrance", "stair landing", "shared access", "private zone", "single destination", "dead end"]


class PassageInfo(BaseModel):
    """One circulation space (a passage or lobby) and what it is for."""
    room_id: str
    name: str
    level: int
    kind: Literal["passage", "lobby"]
    length_m: float
    width_m: float
    area_m2: float
    connections: int  # doors / openings on it
    rooms_served: int  # rooms (not circulation) reached through it
    purpose: Purpose
    justified: float = Field(ge=0.0, le=1.0)  # share of its area its function justifies
    allowed_m2: float  # the area a space serving that many rooms can reasonably take
    unjustified_m2: float


class CirculationMetrics(BaseModel):
    passage_area_m2: float
    passage_length_m: float
    passage_ratio: float  # passage + lobby area / net area
    unjustified_m2: float
    unjustified_ratio: float
    redundant_segments: int  # circulation that serves one room or none
    dead_ends: int
    average_depth: float  # doors from the entrance (or the staircase upstairs), over reachable rooms
    max_depth: int
    unreachable_rooms: list[str] = Field(default_factory=list)
    # rooms reached only by walking through a bedroom or bathroom that is not theirs (an attached bath, a
    # bedroom's own terrace and the like do not count)
    through_private: list[str] = Field(default_factory=list)
    extra_connections: int  # doors beyond a spanning tree: alternative routes
    segments: list[PassageInfo] = Field(default_factory=list)


class RoomQuality(BaseModel):
    room_id: str
    name: str
    level: int
    type: str
    short_m: float
    long_m: float
    proportion: float  # 0..1, 1 = square-ish
    comfort: float  # 0..1: width for the furniture the room is used for (0.5 at the minimum, 1 at the preferred width)
    # its defining furniture (bed, sofa, table, counter ...) fits clear of the door swings; None: no such furniture
    furniture_fits: bool | None = None
    flags: list[str] = Field(default_factory=list)


class EntranceMetrics(BaseModel):
    room_type: str | None
    via_lobby: bool
    lobby_area_m2: float
    doors_to_stair: int | None  # doors between the entrance and the staircase (None: no staircase, or not reachable)
    walk_to_stair_m: float | None = None  # from the main door to the staircase's opening, along the plan's axes
    score: float  # 0..100


class StairMetrics(BaseModel):
    level: int
    risers: int
    riser_mm: float
    tread_mm: float
    stride_mm: float  # 2 x riser + tread: 600..650 is a comfortable step
    flight_width_mm: float
    landing_mm: float
    score: float  # 0..100


class Deficiency(BaseModel):
    code: str
    severity: Literal["major", "minor"]
    message: str
    level: int | None = None


class LayoutMetrics(BaseModel):
    floors: list[FloorAreas]
    total: FloorAreas  # all floors together (ratios recomputed from the sums)
    circulation: CirculationMetrics
    rooms: list[RoomQuality]
    proportion_quality: float  # 0..100, area-weighted
    usability: float  # 0..100, area-weighted comfort
    entrance: EntranceMetrics | None = None
    stairs: list[StairMetrics] = Field(default_factory=list)
    stairs_aligned: bool = True
    apartment: bool = False  # an apartment building: its shared corridor and core are the design, not excess
    deficiencies: list[Deficiency] = Field(default_factory=list)

    @property
    def major(self) -> list[Deficiency]:
        return [d for d in self.deficiencies if d.severity == "major"]
