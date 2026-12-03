"""Probe one brief under one or more Vastu profiles: per option, where the three Planwright anchors land.

    python -m scripts.anchor_probe [--profiles vastu-common,vastu-planwright-priority] [--facing north] [--w 30 --l 40]

Prints, per profile, each option's main-door zone/pada/anchor status, kitchen and master-bedroom zone and share, the
anchor label, the Vastu score and the seconds taken. A diagnostic, not a gate (scripts/anchor_bench.py is the gate).
"""
from __future__ import annotations

import argparse
import time

from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts.scenarios.common import P2, plot, req


def probe(profile: str, w: float, l: float, facing: str, floors=None, strength: str = "high") -> None:
    data = req("probe", "?", plot(w, l, facing=facing), floors or [P2], vastu=True, strength=strength)["data"]
    data["preferences"]["vastu_profile"] = profile
    t = time.time()
    v = validate_requirements(RequirementsInput.model_validate(data))
    out = LayoutGenerator(v.normalized, settings()).run() if v.status == "ok" else None
    secs = time.time() - t
    if not out or not out.candidates:
        print(f"[{profile}] NO PLAN ({secs:.1f}s)")
        return
    for c in out.candidates:
        a = c.vastu.anchors
        e = a.entrance if a else None
        rooms = "; ".join(f"{r.anchor}:{r.dominant_zone}/{r.target_share_pct:.0f}%/{r.status}" for r in (a.rooms if a else []))
        print(f"[{profile}] #{c.rank} vastu={c.vastu.score} total={c.score.total} label={a.label if a else None} "
              f"door={e.actual_zone if e else None}/p{e.pada if e else None}/{e.status if e else None} {rooms} ({secs:.1f}s)")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--profiles", default="vastu-common,vastu-planwright-priority")
    ap.add_argument("--facing", default="north")
    ap.add_argument("--w", type=float, default=30)
    ap.add_argument("--l", type=float, default=40)
    ap.add_argument("--strength", default="high")
    a = ap.parse_args()
    for p in a.profiles.split(","):
        probe(p, a.w, a.l, a.facing, strength=a.strength)


if __name__ == "__main__":
    main()
