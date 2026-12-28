"""Choosing which finished plans to show: diversity, ranking, and the plain-language highlights /
compromises shown on each option card."""
from __future__ import annotations

from typing import Protocol

from app.domain.findings import Candidate, ValidationReport, VastuReport
from app.domain.metrics import LayoutMetrics
from app.domain.plan import BuildingPlan, FloorPlan
from app.planning.metrics import WALK_TO_STAIR_OK_M, analyse
from app.planning.scoring import score_candidate
from app.rules.anchors import anchor_summary_text
from app.rules.vastu import ZONE_NAMES, evaluate_vastu, grouped, not_met_text, parent_profile_id, violations
from app.schemas.requirements import Preferences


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
# Vastu set to "high": the person asked for Vastu first, so a wider tie on overall score (and a smaller Vastu lead)
NEAR_TIE_HIGH = 4.0
VASTU_TIE_MARGIN_HIGH = 2.5
LEAD_NOTE = "Shown first: practically tied on overall score, with better Vastu"
# A profile that extends another (vastu-detailed over vastu-common) only refines it: the plan shown first is never more than
# this many points (on the 0-100 Vastu scale, graded by the extended profile's own rules) below the best of the plans that
# break the fewest placements. The extra rules choose among plans that place the rooms equally well; they never trade a
# room's zone for a window or a stair turn.
COMMON_RULES_MARGIN = 1.0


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
    high = top.vastu.strength == "high"
    tie, margin = (NEAR_TIE_HIGH, VASTU_TIE_MARGIN_HIGH) if high else (NEAR_TIE, VASTU_TIE_MARGIN)

    def within(c: Candidate) -> bool:
        # the tie widens with the Vastu lead: ``tie`` overall points for each ``margin`` Vastu points, up to
        # NEAR_TIE_HIGH (a plan 1.5 points behind with 11.4 more Vastu, 98.8 against 87.4, used to lose on a 1-point tie)
        gain = c.vastu.score - top.vastu.score
        return top.score.total - c.score.total <= max(tie, min(NEAR_TIE_HIGH, tie * gain / margin))

    close = [c for c in pool if c.vastu.score is not None and within(c)]
    if not close:
        return top
    best = max(close, key=lambda c: (c.vastu.score, c.score.total))
    return best if best.vastu.score - top.vastu.score >= margin else top


def _parent_score(c: Candidate) -> float | None:
    """The plan's Vastu score on the rules of the profile its own profile extends (None: it extends nothing)."""
    parent = parent_profile_id(c.plan.rule_versions.get("vastu")) if c.vastu.enabled else None
    if parent is None:
        return None
    return evaluate_vastu(c.plan, True, parent, c.vastu.strength or "balanced").score


def _refining(first: list[Candidate], pool: list[Candidate]) -> list[Candidate]:
    """The plans the lead is chosen from (best overall score first): for a profile that extends another, only plans within
    COMMON_RULES_MARGIN of the best score on the extended profile's rules among ``first`` (the plans that break the fewest
    placements); otherwise the pool as it is."""
    if not pool or _parent_score(pool[0]) is None:
        return pool
    score = {id(c): _parent_score(c) or 0.0 for c in first}
    floor = max(score.values()) - COMMON_RULES_MARGIN
    kept = [c for c in first if score[id(c)] >= floor - 1e-9]  # (first is sorted best overall score first)
    return kept or pool


def vastu_tier(c: Candidate) -> int:
    """How many placements strict Vastu rules out (0 when Vastu is off or only a gentle preference)."""
    return len(c.vastu.violations) if c.vastu.enabled and c.vastu.strict else 0


BREAK_UNIT = 1.5  # a bedroom's or a bathroom's rule weight: one such break counts 1
FLAW_UNITS = 2.0  # a major layout flaw counts like the heaviest single break (a master bedroom, kitchen, entrance)


def break_units(c: Candidate) -> float:
    """Strict Vastu's breaks weighed by their rule's weight: a misplaced master bedroom, kitchen or entrance (weight 3)
    counts 2, a toilet or a second bedroom in an avoided zone (1.5) counts 1, so two toilet corners never outrank a
    master bedroom in the wrong quarter of the house. Every break counts at least 1 (never less than the plain count of
    breaks). 0 when Vastu is off or only a gentle preference."""
    if not (c.vastu.enabled and c.vastu.strict):
        return 0.0
    weighted = sum(max(1.0, o.weight / BREAK_UNIT) for o in violations(c.vastu.outcomes))
    return round(max(float(len(c.vastu.violations)), weighted), 2)


