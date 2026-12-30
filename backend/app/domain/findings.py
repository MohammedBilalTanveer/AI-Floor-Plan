"""Validation, preference and scoring result models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

from app.domain.metrics import LayoutMetrics
from app.domain.plan import BuildingPlan

Severity = Literal["pass", "info", "warning", "fail", "unverified"]
Category = Literal[
    "site",
    "geometry",
    "dimensions",
    "circulation",
    "openings",
    "daylight",
    "multi_floor",
    "program",
    "assumption",
    "professional",
]


class Finding(BaseModel):
    code: str
    severity: Severity
    category: Category
    message: str
    object_ids: list[str] = Field(default_factory=list)
    level: int | None = None
    suggestion: str | None = None


class ValidationReport(BaseModel):
    valid: bool
    validator_version: str
    checked_at: str = Field(default_factory=lambda: datetime.now(timezone.utc).isoformat())
    findings: list[Finding]

    @property
    def failures(self) -> list[Finding]:
        return [f for f in self.findings if f.severity == "fail"]

    def counts(self) -> dict[str, int]:
        out: dict[str, int] = {}
        for f in self.findings:
            out[f.severity] = out.get(f.severity, 0) + 1
        return out


VastuResult = Literal["met", "partly_met", "not_met", "not_evaluated"]


class VastuOutcome(BaseModel):
    rule_id: str
    title: str
    room_ids: list[str]
    level: int | None
    outcome: VastuResult
    preferred_zones: list[str]
    acceptable_zones: list[str] = Field(default_factory=list)
    avoid_zones: list[str] = Field(default_factory=list)
    actual_zone: str | None = None
    weight: float
    explanation: str
    # -1..1 credit behind the outcome (negative in an avoided zone), share (%) of the room inside its preferred zones, and the room's name
    credit: float | None = None
    share_pct: float | None = None
    # % of the room inside zones Vastu advises against, and inside acceptable (not preferred) ones: why a room mostly in an
    # acceptable zone can still be graded not met
    avoid_pct: float | None = None
    acceptable_pct: float | None = None
    avoid_hit: list[str] = Field(default_factory=list)  # the avoided zones the room actually overlaps
    room_name: str | None = None
    # a key room not fully in its preferred zone: what stands there instead, in words
    why_not: str | None = None
    # set when the room lost its preferred zone to another key room Vastu also wants there
    conflict: str | None = None


AnchorStatus = Literal["exact", "compromise", "not_met", "infeasible", "not_evaluated"]


class EntranceAnchor(BaseModel):
    """The main door against the exact north-east target, measured on the built geometry (rules/anchors.py). The zone
    and the pada are separate fields: a good pada never makes a door outside the target zone exact."""
    scope: Literal["building_main_door", "plot_gate", "unit_entry_door"] = "building_main_door"
    unit: str | None = None
    level: int = 0
    opening_id: str | None = None
    point_mm: tuple[float, float] | None = None  # the door's centre (world frame) as graded
    target_zone: str = "NE"
    actual_zone: str | None = None
    boundary_side: str | None = None
    pada: int | None = None
    good_pada: bool = False
    accessible_from_road: bool | None = None  # the door's side is a road (or confirmed side-entrance) side
    target_accessible: bool = True  # an accessible side reaches the target zone at all
    accessible_sides: list[str] = Field(default_factory=list)
    general_rule_status: str | None = None  # the active profile's V-ENTRANCE outcome (met / partly_met / not_met)
    status: AnchorStatus = "not_evaluated"
    exact_target_met: bool = False
    reason: str = ""
    # When the target cannot be reached from any road (a south- or west-only plot): how good the door's position is on
    # the frontage it must use. Never turns the status into exact; it only ranks doors on that frontage.
    frontage_fallback: Literal["frontage_preferred", "frontage_acceptable", "frontage_poor"] | None = None
    # The inner threshold from an entrance foyer or lobby into the home, measured separately from the external door.
    # Reported only: it never changes the entrance's status (an inner opening is not an external NE entrance).
    internal_threshold_opening_id: str | None = None
    internal_threshold_zone: str | None = None
    internal_threshold_into: str | None = None
    # (facing-aware entrance rule) the door is graded by the pada it stands in on its own side, each side counted from
    # its own corner, not by whether it reaches the north-east. "ne_zone": the legacy north-east target.
    entrance_rule: Literal["ne_zone", "facing_padas"] = "ne_zone"
    pada_count: int | None = None
    pada_counted_from: str | None = None  # the corner pada 1 starts at (NE, NW, SE or SW)
    pada_class: Literal["preferred", "conditional", "neutral", "avoid"] | None = None
    approved_padas: list[int] = Field(default_factory=list)
    conditional_padas: list[int] = Field(default_factory=list)
    avoid_padas: list[int] = Field(default_factory=list)
    door_padas: list[int] = Field(default_factory=list)  # the padas the door's width spans
    door_within_approved: bool | None = None  # the whole door width inside approved padas
    door_width_mm: float | None = None
    in_ne_zone: bool | None = None  # reported beside the pada grade; never the grade itself under this rule


class RoomAnchor(BaseModel):
    """A kitchen or master bedroom against its exact target zone, from its actual geometry in the frame it is graded in."""
    anchor: Literal["kitchen", "master_bedroom"]
    room_id: str
    room_name: str
    unit: str | None = None
    level: int
    target_zone: str
    secondary_zones: list[str] = Field(default_factory=list)
    centre_zone: str | None = None
    dominant_zone: str | None = None
    target_share_pct: float = 0.0  # share of the room's clear area in the target zone
    secondary_share_pct: float = 0.0
    avoid_share_pct: float = 0.0
    measurement: Literal["room_cell", "worktop"] = "room_cell"
    zone_area_m2: float | None = None
    min_room_area_m2: float | None = None
    min_room_width_mm: float | None = None
    capacity_share_pct: float = 100.0  # the most a room of this size could have in the target zone of this frame
    required_share_pct: float = 50.0  # what counts as exact here: the policy share, or the capacity when smaller
    master_source: Literal["user", "inferred", "not_applicable"] = "not_applicable"
    open_kitchen: bool = False
    counter_zone: str | None = None  # an open kitchen: where its cooking counter can stand (reported apart)
    status: AnchorStatus = "not_evaluated"
    exact_target_met: bool = False
    reason: str = ""


class AnchorReport(BaseModel):
    """The three Planwright critical anchors (main entrance NE, kitchen SE, master bedroom SW), separate from the
    active profile's general Vastu grade: "General Vastu: met" and "anchor: not met" can both be true."""
    policy_id: str = "planwright-vastu-priority"
    policy_version: str = "1.0.0"
    profile_id: str | None = None
    ranking_active: bool = False  # the active profile ranks plans anchor-first (vastu-planwright-priority)
    frame: dict | None = None  # the zone frame the anchors were measured in (world mm), for overlays and exports
    entrance: EntranceAnchor | None = None
    # each home's own front door, measured in that home's frame (twin homes, flats): a twin's two road doors replace
    # the building entrance in the counts; a flat's door off a common lobby is reported only
    unit_entrances: list[EntranceAnchor] = Field(default_factory=list)
    rooms: list[RoomAnchor] = Field(default_factory=list)
    met: int = 0  # anchors met exactly
    feasible: int = 0  # anchors that can be met at all on this plot (inaccessible targets excluded)
    total: int = 0  # anchors evaluated
    violations: int = 0  # feasible anchors not met exactly
    deviation_cost: float = 0.0  # 0 = every anchor exact; grows with each compromise / miss and missing share
    all_met: bool = False
    label: str | None = None  # exact_anchor_match / anchor_compromise / best_feasible / functional_alternative
    conflicts: list[str] = Field(default_factory=list)


