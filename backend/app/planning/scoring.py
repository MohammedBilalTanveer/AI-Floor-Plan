"""Explainable soft-preference scoring for *valid* candidates only."""
from __future__ import annotations

from collections import deque

from app.domain.catalog import CATALOG, PRIORITY_WEIGHT
from app.domain.findings import CandidateScore, ScoreComponent, ValidationReport, VastuReport
from app.domain.plan import BuildingPlan, FloorPlan
from app.schemas.requirements import Preferences
from app.validation.validator import wall_alignment_ratio

LEVEL_FACTOR = {"low": 0.6, "medium": 1.0, "high": 1.5}
VASTU_WEIGHT = {"low": 0.10, "balanced": 0.35, "high": 0.60}
WET = {"bathroom", "kitchen", "utility"}


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


def area_fit(plan: BuildingPlan) -> tuple[float, str]:
    """1 - (weighted absolute area deviation / weighted area). Area-weighted, so one
    room swallowing surplus space is penalised in proportion to the space involved."""
    dev_sum = base_sum = 0.0
    worst = None
    for fl in plan.floors:
        for r in fl.rooms:
            cat = CATALOG[r.type]
            if cat.category == "open":
                continue
            t = r.spec.target_area_m2
            a = r.clear_area_m2
            w = PRIORITY_WEIGHT.get(r.spec.priority, 1.0)
            # circulation counts only when it exceeds its (small) target
            d = max(0.0, a - t) if cat.category == "circulation" else abs(a - t)
            dev_sum += w * d
            base_sum += w * max(a, t)
            dev = d / t
            if worst is None or dev > worst[0]:
                worst = (dev, r.name, a, t)
    score = _clamp(100 * (1 - dev_sum / base_sum)) if base_sum else 100.0
    expl = "Rooms are close to their target areas."
    if worst and worst[0] > 0.2:
        expl = f"Largest deviation: {worst[1]} {worst[2]:.1f} m² vs target {worst[3]:.1f} m²."
    return score, expl


def daylight(plan: BuildingPlan) -> tuple[float, str]:
    pts = tot = 0.0
    cross = 0
    hab = 0
    for fl in plan.floors:
        counts: dict[str, set[str]] = {}
        walls = {w.id: w for w in fl.walls}
        for o in fl.openings:
            if o.kind in ("window", "ventilator"):
                w = walls.get(o.wall_id)
                host = next((x for x in o.rooms if fl.room(x) and not fl.room(x).is_open), o.rooms[0])  # type: ignore[union-attr]
                counts.setdefault(host, set()).add(w.exterior_direction or f"{w.orientation}{w.line:.0f}" if w else o.id)
        for r in fl.rooms:
            cat = CATALOG[r.type].category
            if cat in ("habitable",) or r.type == "kitchen":
                tot += 1
                hab += 1
                n = len(counts.get(r.id, ()))
                pts += 1.0 if n else 0.0
                if n >= 2:
                    cross += 1
                    pts += 0.25
                    tot += 0.25
            elif r.type == "bathroom":
                tot += 0.5
                pts += 0.5 if counts.get(r.id) else 0.0
    score = 100 * pts / tot if tot else 100.0
    return score, f"{cross} of {hab} habitable rooms/kitchens have windows on two sides (cross-ventilation)."


def _depths(fl: FloorPlan) -> dict[str, int]:
    start = fl.entrance_room_id or next((r.id for r in fl.rooms if r.type == "staircase"), None)
    g: dict[str, set[str]] = {}
    for e in fl.access:
        g.setdefault(e.a, set()).add(e.b)
        g.setdefault(e.b, set()).add(e.a)
    d = {start: 0} if start else {}
    dq = deque([start] if start else [])
    while dq:
        c = dq.popleft()
        for n in g.get(c, ()):
            if n not in d:
                d[n] = d[c] + 1
                dq.append(n)
    return d


def circulation(plan: BuildingPlan) -> tuple[float, str]:
    total = circ = 0.0
    depth_sum = n = 0
    for fl in plan.floors:
        for r in fl.rooms:
            if r.is_open:
                continue
            total += r.clear_area_m2
            if r.type in ("passage", "lobby"):
                circ += r.clear_area_m2
        for rid, dpt in _depths(fl).items():
            depth_sum += dpt
            n += 1
    ratio = circ / total if total else 0
    avg = depth_sum / n if n else 0
    score = _clamp(100 - 150 * ratio - 10 * max(0.0, avg - 1.8))
    return score, f"Dedicated corridor/lobby area {ratio * 100:.0f}% of floor area; average {avg:.1f} doors from the entrance."