def rank_tier(c: Candidate) -> float:
    """The order strict Vastu ranks plans in: its breaks weighed by how much they matter (break_units), plus each major
    layout flaw (a huge lobby, stairs reached through a bedroom, a passage leading nowhere ...) counted like the
    heaviest break (once per floor it is on), so Vastu breaks fewer never buy a plan that does not work."""
    flaws = len(c.metrics.major) if c.metrics is not None else 0
    return break_units(c) + (FLAW_UNITS * flaws if c.vastu.enabled and c.vastu.strict else 0)


def anchors_active(c: Candidate) -> bool:
    """The plan's profile ranks anchor-first (vastu-planwright-priority): NE entrance, SE kitchen, SW master bedroom."""
    a = c.vastu.anchors if c.vastu.enabled else None
    return a is not None and a.ranking_active


def anchor_tier(c: Candidate) -> tuple[int, int]:
    """Anchor-first ranking's leading keys, lower first: (feasible critical anchors missed plus major layout flaws,
    the whole compromise / miss count of the deviation cost). A major flaw counts like a missed anchor, so an anchor
    never buys a plan that does not work; a plan that misses one more anchor never outranks one that misses fewer
    because it scores better elsewhere. (0, 0) when the profile does not rank by anchors."""
    if not anchors_active(c):
        return (0, 0)
    a = c.vastu.anchors
    flaws = len(c.metrics.major) if c.metrics is not None else 0
    return (a.violations + flaws, int(a.deviation_cost))  # type: ignore[union-attr]


def anchor_deviation(c: Candidate) -> float:
    return c.vastu.anchors.deviation_cost if anchors_active(c) else 0.0  # type: ignore[union-attr]


def flaw_tier(c: Candidate) -> int:
    """Anchor-first ranking's first key: major layout flaws (passages taking half the floor, stairs reached through a
    bedroom ...). A plan that does not work never outranks one that does because it meets more anchors; it can still be
    shown after it. 0 when the profile does not rank by anchors (strict Vastu weighs flaws in rank_tier instead)."""
    if not anchors_active(c) or c.metrics is None or _one_flat_of_a_building(c):
        return 0
    return len(c.metrics.major)


def _one_flat_of_a_building(c: Candidate) -> bool:
    """A flat planned on its own before it is joined to an apartment's corridor (its footprint has a corridor side).
    Its flaws are judged on the finished building: alone, the flat's entry hall can read as excess passage that the
    building does not have."""
    ctx = c.plan.plot.context
    return ctx is not None and "corridor" in ctx.sides.values()


def selection_tier(c: Candidate) -> tuple:
    """The groups select_final ranks plans in, before anything else: geometry validity, major flaws, missed critical
    anchors and their whole compromise / miss count (anchor_tier), then strict Vastu's weighed breaks. Plans in the top
    group are the options. The anchors' exact deviation only orders plans inside a group (selection_key): as a group key
    it would leave almost every plan alone in its group, and the options to one plan."""
    return (not c.validation.valid, flaw_tier(c), anchor_tier(c), rank_tier(c))


def selection_key(c: Candidate) -> tuple:
    """The order select_final sorts plans in: its group, then the anchors' exact deviation, then the score."""
    return (*selection_tier(c), anchor_deviation(c), -c.score.total)


# the notes select_final adds; removed first, so selecting the same plans again never repeats them (I-8)
STAIR_CONFLICT_PREFIX = "Vastu and convenience pull apart here"
ANCHOR_RANK_PREFIX = "Critical Vastu anchors"
ANCHOR_LABEL_TEXT = {
    "exact_anchor_match": "Exact Vastu Anchor Match",
    "anchor_compromise": "Vastu Anchor Match — Compromise",
    "best_feasible": "Best Feasible Layout",
    "functional_alternative": "Functional Alternative",
}


def _clear_notes(c: Candidate) -> None:
    c.highlights = [h for h in c.highlights if h != LEAD_NOTE and not h.startswith(ANCHOR_RANK_PREFIX)]
    c.compromises = [x for x in c.compromises if not x.startswith(STAIR_CONFLICT_PREFIX) and x != VASTU_UNMET_NOTE
                     and not x.startswith(ANCHOR_MODE_PREFIX)]


