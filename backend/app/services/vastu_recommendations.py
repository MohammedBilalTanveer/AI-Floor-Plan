"""AI-Guided Vastu Placement.

1. ``strategy_brief``: what a provider is told about the job (rooms, plot, facing, road sides, the profile's anchors).
2. ``recommend``: a provider (OpenAI, a local Ollama model, or the deterministic rules) proposes a LayoutStrategy;
   ``validate_strategy`` checks it against the schema and the brief and corrects what it may not change (the critical
   anchors, rooms that do not exist, areas out of range), saying so in notes. Any provider failure falls back to the
   rules strategy, so the feature works without a key.
3. The user reviews and accepts it; ``guided_requirements`` turns it into the same brief with the anchor-priority
   profile and zone guidance (Preferences.vastu_guidance). The deterministic engine plans it as any other job: the
   strategy names zones, never geometry.
4. ``compare``: recommended against actual, room by room in each dwelling's own Vastu frame, on the finished plan.
5. ``uplift``: the guided plan against the normal generation of the same brief (``baseline_requirements``: same
   profile, strength and budget, no strategy). The AI is credited only when the measured result improves without a
   functional regression.
"""
from __future__ import annotations

from app.ai.layout_strategy import (STRATEGY_PROMPT_VERSION, OllamaStrategyProvider, OpenAIStrategyProvider,
                                    RulesStrategyProvider)
from app.core.config import Settings
from app.core.errors import AppError, ErrorCode
from app.core.logging import get_logger
from app.domain.catalog import CATALOG
from app.domain.findings import Candidate
from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import dominant_zone_in, zone_area_shares_in, zone_rects_in
from app.rules.anchors import anchor_policy, capacity_share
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
    anchors = {k: {"target": v["target"], "secondary": v.get("secondary", [])} for k, v in pol["anchors"].items()}
    return {
        "plot": {"width": inp.plot.width, "length": inp.plot.length, "unit": inp.plot.unit, "facing": inp.plot.facing,
                 "road_sides": road},
        "building": {"floors": inp.building.floors, "house_type": inp.building.house_type},
        "floors": floors,
        "profile": PRIORITY_PROFILE,
        "profile_version": prof.get("version"),
        "anchors": anchors,
        "entrance_reachable_zones": reachable,
        "zones": "3x3 grid on the house footprint, north up: NW N NE / W C E / SW S SE",
        "feasibility": feasibility(inp, anchors, reachable),
    }


# what the engine cannot do, said to the provider so it never recommends it
UNSUPPORTED = ["rotating the plan to true north (the plot edges are taken to face north, south, east and west)",
               "placing a room by coordinates or dimensions (zones and areas only)",
               "guidance for one floor or one dwelling only (zone guidance applies to that room type everywhere)"]


