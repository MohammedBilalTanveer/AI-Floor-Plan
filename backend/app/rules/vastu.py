"""Versioned, configurable Vastu preference evaluation.

Vastu is a *soft preference*: it is evaluated only on plans that already pass
every hard constraint and can never make an invalid plan valid. Zones come
from a 3x3 grid over the plot in the world frame (orientation-aware because
the canonical plan is stored with x = east, y = north).
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.domain.findings import VastuOutcome, VastuReport
from app.domain.orientation import direction_of_point_on_edge, zone_area_shares, zone_rects
from app.domain.plan import BuildingPlan

PROFILE_DIR = Path(__file__).parent / "vastu_profiles"
VALUE = {"met": 1.0, "partly_met": 0.5, "not_met": 0.0}
ZONE_NAMES = {"N": "north", "S": "south", "E": "east", "W": "west", "NE": "north-east", "NW": "north-west",
              "SE": "south-east", "SW": "south-west", "C": "centre"}


@lru_cache
def load_profile(profile_id: str) -> dict:
    path = PROFILE_DIR / f"{profile_id}.json"
    if not path.is_file() or path.parent != PROFILE_DIR:
        raise KeyError(profile_id)
    return json.loads(path.read_text(encoding="utf-8"))


def available_profiles() -> list[dict]:
    out = []
    for p in sorted(PROFILE_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append({"id": d["profile_id"], "version": d["version"], "title": d["title"], "rules": len(d["rules"])})
    return out


def _grade(zone: str, shares: dict[str, float], preferred: list[str], acceptable: list[str]) -> str:
    if zone in preferred:
        return "met"
    if zone in acceptable or sum(shares.get(z, 0) for z in preferred) >= 0.3:
        return "partly_met"
    return "not_met"


def evaluate_vastu(plan: BuildingPlan, enabled: bool, profile_id: str = "vastu-common",
                   strength: str = "balanced") -> VastuReport:
    if not enabled:
        return VastuReport(enabled=False)
    prof = load_profile(profile_id)
    W, H = plan.plot.width_x_mm, plan.plot.depth_y_mm
    outcomes: list[VastuOutcome] = []
    for rule in prof["rules"]:
        target = rule["applies_to"]
        pref, acc = rule["preferred"], rule["acceptable"]
        if target == "main_entrance":
            g = plan.floor(0)
            door = next((o for o in g.openings if o.kind == "main_door"), None) if g else None
            if door is None:
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=rule["title"], room_ids=[], level=0,
                                             outcome="not_evaluated", preferred_zones=pref, acceptable_zones=acc,
                                             weight=rule["weight"], explanation="No main entrance was placed."))
                continue
            zone = direction_of_point_on_edge(door.center[0], door.center[1], W, H)
            res = "met" if zone in pref else "partly_met" if zone in acc else "not_met"
            outcomes.append(VastuOutcome(
                rule_id=rule["id"], title=rule["title"], room_ids=[door.id], level=0, outcome=res,  # type: ignore[arg-type]
                preferred_zones=pref, acceptable_zones=acc, actual_zone=zone, weight=rule["weight"],
                explanation=f"Main door is in the {ZONE_NAMES[zone]} zone. {rule['note']}"))
            continue
        if target == "centre":
            centre = zone_rects(W, H)["C"]
            blocked = set(rule.get("blocked_types", []))
            for fl in plan.floors:
                hits = [(r, r.rect.intersection_area(centre) / centre.area) for r in fl.rooms if r.type in blocked]
                hits = [(r, s) for r, s in hits if s > 0.02]
                share = sum(s for _, s in hits)
                res = "met" if not hits else ("partly_met" if share < 0.25 else "not_met")
                expl = ("Centre zone is free of toilets, stairs and kitchen." if not hits else
                        f"{', '.join(r.name for r, _ in hits)} occupy {share * 100:.0f}% of the centre zone.")
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=f"{rule['title']} ({fl.name})",
                                             room_ids=[r.id for r, _ in hits], level=fl.level, outcome=res,  # type: ignore[arg-type]
                                             preferred_zones=[], weight=rule["weight"] / len(plan.floors),
                                             explanation=f"{expl} {rule['note']}"))
            continue
        for fl in plan.floors:
            for r in fl.rooms:
                if target == "master_bedroom":
                    match = r.type == "bedroom" and r.is_master
                elif target == "bedroom":
                    match = r.type == "bedroom" and not r.is_master
                else:
                    match = r.type == target
                if not match:
                    continue
                shares = zone_area_shares(r.rect, W, H)
                res = _grade(r.zone, shares, pref, acc)
                outcomes.append(VastuOutcome(
                    rule_id=rule["id"], title=rule["title"], room_ids=[r.id], level=fl.level, outcome=res,  # type: ignore[arg-type]
                    preferred_zones=pref, acceptable_zones=acc, actual_zone=r.zone, weight=rule["weight"],
                    explanation=f"{r.name} ({fl.name}) is centred in the {ZONE_NAMES[r.zone]} zone. {rule['note']}"))
    scored = [o for o in outcomes if o.outcome in VALUE]
    total_w = sum(o.weight for o in scored)
    score = round(100 * sum(VALUE[o.outcome] * o.weight for o in scored) / total_w, 1) if total_w else None
    return VastuReport(enabled=True, profile_id=prof["profile_id"], profile_version=prof["version"],
                       strength=strength, score=score, outcomes=outcomes)
