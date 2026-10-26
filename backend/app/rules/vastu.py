"""Versioned, configurable Vastu preference evaluation.

Vastu is a *soft preference*: it is evaluated only on plans that already pass
every hard constraint and can never make an invalid plan valid.

Zones come from a 3x3 grid over the HOUSE (the building footprint, in the world
frame: x = east, y = north) — what people see on the drawing — unless a profile
asks for the whole plot (``"grid_basis": "plot"``). A room is graded by how much
of its area lies in the preferred zones (not just by its centre point):

    credit = clamp((share_preferred + 0.5 * share_acceptable) / full_credit_share, 0, 1)
             - avoid_penalty * share_in_avoided_zones            (so -1 .. 1)
    met >= 0.85 · partly met >= 0.4 · otherwise not met

Zones a rule lists under ``avoid`` (a north-east staircase, a south-west toilet, ...) cost credit
instead of just earning none, so the search steers away from them.

The staircase is the same on every floor, so it is graded once for the building.
``room_credit`` is shared with the search pre-ranking (planning/prerank.py) so the
estimate and the final grade use the same rules.
"""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from app.domain.findings import VastuOutcome, VastuReport
from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import dominant_zone_in, point_zone_on_edge_in, zone_area_shares_in, zone_rects_in
from app.domain.plan import BuildingPlan

PROFILE_DIR = Path(__file__).parent / "vastu_profiles"
VALUE = {"met": 1.0, "partly_met": 0.5, "not_met": 0.0}
ZONE_NAMES = {"N": "north", "S": "south", "E": "east", "W": "west", "NE": "north-east", "NW": "north-west",
              "SE": "south-east", "SW": "south-west", "C": "centre"}
DEFAULT_GRADING = {"met": 0.85, "partly": 0.4, "acceptable_factor": 0.5, "full_credit_share": 0.6,
                   "stair_multi_storey_factor": 1.5, "avoid_penalty": 1.0}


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


def grading(profile: dict) -> dict:
    return {**DEFAULT_GRADING, **profile.get("grading", {})}


def zone_frame(plan: BuildingPlan, profile: dict) -> Rect:
    """The rectangle split into the nine zones: the house footprint (default) or the whole plot."""
    if profile.get("grid_basis", "footprint") == "plot":
        return Rect(x=0, y=0, w=plan.plot.width_x_mm, h=plan.plot.depth_y_mm)
    return plan.plot.footprint


def zones_text(zones: list[str]) -> str:
    names = [ZONE_NAMES[z] for z in zones]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " or " + names[-1]


def room_credit(rect: Rect, frame: Rect, preferred: list[str], acceptable: list[str], g: dict,
                avoid: list[str] = ()) -> tuple[float, float]:
    """(credit -1..1, share of the room inside preferred zones 0..1). Area in ``avoid`` zones costs credit."""
    shares = zone_area_shares_in(rect, frame)
    pref = sum(shares.get(z, 0.0) for z in preferred)
    acc = sum(shares.get(z, 0.0) for z in acceptable)
    bad = sum(shares.get(z, 0.0) for z in avoid)
    credit = min(1.0, max(0.0, (pref + g["acceptable_factor"] * acc) / g["full_credit_share"]))
    return max(-1.0, credit - g["avoid_penalty"] * bad), pref


def _outcome_of(credit: float, g: dict) -> str:
    return "met" if credit >= g["met"] - 1e-9 else "partly_met" if credit >= g["partly"] - 1e-9 else "not_met"


def rule_targets(rule: dict, room_type: str, is_master: bool) -> bool:
    target = rule["applies_to"]
    if target == "master_bedroom":
        return room_type == "bedroom" and is_master
    if target == "bedroom":
        return room_type == "bedroom" and not is_master
    return room_type == target


def evaluate_vastu(plan: BuildingPlan, enabled: bool, profile_id: str = "vastu-common",
                   strength: str = "balanced") -> VastuReport:
    if not enabled:
        return VastuReport(enabled=False)
    prof = load_profile(profile_id)
    g = grading(prof)
    units = sorted({unit_of(r.unit) for f in plan.floors for r in f.rooms})
    if len(units) <= 1:
        outcomes = _outcomes(plan, prof, g, zone_frame(plan, prof), None, "")
    else:  # several homes (twin houses): each is graded over its own part of the building
        outcomes = []
        for u in units:
            # graded over the floor where that home (or the common parts) starts
            home = next(f for f in sorted(plan.floors, key=lambda x: x.level) if any(unit_of(r.unit) == u for r in f.rooms))
            cells = [r.rect for r in home.rooms if unit_of(r.unit) == u]
            frame = Rect.from_bounds(min(c.x for c in cells), min(c.y for c in cells),
                                     max(c.x1 for c in cells), max(c.y1 for c in cells))
            label = "Common parts" if u == COMMON else f"Home {u.upper()}" if len(u) == 1 else u[0].upper() + u[1:]
            outcomes += _outcomes(plan, prof, g, frame, u, f"{label}: ")
    scored = [o for o in outcomes if o.outcome in VALUE]
    total_w = sum(o.weight for o in scored)
    score = round(max(0.0, 100 * sum((o.credit if o.credit is not None else VALUE[o.outcome]) * o.weight
                                     for o in scored) / total_w), 1) if total_w else None
    return VastuReport(enabled=True, profile_id=prof["profile_id"], profile_version=prof["version"],
                       strength=strength, score=score, outcomes=outcomes)


