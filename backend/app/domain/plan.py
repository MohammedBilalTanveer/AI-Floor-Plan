"""Canonical geometric plan model.

Every renderer (SVG, PDF, DXF) and every validator consumes this model and
nothing else. All coordinates are world-frame millimetres (x east, y north,
origin at the plot's south-west corner).

Dimension convention
--------------------
* ``RoomGeometry.rect`` is the room *cell*: its edges lie on the outer face of
  exterior walls and on the centre-line of interior walls.
* ``RoomGeometry.clear`` is the internal clear rectangle (cell minus the wall
  material on each side). Room dimensions and areas shown to users are clear
  internal dimensions.
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.footprint import FootprintSpec
from app.domain.geometry import Rect
from app.domain.orientation import Direction, Zone
from app.domain.units import Unit

PLAN_SCHEMA_VERSION = "1.0"

DIMENSION_CONVENTION = (
    "Room dimensions are clear internal dimensions (finished wall face to wall face, "
    "excluding plaster tolerances). Exterior walls sit inside the building footprint; "
    "interior walls are centred on room boundaries."
)


class WallSpec(BaseModel):
    """Wall thicknesses and the heights every view uses (the 2D sheets, the 3D model and its export)."""
    exterior_mm: float = 230.0
    interior_mm: float = 115.0
    party_mm: float = 230.0  # wall shared with a neighbouring dwelling
    floor_to_floor_mm: float = 3000.0
    slab_mm: float = 150.0  # floor slab thickness, included in floor_to_floor_mm
    door_head_mm: float = 2100.0  # top of doors and open passages, above the finished floor
    plinth_mm: float = 450.0  # ground floor level above the ground outside


class RoomSpecSnapshot(BaseModel):
    """The requirement a room was generated against (kept for re-validation)."""

    min_short_mm: float
    requested_min_width_mm: float | None = None
    min_long_mm: float
    min_area_m2: float
    target_area_m2: float
    max_aspect: float
    exterior: Literal["hard", "soft", "none"]
    required: bool = True
    priority: Literal["high", "medium", "low"] = "medium"


class CounterPlacement(BaseModel):
    rect: Rect
    side: Literal["left", "right", "bottom", "top"]


class RoomGeometry(BaseModel):
    id: str
    type: str
    name: str
    level: int
    rect: Rect
    clear: Rect
    clear_area_m2: float
    attached_to: str | None = None
    is_master: bool = False
    exterior_sides: list[Direction] = Field(default_factory=list)
    zone: Zone = "C"
    is_open: bool = False
    provenance: Literal["user", "inferred"] = "user"
    spec: RoomSpecSnapshot
    unit: str | None = None  # dwelling the room belongs to; None = the one home
    above: str | None = None  # a void: the room on the floor below that it is open to
    counter: CounterPlacement | None = None
    open_kitchen: bool = False  # the kitchen is a counter in this room (an open kitchen)


class WallSegment(BaseModel):
    id: str
    kind: Literal["exterior", "interior", "party", "retaining", "corridor"]
    orientation: Literal["h", "v"]
    line: float  # y for horizontal walls, x for vertical walls (reference line)
    start: float  # along-axis start of the room boundary this wall serves
    end: float
    thickness: float
    rect: Rect  # solid wall material
    rooms: list[str]
    exterior_direction: Direction | None = None


class Opening(BaseModel):
    id: str
    kind: Literal["main_door", "side_door", "door", "opening", "window", "ventilator"]
    wall_id: str
    orientation: Literal["h", "v"]
    rooms: list[str]  # [room] for exterior openings, [a, b] for interior
    center: tuple[float, float]  # on the wall reference line
    width: float
    swing_room: str | None = None
    hinge: Literal["start", "end"] | None = None
    swing_sign: Literal[-1, 1] | None = None  # +1 => toward +y (h wall) / +x (v wall)
    sill_mm: float | None = None
    head_mm: float | None = None


class StairGeometry(BaseModel):
    room_id: str
    rect: Rect  # clear stair well
    stair_type: Literal["dog_leg"] = "dog_leg"
    axis: Literal["x", "y"]  # direction of travel of the flights
    flight_width: float
    landing_depth: float
    risers: int
    riser_mm: float
    tread_mm: float
    treads_per_flight: int
    start_end: Literal["low", "high"]  # flight 1 starts at low or high end of axis
    first_flight_side: Literal["low", "high"]  # which half of the cross-axis flight 1 occupies
    connects: list[int]
    goes_up: bool
    goes_down: bool


class AccessEdge(BaseModel):
    a: str
    b: str
    opening_id: str


class Gate(BaseModel):
    """The plot gate in front of an open stilt floor (no entrance lobby): cars and people come in through it, and
    the staircase opens straight off the parking behind it. It is the building's main entrance for Vastu."""
    side: Direction  # the road side it stands on
    start: tuple[float, float]  # its two ends, on the footprint's road edge
    end: tuple[float, float]
    entry: tuple[float, float]  # where people walk in (the wicket): the point graded as the main entrance