def feasibility(inp: RequirementsInput, anchors: dict, reachable: list[str]) -> dict:
    """Facts the provider may rely on, all computed here by the application, never by the model: the buildable
    footprint and the size of each Vastu zone on it, every room's minimum size per floor and dwelling, which anchor
    targets the plot can hold or reach, and the conflicts known before planning."""
    from app.services.requirements import validate_requirements  # (requirements imports this package's siblings)

    out: dict = {"orientation": "north is the top of the plot; the plot edges face the four directions",
                 "unsupported": UNSUPPORTED}
    try:
        checked = validate_requirements(inp)
    except Exception:  # an unreadable brief: the provider gets the plot and rooms only
        checked = None
    norm = checked.normalized if checked is not None and checked.status == "ok" else None
    if norm is None:
        out.update(footprint_basis="plot", conflicts=[{"code": "BRIEF_NEEDS_CLARIFICATION",
                                                       "detail": "the brief has open questions; zone sizes are not known"}])
        return out
    sb = norm.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
    across, deep = norm.frontage_mm - sb["left"] - sb["right"], norm.depth_mm - sb["front"] - sb["rear"]
    w, h = (across, deep) if norm.facing in ("north", "south") else (deep, across)
    zone = {"width_m": round(w / 3000, 2), "depth_m": round(h / 3000, 2), "area_m2": round(w * h / 9e6, 1)}
    rooms, conflicts = [], []
    for f in norm.floors:
        kind = {r.id: ("master_bedroom" if r.is_master else r.type) for r in f.rooms}
        for r in f.rooms:
            if r.type in ("passage", "lobby", "staircase", "lift", "foyer"):
                continue
            rooms.append({"level": f.level, "type": r.type, **({"unit": r.unit} if r.unit else {}),
                          **({"master": True} if r.is_master else {}),
                          **({"attached_to": kind.get(r.attached_to, "room")} if r.attached_to else {}),
                          "min_area_m2": round(r.spec.min_area_m2, 1), "min_width_m": round(r.spec.min_short_mm / 1000, 2)})
    status = {"main_entrance": {"target": anchors["main_entrance"]["target"],
                                "feasible": anchors["main_entrance"]["target"] in reachable,
                                **({} if anchors["main_entrance"]["target"] in reachable else
                                   {"code": "ENTRANCE_TARGET_UNREACHABLE"})}}
    if not status["main_entrance"]["feasible"]:
        conflicts.append({"code": "ENTRANCE_TARGET_UNREACHABLE",
                          "detail": f"no road reaches the {ZONE_NAMES[anchors['main_entrance']['target']]}; "
                                    f"reachable zones: {', '.join(reachable) or 'none'}"})
    for anchor, room_type, pick in (("kitchen", "kitchen", lambda r: r.type == "kitchen"),
                                    ("master_bedroom", "bedroom", lambda r: r.is_master)):
        mine = [r for f in norm.floors for r in f.rooms if pick(r)]
        if anchor not in anchors or not mine:
            continue
        r = min(mine, key=lambda x: x.spec.min_area_m2)
        fits = r.spec.min_area_m2 <= zone["area_m2"] + 1e-6 and r.spec.min_short_mm <= min(w, h) / 3 + 1e-6
        status[anchor] = {"target": anchors[anchor]["target"], "feasible": True,
                          "fits_inside_zone": fits, "min_area_m2": round(r.spec.min_area_m2, 1)}
        if not fits:
            status[anchor]["code"] = "ZONE_SMALLER_THAN_ROOM"
            conflicts.append({"code": "ZONE_SMALLER_THAN_ROOM",
                              "detail": f"the {room_type} needs {r.spec.min_area_m2:.1f} m2 and "
                                        f"{r.spec.min_short_mm / 1000:.2f} m width; a zone is {zone['area_m2']} m2 "
                                        f"({zone['width_m']} x {zone['depth_m']} m), so most, not all, of it can be there"})
    out.update(footprint_basis="buildable", footprint_m={"width": round(w / 1000, 2), "depth": round(h / 1000, 2)},
               zone=zone, levels=sorted({f.level for f in norm.floors}),
               dwellings=sorted({r["unit"] for r in rooms if "unit" in r}) or ["home"],
               rooms=rooms[:40], anchors=status, conflicts=conflicts)
    return out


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


def _levels_of(brief: dict) -> dict[str, set[int]]:
    """Each room type of the brief and the floors it is on (a master bedroom: every floor that has a bedroom)."""
    out: dict[str, set[int]] = {}
    for f in brief["floors"]:
        for r in f["rooms"]:
            out.setdefault(r["type"], set()).add(f["level"])
            if r["type"] == "bedroom":
                out.setdefault("master_bedroom", set()).add(f["level"])
    return out