def privacy(plan: BuildingPlan) -> tuple[float, str]:
    penalties = []
    for fl in plan.floors:
        types = {r.id: r.type for r in fl.rooms}
        for e in fl.access:
            pair = {types.get(e.a), types.get(e.b)}
            if pair == {"bedroom", "living"}:
                penalties.append("a bedroom opens directly off the living room")
            if "bathroom" in pair and "living" in pair:
                penalties.append("a bathroom opens directly off the living room")
            if "bathroom" in pair and "kitchen" in pair:
                penalties.append("a bathroom opens into the kitchen")
    score = _clamp(100 - 20 * len(penalties))
    return score, ("No privacy conflicts detected." if not penalties else
                   "Trade-offs: " + "; ".join(sorted(set(penalties))) + ".")


def compactness(plan: BuildingPlan) -> tuple[float, str]:
    vals = []
    for fl in plan.floors:
        for r in fl.rooms:
            if CATALOG[r.type].category in ("habitable", "service") and r.clear.short_side > 0:
                ar = r.clear.long_side / r.clear.short_side
                vals.append(max(0.0, 1 - (ar - 1) / max(0.1, r.spec.max_aspect - 1) * 0.6))
    score = 100 * sum(vals) / len(vals) if vals else 100.0
    return score, "Higher when rooms are closer to square, which makes furniture layout easier."


def plumbing(plan: BuildingPlan) -> tuple[float, str]:
    wet = clustered = 0
    for fl in plan.floors:
        types = {r.id: r.type for r in fl.rooms}
        nbs: dict[str, set[str]] = {}
        for w in fl.walls:
            if len(w.rooms) == 2:
                a, b = w.rooms
                nbs.setdefault(a, set()).add(b)
                nbs.setdefault(b, set()).add(a)
        for rid, t in types.items():
            if t in WET:
                wet += 1
                if any(types.get(n) in WET for n in nbs.get(rid, ())):
                    clustered += 1
    score = 100 * clustered / wet if wet else 100.0
    return score, f"{clustered} of {wet} wet rooms share a wall with another wet room (shorter plumbing runs)."


def score_candidate(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, prefs: Preferences) -> CandidateScore:
    if not report.valid:
        raise ValueError("Only valid candidates may be scored")
    comps: list[ScoreComponent] = []

    def add(key, label, fn_result, weight):
        s, e = fn_result
        comps.append(ScoreComponent(key=key, label=label, score=round(s, 1), weight=round(weight, 3), explanation=e))

    add("area_fit", "Room size fit", area_fit(plan), 0.25)
    add("daylight", "Daylight & ventilation", daylight(plan), 0.15 * LEVEL_FACTOR[prefs.ventilation_priority])
    add("circulation", "Circulation efficiency", circulation(plan), 0.15 * LEVEL_FACTOR[prefs.circulation_priority])
    add("privacy", "Privacy", privacy(plan), 0.10 * LEVEL_FACTOR[prefs.privacy_priority])
    add("compactness", "Room proportions", compactness(plan), 0.10)
    add("plumbing", "Plumbing grouping", plumbing(plan), 0.05)
    if len(plan.floors) > 1:
        ratios = [wall_alignment_ratio(a, b) for a, b in zip(plan.floors, plan.floors[1:])]
        add("stacking", "Wall stacking between floors", (100 * sum(ratios) / len(ratios),
                                                          "Share of upper-floor interior walls sitting on walls below."), 0.08)
    if vastu.enabled and vastu.score is not None:
        add("vastu", "Vastu preferences", (vastu.score, f"Weighted share of selected Vastu preferences met "
                                                        f"(profile {vastu.profile_id} v{vastu.profile_version})."),
            VASTU_WEIGHT[prefs.vastu_strength])
    wsum = sum(c.weight for c in comps)
    total = sum(c.score * c.weight for c in comps) / wsum if wsum else 0.0
    return CandidateScore(total=round(total, 1), components=comps)
