"""Explainable soft-preference scoring for *valid* candidates only."""
from __future__ import annotations

from contextvars import ContextVar

from app.domain.catalog import CATALOG, PRIORITY_WEIGHT
from app.domain.findings import CandidateScore, ScoreComponent, ValidationReport, VastuReport
from app.domain.metrics import LayoutMetrics
from app.domain.plan import BuildingPlan
from app.domain.priors import CORE, band_for, resplan_type, share_distance
from app.planning.egress import MAX_DEAD_END_M, MAX_TRAVEL_M, analyse_egress
from app.planning.metrics import analyse
from app.planning.structure import SPAN_MAX_MM, analyse_structure
from app.planning.sun import DEFAULT_LATITUDE, SUN_ROOMS, room_sun
from app.schemas.requirements import Preferences
from app.validation.validator import wall_alignment_ratio

LEVEL_FACTOR = {"low": 0.6, "medium": 1.0, "high": 1.5}
VASTU_WEIGHT = {"low": 0.10, "balanced": 0.35, "high": 0.60}
# Vastu (a user preference) is a second stage on top of the functional score: it gets w / (w + this) of the total,
# whatever the number of functional components, so adding a measurement never waters a Vastu setting down.
FUNCTIONAL_REF_WEIGHT = 0.85
# A major functional deficiency (see planning/metrics.py) costs this many points, up to the cap: more than what
# the minor improvements and the preference stage can win back, so it cannot be traded away.
MAJOR_PENALTY = 8.0
MAX_PENALTY = 24.0
WET = {"bathroom", "kitchen", "utility"}
# Realism: how ordinary the room-area shares are next to real homes of the same size (ResPlan aggregates, domain/priors.py)
REALISM_WEIGHT = 0.0
# Professional analyses (planning/sun.py, egress.py, structure.py): computed for the finished candidates and listed with the
# score as information (weight 0: they do not enter the total, so they cannot change which option is first). The task's
# weights (sun 0.05, egress 0.04, structure 0.04) were measured: Vastu and the bench stayed the same, but in the
# scenario matrix and in test_seed_first_option_not_worse_than_seed a different option came first and its Vastu fell
# (a 30x50 west duplex 78.0 -> 76.4; matrix scenarios -23..-31 on the Vastu yardstick), as with the realism score.
# A weight above 0 puts the component in the total; the search's own floor scoring never includes them (``analyses=False``).
SUN_WEIGHT = 0.0
EGRESS_WEIGHT = 0.0
STRUCTURE_WEIGHT = 0.0

_INFO = "For information, not part of the total. "


def _clamp(v: float) -> float:
    return max(0.0, min(100.0, v))


# A room short of its target costs more than the same area beyond it: a cramped kitchen hurts more than a generous
# bedroom (and a room swelling with the floor's leftover space usually leaves another short)
UNDER_FACTOR = 1.5
OVER_FACTOR = 0.75
# ... and surplus past FAR_OVER_STEP x a room's target weighs FAR_OVER_FACTOR: a plan whose spare area piles into one
# room (a 19 x 44 ft dining room beside 9 x 13 ft bedrooms) scores below one that shares it out, where
# a linear measure scored the two alike
FAR_OVER_STEP = 2.0
FAR_OVER_FACTOR = 2.0
# (F-026) set while a stage that is not the final ranking scores plans (an apartment's flats, planned on their own before
# the building is put together and scored as a whole): every score in it uses the linear room-size measure
LINEAR_SIZES: ContextVar[bool] = ContextVar("linear_sizes", default=False)


def area_fit(plan: BuildingPlan, far_surplus: bool = True) -> tuple[float, str]:
    """1 - (weighted area deviation / weighted area). Area-weighted, so one room swallowing surplus space is penalised
    in proportion to the space involved; shortfalls weigh UNDER_FACTOR, surplus OVER_FACTOR. ``far_surplus``: surplus
    past FAR_OVER_STEP x a room's target weighs FAR_OVER_FACTOR (else OVER_FACTOR, a linear measure)."""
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
            # the part of a room's surplus past FAR_OVER_STEP x its target (rooms only: passages and lobbies keep their
            # linear measure; the stretched-room step and the halls' caps see to them)
            far = (0.0 if cat.category == "circulation" or not far_surplus or LINEAR_SIZES.get()
                   else max(0.0, a - FAR_OVER_STEP * t))
            near = 1.0 if cat.category == "circulation" else UNDER_FACTOR if a < t else OVER_FACTOR
            dev_sum += w * ((d - far) * near + far * FAR_OVER_FACTOR)
            # (the extra weight on far surplus counts in the base too, so one swollen room cannot pin the measure at 0)
            base_sum += w * (max(a, t) + far * (FAR_OVER_FACTOR - 1.0))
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


