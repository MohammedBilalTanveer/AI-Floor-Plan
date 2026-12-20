"""Requirement contracts: raw input (form / parsed prompt) and normalized output.

Raw input values are expressed in the user's unit. Normalized values are mm / m2.
Fields are optional on input so that missing essentials can be detected and
asked about instead of being invented.
"""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.domain.catalog import USER_ROOM_TYPES
from app.domain.findings import Finding
from app.domain.house_types import MAX_STOREYS, FloorUse, HouseType
from app.domain.orientation import Direction
from app.domain.plan import RoomSpecSnapshot, WallSpec
from app.domain.units import Unit

# parsed_prompt = read by an AI (or the offline parser when no AI ran);
# parsed_rules = left empty by the AI and filled by the offline parser
ProvenanceSource = Literal["user_form", "parsed_prompt", "parsed_rules", "inferred", "default", "confirmed"]
Priority = Literal["high", "medium", "low"]
Level3 = Literal["low", "medium", "high"]
# Vastu placements a user may mark as the ones that matter most to them (the profile's rule targets)
VastuFocus = Literal["main_entrance", "kitchen", "master_bedroom", "staircase", "pooja", "living"]


class Setbacks(BaseModel):
    model_config = ConfigDict(extra="forbid")
    front: float = Field(0, ge=0, le=200)
    rear: float = Field(0, ge=0, le=200)
    left: float = Field(0, ge=0, le=200)
    right: float = Field(0, ge=0, le=200)


class PlotInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    width: float | None = Field(None, gt=0, le=2000, description="Frontage along the primary road")
    length: float | None = Field(None, gt=0, le=2000, description="Depth away from the primary road")
    unit: Unit | None = None
    shape: Literal["rectangle", "irregular"] = "rectangle"
    # irregular plots: corner points in the user's unit, x along the road frontage, y away from the road
    outline: list[tuple[float, float]] | None = Field(None, min_length=3, max_length=16)
    facing: Direction | None = None
    road_sides: list[Direction] = Field(default_factory=list, max_length=4)
    stated_area: float | None = Field(None, gt=0, description="Plot area as stated by the user, in unit^2")
    setbacks: Setbacks | None = None
    setbacks_known: bool = False

    @field_validator("road_sides")
    @classmethod
    def _dedupe(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(v))


RoomTypeIn = Literal[
    "living", "dining", "kitchen", "bedroom", "bathroom", "staircase", "parking",
    "pooja", "utility", "study", "store", "family_lounge",
]
assert set(RoomTypeIn.__args__) == set(USER_ROOM_TYPES)  # type: ignore[attr-defined]


class RoomRequirement(BaseModel):
    model_config = ConfigDict(extra="forbid")
    type: RoomTypeIn
    count: int = Field(1, ge=1, le=8)
    attached_bathroom: bool = False
    is_master: bool = False
    target_area: float | None = Field(None, gt=0, le=2000, description="Target clear area in unit^2")
    min_width: float | None = Field(None, gt=0, le=100, description="Minimum clear width in unit")
    priority: Priority = "medium"
    required: bool = True
    label: str | None = Field(None, max_length=40)
    double_height: bool = False  # open to the floor above (living rooms, lounges)
    open_kitchen: bool = False  # a kitchen: an open kitchen, a counter in the floor's living room (no room of its own)


class FloorRequirements(BaseModel):
    model_config = ConfigDict(extra="forbid")
    level: int = Field(ge=-1, le=MAX_STOREYS - 1, description="0 = ground, -1 = basement")
    rooms: list[RoomRequirement] = Field(default_factory=list, max_length=30)
    use: FloorUse = "home"  # part of the family home, a stilt parking floor, or a separate flat
    same_as: int | None = Field(None, ge=0, le=MAX_STOREYS - 1, description="Repeat the rooms of this level")


