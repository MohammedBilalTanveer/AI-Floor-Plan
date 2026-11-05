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
        # a car lift's bay, a lift core and the living room do not fit across 30 ft: a clear reason and tested fixes
        {"name": "REPORTED | lift + basement parking below, 30x42 ft north | 2BHK + dining x3", "expect": "fails",
         "data": _load("reported_30x42_lift_basement.json")},
        {"name": "REPORTED | lift + parking at ground level, 30x42 ft north | 2BHK + dining x3", "expect": "works",
         "data": _ground_parking(_load("reported_30x42_lift_basement.json")), "checks": ["one_entrance"]},
    ]


def _ground_parking(d: dict) -> dict:
    d["building"]["basement_level"] = "ground"
    return d