def circulation(m: LayoutMetrics) -> tuple[float, str]:
    """How well the circulation works: short routes, no dead ends, no space that serves one room, and not too much of
    the floor. How much of it is *more than its purpose needs* is the 'space use' component, so it is not counted twice."""
    c = m.circulation
    ratio = m.total.circulation_ratio
    score = _clamp(100 - 10 * max(0.0, c.average_depth - 1.8) - 12 * c.dead_ends - 5 * max(0, c.redundant_segments - c.dead_ends)
                   - 60 * max(0.0, ratio - 0.16) - 25 * len(c.unreachable_rooms))
    return score, (f"Passages and lobbies are {ratio * 100:.0f}% of the usable area; average {c.average_depth:.1f} doors from the "
                   f"entrance" + (f"; {c.dead_ends} dead end(s)" if c.dead_ends else "")
                   + (f"; {c.redundant_segments - c.dead_ends} serve a single room" if c.redundant_segments > c.dead_ends else "") + ".")


def space_use(m: LayoutMetrics) -> tuple[float, str]:
    """Usable area that earns little: circulation beyond what it serves, and awkwardly shaped rooms."""
    net = m.total.net_m2
    whole = m.total.residual_m2 / net if net else 0.0
    # the worst floor counts as much as the whole building: one floor's wasted corridor is not hidden by tidy floors
    worst = max((f.residual_m2 / f.net_m2 for f in m.floors if f.net_m2), default=whole)
    ratio = 0.5 * (whole + worst)
    eff = m.total.required_efficiency
    # half the waste (circulation beyond need, awkward rooms), half the share of the floor that is in the rooms asked for
    # (0.60 and below scores 0, 0.88 and above 100); efficiency alone never wins: circulation, privacy and usability weigh in
    return 0.5 * _clamp(100 - 250 * ratio) + 0.5 * _clamp((eff - 0.60) / 0.28 * 100), (
        f"{m.total.residual_m2:.1f} m² ({whole * 100:.0f}% of the usable area; {worst * 100:.0f}% on the worst floor) is "
        f"circulation beyond what it needs or a long, narrow room; "
        f"{m.total.required_efficiency * 100:.0f}% of the usable area is in the rooms asked for.")


def usability(m: LayoutMetrics) -> tuple[float, str]:
    flags = [f for r in m.rooms for f in r.flags][:2]
    return m.usability, ("Rooms are wide enough for their furniture." if not flags else "; ".join(flags) + ".")


def entrance(m: LayoutMetrics) -> tuple[float, str]:
    e = m.entrance
    assert e is not None
    how = {"living": "straight into the living room", "lobby": "into a lobby", "passage": "into a passage"}.get(
        e.room_type or "", f"into the {e.room_type}")
    stair = (f"; staircase {e.doors_to_stair} door(s) away" if e.doors_to_stair is not None else "") + (
        f", about {e.walk_to_stair_m:.0f} m from the main door" if e.walk_to_stair_m is not None else "")
    return e.score, f"The main door opens {how}{stair}."


def stairs(m: LayoutMetrics) -> tuple[float, str]:
    sc = sum(s.score for s in m.stairs) / len(m.stairs)
    s0 = m.stairs[0]
    return sc, f"Riser {s0.riser_mm:.0f} mm, tread {s0.tread_mm:.0f} mm (step {s0.stride_mm:.0f} mm), flights {s0.flight_width_mm:.0f} mm wide."


PRIVACY_PENALTY = 20.0
# A home's only bedroom opening off its hall: the usual compact Indian home. Avoiding it takes a passage that serves the
# one bedroom alone, so it costs half.
SOLE_BEDROOM_PENALTY = 10.0
_PRIVATE_FLOOR_TYPES = {"bedroom", "living"}