def select_final(out: list[Candidate], k: int) -> list[Candidate]:
    """The best few plans that are worth comparing (labelled Option A, B, ...). With strict Vastu, the options are the
    plans that break the fewest Vastu placements, whatever the rest of their score; plans that break more are shown
    apart, as alternatives, when they work clearly better (see _layout_alternatives). Within that, the top-scoring plan (or a near-tie with clearly better Vastu) leads, then
    repeatedly the plan with the best score-minus-similarity among those within SCORE_WINDOW points of it.
    With an anchor-first profile (vastu-planwright-priority) the order is lexicographic before all of that: critical
    anchors missed (anchor_tier), then the anchors' deviation cost, then the strict Vastu breaks, then the score.
    Deterministic: ties fall back to tree signature and mirroring. Idempotent: selecting the same plans again (the
    generator may, on held door arrangements) gives the same notes once."""
    tie = _tie
    for c in out:
        _clear_notes(c)
    tier = selection_tier
    out.sort(key=lambda c: (*selection_key(c), *tie(c)))
    seen: set = set()
    unique: list[Candidate] = []
    for c in out:  # exact duplicates (same rooms in the same zones on every floor) never take a slot
        key = tuple(_zone_mix(c))
        if anchors_active(c):
            key = tuple((f.level,
                         tuple(sorted((r.id, r.unit, r.is_master, r.rect.x, r.rect.y, r.rect.w, r.rect.h)
                                      for r in f.rooms)),
                         tuple(sorted((o.kind, o.center) for o in f.openings if o.kind in ("main_door", "side_door"))))
                        for f in c.plan.floors)
        if key not in seen:
            seen.add(key)
            unique.append(c)
    if not unique:
        return []
    top_tier = tier(unique[0])
    first = [c for c in unique if tier(c) == top_tier]
    best = first[0].score.total
    pool = [c for c in first if c.score.total >= best - SCORE_WINDOW]
    if len(pool) < 2:
        # always offer a second option when one exists (with strict Vastu, a plan that breaks more of it is offered as
        # an alternative instead, apart from the options)
        tiered = any(tier(c) != top_tier for c in unique)
        pool = first[:2] if len(first) >= 2 or tiered else unique[:2]
    lead_pool = _refining(first, pool)
    lead = _lead(lead_pool)
    picked = [lead]
    rest = [c for c in pool if c is not lead]
    while rest and len(picked) < k:
        nxt = max(rest, key=lambda c: (c.score.total - SIMILARITY_PENALTY * max(similarity(c, p) for p in picked),
                                       -unique.index(c)))
        picked.append(nxt)
        rest.remove(nxt)
    picked = [lead] + sorted(picked[1:], key=lambda c: (*selection_key(c), *tie(c)))
    return _finish(picked, _layout_alternatives(unique, picked), lead is not lead_pool[0])


def _tie(c: Candidate) -> tuple:
    return (c.plan.generator.tree_signatures.get(0, ""), c.plan.generator.mirrored)


def reorder(cands: list[Candidate]) -> list[Candidate]:
    """The plans select_final chose, ordered again by its rules after their scores changed (a swollen hall cut back
    after selection, F-023): the same options and alternatives, the options in selection order with the lead chosen as
    select_final chooses it, labels, ranks and notes renewed. Plans that were not selected are returned as they are."""
    if not cands or any(c.group not in ("main", "alternative") for c in cands):
        return cands
    main = [c for c in cands if c.group == "main"]
    alts = [c for c in cands if c.group == "alternative"]
    if not main:
        return cands
    for c in cands:
        _clear_notes(c)
    main.sort(key=lambda c: (*selection_key(c), *_tie(c)))
    first = [c for c in main if selection_tier(c) == selection_tier(main[0])]
    lead_pool = _refining(first, first)
    lead = _lead(lead_pool)
    picked = [lead] + [c for c in main if c is not lead]
    return _finish(picked, alts, lead is not lead_pool[0])


