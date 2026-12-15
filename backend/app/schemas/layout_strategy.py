"""AI-Guided Vastu Placement: the structured strategy a language model may recommend, and nothing more.

A strategy names zones (the 3 x 3 Vastu grid), room areas, adjacencies, conflicts and alternatives. It never holds a
coordinate, a wall, a drawing or any geometry: every model here forbids extra fields, so a provider that sends
``x``/``y``/``polygon``/``svg``/... is rejected, and free text is short and free of markup. The deterministic engine
turns an accepted strategy into a plan (services/vastu_recommendations.py).
"""
from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

ZoneId = Literal["NW", "N", "NE", "W", "C", "E", "SW", "S", "SE"]
Priority = Literal["critical", "high", "medium", "low"]
STRATEGY_VERSION = "1.0"

# text a strategy may never carry: markup, drawing commands, code
_FORBIDDEN = re.compile(r"<[a-zA-Z/!]|\bsvg\b|\bpolygon\b|\bpolyline\b|\bLWPOLYLINE\b|\bpath d=|```|\bcoordinates?\b",
                        re.IGNORECASE)


def _clean(v: str) -> str:
    v = " ".join(v.split())
    if _FORBIDDEN.search(v):
        raise ValueError("free text may not contain markup, drawing commands or coordinates")
    return v


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_max_length=400)


class ZoneRecommendation(_Strict):
    room_type: str = Field(max_length=40)
    room_name: str | None = Field(None, max_length=60)
    level: int = Field(0, ge=-1, le=6)
    target_zone: ZoneId
    secondary_zones: list[ZoneId] = Field(default_factory=list, max_length=3)
    avoid_zones: list[ZoneId] = Field(default_factory=list, max_length=4)
    priority: Priority = "medium"
    reason: str = Field("", max_length=300)

    _c = field_validator("reason", "room_name")(lambda v: _clean(v) if isinstance(v, str) else v)


class EntranceRecommendation(_Strict):
    target_zone: ZoneId
    side: Literal["north", "south", "east", "west"] | None = None
    reason: str = Field("", max_length=300)

    _c = field_validator("reason")(_clean)


class AreaRecommendation(_Strict):
    room_type: str = Field(max_length=40)
    target_m2: float = Field(gt=0, le=80)
    reason: str = Field("", max_length=200)

    _c = field_validator("reason")(_clean)


class AdjacencyRecommendation(_Strict):
    a: str = Field(max_length=40)
    b: str = Field(max_length=40)
    relation: Literal["adjacent", "near", "apart"]
    reason: str = Field("", max_length=200)

    _c = field_validator("reason")(_clean)


ConflictCode = Literal["ENTRANCE_TARGET_UNREACHABLE", "ZONE_SMALLER_THAN_ROOM", "ROOM_GROUP_SPLIT", "ADJACENCY_CONFLICT",
                       "AREA_CONFLICT", "PROVIDER_NOTE"]


class ConflictNote(_Strict):
    # what kind of conflict: set by the provider, or by the validation for the conflicts it finds itself; a provider's
    # conflict without a code is kept as a PROVIDER_NOTE
    code: ConflictCode | None = None
    description: str = Field(max_length=300)
    affected: list[str] = Field(default_factory=list, max_length=6)
    resolution: str = Field("", max_length=300)

    _c = field_validator("description", "resolution")(_clean)


class AlternativeStrategy(_Strict):
    title: str = Field(max_length=80)
    detail: str = Field(max_length=300)

    _c = field_validator("title", "detail")(_clean)


class LayoutStrategy(_Strict):
    """What the model may say. Validated before anyone sees it; validated again against the brief (rooms that exist,
    the profile's critical anchors) by services/vastu_recommendations.py."""
    strategy_version: Literal["1.0"] = STRATEGY_VERSION
    summary: str = Field(max_length=400)
    entrance: EntranceRecommendation
    zones: list[ZoneRecommendation] = Field(max_length=24)
    areas: list[AreaRecommendation] = Field(default_factory=list, max_length=24)
    adjacencies: list[AdjacencyRecommendation] = Field(default_factory=list, max_length=16)
    conflicts: list[ConflictNote] = Field(default_factory=list, max_length=8)
    alternatives: list[AlternativeStrategy] = Field(default_factory=list, max_length=4)
    confidence: float = Field(0.5, ge=0, le=1)

    _c = field_validator("summary")(_clean)


def strategy_json_schema() -> dict:
    """The JSON schema handed to providers that support structured output."""
    return LayoutStrategy.model_json_schema()
