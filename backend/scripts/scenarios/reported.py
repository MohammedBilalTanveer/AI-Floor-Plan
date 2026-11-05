"""Briefs users reported with a wrong plan, saved as they were sent (reported_*.json), each with what must hold now.

- 31x40 north, G+2, a 2BHK + dining home on every floor: a bedroom opened off the stair lobby, outside the home.
- 39x28 north, the same homes: the shared staircase was moved inside the ground-floor home, far from the entrance.
"""
from __future__ import annotations

import json
from pathlib import Path

HERE = Path(__file__).resolve().parent


def _load(name: str) -> dict:
    return json.loads((HERE / name).read_text(encoding="utf-8"))


def scenarios() -> list[dict]:
    return [
        {"name": "REPORTED | rental floors G+2 31x40 ft north | 2BHK + dining each, Vastu", "expect": "works",
         "data": _load("reported_31x40_lobby_door.json"), "checks": ["one_entrance", "shared_stair", "vastu_best"]},
        {"name": "REPORTED | rental floors G+2 39x28 ft north | 2BHK + dining each, Vastu", "expect": "works",
         "data": _load("reported_39x28_shared_stair.json"), "checks": ["one_entrance", "shared_stair", "vastu_best"]},
    ]