def validate_strategy(raw: dict, brief: dict) -> tuple[LayoutStrategy, list[str]]:
    """Schema first (anything unexpected, including any geometry, is refused); then the brief, floor by floor: rooms that
    are not in it, or not on the floor named, are dropped (or moved to the one floor that has them), duplicates are
    dropped, the critical anchors are kept at the profile's targets and priority, secondary and avoided zones that
    contradict the target are removed, areas outside a room's sensible range are clamped, adjacencies naming rooms
    that do not exist are dropped. Every correction is a note the user sees; every conflict carries a code."""
    try:
        st = LayoutStrategy.model_validate(raw)
    except Exception as e:  # pydantic.ValidationError: never echo the model's text back
        n = len(getattr(e, "errors", lambda: [])())
        raise AppError(ErrorCode.LLM_OUTPUT_INVALID, f"The recommendation did not match the strategy schema ({n} problem"
                                                     f"{'s' if n != 1 else ''}).", 502)
    notes: list[str] = []
    types = _brief_types(brief)
    levels = _levels_of(brief)
    anchors = brief["anchors"]
    kept: list[ZoneRecommendation] = []
    seen: set[tuple[str, int]] = set()
    for z in st.zones:
        label = z.room_type.replace("_", " ")
        if z.room_type not in types and z.room_type != "main_entrance":
            notes.append(f"Dropped a recommendation for a {label}: there is none in the brief.")
            continue
        on = levels.get(z.room_type, {0})
        if z.level not in on:
            if len(on) == 1:
                lvl = next(iter(on))
                notes.append(f"The {label} is only on floor {lvl}: its recommendation for floor {z.level} applies there.")
                z = z.model_copy(update={"level": lvl})
            else:
                notes.append(f"Dropped a recommendation for a {label} on floor {z.level}: the brief has none there.")
                continue
        if (z.room_type, z.level) in seen:
            notes.append(f"Dropped a second recommendation for the {label} on floor {z.level}.")
            continue
        seen.add((z.room_type, z.level))
        if z.room_type in anchors:
            a = anchors[z.room_type]
            if z.target_zone != a["target"]:
                notes.append(f"The {label} is a critical anchor: kept in the {ZONE_NAMES[a['target']]} "
                             f"(the recommendation said {ZONE_NAMES[z.target_zone]}).")
            if z.target_zone != a["target"] or z.priority != "critical":
                z = z.model_copy(update={"target_zone": a["target"], "priority": "critical"})
        secondary = [x for x in dict.fromkeys(z.secondary_zones) if x != z.target_zone]
        avoid = [x for x in dict.fromkeys(z.avoid_zones) if x != z.target_zone and x not in secondary]
        if len(secondary) != len(z.secondary_zones) or len(avoid) != len(z.avoid_zones):
            notes.append(f"The {label}: removed zones listed twice or both as wanted and as avoided.")
            z = z.model_copy(update={"secondary_zones": secondary, "avoid_zones": avoid})
        kept.append(z)
    for t, a in anchors.items():
        if t != "main_entrance" and t in types and not any(z.room_type == t for z in kept):
            kept.append(ZoneRecommendation(
                room_type=t, level=min(levels.get(t, {0})), target_zone=a["target"], secondary_zones=a["secondary"][:3],
                priority="critical", reason="Critical anchor of the profile."))
    reachable = brief["entrance_reachable_zones"]
    roads = brief["plot"].get("road_sides") or []
    ent = st.entrance
    if ent.target_zone != anchors["main_entrance"]["target"] and anchors["main_entrance"]["target"] in reachable:
        notes.append("The main entrance is a critical anchor: kept in the north-east, which the road reaches.")
        ent = ent.model_copy(update={"target_zone": anchors["main_entrance"]["target"]})
    if ent.side is not None and ent.side not in roads:
        notes.append(f"The main door cannot be on the {ent.side} side: no road reaches it.")
        ent = ent.model_copy(update={"side": None})
    conflicts = [c if c.code else c.model_copy(update={"code": "PROVIDER_NOTE"}) for c in st.conflicts]
    if ent.target_zone not in reachable:
        if not any(c.code == "ENTRANCE_TARGET_UNREACHABLE" or "main_entrance" in c.affected for c in conflicts):
            conflicts.append(ConflictNote(
                code="ENTRANCE_TARGET_UNREACHABLE",
                description=f"The road does not reach the {ZONE_NAMES[ent.target_zone]}: a main door there would not "
                            "open to the road.",
                affected=["main_entrance"],
                resolution="The engine places the door on the best reachable zone and reports it."))
        notes.append(f"The {ZONE_NAMES[ent.target_zone]} is not reachable from the road; the engine will use the best "
                     "reachable zone and say so.")
    for k in (brief.get("feasibility") or {}).get("conflicts") or []:
        if k["code"] == "ZONE_SMALLER_THAN_ROOM" and not any(
                c.code == k["code"] and c.description == k["detail"][:300] for c in conflicts):
            room = "kitchen" if "kitchen" in k["detail"] else "master_bedroom"
            conflicts.append(ConflictNote(code="ZONE_SMALLER_THAN_ROOM", description=k["detail"][:300], affected=[room],
                                          resolution="Exact then means as much of the room as the zone can hold."))
    areas = []
    for a in st.areas:
        spec = CATALOG.get(a.room_type)
        if spec is None or a.room_type not in types:
            notes.append(f"Dropped an area for a {a.room_type.replace('_', ' ')}: there is none in the brief.")
            continue
        lo, hi = spec.min_area_m2, max(spec.target_area_m2 * 2.5, spec.min_area_m2 + 1)
        if not lo <= a.target_m2 <= hi:
            clamped = round(min(max(a.target_m2, lo), hi), 1)
            notes.append(f"{spec.label}: {a.target_m2:g} m² is outside {lo:g}–{hi:g} m²; using {clamped:g} m².")
            a = a.model_copy(update={"target_m2": clamped})
        areas.append(a)
    adj = []
    for x in st.adjacencies:
        if x.a in types and x.b in types and x.a != x.b:
            adj.append(x)
        else:
            notes.append(f"Dropped an adjacency between {x.a.replace('_', ' ')} and {x.b.replace('_', ' ')}: "
                         "it does not name two rooms of the brief.")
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