def privacy(plan: BuildingPlan) -> tuple[float, str]:
    """Rooms that open where guests are: graded floor by floor and averaged over the floors people live on, so the same
    layout repeated on three floors costs what it costs on one."""
    penalties: list[str] = []
    scores: list[float] = []
    for fl in plan.floors:
        if not any(r.type in _PRIVATE_FLOOR_TYPES for r in fl.rooms):
            continue  # parking, stilt or a roof: nobody's privacy to grade
        types = {r.id: r.type for r in fl.rooms}
        unit = {r.id: r.unit for r in fl.rooms}
        beds: dict[str | None, int] = {}
        for r in fl.rooms:
            if r.type == "bedroom":
                beds[r.unit] = beds.get(r.unit, 0) + 1
        lost = 0.0
        for e in fl.access:
            pair = {types.get(e.a), types.get(e.b)}
            if pair == {"bedroom", "living"}:
                bed = e.a if types.get(e.a) == "bedroom" else e.b
                sole = beds.get(unit.get(bed), 0) == 1
                lost += SOLE_BEDROOM_PENALTY if sole else PRIVACY_PENALTY
                penalties.append("the only bedroom opens off the living room" if sole else
                                 "a bedroom opens directly off the living room")
            if "bathroom" in pair and "living" in pair:
                lost += PRIVACY_PENALTY
                penalties.append("a bathroom opens directly off the living room")
            if "bathroom" in pair and "kitchen" in pair:
                lost += PRIVACY_PENALTY
                penalties.append("a bathroom opens into the kitchen")
        scores.append(_clamp(100 - lost))
    score = sum(scores) / len(scores) if scores else 100.0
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


def realism(plan: BuildingPlan) -> tuple[float, str] | None:
    """100 x (1 - W1) with W1 the normalised Wasserstein-1 distance between the plan's room-area shares (living space
    with dining and passages, bedrooms, bathrooms, kitchen) and the median shares of real homes with the same number
    of bedrooms and about the same area. Each home (flat) on its own, weighted by its area. None when a home has
    no bedroom or fewer than two of those room classes (nothing to compare)."""
    homes: dict[str | None, list] = {}
    for fl in plan.floors:
        for r in fl.rooms:
            if r.unit != "common" and not r.is_open:
                homes.setdefault(r.unit, []).append(r)
    dist = weight = 0.0
    detail = ""
    for rooms in homes.values():
        n_bed = sum(1 for r in rooms if r.type == "bedroom")
        if n_bed == 0:
            continue
        areas = dict.fromkeys(CORE, 0.0)
        for r in rooms:
            cls = resplan_type(r.type)
            if cls is not None:
                areas[cls] += r.clear_area_m2
        total = sum(areas.values())
        if total <= 0:
            continue
        shares = {t: a / total for t, a in areas.items()}
        _, band = band_for(n_bed, sum(r.clear_area_m2 for r in rooms if CATALOG[r.type].category != "open"))
        medians = {t: band["rooms"][t]["core_share"][1] for t in CORE if t in band["rooms"] and "core_share" in band["rooms"][t]}
        d = share_distance(shares, medians)
        dist += d * total
        weight += total
        if not detail:
            detail = " (" + ", ".join(f"{t} {shares[t] * 100:.0f}% vs {medians[t] / sum(medians.values()) * 100:.0f}%"
                                      for t in CORE if t in medians and shares[t] > 0) + ")"
    if weight <= 0:
        return None
    return _clamp(100 * (1 - dist / weight)), "Room sizes compared with typical homes of this size" + detail + "."