class FloorPlan(BaseModel):
    level: int
    name: str
    rooms: list[RoomGeometry]
    walls: list[WallSegment] = Field(default_factory=list)
    openings: list[Opening] = Field(default_factory=list)
    stair: StairGeometry | None = None
    extra_stairs: list[StairGeometry] = Field(default_factory=list)  # one per home on twin floors
    access: list[AccessEdge] = Field(default_factory=list)
    entrance_room_id: str | None = None
    repeats: int = 1  # identical storeys this sheet stands for (an apartment's typical floor)
    # a car lift's platform (basement parking): in the ground-floor parking, and the same place in the basement
    car_lift: Rect | None = None
    gate: Gate | None = None  # an open stilt floor's plot gate (see Gate)

    def room(self, room_id: str) -> RoomGeometry | None:
        return next((r for r in self.rooms if r.id == room_id), None)


class PlotGeometry(BaseModel):
    width_x_mm: float
    depth_y_mm: float
    frontage_mm: float
    depth_mm: float
    road_side: Direction
    facing: Direction
    road_sides: list[Direction]
    footprint: Rect
    setbacks_mm: dict[str, float] | None = None
    footprint_provisional: bool = False
    original_unit: Unit
    north_rotation_deg: float = 0.0
    # sides that are not open to the outside and extra entrances; None = four open sides, one road entrance
    context: FootprintSpec | None = None
    # irregular plots: the plot's corners (world mm); None = the rectangle 0..width_x x 0..depth_y
    outline_mm: list[tuple[float, float]] | None = None
    # a house that follows an irregular plot (L, T, U, Z): the parts of the footprint rectangle off the plot (world mm)
    footprint_cuts: list[Rect] = Field(default_factory=list)

    @property
    def rect(self) -> Rect:
        return Rect(x=0, y=0, w=self.width_x_mm, h=self.depth_y_mm)

    @property
    def built_area_mm2(self) -> float:
        """The house's own footprint area: its rectangle less the parts cut out of it."""
        return self.footprint.area - sum(c.area for c in self.footprint_cuts)

    def footprint_ring(self) -> list[tuple[float, float]]:
        """The house's outline (world mm, closed): the footprint rectangle, or its L / T / U / Z shape."""
        fp = self.footprint
        if not self.footprint_cuts:
            return [(fp.x, fp.y), (fp.x1, fp.y), (fp.x1, fp.y1), (fp.x, fp.y1), (fp.x, fp.y)]
        from shapely.geometry import box

        shape = box(fp.x, fp.y, fp.x1, fp.y1)
        for c in self.footprint_cuts:
            shape = shape.difference(box(c.x, c.y, c.x1, c.y1))
        poly = max(getattr(shape, "geoms", [shape]), key=lambda g: g.area)
        return [(round(x, 1), round(y, 1)) for x, y in poly.exterior.coords]

    def footprint_spec(self, level: int = 0) -> FootprintSpec:
        spec = self.context or FootprintSpec.default(self.road_side)
        if level < 0:  # below ground every side is against earth
            spec = spec.model_copy(update={"sides": {d: "retaining" for d in ("north", "south", "east", "west")}})
        return spec


class GeneratorInfo(BaseModel):
    name: str = "slicing-cpsat"
    version: str = "1.0.0"
    family: str = ""
    tree_signatures: dict[int, str] = Field(default_factory=dict)
    mirrored: bool = False
    seed: int = 7
    solver: dict[int, dict] = Field(default_factory=dict)


class ApartmentFlat(BaseModel):
    unit: str  # "Flat 1"
    row: Literal["front", "rear", "side"]  # road side of the corridor, behind it, or beside the core (two a floor)
    carpet_m2: float  # the flat's rooms, clear of walls
    bedrooms: int


class ApartmentSummary(BaseModel):
    """Area statement of an apartment building (concept figures)."""
    storeys: int  # including the stilt floor
    typical_floors: int
    flats_per_floor: int
    total_flats: int
    lifts: int
    stairs: int
    plate_m2: float  # built-up area of one floor (the footprint)
    common_m2: float  # corridor and core on a typical floor
    flats: list[ApartmentFlat]
    total_carpet_m2: float
    efficiency: float  # flats' carpet area / floor plate


class BuildingPlan(BaseModel):
    id: str
    schema_version: str = PLAN_SCHEMA_VERSION
    created_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    title: str = "Concept floor plan"
    house_type: str = "independent"  # duplex, triplex, ... (labels on the sheet)
    plot: PlotGeometry
    wall_spec: WallSpec = Field(default_factory=WallSpec)
    floors: list[FloorPlan]
    display_unit: Unit
    dimension_convention: str = DIMENSION_CONVENTION
    generator: GeneratorInfo = Field(default_factory=GeneratorInfo)
    requirements_fingerprint: str = ""
    assumptions: list[str] = Field(default_factory=list)
    rule_versions: dict[str, str] = Field(default_factory=dict)
    preferences: dict = Field(default_factory=dict)
    required_rooms: dict[int, list[str]] = Field(default_factory=dict)
    apartment: ApartmentSummary | None = None

    def floor(self, level: int) -> FloorPlan | None:
        return next((f for f in self.floors if f.level == level), None)