def _finish(picked: list[Candidate], alts: list[Candidate], promoted: bool) -> list[Candidate]:
    """Labels, ranks and notes for the options (lead first) and the alternatives after them."""
    lead = picked[0]
    if promoted:
        lead.highlights = [LEAD_NOTE, *lead.highlights]
    for i, c in enumerate(picked):
        c.rank = i + 1
        c.label = f"Option {chr(65 + i)}"
        c.group = "main"
    for i, c in enumerate(alts):
        c.rank = len(picked) + i + 1
        c.label = f"Alternative {i + 1}"
        c.group = "alternative"
    everyone = picked + alts
    for c in everyone:
        c.ranking = ranking_reasons(c, everyone)
    for c in picked:
        note = stair_conflict_note(c, alts)
        if note:
            c.ranking.append(note)
            c.compromises = [*c.compromises, note][:10]
    _anchor_labels(picked, alts)
    _anchor_mode_note(picked)
    if all(vastu_tier(c) > 0 for c in picked):  # strict Vastu could not be met by any layout found: say so first
        for c in picked:
            c.ranking = [VASTU_UNMET_NOTE, *c.ranking]
            c.compromises = [VASTU_UNMET_NOTE, *[x for x in c.compromises if x != VASTU_UNMET_NOTE]][:10]
    return everyone


# With strict Vastu the options follow Vastu first. A plan that breaks more of it but works clearly better (stairs near
# the door, less passage, roomier rooms) is still worth seeing: up to this many are shown after them, labelled
# "Alternative", when they beat every option on functional quality by at least ALT_MIN_GAIN points.
MAX_ALTERNATIVES = 2
ALT_MIN_GAIN = 3.0
ALT_NOTE = "Alternative: a better layout than the Vastu options, but it does not follow every Vastu placement."
ALT_OTHER_NOTE = "Alternative: another layout to compare; it does not follow every Vastu placement."


def _functional(c: Candidate) -> float:
    return c.score.functional if c.score.functional is not None else c.score.total


ANCHOR_MODE_PREFIX = "Ranked by the"


def _anchor_mode_note(picked: list[Candidate]) -> None:
    """A profile that does not rank anchor-first (vastu-common, vastu-detailed: a different preference mode the user
    chose) can lead with a plan that meets fewer critical anchors than another option. Say so on that plan, so the
    trade-off is recorded instead of silent (upgrade plan section 6.3, the campaign's Category-E probe)."""
    if not picked or anchors_active(picked[0]):
        return
    lead = picked[0]
    a = lead.vastu.anchors if lead.vastu and lead.vastu.enabled else None
    if a is None:
        return
    better = [c for c in picked[1:] if c.vastu.anchors is not None and c.vastu.anchors.met > a.met]
    if not better:
        return
    other = max(better, key=lambda c: c.vastu.anchors.met)
    note = (f"{ANCHOR_MODE_PREFIX} {lead.vastu.profile_id} profile's own Vastu score: {other.label} meets "
            f"{other.vastu.anchors.met} of {other.vastu.anchors.total} critical placements (entrance, kitchen, master "
            f"bedroom), this one {a.met}. The default profile ranks plans by those placements first.")
    lead.ranking.append(note)
    lead.compromises = [*lead.compromises, note][:10]


def _anchor_labels(picked: list[Candidate], alts: list[Candidate]) -> None:
    """The anchor label of each option (exact match / compromise / best feasible) and of each alternative (functional
    alternative), and one plain ranking line saying how many critical anchors it meets."""
    if not any(anchors_active(c) for c in picked):
        return
    def exact(a) -> bool:
        return a.all_met and a.met == a.total

    exact_exists = any(exact(c.vastu.anchors) for c in picked if anchors_active(c))
    best = min(anchor_tier(c) for c in picked)
    for c in picked + alts:
        a = c.vastu.anchors if anchors_active(c) else None
        if a is None:
            continue
        if c.group == "alternative":
            a.label = "functional_alternative"
        elif exact(a):
            a.label = "exact_anchor_match"
        elif not exact_exists and anchor_tier(c) == best:
            a.label = "best_feasible"  # (nothing exact was found or is reachable: the closest the plot allows)
        else:
            a.label = "anchor_compromise"
        line = (f"{ANCHOR_RANK_PREFIX}: {a.met} of {a.total} exact"
                f"{f' ({a.total - a.feasible} not reachable on this plot)' if a.feasible < a.total else ''}"
                f" — {ANCHOR_LABEL_TEXT[a.label]}.")
        c.ranking = [line, *anchor_summary_text(a), *c.ranking]  # (rebuilt on every selection)
        c.highlights = [line, *c.highlights]  # (cleared by _clear_notes on the next selection)