def _outcomes(plan: BuildingPlan, prof: dict, g: dict, frame: Rect, unit: str | None, prefix: str) -> list[VastuOutcome]:
    """Every rule graded over ``frame`` for the rooms of ``unit`` (None = all rooms); titles get ``prefix``."""
    multi = len(plan.floors) > 1
    lowest = min((f.level for f in plan.floors), default=0)

    def mine(rooms):
        return [r for r in rooms if unit is None or unit_of(r.unit) == unit]

    outcomes: list[VastuOutcome] = []
    for rule in prof["rules"]:
        target = rule["applies_to"]
        pref, acc, avoid = rule["preferred"], rule["acceptable"], rule.get("avoid", [])
        if target == "main_entrance":
            gf = plan.floor(0)
            own = {r.id for r in mine(gf.rooms)} if gf else set()
            door = next((o for o in gf.openings if o.kind == "main_door" and o.rooms[0] in own), None) if gf else None
            level, where = 0, "house"
            if door is None and unit not in (None, COMMON):  # a flat: its front door off the common lobby
                for fl in sorted(plan.floors, key=lambda x: x.level):
                    ids, shared = {r.id for r in mine(fl.rooms)}, {r.id for r in fl.rooms if unit_of(r.unit) == COMMON}
                    door = next((o for o in fl.openings if o.kind == "door" and len(o.rooms) == 2
                                 and len(ids & set(o.rooms)) == 1 and len(shared & set(o.rooms)) == 1), None)
                    if door is not None:
                        level, where = fl.level, "flat"
                        break
            if door is None:
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=f"{prefix}Main entrance", room_ids=[], level=0,
                                             outcome="not_evaluated", preferred_zones=pref, acceptable_zones=acc,
                                             weight=rule["weight"], explanation="No main entrance was placed."))
                continue
            zone = point_zone_on_edge_in(frame, door.center[0], door.center[1])
            res = "met" if zone in pref else "partly_met" if zone in acc else "not_met"
            outcomes.append(VastuOutcome(
                rule_id=rule["id"], title=f"{prefix}Main entrance", room_ids=[door.id], level=level, outcome=res,  # type: ignore[arg-type]
                preferred_zones=pref, acceptable_zones=acc, avoid_zones=avoid, actual_zone=zone, weight=rule["weight"],
                credit=-g["avoid_penalty"] if zone in avoid else VALUE[res], room_name="Main entrance",
                explanation=f"The main door is in the {ZONE_NAMES[zone]} part of the {where}; "
                            f"Vastu prefers {zones_text(pref)}. {rule['note']}"))
            continue
        if target == "centre":
            centre = zone_rects_in(frame)["C"]
            blocked = set(rule.get("blocked_types", []))
            for fl in plan.floors:
                hits = [(r, r.rect.intersection_area(centre) / centre.area) for r in mine(fl.rooms) if r.type in blocked]
                hits = [(r, s) for r, s in hits if s > 0.02]
                share = sum(s for _, s in hits)
                res = "met" if not hits else ("partly_met" if share < 0.25 else "not_met")
                expl = ("The centre of the house is free of toilets, stairs and kitchen." if not hits else
                        f"{', '.join(r.name for r, _ in hits)} take up {share * 100:.0f}% of the centre of the house.")
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=f"{prefix}Centre of the house ({fl.name})",
                                             room_ids=[r.id for r, _ in hits], level=fl.level, outcome=res,  # type: ignore[arg-type]
                                             preferred_zones=[], weight=rule["weight"] / len(plan.floors),
                                             credit=VALUE[res], explanation=f"{expl} {rule['note']}"))
            continue
        for fl in plan.floors:
            if target == "staircase" and fl.level != lowest:
                continue  # same stair on every floor: graded once for the building
            for r in mine(fl.rooms):
                if not rule_targets(rule, r.type, r.is_master):
                    continue
                credit, share = room_credit(r.rect, frame, pref, acc, g, avoid)
                res = _outcome_of(credit, g)
                actual = dominant_zone_in(r.rect, frame)
                warn = f" Vastu advises against the {ZONE_NAMES[actual]}." if actual in avoid else ""
                weight = rule["weight"] * (g["stair_multi_storey_factor"] if target == "staircase" and multi else 1.0)
                where = "all floors" if target == "staircase" and multi else fl.name
                outcomes.append(VastuOutcome(
                    rule_id=rule["id"], title=prefix + (f"{r.name} ({where})" if multi else r.name), room_ids=[r.id],
                    level=None if target == "staircase" and multi else fl.level, outcome=res,  # type: ignore[arg-type]
                    preferred_zones=pref, acceptable_zones=acc, avoid_zones=avoid, actual_zone=actual, weight=weight,
                    credit=round(credit, 3), share_pct=round(100 * share), room_name=r.name,
                    explanation=f"{100 * share:.0f}% of the {r.name.lower()} is in the {zones_text(pref)} part of the "
                                f"house; most of it is in the {ZONE_NAMES[actual]}.{warn} {rule['note']}"))
    return outcomes


def not_met_text(o: VastuOutcome) -> str:
    """One plain sentence for an option's trade-off list."""
    if o.room_name == "Main entrance" and o.actual_zone:
        return f"Vastu: main entrance is in the {ZONE_NAMES[o.actual_zone]} (preferred: {zones_text(o.preferred_zones)})"
    if o.room_name and o.actual_zone:
        avoided = " (a zone Vastu advises against)" if o.actual_zone in o.avoid_zones else ""
        return (f"Vastu: {o.room_name} is mostly in the {ZONE_NAMES[o.actual_zone]}{avoided} "
                f"(preferred: {zones_text(o.preferred_zones)})")
    return f"Vastu: {o.title} — {o.explanation.split('. ')[0]}"
