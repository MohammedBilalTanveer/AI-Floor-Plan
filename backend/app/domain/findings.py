"""Validation, preference and scoring result models."""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field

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
    room_name: str | None = None


class VastuReport(BaseModel):
    enabled: bool
    profile_id: str | None = None
    profile_version: str | None = None
    strength: str | None = None
    score: float | None = None  # 0..100 weighted
    outcomes: list[VastuOutcome] = Field(default_factory=list)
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
    total: float
    components: list[ScoreComponent]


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