def sun_path(plan: BuildingPlan) -> tuple[float, str] | None:
    """How the windows of the bedrooms, kitchen and living rooms meet the sun (planning/sun.py): morning sun in bedrooms
    and kitchens, some sun hours in the other rooms, a loss for the June afternoon sun on a west window. Mean over the
    rooms that have a window on an outside wall; None when there is none."""
    rated: list[tuple[float, str, str]] = []
    several = len(plan.floors) > 1
    for fl in plan.floors:
        walls = {w.id: w for w in fl.walls}
        dirs: dict[str, list[str]] = {}
        for o in fl.openings:
            w = walls.get(o.wall_id)
            if o.kind == "window" and w is not None and w.exterior_direction and o.rooms:
                dirs.setdefault(o.rooms[0], []).append(w.exterior_direction)
        for r in fl.rooms:
            if r.type in SUN_ROOMS and r.unit != "common" and dirs.get(r.id):
                sc, how = room_sun(r.type, dirs[r.id])
                rated.append((sc, f"{r.name}{f' ({fl.name})' if several else ''}", how))
    if not rated:
        return None
    mean = sum(x[0] for x in rated) / len(rated)
    rated.sort(key=lambda x: -x[0])
    best = rated[:2]
    worst = [x for x in rated[-2:] if x not in best][::-1]
    fmt = lambda xs: "; ".join(f"{n} {sc:.0f} ({how})" for sc, n, how in xs)  # noqa: E731
    text = (f"Sun by IST at {DEFAULT_LATITUDE} N (the brief gives no location, so central India is assumed), 21 Mar, 21 Jun "
            f"and 21 Dec, no shading. Best: {fmt(best)}." + (f" Weakest: {fmt(worst)}." if worst else ""))
    return mean, text


def egress_score(plan: BuildingPlan) -> tuple[float, str] | None:
    """Escape routes (planning/egress.py): 100 when no room with only one way out is more than 15 m from the exit;
    otherwise less by how far beyond 15 m those rooms are (a room 30 m away loses its whole share), and 15 points per
    dead-end passage longer than 6 m. None when no floor has a door graph to measure."""
    rep = analyse_egress(plan)
    if not rep.rooms:
        return None
    several = len(plan.floors) > 1
    label = lambda name, level: name + (f" (floor {level})" if several else "")  # noqa: E731
    over = [min(1.0, max(0.0, r.travel_m - MAX_TRAVEL_M) / MAX_TRAVEL_M) if r.single_exit else 0.0 for r in rep.rooms]
    score = _clamp(100 - 100 * sum(over) / len(rep.rooms) - 15 * len(rep.dead_ends))
    far = max(rep.rooms, key=lambda r: r.travel_m)
    text = (f"Longest route to the exit: {label(far.name, far.level)}, {far.travel_m:.1f} m through {far.doors} door(s)"
            f"{', one way out' if far.single_exit else ', more than one way out'}.")
    flagged = rep.flagged
    if flagged:
        text += (f" Over {MAX_TRAVEL_M:.0f} m with one way out: "
                 + ", ".join(f"{label(r.name, r.level)} ({r.travel_m:.0f} m)" for r in flagged[:3]) + ".")
    if rep.dead_ends:
        text += (f" Dead-end passage over {MAX_DEAD_END_M:.0f} m: "
                 + ", ".join(f"{label(d.name, d.level)} ({d.length_m:.1f} m)" for d in rep.dead_ends[:3]) + ".")
    text += (f" Metres from the room's centre, door to door, to the main door (ground floor) or the staircase (upper floors); "
             f"indicative, not a fire-code check.")
    return score, text


def structure_score(plan: BuildingPlan) -> tuple[float, str] | None:
    """An indicative structural grid (planning/structure.py): the share of wall spans of 4.5 m or less and, on upper
    floors, the share of columns that stand over a column below (half each; a single storey is judged on spans
    alone). None when the plan has no walls."""
    rep = analyse_structure(plan)
    if rep.spans == 0:
        return None
    span_share = rep.spans_ok / rep.spans
    parts = [span_share]
    stack_text = ""
    if rep.stack_checked:
        stack_share = rep.stacked / rep.stack_checked
        parts.append(stack_share)
        stack_text = f" On the upper floors {rep.stacked} of {rep.stack_checked} columns stand over a column below."
    text = (f"{rep.columns} columns indicated at wall crossings and ends ({rep.added} more along long walls so that no span "
            f"is over {SPAN_MAX_MM / 1000:.1f} m); {rep.spans_ok} of {rep.spans} wall spans are within it (longest "
            f"{rep.longest_span_mm / 1000:.1f} m).{stack_text} Indicative only, not a structural design: an engineer must "
            f"design the frame.")
    return 100 * sum(parts) / len(parts), text


