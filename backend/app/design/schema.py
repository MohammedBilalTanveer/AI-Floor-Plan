"""The design document: how a plan looks, kept apart from its geometry.

A finish change saves a new *design* version; it never creates a plan version. Every finish, theme, slot and
furniture model is named by a catalogue id (catalog_ids.json, generated from the frontend catalogue) or, for a custom
paint, by "paint:#rrggbb[:matte|satin|gloss]". Anything else (a URL, a file path, markup) is refused, so a saved design
can only ever point at the trusted, versioned catalogue. The frontend's design/document.ts describes the same shape."""
from __future__ import annotations

import json
import re
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

CATALOG_FILE = Path(__file__).with_name("catalog_ids.json")
SCHEMA_VERSION = 1

PAINT = re.compile(r"^paint:#[0-9a-f]{6}(:(matte|satin|gloss))?$")
SCOPE = re.compile(r"^[LS]-?\d{1,3}$")
ROOM_KEY = re.compile(r"^[LS]-?\d{1,3}:[A-Za-z0-9_\-.]{1,64}$")
OBJECT_KEY = re.compile(r"^[LS]-?\d{1,3}\|[a-z_]+:[A-Za-z0-9_\-.@#~,:]{1,160}$")
FURNITURE_KEY = re.compile(r"^[LS]-?\d{1,3}\|[A-Za-z][A-Za-z0-9_\-]{0,40}@[A-Za-z0-9_\-.]{1,64}$")
ID = re.compile(r"^[A-Za-z0-9_\-.]{1,64}$")
MODEL = re.compile(r"^[a-z0-9_]{1,40}$")


@lru_cache
def catalog() -> dict[str, frozenset[str]]:
    raw = json.loads(CATALOG_FILE.read_text(encoding="utf-8"))
    return {k: frozenset(raw[k]) for k in ("tokens", "themes", "slots", "models")}


def valid_token(t: str) -> bool:
    return t in catalog()["tokens"] or bool(PAINT.match(t))


def _token(v: str) -> str:
    if not valid_token(v):
        raise ValueError(f"unknown finish {v[:60]!r}")
    return v


Token = Annotated[str, Field(max_length=40)]


class ScopeStyle(BaseModel):
    model_config = ConfigDict(extra="forbid")
    theme: str | None = None
    slots: dict[str, Token] = Field(default_factory=dict, max_length=60)

    @field_validator("theme")
    @classmethod
    def _theme(cls, v: str | None) -> str | None:
        if v is not None and v not in catalog()["themes"]:
            raise ValueError(f"unknown theme {v[:60]!r}")
        return v

    @field_validator("slots")
    @classmethod
    def _slots(cls, v: dict[str, str]) -> dict[str, str]:
        for slot, token in v.items():
            if slot not in catalog()["slots"]:
                raise ValueError(f"unknown slot {slot[:40]!r}")
            _token(token)
        return v


class ObjectOverride(BaseModel):
    model_config = ConfigDict(extra="forbid")
    token: Token
    fp: str | None = Field(None, max_length=300)
    uv_scale: float | None = Field(None, ge=0.25, le=4)
    uv_rotation: float | None = Field(None, ge=0, lt=360)

    @field_validator("token")
    @classmethod
    def _tok(cls, v: str) -> str:
        return _token(v)


class FurnitureEdit(BaseModel):
    model_config = ConfigDict(extra="forbid")
    dx: float | None = Field(None, ge=-20000, le=20000)
    dy: float | None = Field(None, ge=-20000, le=20000)
    turns: int | None = Field(None, ge=0, le=3)
    removed: bool | None = None
    scale: float | None = Field(None, ge=0.75, le=1.25)
    model: str | None = None

    @field_validator("model")
    @classmethod
    def _model(cls, v: str | None) -> str | None:
        if v is not None and (not MODEL.match(v) or v not in catalog()["models"]):
            raise ValueError(f"unknown furniture model {v[:40]!r}")
        return v


class AddedFurniture(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    level: int = Field(ge=-5, le=60)
    storey: int | None = Field(None, ge=-5, le=60)
    room_id: str = Field(pattern=ID.pattern)
    model: str
    x: float = Field(ge=-1e6, le=1e6)
    y: float = Field(ge=-1e6, le=1e6)
    turns: int = Field(0, ge=0, le=3)

    @field_validator("model")
    @classmethod
    def _model(cls, v: str) -> str:
        if not MODEL.match(v) or v not in catalog()["models"]:
            raise ValueError(f"unknown furniture model {v[:40]!r}")
        return v


Vec3 = Annotated[list[Annotated[float, Field(ge=-1e5, le=1e5)]], Field(min_length=3, max_length=3)]


class SavedView(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,40}$")
    name: str = Field(min_length=1, max_length=60)
    mode: Literal["exterior", "top", "interior", "cutaway", "walk", "character"]
    storey: int = Field(ge=-5, le=60)
    position: Vec3
    target: Vec3


class Environment(BaseModel):
    model_config = ConfigDict(extra="forbid")
    hour: float | None = Field(None, ge=0, le=24)
    presentation: Literal["standard", "realistic"] | None = None


class DesignDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    schema_version: int = Field(SCHEMA_VERSION, ge=1, le=SCHEMA_VERSION)
    theme: str | None = None
    building: ScopeStyle = Field(default_factory=ScopeStyle)
    floors: dict[str, ScopeStyle] = Field(default_factory=dict, max_length=130)
    rooms: dict[str, ScopeStyle] = Field(default_factory=dict, max_length=3000)
    objects: dict[str, ObjectOverride] = Field(default_factory=dict, max_length=5000)
    furniture: dict[str, FurnitureEdit] = Field(default_factory=dict, max_length=3000)
    added: list[AddedFurniture] = Field(default_factory=list, max_length=200)
    views: list[SavedView] = Field(default_factory=list, max_length=30)
    environment: Environment = Field(default_factory=Environment)

    @field_validator("theme")
    @classmethod
    def _theme(cls, v: str | None) -> str | None:
        if v is not None and v not in catalog()["themes"]:
            raise ValueError(f"unknown theme {v[:60]!r}")
        return v

    @model_validator(mode="after")
    def _keys(self) -> "DesignDocument":
        for k in self.floors:
            if not SCOPE.match(k):
                raise ValueError(f"bad floor scope {k[:40]!r}")
        for k in self.rooms:
            if not ROOM_KEY.match(k):
                raise ValueError(f"bad room scope {k[:80]!r}")
        for k in self.objects:
            if not OBJECT_KEY.match(k):
                raise ValueError(f"bad object key {k[:80]!r}")
        for k in self.furniture:
            if not FURNITURE_KEY.match(k):
                raise ValueError(f"bad furniture key {k[:80]!r}")
        if self.building.theme is not None:
            raise ValueError("the building's theme is the document's theme")
        return self


class DesignPut(BaseModel):
    model_config = ConfigDict(extra="forbid")
    #: the design version this change was made on (0: there was none); a newer one on the server is a conflict
    base_design_version: int = Field(ge=0)
    #: the plan version the design was checked against when saved (for reconciling after geometry edits)
    plan_version: int = Field(ge=1)
    design: DesignDocument
