"""AI-Guided Vastu Placement.

1. ``strategy_brief``: what a provider is told about the job (rooms, plot, facing, road sides, the profile's anchors).
2. ``recommend``: a provider (OpenAI, a local Ollama model, or the deterministic rules) proposes a LayoutStrategy;
   ``validate_strategy`` checks it against the schema and the brief and corrects what it may not change (the critical
   anchors, rooms that do not exist, areas out of range), saying so in notes. Any provider failure falls back to the
   rules strategy, so the feature works without a key.
3. The user reviews and accepts it; ``guided_requirements`` turns it into the same brief with the anchor-priority
   profile and zone guidance (Preferences.vastu_guidance). The deterministic engine plans it as any other job: the
   strategy names zones, never geometry.
4. ``compare``: recommended against actual, per room, on the finished plan (with the plan's own Vastu report).
"""
from __future__ import annotations

from app.ai.layout_strategy import (STRATEGY_PROMPT_VERSION, OllamaStrategyProvider, OpenAIStrategyProvider,
                                    RulesStrategyProvider)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.domain.catalog import CATALOG
from app.domain.findings import Candidate
from app.domain.orientation import dominant_zone_in, zone_area_shares_in
from app.rules.anchors import anchor_policy
from app.rules.vastu import GUIDABLE, ZONE_NAMES, load_profile, zone_frame
from app.schemas.layout_strategy import ConflictNote, LayoutStrategy, ZoneRecommendation
from app.schemas.requirements import RequirementsInput, ZoneGuidance

log = get_logger(__name__)

PRIORITY_PROFILE = "vastu-planwright-priority"
ANCHOR_ROOMS = {"main_entrance": "main_entrance", "kitchen": "kitchen", "master_bedroom": "master_bedroom"}
SIDE_ZONES = {"north": ("NW", "N", "NE"), "south": ("SW", "S", "SE"), "east": ("NE", "E", "SE"), "west": ("NW", "W", "SW")}
PROVIDERS = ("auto", "openai", "ollama", "rules")


# ------------------------------------------------------------------------------------------------ 1. the brief
def strategy_brief(inp: RequirementsInput) -> dict:
    """The job as a provider sees it. No project name, ids, owner or free text from the user."""
    prof = load_profile(PRIORITY_PROFILE)
    pol = anchor_policy(prof)
    road = list(inp.plot.road_sides or ([inp.plot.facing] if inp.plot.facing else []))
    reachable = sorted({z for s in road for z in SIDE_ZONES.get(s, ())})
    floors = []
    for f in inp.floors:
        rooms = []
        for r in f.rooms:
            rooms.append({"type": r.type, "count": r.count, **({"master": True} if r.is_master else {}),
                          **({"attached_bathroom": True} if r.attached_bathroom else {}),
                          **({"target_area_m2": _m2(r.target_area, inp.plot.unit)} if r.target_area else {})})
        floors.append({"level": f.level, "use": f.use, "rooms": rooms})
    return {
        "plot": {"width": inp.plot.width, "length": inp.plot.length, "unit": inp.plot.unit, "facing": inp.plot.facing,
                 "road_sides": road},
        "building": {"floors": inp.building.floors, "house_type": inp.building.house_type},
        "floors": floors,
        "profile": PRIORITY_PROFILE,
        "anchors": {k: {"target": v["target"], "secondary": v.get("secondary", [])} for k, v in pol["anchors"].items()},
        "entrance_reachable_zones": reachable,
        "zones": "3x3 grid on the house footprint, north up: NW N NE / W C E / SW S SE",
    }


def _m2(area: float | None, unit: str) -> float | None:
    if area is None:
        return None
    return round(area * (0.092903 if unit == "ft" else 1.0), 1)


def _brief_types(brief: dict) -> set[str]:
    out = {r["type"] for f in brief["floors"] for r in f["rooms"]}
    if "bedroom" in out:
        out.add("master_bedroom")
    return out