class BuildingRequirements(BaseModel):
    model_config = ConfigDict(extra="forbid")
    floors: int | None = Field(None, ge=1, le=MAX_STOREYS, description="Storeys above ground, incl. a stilt floor")
    building_type: Literal["residential"] = "residential"
    house_type: HouseType = "independent"
    units_per_floor: int | None = Field(None, ge=1, le=12, description="Flats on each floor (flats / apartments)")
    parking: bool | None = None
    parking_required: bool = False
    stair_type: Literal["internal", "external"] = "internal"
    side_entrance: bool | None = None  # corner plots: a side door on the other road (None = yes)
    lift: bool | None = None
    basement: bool = False
    # where the basement is: below ground (a real basement), or at ground level (the ground floor is the parking or
    # storage floor and the home starts on the first floor, as in the classic stilt house)
    basement_level: Literal["below", "ground"] = "below"
    # what the basement is for (parking: cars, reached by a ramp or a car lift below ground)
    basement_use: Literal["parking", "storage"] = "storage"


class ZoneGuidance(BaseModel):
    """One placement of an accepted AI-guided Vastu strategy: a room type and the zones it should lie in (best first).
    Zones only, never coordinates: the deterministic engine decides where the room actually goes."""
    model_config = ConfigDict(extra="forbid")
    room_type: Literal["bedroom", "pooja", "staircase", "bathroom", "living", "dining", "parking", "utility", "study"]
    zones: list[Literal["NW", "N", "NE", "W", "C", "E", "SW", "S", "SE"]] = Field(min_length=1, max_length=3)


DEFAULT_VASTU_PROFILE = "vastu-planwright-priority"


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")
    vastu_enabled: bool = False
    # the default for a new request, whatever the channel (web form, API, parsed prompt): the Planwright priority
    # profile (entrance NE, kitchen SE, master bedroom SW first). A saved request keeps the profile it was stored with.
    vastu_profile: str = Field(DEFAULT_VASTU_PROFILE, max_length=200, pattern=r"^[a-z0-9-]+(\+[a-z_,]*)?(~[a-zA-Z_=.|]*)?$")
    vastu_strength: Literal["low", "balanced", "high"] = "balanced"
    # the Vastu placements that matter most to the user: their rules count double in the grade and the search
    vastu_focus: list[VastuFocus] = Field(default_factory=list, max_length=6)
    # zones from an accepted AI-guided Vastu strategy (services/vastu_recommendations.py); empty for ordinary plans
    vastu_guidance: list[ZoneGuidance] = Field(default_factory=list, max_length=9)
    # a south or west road (the north-east has no road): keep a walkway along the east (south road) or north (west road)
    # side so the main door can stand in the north-east. Where that side's setback is already wide enough it is tried
    # anyway; this asks for the walkway to be kept even where it narrows the house (by SIDE_PATH_RESERVE_MM)
    side_path_entrance: bool = False
    ventilation_priority: Level3 = "medium"
    circulation_priority: Level3 = "medium"
    privacy_priority: Level3 = "medium"


class DwellingProgram(BaseModel):
    """One home of a twin house whose two homes differ (a 2BHK beside a 1BHK): its own rooms, floor by floor.
    Without these, the rooms in ``floors`` are for one home and the other is its mirror image or a repeat."""
    model_config = ConfigDict(extra="forbid")
    id: Literal["a", "b"]
    label: str | None = Field(None, max_length=40)
    floors: list[FloorRequirements] = Field(default_factory=list, max_length=MAX_STOREYS + 1)
    # this home's share of the frontage, %; None: searched (an even split and one in proportion to the rooms)
    share_pct: float | None = Field(None, ge=25, le=75)


class RequirementsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")
    project_name: str | None = Field(None, max_length=80)
    plot: PlotInput = Field(default_factory=PlotInput)
    building: BuildingRequirements = Field(default_factory=BuildingRequirements)
    floors: list[FloorRequirements] = Field(default_factory=list, max_length=MAX_STOREYS + 1)
    # twin houses only: the two homes' own programs, when they differ (empty: the legacy one-program twin)
    units: list[DwellingProgram] = Field(default_factory=list, max_length=2)
    preferences: Preferences = Field(default_factory=Preferences)
    provenance: dict[str, ProvenanceSource] = Field(default_factory=dict)
    confirmed_assumptions: list[str] = Field(default_factory=list, max_length=50)