def baseline_requirements(inp: RequirementsInput) -> RequirementsInput:
    """The normal generation an AI-guided job is measured against: the same brief, profile, strength and search budget
    as guided_requirements, without the strategy's zone guidance or areas. Only the strategy differs."""
    prefs = inp.preferences.model_copy(update={"vastu_enabled": True, "vastu_profile": PRIORITY_PROFILE,
                                               "vastu_strength": "high", "vastu_guidance": []})
    return inp.model_copy(update={"preferences": prefs})


# ------------------------------------------------------------------------------------------------ 4. comparison
SHARE_TOL = 0.005


def _frames(cand: Candidate, prof: dict) -> dict[str | None, Rect]:
    """The zone frame each dwelling was graded in (None: the building), exactly as the plan's own Vastu report used
    them; plans graded before the frames were stored fall back to the building frame."""
    out: dict[str | None, Rect] = {}
    for f in cand.vastu.frames or []:
        out[f.get("unit")] = Rect(x=f["x"], y=f["y"], w=f["w"], h=f["h"])
    if None not in out:
        out[None] = zone_frame(cand.plan, prof)
    return out


def _rooms_for(z: ZoneRecommendation, plan) -> list:
    """The rooms a recommendation is about: of its type (a master bedroom: the masters; a bedroom: the others), on its
    floor when that floor has any, else on every floor (strategies saved before recommendations had a floor)."""
    def mine(r) -> bool:
        if z.room_type == "master_bedroom":
            return r.is_master
        return r.type == z.room_type and not (z.room_type == "bedroom" and r.is_master)
    every = [(f.level, r) for f in plan.floors for r in f.rooms if mine(r)]
    here = [(lvl, r) for lvl, r in every if lvl == z.level]
    return here or every


def compare(strategy: LayoutStrategy, cand: Candidate) -> dict:
    """Recommended against actual on a finished plan, room by room: each room in the frame of its own dwelling (the
    frame the plan's Vastu report graded it in), its dominant zone, its share in the recommended zone, and
    ``followed`` only when that share reaches the profile's exact threshold (or all a room of that size can have in that
    zone) and the zone is the room's dominant one. The entrance and the critical anchors come from the plan's own
    report; adjacencies are advisory and reported as such."""
    plan = cand.plan
    prof = load_profile(PRIORITY_PROFILE)
    pol = anchor_policy(prof)
    need = float(pol.get("min_target_share", 0.5))
    frames = _frames(cand, prof)
    multi = len({unit_of(r.unit) for f in plan.floors for r in f.rooms} - {COMMON}) > 1
    rule_ids: dict[str, set[str]] = {}
    for rule in prof["rules"]:
        rule_ids.setdefault(rule["applies_to"], set()).add(rule["id"])
    rows = []
    for z in strategy.zones:
        if z.room_type == "main_entrance":
            continue
        rooms = _rooms_for(z, plan)
        if not rooms:
            rows.append({"room_type": z.room_type, "recommended": z.target_zone, "secondary": list(z.secondary_zones),
                         "actual": None, "status": "missing", "priority": z.priority, "room_names": [],
                         "level": z.level, "unit": None, "room_id": None})
            continue
        for lvl, r in rooms:
            u = unit_of(r.unit)
            frame = frames.get(u if multi and u != COMMON else None) or frames[None]
            counter = getattr(r, "counter", None) if pol.get("open_kitchen_basis") == "counter" else None
            rect = counter.rect if counter else r.rect
            shares = zone_area_shares_in(rect, frame)
            actual = dominant_zone_in(rect, frame)
            required = min(need, capacity_share(rect, zone_rects_in(frame)[z.target_zone]))
            share = shares.get(z.target_zone, 0.0)
            status = ("followed" if actual == z.target_zone and share >= required - SHARE_TOL
                      else "secondary" if actual in z.secondary_zones else "not_followed")
            graded = sorted({o.outcome for o in cand.vastu.outcomes
                             if o.rule_id in rule_ids.get(z.room_type, ()) and r.id in o.room_ids})
            rows.append({"room_type": z.room_type, "room_id": r.id, "room_names": [r.name], "level": lvl,
                         "unit": r.unit if multi else None, "recommended": z.target_zone,
                         "secondary": list(z.secondary_zones), "actual": actual,
                         "target_share_pct": round(100 * share), "required_share_pct": round(100 * required),
                         "measured_on": "worktop" if counter else "room", "status": status, "priority": z.priority,
                         "vastu_grade": graded[0] if len(graded) == 1 else graded or None})
    anchors = cand.vastu.anchors
    ent = anchors.entrance if anchors else None
    entrance = {"recommended": strategy.entrance.target_zone, "actual": ent.actual_zone if ent else None,
                "status": ent.status if ent else "not_evaluated", "reason": ent.reason if ent else None}
    by_floor: dict[str, dict] = {}
    for r in rows:
        key = f"{r['level']}:{r['unit'] or ''}"
        g = by_floor.setdefault(key, {"level": r["level"], "unit": r["unit"], "followed": 0, "secondary": 0, "total": 0})
        g["total"] += 1
        g["followed"] += r["status"] == "followed"
        g["secondary"] += r["status"] == "secondary"
    return {"rooms": rows, "entrance": entrance,
            "followed": sum(1 for r in rows if r["status"] == "followed"),
            "secondary": sum(1 for r in rows if r["status"] == "secondary"), "total": len(rows),
            "by_floor": sorted(by_floor.values(), key=lambda g: (g["level"], g["unit"] or "")),
            "threshold_pct": round(100 * need), "profile": {"id": prof["profile_id"], "version": prof.get("version")},
            "anchors": anchors.model_dump(mode="json") if anchors else None,
            "adjacencies": [{"a": a.a, "b": a.b, "relation": a.relation, "status": "advisory"} for a in strategy.adjacencies],
            "vastu_score": cand.vastu.score, "validation_valid": cand.validation.valid}