# ------------------------------------------------------------------------------------------------ 2. strategies
def rules_strategy(brief: dict) -> dict:
    """The deterministic strategy: each room in the brief in its profile zones; the anchors at their targets; an
    unreachable entrance target reported as a conflict."""
    prof = load_profile(PRIORITY_PROFILE)
    rules = {r["applies_to"]: r for r in prof["rules"]}
    anchors = brief["anchors"]
    types = _brief_types(brief)
    zones = []
    for t in sorted(types):
        if t in anchors:
            a = anchors[t]
            zones.append({"room_type": t, "target_zone": a["target"], "secondary_zones": a["secondary"][:3],
                          "priority": "critical", "reason": f"Critical anchor of the profile: the {ZONE_NAMES[a['target']]}."})
            continue
        r = rules.get(t)
        if not r or not r.get("preferred"):
            continue
        zones.append({"room_type": t, "target_zone": r["preferred"][0],
                      "secondary_zones": (r["preferred"][1:] + r.get("acceptable", []))[:3],
                      "avoid_zones": r.get("avoid", [])[:4], "priority": "medium", "reason": r.get("title", "")[:300]})
    ent = anchors["main_entrance"]
    reachable = brief["entrance_reachable_zones"]
    conflicts = []
    entrance_zone = ent["target"]
    if entrance_zone not in reachable:
        fallback = next((z for z in ent["secondary"] if z in reachable), reachable[0] if reachable else ent["target"])
        conflicts.append({"description": f"The road does not reach the {ZONE_NAMES[ent['target']]}: a main door there "
                                         "would not open to the road.",
                          "affected": ["main_entrance"],
                          "resolution": f"The door goes to the best reachable zone ({ZONE_NAMES[fallback]}); the kitchen "
                                        "and master bedroom anchors stay exact."})
        entrance_zone = fallback
    return {"summary": "Profile placements: main entrance north-east, kitchen south-east, master bedroom south-west; "
                       "the other rooms in their profile zones.",
            "entrance": {"target_zone": entrance_zone, "reason": "Critical anchor (main entrance)."},
            "zones": zones, "conflicts": conflicts, "confidence": 0.7}


def validate_strategy(raw: dict, brief: dict) -> tuple[LayoutStrategy, list[str]]:
    """Schema first (anything unexpected, including any geometry, is refused); then the brief: rooms that are not in it
    are dropped, the critical anchors are kept at the profile's targets, areas outside a room's sensible range are
    clamped. Every correction is a note the user sees."""
    try:
        st = LayoutStrategy.model_validate(raw)
    except Exception as e:  # pydantic.ValidationError: never echo the model's text back
        n = len(getattr(e, "errors", lambda: [])())
        raise AppError(ErrorCode.LLM_OUTPUT_INVALID, f"The recommendation did not match the strategy schema ({n} problem"
                                                     f"{'s' if n != 1 else ''}).", 502)
    notes: list[str] = []
    types = _brief_types(brief)
    anchors = brief["anchors"]
    kept = []
    seen: set[tuple[str, int]] = set()
    for z in st.zones:
        if z.room_type not in types and z.room_type != "main_entrance":
            notes.append(f"Dropped a recommendation for a {z.room_type.replace('_', ' ')}: there is none in the brief.")
            continue
        if (z.room_type, z.level) in seen:
            continue
        seen.add((z.room_type, z.level))
        if z.room_type in anchors and z.target_zone != anchors[z.room_type]["target"]:
            want = anchors[z.room_type]["target"]
            notes.append(f"The {z.room_type.replace('_', ' ')} is a critical anchor: kept in the {ZONE_NAMES[want]} "
                         f"(the recommendation said {ZONE_NAMES[z.target_zone]}).")
            z = z.model_copy(update={"target_zone": want, "priority": "critical"})
        kept.append(z)
    for t, a in anchors.items():
        if t != "main_entrance" and t in types and not any(z.room_type == t for z in kept):
            kept.append(ZoneRecommendation(
                room_type=t, target_zone=a["target"], secondary_zones=a["secondary"][:3], priority="critical",
                reason="Critical anchor of the profile."))
    reachable = brief["entrance_reachable_zones"]
    ent = st.entrance
    if ent.target_zone != anchors["main_entrance"]["target"] and anchors["main_entrance"]["target"] in reachable:
        notes.append("The main entrance is a critical anchor: kept in the north-east, which the road reaches.")
        ent = ent.model_copy(update={"target_zone": anchors["main_entrance"]["target"]})
    conflicts = list(st.conflicts)
    if ent.target_zone not in reachable:
        if not conflicts:
            conflicts.append(ConflictNote(
                description=f"The road does not reach the {ZONE_NAMES[ent.target_zone]}: a main door there would not "
                            "open to the road.",
                affected=["main_entrance"],
                resolution="The engine places the door on the best reachable zone and reports it."))
        notes.append(f"The {ZONE_NAMES[ent.target_zone]} is not reachable from the road; the engine will use the best "
                     "reachable zone and say so.")
    areas = []
    for a in st.areas:
        spec = CATALOG.get(a.room_type)
        if spec is None or a.room_type not in types:
            continue
        lo, hi = spec.min_area_m2, max(spec.target_area_m2 * 2.5, spec.min_area_m2 + 1)
        if not lo <= a.target_m2 <= hi:
            clamped = round(min(max(a.target_m2, lo), hi), 1)
            notes.append(f"{spec.label}: {a.target_m2:g} m² is outside {lo:g}–{hi:g} m²; using {clamped:g} m².")
            a = a.model_copy(update={"target_m2": clamped})
        areas.append(a)
    adj = [x for x in st.adjacencies if x.a in types and x.b in types]
    return st.model_copy(update={"zones": kept, "entrance": ent, "conflicts": conflicts, "areas": areas,
                                 "adjacencies": adj}), notes