def _layout_alternatives(unique: list[Candidate], picked: list[Candidate]) -> list[Candidate]:
    if not any(c.vastu.enabled and c.vastu.strict for c in picked) and not any(anchors_active(c) for c in picked):
        return []
    bar = max(_functional(c) for c in picked) + ALT_MIN_GAIN
    lead_anchor = min(anchor_tier(c) for c in picked)
    others = [c for c in sorted(unique, key=lambda c: -_functional(c))
              if c not in picked
              # a plan that follows Vastu (and meets as many anchors) is never an "alternative"
              and (vastu_tier(c) > 0 or anchor_tier(c) > lead_anchor)
              and not any(similarity(c, p) >= 0.9 for p in picked)]
    out: list[Candidate] = []
    for c in others:
        if len(out) >= MAX_ALTERNATIVES or _functional(c) < bar:
            break
        if not any(similarity(c, o) >= 0.9 for o in out):
            out.append(c)
    if not out and len(picked) < 2 and others:
        out = others[:1]  # a single Vastu option: the best other plan is still worth seeing, apart
    return out


# A main option's stairs this much further from the door than an alternative's are worth explaining
STAIR_CONFLICT_GAP_M = 3.0


def _walk(c: Candidate) -> float | None:
    e = c.metrics.entrance if c.metrics is not None else None
    return e.walk_to_stair_m if e is not None else None


def stair_conflict_note(c: Candidate, alts: list[Candidate]) -> str | None:
    """When following Vastu keeps the stairs far from the main door and an alternative has them close: say so,
    with both walks and the zone the nearer stairs stand in (the guide's anchor conflict, made visible)."""
    walk = _walk(c)
    if walk is None or walk <= WALK_TO_STAIR_OK_M:
        return None
    near = [(w, a) for a in alts if (w := _walk(a)) is not None and w <= walk - STAIR_CONFLICT_GAP_M]
    if not near:
        return None
    w, a = min(near, key=lambda x: x[0])
    stair = next((o for o in a.vastu.outcomes if o.rule_id == "V-STAIR" and o.actual_zone), None)
    where = ""
    if stair is not None:
        z = stair.actual_zone
        why = (", a zone Vastu advises against" if z in stair.avoid_zones else
               ", which Vastu does not recommend for stairs" if z not in stair.preferred_zones + stair.acceptable_zones else "")
        where = f", but that puts them in the {ZONE_NAMES[z]}{why}"
    return (f"Vastu and convenience pull apart here: the stairs are {walk:.0f} m from the main door. "
            f"{a.label} has them {w:.0f} m away{where}.")


VASTU_UNMET_NOTE = ("No layout found for this plot and room list follows every key Vastu placement; the options shown "
                    "break the fewest. A wider plot, parking that is not at the front, or fewer rooms on the ground floor "
                    "gives Vastu more room.")


# components that differ by fewer points than this are not worth mentioning when two options are compared
MATERIAL_GAP = 4.0