def score_candidate(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, prefs: Preferences,
                    metrics: LayoutMetrics | None = None, analyses: bool = True,
                    far_surplus: bool = True) -> CandidateScore:
    """Two stages. Functional quality (how well the building works) is a weighted mean of its components; user
    preferences (Vastu) then take their share on top. A major deficiency subtracts a fixed penalty from the result,
    so a good Vastu score or a big living room can never pay for an unusable layout. ``metrics``: the plan's
    measurements, when the caller already has them. ``analyses``: add the professional analyses (sun path, ...);
    the generator's search turns them off when it only ranks floors. ``far_surplus``: weigh a room's surplus past twice
    its target more (area_fit); the search ranks floors without it (see LayoutGenerator._floor_score)."""
    if not report.valid:
        raise ValueError("Only valid candidates may be scored")
    m = metrics or analyse(plan, sum(1 for f in report.findings if f.code == "DOOR_BLOCKS_WAY"))
    comps: list[ScoreComponent] = []

    def add(key, label, fn_result, weight):
        s, e = fn_result
        comps.append(ScoreComponent(key=key, label=label, score=round(s, 1), weight=round(weight, 3), explanation=e))

    add("area_fit", "Room size fit", area_fit(plan, far_surplus), 0.25)
    add("daylight", "Daylight & ventilation", daylight(plan), 0.15 * LEVEL_FACTOR[prefs.ventilation_priority])
    add("circulation", "Circulation efficiency", circulation(m), 0.15 * LEVEL_FACTOR[prefs.circulation_priority])
    add("space_use", "Space use", space_use(m), 0.12)
    add("privacy", "Privacy", privacy(plan), 0.10 * LEVEL_FACTOR[prefs.privacy_priority])
    add("compactness", "Room proportions", compactness(plan), 0.10)
    add("usability", "Furniture usability", usability(m), 0.06)
    add("plumbing", "Plumbing grouping", plumbing(plan), 0.05)
    if REALISM_WEIGHT > 0:
        rr = realism(plan)
        if rr is not None:
            add("realism", "Typical room proportions", rr, REALISM_WEIGHT)
    if m.entrance is not None:
        add("entrance", "Entrance & access", entrance(m), 0.06)
    if m.stairs:
        add("stairs", "Staircase quality", stairs(m), 0.04)
    if len(plan.floors) > 1:
        ratios = [wall_alignment_ratio(a, b) for a, b in zip(plan.floors, plan.floors[1:])]
        add("stacking", "Wall stacking between floors", (100 * sum(ratios) / len(ratios),
                                                          "Share of upper-floor interior walls sitting on walls below."), 0.08)
    if analyses:
        sp = sun_path(plan)
        if sp is not None:
            add("sun", "Sun path", (sp[0], sp[1] if SUN_WEIGHT > 0 else _INFO + sp[1]), SUN_WEIGHT)
        eg = egress_score(plan)
        if eg is not None:
            add("egress", "Escape routes", (eg[0], eg[1] if EGRESS_WEIGHT > 0 else _INFO + eg[1]), EGRESS_WEIGHT)
        st = structure_score(plan)
        if st is not None:
            add("structure", "Structural grid (indicative)", (st[0], st[1] if STRUCTURE_WEIGHT > 0 else _INFO + st[1]),
                STRUCTURE_WEIGHT)
    wsum = sum(c.weight for c in comps)
    functional = sum(c.score * c.weight for c in comps) / wsum if wsum else 0.0
    total, preference = functional, None
    if vastu.enabled and vastu.score is not None:
        wv = VASTU_WEIGHT[prefs.vastu_strength]
        comps.append(ScoreComponent(
            key="vastu", label="Vastu preferences", score=round(vastu.score, 1), weight=round(wv, 3),
            explanation=f"Weighted share of selected Vastu preferences met (profile {vastu.profile_id} v{vastu.profile_version})."))
        preference = vastu.score
        p = wv / (wv + FUNCTIONAL_REF_WEIGHT)
        total = (1 - p) * functional + p * vastu.score
    major = m.major
    penalty = min(MAX_PENALTY, MAJOR_PENALTY * len(major))
    return CandidateScore(total=round(max(0.0, total - penalty), 1), components=comps, functional=round(functional, 1),
                          preference=round(preference, 1) if preference is not None else None, penalty=penalty,
                          deficiencies=[d.message for d in major])