def _providers(settings: Settings, choice: str, transport=None) -> list:
    if choice == "rules":
        return []
    chain = settings.llm_chain if choice == "auto" else [choice]
    out = []
    for name in chain:
        if name == "openai":
            p = OpenAIStrategyProvider(settings, transport)
            if p.configured():
                out.append(p)
        elif name == "ollama":
            out.append(OllamaStrategyProvider(settings, transport))
    return out


async def recommend(inp: RequirementsInput, settings: Settings, choice: str = "auto", transport=None) -> dict:
    """A validated strategy for this brief, from the first provider that gives a valid one; the rules strategy when none
    does (``fallback`` then says why, in words that never hold a key or the model's raw text)."""
    if choice not in PROVIDERS:
        raise AppError(ErrorCode.INVALID_INPUT, "Unknown recommendation provider.", 422)
    brief = strategy_brief(inp)
    reasons: list[str] = []
    for p in _providers(settings, choice, transport):
        try:
            raw = await p.recommend(brief)
            st, notes = validate_strategy(raw, brief)
            return {"strategy": st.model_dump(mode="json"), "provider": p.name, "model": p.model,
                    "prompt_version": STRATEGY_PROMPT_VERSION, "notes": notes, "fallback": None, "brief": brief}
        except AppError as e:
            log.info("vastu strategy: provider %s failed: %s", p.name, e.code)
            reasons.append(f"{p.name}: {e.message}")
    if choice in ("openai", "ollama") and not reasons:
        reasons.append(f"{choice}: not configured")
    st, notes = validate_strategy(await RulesStrategyProvider().recommend(brief), brief)
    return {"strategy": st.model_dump(mode="json"), "provider": "rules", "model": None,
            "prompt_version": STRATEGY_PROMPT_VERSION, "notes": notes,
            "fallback": "; ".join(reasons) if reasons else None, "brief": brief}