class VastuReport(BaseModel):
    enabled: bool
    profile_id: str | None = None
    profile_version: str | None = None
    strength: str | None = None
    score: float | None = None  # 0..100 weighted
    outcomes: list[VastuOutcome] = Field(default_factory=list)
    # strict Vastu (strength balanced or high): placements Vastu rules out, in words. A plan with fewer of them is
    # always shown before one with more, whatever the rest of its score.
    strict: bool = False
    violations: list[str] = Field(default_factory=list)
    # two key rooms that want the same corner, in words: which one has it (the planning guide's anchor conflict)
    conflicts: list[str] = Field(default_factory=list)
    # every placement not met, then every one partly met, in words ({outcome, title, text}): stated openly with the plan
    gaps: list[dict[str, str]] = Field(default_factory=list)
    # the NE entrance / SE kitchen / SW master bedroom anchors measured on this plan (rules/anchors.py); None on plans
    # saved before anchors were reported
    anchors: AnchorReport | None = None
    # the zone frames the outcomes were graded in: {"unit": ..., "x", "y", "w", "h"} (world mm); one per home when
    # each home of a multi-home building is graded over its own part (overlays draw these, not a guess)
    frames: list[dict] = Field(default_factory=list)
    orientation_assumed: bool = True  # plot edges taken as facing the cardinal directions (no true-north rotation)
    disclaimer: str = (
        "Vastu is applied as a user-selected design preference using a simplified 3x3 "
        "directional grid over the house (building footprint). Interpretations vary between practitioners; "
        "no outcome is claimed for health, wealth or other effects."
    )


class ScoreComponent(BaseModel):
    key: str
    label: str
    score: float  # 0..100
    weight: float
    explanation: str


class CandidateScore(BaseModel):
    """Stage 2 (functional quality) and stage 3 (preferences such as Vastu) are kept apart so a ranking can be
    explained; ``total`` is the stages combined, less the penalty for major deficiencies."""
    total: float
    components: list[ScoreComponent]
    functional: float | None = None  # how well the building works, before preferences
    preference: float | None = None  # the preference stage (Vastu), when one was asked for
    penalty: float = 0.0  # points taken off for major deficiencies
    deficiencies: list[str] = Field(default_factory=list)  # the major ones, in words


class Candidate(BaseModel):
    id: str
    rank: int
    label: str
    plan: BuildingPlan
    validation: ValidationReport
    vastu: VastuReport
    score: CandidateScore
    highlights: list[str] = Field(default_factory=list)
    compromises: list[str] = Field(default_factory=list)
    metrics: LayoutMetrics | None = None  # usable-area, circulation, usability, entrance and staircase measurements
    ranking: list[str] = Field(default_factory=list)  # why this option sits where it does among the options shown
    trace: list[str] = Field(default_factory=list)  # why the layout is as it is: door, stairs, passages, area (measured)
    # "main": an option ranked by the full rules (Vastu first when it is strict); "alternative": shown beside them for
    # working clearly better while breaking more Vastu placements
    group: Literal["main", "alternative"] = "main"
