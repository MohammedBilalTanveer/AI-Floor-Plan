"""Choosing which finished plans to show: diversity, ranking, and the plain-language highlights /
compromises shown on each option card."""
from __future__ import annotations

from typing import Protocol

from app.domain.findings import Candidate, ValidationReport, VastuReport
from app.domain.plan import BuildingPlan, FloorPlan
from app.rules.vastu import not_met_text


class _HasFloor(Protocol):
    floor: FloorPlan


def diverse(cands: list[_HasFloor], k: int) -> list:
    """First candidate of each distinct room-type/zone mix, up to k (single-floor pre-selection)."""
    picked: list = []
    seen: set = set()
    for c in cands:
        key = tuple(sorted((r.type, r.zone) for r in c.floor.rooms))
        if key in seen:
            continue
        seen.add(key)
        picked.append(c)
        if len(picked) >= k:
            break
    return picked


# A plan is only worth showing if it is close to the best one and genuinely different from those
# already picked: score - SIMILARITY_PENALTY x (similarity to the closest picked plan).
SCORE_WINDOW = 12.0
SIMILARITY_PENALTY = 25.0
# Plans within NEAR_TIE points overall are practically equal; with Vastu on, one that is at least
# VASTU_TIE_MARGIN points better on Vastu is shown first.
NEAR_TIE = 1.0
VASTU_TIE_MARGIN = 5.0
LEAD_NOTE = "Shown first: practically tied on overall score, with better Vastu"


def _zone_mix(c: Candidate) -> list[tuple[int, str, str]]:
    return sorted((f.level, r.type, r.zone) for f in c.plan.floors for r in f.rooms)


def _ground_stair(c: Candidate):
    g = c.plan.floor(0)
    st = next((r for r in g.rooms if r.type == "staircase"), None) if g else None
    return (round(st.rect.x), round(st.rect.y), round(st.rect.w), round(st.rect.h)) if st else None


def similarity(a: Candidate, b: Candidate) -> float:
    """0 (unrelated) .. 1 (practically the same plan)."""
    same_tree = a.plan.generator.tree_signatures.get(0, "") == b.plan.generator.tree_signatures.get(0, "")
    stair = _ground_stair(a)
    same_stair = stair is not None and stair == _ground_stair(b)
    ma, mb = _zone_mix(a), _zone_mix(b)
    sa, sb = set(ma), set(mb)
    jaccard = len(sa & sb) / len(sa | sb) if sa | sb else 1.0
    return 0.5 * same_tree + 0.3 * same_stair + 0.2 * jaccard


def _lead(pool: list[Candidate]) -> Candidate:
    """The plan shown first: the best score, unless a near-tie has clearly better Vastu."""
    top = pool[0]
    if not top.vastu.enabled or top.vastu.score is None:
        return top
    close = [c for c in pool if top.score.total - c.score.total <= NEAR_TIE and c.vastu.score is not None]
    best = max(close, key=lambda c: (c.vastu.score, c.score.total))
    return best if best.vastu.score - top.vastu.score >= VASTU_TIE_MARGIN else top


def select_final(out: list[Candidate], k: int) -> list[Candidate]:
    """The best few plans that are worth comparing (labelled Option A, B, ...): the top-scoring plan (or a
    near-tie with clearly better Vastu), then repeatedly the plan with the best score-minus-similarity among
    those within SCORE_WINDOW points of it.
    Deterministic: ties fall back to tree signature and mirroring."""
    def tie(c: Candidate):
        return (c.plan.generator.tree_signatures.get(0, ""), c.plan.generator.mirrored)

    out.sort(key=lambda c: (-c.score.total, *tie(c)))
    seen: set = set()
    unique: list[Candidate] = []
    for c in out:  # exact duplicates (same rooms in the same zones on every floor) never take a slot
        key = tuple(_zone_mix(c))
        if key not in seen:
            seen.add(key)
            unique.append(c)
    if not unique:
        return []
    best = unique[0].score.total
    pool = [c for c in unique if c.score.total >= best - SCORE_WINDOW]
    if len(pool) < 2:
        pool = unique[:2]  # always offer a second option when one exists
    lead = _lead(pool)
    picked = [lead]
    rest = [c for c in pool if c is not lead]
    while rest and len(picked) < k:
        nxt = max(rest, key=lambda c: (c.score.total - SIMILARITY_PENALTY * max(similarity(c, p) for p in picked),
                                       -unique.index(c)))
        picked.append(nxt)
        rest.remove(nxt)
    picked = [lead] + sorted(picked[1:], key=lambda c: (-c.score.total, *tie(c)))
    if lead is not pool[0]:
        lead.highlights = [LEAD_NOTE, *lead.highlights]
    for i, c in enumerate(picked):
        c.rank = i + 1
        c.label = f"Option {chr(65 + i)}"
    return picked


def highlights(plan: BuildingPlan, vastu: VastuReport, score) -> list[str]:
    out = []
    best = sorted(score.components, key=lambda c: -c.score)[:2]
    for c in best:
        out.append(f"{c.label}: {c.score:.0f}/100")
    if vastu.enabled:
        scored = [o for o in vastu.outcomes if o.outcome != "not_evaluated"]
        met = [o for o in scored if o.outcome == "met"]
        if met:
            out.append(f"Vastu: {len(met)} of {len(scored)} placements as preferred")
    return out


def compromises(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, dropped: list[str]) -> list[str]:
    out = list(dropped)
    for f in report.findings:
        if f.severity == "warning":
            out.append(f.message)
    if vastu.enabled:
        for o in vastu.outcomes:
            if o.outcome == "not_met":
                out.append(not_met_text(o))
    return out[:10]