# ------------------------------------------------------------------------------------------------ 5. measured uplift
FUNCTIONAL_TOLERANCE = 2.0  # points of functional score the guided plan may lose before it counts as a regression
VASTU_TIE = 1.0  # Vastu points that count as a real difference


def plan_measures(cand: Candidate) -> dict:
    a = cand.vastu.anchors
    return {"valid": cand.validation.valid, "vastu_score": cand.vastu.score,
            "anchors_met": a.met if a else None, "anchors_total": a.total if a else None,
            "anchors_missed": a.violations if a else None,
            "functional": cand.score.functional if cand.score.functional is not None else cand.score.total,
            "major_flaws": len(cand.metrics.major) if cand.metrics else 0,
            "unjustified_circulation_m2": cand.metrics.circulation.unjustified_m2 if cand.metrics else None,
            "total": cand.score.total}


def uplift(guided: Candidate, baseline: Candidate) -> dict:
    """Did the AI strategy help? The first option of the guided job against the first option of the normal generation
    of the same brief (baseline_requirements). ``improved`` only when it meets more critical anchors, or as many with
    clearly better Vastu, without a functional regression (an invalid plan, a new major flaw, or more than
    FUNCTIONAL_TOLERANCE points of functional score lost); a gain bought with a regression is ``mixed``."""
    g, b = plan_measures(guided), plan_measures(baseline)
    anchors = (g["anchors_met"] or 0) - (b["anchors_met"] or 0)
    vastu = round((g["vastu_score"] or 0.0) - (b["vastu_score"] or 0.0), 1)
    functional = round(g["functional"] - b["functional"], 1)
    regression = ((b["valid"] and not g["valid"]) or g["major_flaws"] > b["major_flaws"]
                  or functional < -FUNCTIONAL_TOLERANCE)
    gain = anchors > 0 or (anchors == 0 and vastu >= VASTU_TIE)
    loss = anchors < 0 or (anchors == 0 and vastu <= -VASTU_TIE)
    if gain:
        verdict = "mixed" if regression else "improved"
    elif loss or regression:
        verdict = "worsened"
    else:
        verdict = "tied"
    why = {"improved": "the guided plan meets more of the critical anchors or scores clearly higher on Vastu, with no "
                       "loss in how the plan works",
           "mixed": "the guided plan gains on Vastu but loses on how the plan works",
           "worsened": "the normal generation did better",
           "tied": "practically the same result: the strategy confirmed what the engine finds by itself"}[verdict]
    return {"verdict": verdict, "credited": verdict == "improved", "explanation": why,
            "delta": {"anchors_met": anchors, "vastu_score": vastu, "functional": functional},
            "guided": g, "baseline": b}