def ranking_reasons(c: Candidate, picked: list[Candidate]) -> list[str]:
    """Plain-language reasons for where ``c`` sits among the options shown: the biggest differences from the lead
    option, the layout facts behind them, and the stage (functional quality, then preferences) that decided it."""
    lead = picked[0]
    out: list[str] = []
    if c.group == "alternative":
        better = _functional(c) >= _functional(lead) + ALT_MIN_GAIN
        out.append((ALT_NOTE if better else ALT_OTHER_NOTE)
                   + f" Functional quality {_functional(c):.0f}/100 against {_functional(lead):.0f}/100 for {lead.label}.")
    if c is lead:
        out.append(f"Highest overall score of the options shown ({c.score.total:.0f}/100).")
        if len(picked) > 1:
            nxt = picked[1]
            gains = _diffs(c, nxt)
            if gains:
                out.append(f"Ahead of {nxt.label} mainly on {' and '.join(gains)}.")
    else:
        gap = lead.score.total - c.score.total
        behind, ahead = _diffs(lead, c), _diffs(c, lead)
        out.append(f"{abs(gap):.1f} point{'s' if abs(gap) != 1 else ''} {'behind' if gap > 0 else 'ahead of'} {lead.label}"
                   + (f", mainly on {' and '.join(behind)}" if behind and gap > 0 else "") + ".")
        if ahead:
            out.append(f"Better than {lead.label} on {' and '.join(ahead)}.")
        if similarity(c, lead) < 0.5:
            out.append(f"Shown because it is laid out differently from {lead.label}.")
    if c.vastu.enabled and c.vastu.strict:
        if c.vastu.violations:
            out.append(f"Breaks {len(c.vastu.violations)} Vastu placement{'s' if len(c.vastu.violations) > 1 else ''}: "
                       + "; ".join(v.removeprefix("Vastu: ") for v in c.vastu.violations[:3]) + ".")
        else:
            out.append("Follows every key Vastu placement (entrance, kitchen, master bedroom, staircase, pooja, centre).")
    sc = c.score
    if sc.preference is not None and sc.functional is not None:
        out.append(f"Functional quality {sc.functional:.0f}/100; preference (Vastu) {sc.preference:.0f}/100.")
    if sc.penalty:
        out.append(f"{sc.penalty:.0f} points taken off for: {'; '.join(sc.deficiencies)}")
    m = c.metrics
    if m is not None:
        out.append(f"{m.total.required_efficiency * 100:.0f}% of the usable area is in the rooms asked for; passages and lobbies take "
                   f"{m.total.circulation_ratio * 100:.0f}%.")
    return out


def _diffs(a: Candidate, b: Candidate) -> list[str]:
    """Labels of the components where ``a`` beats ``b`` by a material margin, biggest first."""
    other = {x.key: x.score for x in b.score.components}
    gaps = [(x.score - other[x.key], x.label.lower()) for x in a.score.components if x.key in other and x.weight > 0]
    return [f"{label} (+{g:.0f})" for g, label in sorted(gaps, reverse=True) if g >= MATERIAL_GAP][:2]


def highlights(plan: BuildingPlan, vastu: VastuReport, score, metrics: LayoutMetrics | None = None) -> list[str]:
    out = []
    best = sorted((c for c in score.components if c.weight > 0), key=lambda c: -c.score)[:2]  # information-only ones excluded
    for c in best:
        out.append(f"{c.label}: {c.score:.0f}/100")
    if metrics is not None and metrics.total.net_m2:
        out.append(f"{metrics.total.required_efficiency * 100:.0f}% of the usable area is in the rooms asked for")
    if vastu.enabled:
        scored = [o for o in grouped(vastu.outcomes) if o.outcome != "not_evaluated"]  # once per placement, as listed
        met = [o for o in scored if o.outcome == "met"]
        if vastu.strict and not vastu.violations:
            out.append("Vastu: no placement Vastu advises against")
        if met:
            out.append(f"Vastu: {len(met)} of {len(scored)} placements as preferred")
    return out


def compromises(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, dropped: list[str],
                metrics: LayoutMetrics | None = None) -> list[str]:
    out = list(dropped)
    for f in report.findings:
        if f.severity == "warning":
            out.append(f.message)
    if metrics is not None:
        out += [d.message for d in metrics.major]
    if vastu.enabled:
        out += list(dict.fromkeys(vastu.violations))  # strict Vastu: what it rules out comes first (once each)
        for o in vastu.outcomes:
            if o.outcome == "not_met" and not_met_text(o) not in out:
                out.append(not_met_text(o))
    return list(dict.fromkeys(out))[:10]  # a warning repeated on every floor is listed once


def assemble_candidate(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, prefs: Preferences,
                       dropped: list[str], notes: list[str] | None = None) -> Candidate:
    """A validated plan with its measurements, explainable score, highlights and compromises. The one place a
    candidate is put together, so houses, twins and apartments are scored the same way."""
    m = analyse(plan, sum(1 for f in report.findings if f.code == "DOOR_BLOCKS_WAY"))
    score = score_candidate(plan, report, vastu, prefs, metrics=m)
    return Candidate(id=plan.id, rank=0, label="", plan=plan, validation=report, vastu=vastu, score=score,
                     highlights=[*(notes or []), *highlights(plan, vastu, score, m)],
                     compromises=compromises(plan, report, vastu, dropped, m), metrics=m)
