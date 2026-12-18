"""Vastu rows for the campaign: the engine's own outcomes and anchors, copied as they are (never re-graded), plus
diagnostic counts derived from them. The official score is always the engine's ``VastuReport.score``."""
from __future__ import annotations

import time

from app.rules.vastu import evaluate_vastu

CORRECTIONS = {
    "V-ENTRANCE": "Move the main door toward the north-east part of a road-facing wall (N3-N5 / E3-E4 padas).",
    "V-KITCHEN": "Place the kitchen in the south-east cell (north-west as the alternative); keep stairs out of the SE.",
    "V-MASTER": "Place the master bedroom in the south-west cell; keep the staircase / entrance out of the SW.",
    "V-BEDROOM": "Put other bedrooms in the S / W / NW cells, away from NE and SE.",
    "V-POOJA": "Put the pooja room in the north-east cell.",
    "V-STAIR": "Put the staircase in the S / W / SW cells, never NE or centre.",
    "V-BATH": "Put bathrooms in the NW / W cells, away from NE, SW and the centre.",
    "V-CENTRE": "Keep bathrooms, stairs and the kitchen out of the central cell.",
    "V-LIVING": "Put the living room toward the N / E / NE.",
    "V-DINING": "Put dining in the W or E cell next to the kitchen.",
    "V-PARKING": "Put parking in the NW or SE.",
    "V-UTILITY": "Put the utility in the NW or SE.",
    "V-STUDY": "Put the study in the W / N / NE / E.",
}


def grade_band(score):
    """Diagnostic band only (the engine has no letter grade): A >= 85, B >= 70, C >= 55, D below."""
    if score is None:
        return None
    return "A" if score >= 85 else "B" if score >= 70 else "C" if score >= 55 else "D"


def vastu_rows(case_id: str, cand) -> tuple[dict, list[dict], list[dict], float]:
    """(overview row, rule rows, anchor rows, seconds to re-evaluate). The re-evaluation is a consistency check: the
    score recomputed from the plan must equal the one the candidate carries."""
    v = cand.vastu
    t0 = time.perf_counter()
    recheck = None
    if v.enabled:
        again = evaluate_vastu(cand.plan, True, v.profile_id or "vastu-common", v.strength or "balanced")
        recheck = again.score
    secs = time.perf_counter() - t0
    oc = v.outcomes
    cnt = {k: sum(1 for o in oc if o.outcome == k) for k in ("met", "partly_met", "not_met", "not_evaluated")}
    a = v.anchors
    anchors = []
    if a is not None:
        if a.entrance is not None:
            e = a.entrance
            anchors.append({"case_id": case_id, "candidate_id": cand.id, "anchor": "main_entrance", "unit": e.unit,
                            "floor": e.level, "target_zone": e.target_zone, "actual_zone": e.actual_zone,
                            "target_share_pct": None, "secondary_share_pct": None, "avoid_share_pct": None,
                            "status": e.status, "exact": e.exact_target_met,
                            "feasible": e.status != "infeasible" and e.target_accessible,
                            "reason": e.reason, "road_accessible": e.accessible_from_road, "pada": e.pada,
                            "good_pada": e.good_pada, "boundary_side": e.boundary_side, "scope": e.scope,
                            "required_share_pct": None, "capacity_share_pct": None,
                            "general_rule_status": e.general_rule_status})
        for r in a.rooms:
            anchors.append({"case_id": case_id, "candidate_id": cand.id, "anchor": r.anchor, "unit": r.unit,
                            "floor": r.level, "target_zone": r.target_zone, "actual_zone": r.dominant_zone,
                            "centre_zone": r.centre_zone, "target_share_pct": r.target_share_pct,
                            "secondary_share_pct": r.secondary_share_pct, "avoid_share_pct": r.avoid_share_pct,
                            "status": r.status, "exact": r.exact_target_met, "feasible": r.status != "infeasible",
                            "reason": r.reason, "road_accessible": None, "pada": None, "good_pada": None,
                            "required_share_pct": r.required_share_pct, "capacity_share_pct": r.capacity_share_pct,
                            "measurement": r.measurement, "open_kitchen": r.open_kitchen, "counter_zone": r.counter_zone,
                            "room_id": r.room_id, "master_source": r.master_source})
    st = [x["status"] for x in anchors]
    over = {
        "case_id": case_id, "candidate_id": cand.id, "rank": cand.rank, "enabled": v.enabled, "profile": v.profile_id,
        "profile_version": v.profile_version, "strength": v.strength, "score": v.score, "score_recomputed": recheck,
        "score_consistent": None if recheck is None else abs((recheck or 0) - (v.score or 0)) < 0.05,
        "band": grade_band(v.score), "rules": len(oc), **cnt,
        "exact_anchors": st.count("exact"), "compromise_anchors": st.count("compromise"),
        "missed_anchors": st.count("not_met"), "infeasible_anchors": st.count("infeasible"),
        "anchor_violations": a.violations if a else None, "anchor_feasible": a.feasible if a else None,
        "anchor_total": a.total if a else None, "deviation_cost": a.deviation_cost if a else None,
        "anchor_label": a.label if a else None, "strict_violations": len(v.violations),
        "avoid_rules": sum(1 for o in oc if (o.avoid_pct or 0) > 0 or (o.actual_zone and o.actual_zone in o.avoid_zones)),
        "conflicts": len(v.conflicts), "frames": len(v.frames),
        "status": None if not v.enabled else ("all_met" if cnt["not_met"] == 0 and cnt["partly_met"] == 0 else
                                              "has_partial" if cnt["not_met"] == 0 else "has_not_met"),
    }
    rules = []
    for o in oc:
        rules.append({"case_id": case_id, "candidate_id": cand.id, "rank": cand.rank, "rule_id": o.rule_id,
                      "title": o.title, "room_name": o.room_name, "room_ids": ",".join(o.room_ids), "floor": o.level,
                      "dwelling": _unit_of(cand.plan, o.room_ids), "preferred": ",".join(o.preferred_zones),
                      "acceptable": ",".join(o.acceptable_zones), "avoid": ",".join(o.avoid_zones),
                      "actual_zone": o.actual_zone, "outcome": o.outcome, "credit": o.credit, "share_pct": o.share_pct,
                      "acceptable_pct": o.acceptable_pct, "avoid_pct": o.avoid_pct, "avoid_hit": ",".join(o.avoid_hit),
                      "weight": o.weight, "conflict": o.conflict, "explanation": o.explanation, "why_not": o.why_not,
                      "correction": CORRECTIONS.get(o.rule_id.split(":")[-1].split("@")[0], "") if o.outcome in
                      ("not_met", "partly_met") else ""})
    return over, rules, anchors, secs


def _unit_of(plan, room_ids):
    for f in plan.floors:
        for r in f.rooms:
            if r.id in room_ids:
                return r.unit
    return None
