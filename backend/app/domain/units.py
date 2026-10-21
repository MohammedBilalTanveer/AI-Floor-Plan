"""Unit handling.

Canonical internal unit: **millimetre** (float). Every geometric value in the
domain model is stored in mm. The user's original unit ("ft" or "m") is kept
only for display. Rounding happens exclusively in renderers / formatters.

The layout solver works on an integer grid whose cell size depends on the
display unit so that user-entered dimensions stay exact:
  * ft -> 1 inch  (25.4 mm)  : 30 ft == 360 grid units exactly
  * m  -> 5 cm    (50 mm)    : any trim to the grid is reported as an assumption
"""
from __future__ import annotations

import math
from typing import Literal

Unit = Literal["ft", "m"]

MM_PER_FT = 304.8
MM_PER_IN = 25.4
MM_PER_M = 1000.0
MM2_PER_M2 = 1_000_000.0
FT2_PER_M2 = 10.763910416709722

# Geometric tolerance for predicates (half a millimetre).
TOL_MM = 0.5


def to_mm(value: float, unit: Unit) -> float:
    if unit == "ft":
        return value * MM_PER_FT
    if unit == "m":
        return value * MM_PER_M
    raise ValueError(f"Unsupported unit: {unit}")


def from_mm(mm: float, unit: Unit) -> float:
    if unit == "ft":
        return mm / MM_PER_FT
    if unit == "m":
        return mm / MM_PER_M
    raise ValueError(f"Unsupported unit: {unit}")


def area_to_m2(value: float, unit: Unit) -> float:
    """Convert an area expressed in unit^2 to m^2."""
    return value / FT2_PER_M2 if unit == "ft" else value


def m2_to_area(m2: float, unit: Unit) -> float:
    return m2 * FT2_PER_M2 if unit == "ft" else m2


def solver_grid_mm(unit: Unit) -> float:
    return MM_PER_IN if unit == "ft" else 50.0


def snap_step_units(unit: Unit) -> int:
    """Preferred dimension module in grid units: 3 inches or 10 cm."""
    return 3 if unit == "ft" else 2


def approx_equal(a: float, b: float, tol: float = TOL_MM) -> bool:
    return abs(a - b) <= tol


def format_length(mm: float, unit: Unit) -> str:
    if unit == "ft":
        total_half_inches = round(mm / MM_PER_IN * 2)
        feet, rem = divmod(total_half_inches, 24)
        inches = rem / 2
        if inches == int(inches):
            return f"{feet}'-{int(inches)}\""
        return f"{feet}'-{int(inches)}½\""
    return f"{mm / 1000:.2f}"


def format_length_with_unit(mm: float, unit: Unit) -> str:
    return format_length(mm, unit) if unit == "ft" else f"{format_length(mm, unit)} m"


def format_area(m2: float, unit: Unit) -> str:
    if unit == "ft":
        return f"{m2 * FT2_PER_M2:,.0f} sq ft"
    return f"{m2:,.1f} m²"


def ceil_units(mm: float, grid_mm: float) -> int:
    return int(math.ceil(mm / grid_mm - 1e-9))


def floor_units(mm: float, grid_mm: float) -> int:
    return int(math.floor(mm / grid_mm + 1e-9))
