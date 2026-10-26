"""Scenario registry for scripts.scenario_matrix. Each module exposes ``scenarios() -> list[dict]``;
new house types add their own module here instead of editing a shared list."""
from __future__ import annotations

from . import house_types, houses, quality

MODULES = [houses, quality, house_types]


def all_scenarios() -> list[dict]:
    out: list[dict] = []
    for m in MODULES:
        out.extend(m.scenarios())
    return out