# ------------------------------------------------------------------------------------------------ 3. execution
def guided_requirements(inp: RequirementsInput, strategy: LayoutStrategy) -> RequirementsInput:
    """The same brief, planned with the anchor-priority profile, high strength, and the strategy's zones as guidance.
    Areas the user did not set take the strategy's (validated) area. Nothing here is geometry."""
    zones: dict[str, list[str]] = {}
    for z in strategy.zones:
        if z.room_type not in GUIDABLE:
            continue
        cur = zones.setdefault(z.room_type, [])
        for zone in [z.target_zone, *z.secondary_zones]:
            if zone not in cur and len(cur) < 3:
                cur.append(zone)
    guidance = [ZoneGuidance(room_type=t, zones=v) for t, v in sorted(zones.items())]  # type: ignore[arg-type]
    area_of = {a.room_type: a.target_m2 for a in strategy.areas}
    floors = []
    for f in inp.floors:
        rooms = []
        for r in f.rooms:
            if r.target_area is None and r.type in area_of:
                per = area_of[r.type] / (0.092903 if inp.plot.unit == "ft" else 1.0)
                r = r.model_copy(update={"target_area": round(per, 1)})
            rooms.append(r)
        floors.append(f.model_copy(update={"rooms": rooms}))
    prefs = inp.preferences.model_copy(update={"vastu_enabled": True, "vastu_profile": PRIORITY_PROFILE,
                                               "vastu_strength": "high", "vastu_guidance": guidance})
    return inp.model_copy(update={"floors": floors, "preferences": prefs})


# ------------------------------------------------------------------------------------------------ 4. comparison
def compare(strategy: LayoutStrategy, cand: Candidate) -> dict:
    """Recommended against actual on a finished plan: per recommended room, where it is (its dominant zone, its share
    in the recommended zone) and whether the recommendation was followed; the entrance and the critical anchors from
    the plan's own Vastu report; adjacencies are advisory and reported as such."""
    plan = cand.plan
    # (the frame the Vastu report itself grades on, so the comparison and the report never disagree about a zone)
    prof = load_profile(PRIORITY_PROFILE)
    frame = zone_frame(plan, prof)
    rule_ids: dict[str, set[str]] = {}
    for rule in prof["rules"]:
        rule_ids.setdefault(rule["applies_to"], set()).add(rule["id"])
    rows = []
    for z in strategy.zones:
        if z.room_type == "main_entrance":
            continue
        if z.room_type == "master_bedroom":
            rooms = [r for f in plan.floors for r in f.rooms if r.is_master]
        else:
            rooms = [r for f in plan.floors for r in f.rooms if r.type == z.room_type and not (
                z.room_type == "bedroom" and r.is_master)]
        if not rooms:
            rows.append({"room_type": z.room_type, "recommended": z.target_zone, "actual": None, "status": "missing",
                         "priority": z.priority, "room_names": []})
            continue
        actual = [dominant_zone_in(r.rect, frame) for r in rooms]
        share = max(zone_area_shares_in(r.rect, frame).get(z.target_zone, 0.0) for r in rooms)
        status = ("followed" if z.target_zone in actual
                  else "secondary" if any(a in z.secondary_zones for a in actual) else "not_followed")
        # the plan's own Vastu grade of these rooms (it counts the share in every preferred zone, so a room whose middle
        # is elsewhere can still be graded met): shown beside the comparison, never instead of it
        ids = {r.id for r in rooms}
        graded = sorted({o.outcome for o in cand.vastu.outcomes
                         if o.rule_id in rule_ids.get(z.room_type, ()) and ids & set(o.room_ids)})
        rows.append({"room_type": z.room_type, "recommended": z.target_zone, "secondary": list(z.secondary_zones),
                     "actual": actual[0] if len(set(actual)) == 1 else actual, "target_share_pct": round(100 * share),
                     "status": status, "priority": z.priority, "room_names": [r.name for r in rooms],
                     "vastu_grade": graded[0] if len(graded) == 1 else graded or None})
    anchors = cand.vastu.anchors
    ent = anchors.entrance if anchors else None
    entrance = {"recommended": strategy.entrance.target_zone, "actual": ent.actual_zone if ent else None,
                "status": ent.status if ent else "not_evaluated", "reason": ent.reason if ent else None}
    followed = sum(1 for r in rows if r["status"] == "followed")
    secondary = sum(1 for r in rows if r["status"] == "secondary")
    return {"rooms": rows, "entrance": entrance, "secondary": secondary,
            "anchors": anchors.model_dump(mode="json") if anchors else None,
            "followed": followed, "total": len(rows),
            "adjacencies": [{"a": a.a, "b": a.b, "relation": a.relation, "status": "advisory"} for a in strategy.adjacencies],
            "vastu_score": cand.vastu.score, "validation_valid": cand.validation.valid}
