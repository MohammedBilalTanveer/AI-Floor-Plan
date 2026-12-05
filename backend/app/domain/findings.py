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
