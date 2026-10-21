"""Axis-aligned rectangle primitive used throughout the domain model (mm)."""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field
from shapely.geometry import box

from app.domain.units import TOL_MM


class Rect(BaseModel):
    model_config = ConfigDict(frozen=True)

    x: float
    y: float
    w: float = Field(ge=0)
    h: float = Field(ge=0)

    @property
    def x1(self) -> float:
        return self.x + self.w

    @property
    def y1(self) -> float:
        return self.y + self.h

    @property
    def area(self) -> float:
        return self.w * self.h

    @property
    def center(self) -> tuple[float, float]:
        return (self.x + self.w / 2, self.y + self.h / 2)

    @property
    def short_side(self) -> float:
        return min(self.w, self.h)

    @property
    def long_side(self) -> float:
        return max(self.w, self.h)

    @classmethod
    def from_bounds(cls, x0: float, y0: float, x1: float, y1: float) -> "Rect":
        return cls(x=min(x0, x1), y=min(y0, y1), w=abs(x1 - x0), h=abs(y1 - y0))

    def to_shapely(self):
        return box(self.x, self.y, self.x1, self.y1)

    def contains(self, other: "Rect", tol: float = TOL_MM) -> bool:
        return (
            other.x >= self.x - tol
            and other.y >= self.y - tol
            and other.x1 <= self.x1 + tol
            and other.y1 <= self.y1 + tol
        )

    def intersection_area(self, other: "Rect") -> float:
        dx = min(self.x1, other.x1) - max(self.x, other.x)
        dy = min(self.y1, other.y1) - max(self.y, other.y)
        if dx <= 0 or dy <= 0:
            return 0.0
        return dx * dy

    def inset(self, left: float, right: float, bottom: float, top: float) -> "Rect":
        return Rect(
            x=self.x + left,
            y=self.y + bottom,
            w=max(0.0, self.w - left - right),
            h=max(0.0, self.h - bottom - top),
        )

    def rounded(self, nd: int = 3) -> "Rect":
        return Rect(x=round(self.x, nd), y=round(self.y, nd), w=round(self.w, nd), h=round(self.h, nd))