# ---------------------------------------------------------------- normalized


class RoomInstance(BaseModel):
    id: str
    type: str
    name: str
    level: int
    spec: RoomSpecSnapshot
    attached_to: str | None = None
    is_master: bool = False
    provenance: Literal["user", "inferred"] = "user"
    unit: str | None = None  # dwelling the room belongs to; None = the one home
    double_height: bool = False  # open to the floor above (a void is planned there)
    above: str | None = None  # a void: the room on the floor below it opens onto
    open_kitchen: bool = False  # a kitchen asked for as an open kitchen; a hall with that kitchen as a counter in it
    # an open-kitchen hall: the hall and the kitchen as asked, put back when the open kitchen does not fit the plot
    closed_as: list["RoomInstance"] | None = None


class NormalizedFloor(BaseModel):
    level: int
    rooms: list[RoomInstance]
    use: Literal["home", "parking", "flat", "basement"] = "home"  # "parking": a stilt floor


class NormalizedUnit(BaseModel):
    """A twin home's own normalized program (``RequirementsInput.units``): its floors, rooms and frontage share."""
    id: Literal["a", "b"]
    label: str
    floors: list[NormalizedFloor]
    share_pct: float | None = None


class Assumption(BaseModel):
    id: str
    message: str
    field: str | None = None
    requires_confirmation: bool = False
    confirmed: bool = False


class ClarificationQuestion(BaseModel):
    id: str
    field: str
    question: str
    kind: Literal["missing", "conflict", "confirm"]
    options: list[str] | None = None


class ApartmentSpec(BaseModel):
    storeys: int  # including the stilt floor
    flats_per_floor: int
    lifts: int
    stairs: int


class NormalizedRequirements(BaseModel):
    project_name: str
    house_type: HouseType = "independent"
    unit: Unit
    frontage_mm: float
    depth_mm: float
    road_side: Direction
    facing: Direction
    road_sides: list[Direction]
    side_entrances: list[Direction] = Field(default_factory=list)  # roads that get a side door
    setbacks_mm: dict[str, float] | None
    footprint_provisional: bool
    plot_outline_mm: list[tuple[float, float]] | None = None  # irregular plots: corners, plot frame, mm
    # irregular plots: parts of the house's outer rectangle (the setbacks above) outside the plot, (x, y, w, h) in the
    # plot frame, mm: the house follows an L, T, U or Z plot instead of leaving its corners empty
    footprint_cuts_mm: list[tuple[float, float, float, float]] = Field(default_factory=list)
    # ... and the largest single rectangle as setbacks, the fallback when no layout fits the shape
    rect_setbacks_mm: dict[str, float] | None = None
    floors: list[NormalizedFloor]
    preferences: Preferences
    wall_spec: WallSpec = Field(default_factory=WallSpec)
    provenance: dict[str, ProvenanceSource] = Field(default_factory=dict)
    assumptions: list[Assumption] = Field(default_factory=list)
    stated_area_m2: float | None = None
    apartment: ApartmentSpec | None = None  # an apartment building: the floors are the stilt floor and one flat
    # a twin house whose homes differ: each home's own program (the floors above are home A's); empty otherwise
    units: list[NormalizedUnit] = Field(default_factory=list)
    basement_parking: bool = False  # cars park in the basement, reached by a car lift from the ground-floor parking

    def fingerprint(self) -> str:
        import hashlib

        skip = {"provenance", "assumptions"} | (set() if self.units else {"units"})  # (unchanged without twin homes)
        return hashlib.sha256(self.model_dump_json(exclude=skip).encode()).hexdigest()[:16]


class RequirementsValidation(BaseModel):
    status: Literal["ok", "needs_clarification", "invalid"]
    normalized: NormalizedRequirements | None = None
    findings: list[Finding] = Field(default_factory=list)
    questions: list[ClarificationQuestion] = Field(default_factory=list)
    assumptions: list[Assumption] = Field(default_factory=list)
