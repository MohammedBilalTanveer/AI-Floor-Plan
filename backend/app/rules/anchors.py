"""The three Planwright critical Vastu anchors, measured on a finished plan.

    main entrance  -> north-east (NE), on an outside wall that is reachable from a road
    kitchen        -> south-east (SE)
    master bedroom -> south-west (SW)

This is the one place the anchors are measured; the Vastu report, the candidate ranking (planning/selection.py), the
AI-guided comparison (services/vastu_recommendations.py), the API and the exports all read its ``AnchorReport``. It
is computed from the same geometry and the same zone frames as the general grade (rules/vastu.py calls it with the
frames it graded in), so a room never sits in one zone on the drawing and in another in the anchor report.

It answers a different question from the profile's general rules: "is the door exactly in the north-east?", not "is
the door somewhere Vastu accepts?". Both are reported; neither overrides the other:

* the door's zone and its pada are separate fields. A good pada never makes a door outside the NE exact;
* a room is exact when its dominant zone is the target and at least ``min_target_share`` of it lies there, or, when the
  target zone is smaller than the room, as much as a room of that size could have there (its capacity);
* an anchor no arrangement can meet (a NE door on a plot reached only from the south or west) is ``infeasible``: it is
  explained and left out of the violation count, never reported as met.

Zones are the 3x3 grid of the frame (rules/vastu.zone_frame: the house footprint by default), plot edges facing the
cardinal directions (true-north rotation is not modelled: ``VastuReport.orientation_assumed``).
"""
from __future__ import annotations

from app.domain.findings import AnchorReport, EntranceAnchor, RoomAnchor, VastuOutcome
from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import (dominant_zone_in, edge_of_point_in, pada_of_point, point_zone_on_edge_in,
                                    zone_area_shares_in, zone_of_point_in, zone_rects_in)
from app.domain.plan import BuildingPlan

ZONE_NAMES = {"N": "north", "S": "south", "E": "east", "W": "west", "NE": "north-east", "NW": "north-west",
              "SE": "south-east", "SW": "south-west", "C": "centre"}

# The policy every profile is measured against when it has none of its own (vastu-common, vastu-detailed): the anchors
# are always reported; only a profile carrying an ``anchor_policy`` ranks plans by them.
DEFAULT_POLICY: dict = {
    "id": "planwright-vastu-priority",
    "version": "1.0.0",
    "ranking": "lexicographic",
    "min_target_share": 0.5,
    "anchors": {
        "main_entrance": {"target": "NE", "secondary": ["N", "E"], "avoid": ["SW"], "priority": "critical"},
        "kitchen": {"target": "SE", "secondary": ["NW"], "avoid": ["NE", "SW"], "priority": "critical"},
        "master_bedroom": {"target": "SW", "secondary": ["S", "W"], "avoid": ["NE", "SE"], "priority": "critical"},
    },
}

# the sides of a rectangular house each corner / edge zone touches: a door can only stand in a zone on these sides
ZONE_SIDES: dict[str, tuple[str, ...]] = {"NE": ("north", "east"), "NW": ("north", "west"), "SE": ("south", "east"),
                                          "SW": ("south", "west"), "N": ("north",), "S": ("south",), "E": ("east",),
                                          "W": ("west",), "C": ()}
SET_BACK_MM = 600.0  # a door farther than this from every side of the house stands behind a car porch (as rules/vastu)
SHARE_TOL = 0.01


def anchor_policy(prof: dict) -> dict:
    """The profile's own anchor policy, or the Planwright default."""
    return prof.get("anchor_policy") or DEFAULT_POLICY


def ranks_by_anchors(prof: dict) -> bool:
    """Whether plans graded on this profile are ranked anchor-first (the profile carries a lexicographic policy)."""
    pol = prof.get("anchor_policy")
    return bool(pol) and pol.get("ranking") == "lexicographic"


def accessible_sides(plan: BuildingPlan) -> list[str]:
    """The sides of the house a main entrance can be reached from: the road sides (a corner plot's side road
    included) and a side the plan reaches by a walkway along its setback (an entrance ``via="side_path"``). An entrance
    on any other side would have no way in from outside the plot."""
    paths = [e.direction for e in (plan.plot.context.entrances if plan.plot.context else []) if e.via == "side_path"]
    return list(dict.fromkeys([plan.plot.road_side, *(plan.plot.road_sides or []), *paths]))


def target_access(plan: BuildingPlan, frame: Rect, target: str) -> tuple[bool, list[str], list[str]]:
    """(the target zone has an accessible outside edge, the sides it could be entered from, the edge intervals in
    words). On an irregular house a corner cut away from the footprint takes its edge with it."""
    sides = [s for s in ZONE_SIDES.get(target, ()) if s in accessible_sides(plan)]
    zr = zone_rects_in(frame)[target]
    cut = sum(c.intersection_area(zr) for c in plan.plot.footprint_cuts)
    if zr.area > 0 and cut >= 0.95 * zr.area:
        return False, [], []
    intervals = []
    for s in sides:
        if s in ("north", "south"):
            intervals.append(f"{s} wall, {round(zr.x - frame.x)}-{round(zr.x1 - frame.x)} mm from its west end")
        else:
            intervals.append(f"{s} wall, {round(zr.y - frame.y)}-{round(zr.y1 - frame.y)} mm from its south end")
    return bool(sides), sides, intervals


def facing_access(plan: BuildingPlan, frame: Rect, prof: dict) -> list[tuple[str, list[int], str]]:
    """(side, approved padas, where they lie in words) for each road-accessible side whose approved padas are not cut
    away from the house (facing-aware entrance rule). Empty: no accessible side can take an approved door."""
    from app.rules.vastu import entrance_rule, side_padas

    cfg = entrance_rule(prof)
    if cfg is None:
        return []
    n = int(cfg.get("count", 9))
    out = []
    for side in accessible_sides(plan):
        t = side_padas(cfg, side)
        good = sorted(t.get("preferred", []))
        if not good:
            continue
        horizontal = side in ("north", "south")
        lo, hi = (frame.x, frame.x1) if horizontal else (frame.y, frame.y1)
        step = (hi - lo) / n
        from_low = ("E" not in t["count_from"]) if horizontal else (not t["count_from"].startswith("N"))
        a0 = min(lo + (p - 1) * step if from_low else hi - p * step for p in good)
        a1 = max(lo + p * step if from_low else hi - (p - 1) * step for p in good)
        edge = {"north": Rect(x=a0, y=frame.y1 - 50, w=a1 - a0, h=50), "south": Rect(x=a0, y=frame.y, w=a1 - a0, h=50),
                "east": Rect(x=frame.x1 - 50, y=a0, w=50, h=a1 - a0), "west": Rect(x=frame.x, y=a0, w=50, h=a1 - a0)}[side]
        if sum(c.intersection_area(edge) for c in plan.plot.footprint_cuts) >= 0.95 * edge.area:
            continue
        near, far = (a0 - lo, a1 - lo) if from_low else (hi - a1, hi - a0)
        out.append((side, good, (f"{side} wall padas {good[0]}-{good[-1]}, {round(near)}-{round(far)} mm from its "
                                 f"{ZONE_NAMES[t['count_from']]} corner")))
    return out


def _facing_entrance(out: EntranceAnchor, plan: BuildingPlan, prof: dict, frame: Rect, x: float, y: float, side: str,
                     width: float, where: str, unit: str | None = None) -> None:
    """Grade a road door by the facing-aware nine-pada rule: its side's own count, corner and approved padas."""
    from app.rules.vastu import entrance_rule, facing_pada, side_padas

    cfg = entrance_rule(prof)
    t = side_padas(cfg, side)
    n = int(cfg.get("count", 9))
    out.entrance_rule = "facing_padas"
    out.pada_count, out.pada_counted_from = n, t.get("count_from")
    out.approved_padas = sorted(t.get("preferred", []))
    out.conditional_padas = sorted(t.get("conditional", []))
    out.avoid_padas = sorted(t.get("avoid", []))
    out.door_width_mm = round(width, 1)
    out.in_ne_zone = out.actual_zone == "NE"
    pada, cls = facing_pada(prof, frame, x, y, side) or (None, None)
    out.pada, out.pada_class, out.good_pada = pada, cls, cls == "preferred"  # type: ignore[assignment]
    along = side in ("north", "south")
    ends = [facing_pada(prof, frame, *((x + d, y) if along else (x, y + d)), side) for d in (-width / 2 + 1, width / 2 - 1)]
    span = sorted({e[0] for e in ends if e is not None} | ({pada} if pada else set()))
    out.door_padas = list(range(span[0], span[-1] + 1)) if span else []
    out.door_within_approved = bool(out.door_padas) and all(p in out.approved_padas for p in out.door_padas)
    access = facing_access(plan, frame, prof)
    out.target_accessible = bool(access)
    out.target_zone = f"{side[0].upper()}{','.join(str(p) for p in out.approved_padas)}"
    corner = ZONE_NAMES.get(t.get("count_from", ""), "?")
    word = {"preferred": "an approved entrance pada", "conditional": "a conditional (fallback) pada",
            "avoid": "a pada to avoid", "neutral": "a pada that is neither approved nor avoided"}.get(cls or "", "")

    def lst(v: list[int]) -> str:
        return ", ".join(str(p) for p in v) or "none"
    who = f"Home {unit.upper()}'s front door" if unit else where
    whole = ("" if cls != "preferred" else " The whole door width stays inside the approved padas." if out.door_within_approved
             else f" Its width spans padas {lst(out.door_padas)}; its centre is on the approved pada.")
    base = (f"{who} is on the {side} side, in pada {pada} of {n} counted from the {corner} corner: {word} on a "
            f"{side}-facing wall (approved {lst(out.approved_padas)}; conditional {lst(out.conditional_padas)}; avoid "
            f"{lst(out.avoid_padas)}).{whole} It stands in the {ZONE_NAMES[out.actual_zone or 'C']} of the "
            f"{'home' if unit else 'house'}; under this rule the door is graded by its own side's padas, not by whether "
            f"it reaches the north-east.")
    if not out.accessible_from_road:
        out.status = "not_met"
        out.reason = f"{base} That side is not reached from a road, so it is not a usable external entrance."
    elif cls == "preferred":
        out.status, out.exact_target_met = "exact", True
        out.reason = f"{base} Approved entrance pada met."
    elif not access:
        out.status = "infeasible"
        out.reason = f"{base} No road side of this house can hold a door on an approved pada; a declared compromise."
    elif cls == "conditional":
        out.status = "compromise"
        out.reason = (f"{base} An approved pada is reachable ({'; '.join(a[2] for a in access)}): a disclosed "
                      f"compromise, not an exact match.")
    else:
        out.status = "not_met"
        out.reason = f"{base} An approved pada is reachable ({'; '.join(a[2] for a in access)}) and was not used."


def _set_back(frame: Rect, x: float, y: float) -> bool:
    return min(abs(y - frame.y), abs(frame.y1 - y), abs(x - frame.x), abs(frame.x1 - x)) > SET_BACK_MM


def _on_side(frame: Rect, x: float, y: float, side: str) -> tuple[float, float]:
    x = min(max(x, frame.x), frame.x1)
    y = min(max(y, frame.y), frame.y1)
    return {"north": (x, frame.y1), "south": (x, frame.y), "east": (frame.x1, y), "west": (frame.x, y)}[side]


def entrance_anchor(plan: BuildingPlan, prof: dict, frame: Rect, general: VastuOutcome | None,
                    unit: str | None = None) -> EntranceAnchor:
    """The building's main entrance against the target: the plot gate of an open stilt floor, else the ground floor's
    main door. Flats' doors off a common lobby are unit entries, never the building's main entrance. With ``unit``:
    that home's own front door (on whichever floor it is), in that home's frame ``frame``."""
    if unit is not None:
        return _unit_entrance(plan, prof, frame, unit)
    pol = anchor_policy(prof)["anchors"]["main_entrance"]
    target, secondary = pol["target"], pol.get("secondary", [])
    feasible, sides, intervals = target_access(plan, frame, target)
    acc_sides = accessible_sides(plan)
    out = EntranceAnchor(target_zone=target, accessible_sides=acc_sides, target_accessible=feasible,
                         general_rule_status=general.outcome if general is not None else None)
    gf = plan.floor(0)
    if gf is None:
        out.reason = "The plan has no ground floor, so no main entrance was measured."
        return out
    porch = ""
    if gf.gate is not None:
        out.scope = "plot_gate"
        x, y = gf.gate.entry
        side = gf.gate.side
        what = "plot gate (people walk in through it to the stair behind the parking)"
    else:
        door = next((o for o in gf.openings if o.kind == "main_door"), None)
        if door is None:
            out.reason = "No main door was placed on the ground floor."
            return out
        out.opening_id = door.id
        x, y = door.center
        side = edge_of_point_in(frame, x, y)
        what = "main door"
        if _set_back(frame, x, y):
            side = plan.plot.road_side
            x, y = _on_side(frame, x, y, side)
            porch = " It opens from the car porch, so it is measured where the porch meets the road."
    out.point_mm = (round(x, 1), round(y, 1))
    out.boundary_side = side
    zone = point_zone_on_edge_in(frame, x, y)
    out.actual_zone = zone
    from app.rules.vastu import entrance_rule
    if entrance_rule(prof) is not None and side is not None:
        out.accessible_from_road = side in acc_sides
        width = 1000.0 if gf.gate is not None else next(
            (o.width for o in gf.openings if o.id == out.opening_id), 1000.0)
        path = next((e for e in (plan.plot.context.entrances if plan.plot.context else [])
                     if e.via == "side_path" and e.direction == side), None)
        _facing_entrance(out, plan, prof, frame, x, y, side, width, f"The {what}")
        if porch:
            out.reason += porch
        if path is not None:
            out.reason += f" It is reached by a walkway along the {side} setback from the {plan.plot.road_side} road."
        if gf.gate is None:
            _internal_threshold(out, plan, frame)
        return out
    table = prof.get("entrance_padas")
    if table:
        out.pada = pada_of_point(frame, x, y, side, table["count"])  # type: ignore[arg-type]
        out.good_pada = out.pada in table["good"].get(side, [])
    out.accessible_from_road = side in acc_sides
    pada_txt = (f" It is in pada {out.pada} of {table['count']} on the {side} side"
                f"{' (a traditionally good pada)' if out.good_pada else ''}; the pada does not change the zone."
                if out.pada is not None else "")
    path = next((e for e in (plan.plot.context.entrances if plan.plot.context else [])
                 if e.via == "side_path" and e.direction == side), None)
    via = (f" It is reached by a walkway along the {side} setback from the {plan.plot.road_side} road."
           if path is not None else "")
    where = f"The {what} is on the {side} side, in the {ZONE_NAMES[zone]} of the house.{porch}{via}{pada_txt}"
    if zone == target and out.accessible_from_road:
        out.status, out.exact_target_met = "exact", True
        out.reason = f"{where} Exact {ZONE_NAMES[target]} target met."
    elif not feasible:
        out.status = "infeasible"
        roads = " and ".join(acc_sides) or "no"
        out.frontage_fallback = _frontage_fallback(prof, zone, out.good_pada, out.pada is not None)
        fb = {"frontage_preferred": " On that frontage the door stands in a traditionally good pada (the best "
                                    "fallback position).",
              "frontage_acceptable": " On that frontage the door is outside the traditionally good padas but not in an "
                                     "avoided zone.",
              "frontage_poor": " On that frontage the door stands in an avoided zone."}.get(out.frontage_fallback or "", "")
        out.reason = (f"{where} The {ZONE_NAMES[target]} cannot hold the entrance on this plot: it is reached from the "
                      f"{roads} road{'s' if len(acc_sides) > 1 else ''} only, and the {ZONE_NAMES[target]} lies on the "
                      f"{' and '.join(ZONE_SIDES[target])} sides. Confirm a permitted north or east entrance (or a "
                      f"side road there) to make it possible; until then this is a declared compromise, not a match."
                      f"{fb}")
    elif zone in secondary:
        out.status = "compromise"
        out.reason = (f"{where} The {ZONE_NAMES[target]} target is reachable ({'; '.join(intervals)}), but the door "
                      f"stands in the {ZONE_NAMES[zone]}: a disclosed compromise, not an exact match.")
    else:
        out.status = "not_met"
        out.reason = (f"{where} The {ZONE_NAMES[target]} target is reachable ({'; '.join(intervals)}) and was not met.")
    if gf.gate is None:
        _internal_threshold(out, plan, frame)
    return out


def _unit_entrance(plan: BuildingPlan, prof: dict, frame: Rect, unit: str) -> EntranceAnchor:
    """One home's front door in its own frame: a door on the road (a twin home: graded like a main entrance) or a door
    off a common lobby or landing (a flat: its direction is reported, never as a road entrance)."""
    pol = anchor_policy(prof)["anchors"]["main_entrance"]
    target, secondary = pol["target"], pol.get("secondary", [])
    acc_sides = accessible_sides(plan)
    out = EntranceAnchor(scope="unit_entry_door", unit=unit, target_zone=target, accessible_sides=acc_sides)
    for f in sorted(plan.floors, key=lambda x: (x.level < 0, x.level)):
        rooms = {r.id: r for r in f.rooms}
        mine = {rid for rid, r in rooms.items() if unit_of(r.unit) == unit}
        door = next((o for o in f.openings if o.kind == "main_door" and len(o.rooms) == 1 and o.rooms[0] in mine), None)
        lobby = None
        if door is None:  # a flat: its door from a common lobby / landing into the home
            door = next((o for o in f.openings if o.kind in ("door", "opening") and len(o.rooms) == 2
                         and sum(x in mine for x in o.rooms) == 1
                         and unit_of(rooms[next(x for x in o.rooms if x not in mine)].unit) == COMMON), None)
            lobby = door
        if door is None:
            continue
        x, y = door.center
        out.level, out.opening_id, out.point_mm = f.level, door.id, (round(x, 1), round(y, 1))
        zone = zone_of_point_in(frame, x, y) if lobby is not None else point_zone_on_edge_in(frame, x, y)
        out.actual_zone = zone
        if lobby is not None:
            out.accessible_from_road = False
            out.target_accessible = False
            out.status = "infeasible"
            out.reason = (f"Home {unit.upper()}'s front door opens off the common "
                          f"{rooms[next(x for x in lobby.rooms if x not in mine)].name.lower()} on floor {f.level}, in the "
                          f"{ZONE_NAMES[zone]} of the home. It is not on a road, so it is reported, not graded as an "
                          f"entrance from the street.")
            return out
        side = edge_of_point_in(frame, x, y)
        out.boundary_side = side
        out.accessible_from_road = side in acc_sides
        from app.rules.vastu import entrance_rule
        if entrance_rule(prof) is not None:
            _facing_entrance(out, plan, prof, frame, x, y, side, door.width, "", unit=unit)
            return out
        feasible, _, intervals = target_access(plan, frame, target)
        out.target_accessible = feasible
        table = prof.get("entrance_padas")
        if table:
            out.pada = pada_of_point(frame, x, y, side, table["count"])  # type: ignore[arg-type]
            out.good_pada = out.pada in table["good"].get(side, [])
        where = f"Home {unit.upper()}'s front door is on the {side} side, in the {ZONE_NAMES[zone]} of the home."
        if zone == target and out.accessible_from_road:
            out.status, out.exact_target_met = "exact", True
            out.reason = f"{where} Exact {ZONE_NAMES[target]} target met."
        elif not feasible:
            out.status = "infeasible"
            out.frontage_fallback = _frontage_fallback(prof, zone, out.good_pada, out.pada is not None)
            out.reason = (f"{where} The home's {ZONE_NAMES[target]} is not on a road side, so its door cannot stand "
                          f"there; this is a declared compromise, not a match.")
        elif zone in secondary:
            out.status = "compromise"
            out.reason = f"{where} The {ZONE_NAMES[target]} is reachable ({'; '.join(intervals)}): a disclosed compromise."
        else:
            out.status = "not_met"
            out.reason = f"{where} The {ZONE_NAMES[target]} is reachable ({'; '.join(intervals)}) and was not met."
        return out
    out.reason = f"No front door of Home {unit.upper()} was found."
    return out


def _frontage_fallback(prof: dict, zone: str, good_pada: bool, has_pada: bool) -> str:
    """The door's quality on the only frontage it can use: a good pada, else outside the profile's avoided zones."""
    rule = next((r for r in prof.get("rules", []) if r.get("applies_to") == "main_entrance"), {})
    if zone in rule.get("avoid", []):
        return "frontage_poor"
    if has_pada and good_pada:
        return "frontage_preferred"
    return "frontage_acceptable"


THRESHOLD_FROM = ("foyer", "lobby", "passage")


def _internal_threshold(out: EntranceAnchor, plan: BuildingPlan, frame: Rect) -> None:
    """Where an entrance foyer or lobby opens into the home: its opening into the living room (else the first room it
    opens into that is not circulation). Measured separately from the external door and never graded as it."""
    gf = plan.floor(0)
    eid = gf.entrance_room_id if gf is not None else None
    if not eid:
        return
    rooms = {r.id: r for r in gf.rooms}
    first = rooms.get(eid)
    if first is None or first.type not in THRESHOLD_FROM:
        return
    inner = [o for o in gf.openings if o.kind in ("door", "opening") and eid in o.rooms and len(o.rooms) == 2]
    def into(o):
        return rooms.get(next(x for x in o.rooms if x != eid))
    inner = [o for o in inner if into(o) is not None and into(o).type not in THRESHOLD_FROM + ("staircase", "lift")]
    if not inner:
        return
    best = min(inner, key=lambda o: (into(o).type != "living", o.id))
    out.internal_threshold_opening_id = best.id
    out.internal_threshold_zone = zone_of_point_in(frame, *best.center)
    out.internal_threshold_into = into(best).name
    out.reason += (f" Inside, the {first.name} opens into the {into(best).name} in the "
                   f"{ZONE_NAMES[out.internal_threshold_zone]} of the house: an inner threshold, reported on its own and "
                   f"never counted as the main entrance.")


def capacity_share(room: Rect, zone: Rect) -> float:
    """The largest share of a room this size (either way round) that can lie inside ``zone`` (placed in its corner)."""
    best = 0.0
    for w, h in ((room.w, room.h), (room.h, room.w)):
        if w <= 0 or h <= 0:
            continue
        best = max(best, min(w, zone.w) * min(h, zone.h) / (w * h))
    return min(1.0, best)


def room_anchor(anchor: str, r, level: int, unit: str | None, frame: Rect, prof: dict, master_source: str,
                counter_zone: str | None = None, general: VastuOutcome | None = None) -> RoomAnchor:
    pol = anchor_policy(prof)
    a = pol["anchors"][anchor]
    target, secondary, avoid = a["target"], a.get("secondary", []), a.get("avoid", [])
    need = float(pol.get("min_target_share", 0.5))
    counter = getattr(r, "counter", None) if pol.get("open_kitchen_basis") == "counter" else None
    rect = counter.rect if counter else r.rect
    shares = zone_area_shares_in(rect, frame)
    zr = zone_rects_in(frame)[target]
    cap = capacity_share(rect, zr)
    required = min(need, cap)
    t_share = shares.get(target, 0.0)
    dom = dominant_zone_in(rect, frame)
    out = RoomAnchor(anchor=anchor, room_id=r.id, room_name=r.name, unit=unit, level=level, target_zone=target,  # type: ignore[arg-type]
                     secondary_zones=secondary, centre_zone=zone_of_point_in(frame, *rect.center), dominant_zone=dom,
                     target_share_pct=round(100 * t_share, 1),
                     secondary_share_pct=round(100 * sum(shares.get(z, 0.0) for z in secondary), 1),
                     avoid_share_pct=round(100 * sum(shares.get(z, 0.0) for z in avoid), 1),
                     capacity_share_pct=round(100 * cap, 1), required_share_pct=round(100 * required, 1),
                     master_source=master_source, open_kitchen=bool(getattr(r, "open_kitchen", False)),  # type: ignore[arg-type]
                     measurement="worktop" if counter else "room_cell", zone_area_m2=round(zr.area / 1e6, 3),
                     min_room_area_m2=r.spec.min_area_m2, min_room_width_mm=r.spec.min_short_mm,
                     counter_zone=counter_zone)
    label = r.name.lower()
    tz = ZONE_NAMES[target]
    measured = (f"The {label} lies mostly in the {ZONE_NAMES[dom]}; {out.target_share_pct:.0f}% of it is in the {tz} "
                f"(exact needs {out.required_share_pct:.0f}%"
                f"{', all a room of this size can have there' if cap < need - SHARE_TOL else ''}).")
    exact = dom == target and t_share >= required - SHARE_TOL
    if counter:
        out.counter_zone = dom
        measured = (f"The cooking counter is mainly in the {ZONE_NAMES[dom]}. "
                    f"{out.target_share_pct:g}% of its worktop is in the {tz}.")
    elif out.open_kitchen:
        # the kitchen is a counter in a hall: the counter's corner and the hall's are reported apart, and a counter in
        # the target corner alone is never the whole kitchen in place
        cz = counter_zone
        measured = (f"Open kitchen in the {label}: its cooking counter can stand in the "
                    f"{ZONE_NAMES[cz] if cz else 'no preferred part'} of the house; the hall itself lies mostly in the "
                    f"{ZONE_NAMES[dom]} ({out.target_share_pct:.0f}% in the {tz}).")
        exact = exact and cz == target
        if not exact and cz == target:
            out.status, out.reason = "compromise", f"{measured} The counter is in the {tz} but the hall is not: a compromise."
            return out
    if exact:
        out.status, out.exact_target_met = "exact", True
        out.reason = f"{measured} Exact {tz} target met."
    elif dom in secondary or (out.open_kitchen and counter_zone in secondary):
        out.status = "compromise"
        out.reason = f"{measured} The {ZONE_NAMES[dom]} is this policy's disclosed fallback, not the {tz}."
    else:
        out.status = "not_met"
        out.reason = f"{measured} The {tz} target was not met."
    if general is not None and general.why_not and not out.exact_target_met:
        out.reason += " " + general.why_not
    if master_source == "inferred" and anchor == "master_bedroom":
        out.reason += " (No master bedroom was marked, so the planner took this one as the master; mark one to choose.)"
    return out


def _find(outcomes: list[VastuOutcome], rule_id: str, room_id: str | None = None) -> VastuOutcome | None:
    return next((o for o in outcomes if o.rule_id == rule_id and (room_id is None or room_id in o.room_ids)), None)


def evaluate_anchors(plan: BuildingPlan, prof: dict, frames: dict[str | None, Rect], outcomes: list[VastuOutcome],
                     home_masters: set[str], counter_zone_of) -> AnchorReport:
    """The anchor report of ``plan``. ``frames``: the zone frame each unit was graded in (None = the one home / the
    building), exactly as rules/vastu.evaluate_vastu used them; ``home_masters``: the bedrooms it graded as an upper
    home's master; ``counter_zone_of(room, frame, zones)``: where an open kitchen's counter can stand."""
    pol = anchor_policy(prof)
    building = frames.get(None) or next(iter(frames.values()), plan.plot.footprint)
    rep = AnchorReport(policy_id=pol.get("id", DEFAULT_POLICY["id"]), policy_version=pol.get("version", "1.0.0"),
                       profile_id=prof.get("profile_id"), ranking_active=ranks_by_anchors(prof),
                       frame={"x": building.x, "y": building.y, "w": building.w, "h": building.h})
    rep.entrance = entrance_anchor(plan, prof, building, _find(outcomes, "V-ENTRANCE"))
    homes = sorted({unit_of(r.unit) for f in plan.floors for r in f.rooms} - {COMMON})
    multi = len(homes) > 1
    for u in homes:
        frame = frames.get(u if multi else None) or building
        unit = u if multi else None
        mine = [(f.level, r) for f in sorted(plan.floors, key=lambda x: x.level) for r in f.rooms if unit_of(r.unit) == u]
        for lvl, r in mine:
            if r.type == "kitchen" or getattr(r, "open_kitchen", False):
                cz = None
                if getattr(r, "open_kitchen", False):
                    kz = anchor_policy(prof)["anchors"]["kitchen"]
                    cz = counter_zone_of(r, frame, [kz["target"]])[0] or counter_zone_of(r, frame, kz.get("secondary", []))[0]
                rep.rooms.append(room_anchor("kitchen", r, lvl, unit, frame, prof, "not_applicable", cz,
                                             _find(outcomes, "V-KITCHEN", r.id)))
        masters = [(lvl, r) for lvl, r in mine if r.type == "bedroom" and (r.is_master or r.id in home_masters)]
        source = "user"
        if not masters:
            beds = [(lvl, r) for lvl, r in mine if r.type == "bedroom"]
            if beds:  # nothing marked: the largest bedroom on the lowest floor with bedrooms, said so
                low = min(lvl for lvl, _ in beds)
                masters = [max(((lvl, r) for lvl, r in beds if lvl == low), key=lambda x: (x[1].rect.area, x[1].id))]
                source = "inferred"
        for lvl, r in masters:
            src = "inferred" if (source == "inferred" or getattr(r, "master_inferred", False) or r.id in home_masters) else "user"
            rep.rooms.append(room_anchor("master_bedroom", r, lvl, unit, frame, prof, src,
                                         general=_find(outcomes, "V-MASTER", r.id)))
    if multi:
        rep.unit_entrances = [entrance_anchor(plan, prof, frames.get(u) or building, None, unit=u) for u in homes]
    entrances = [rep.entrance] if rep.entrance and rep.entrance.status != "not_evaluated" else []
    road_doors = [e for e in rep.unit_entrances if e.boundary_side is not None]
    if plan.house_type == "twin" and road_doors and len(road_doors) == len(rep.unit_entrances):
        entrances = road_doors  # each twin home has its own door on the road: grade both, not one of them
    items = entrances + list(rep.rooms)
    rep.total = len(items)
    rep.met = sum(1 for a in items if a.exact_target_met)
    rep.feasible = sum(1 for a in items if a.status != "infeasible")
    rep.violations = sum(1 for a in items if a.status in ("compromise", "not_met"))
    cost = 0.0
    for a in items:
        if a.status == "compromise":
            cost += 1.0
        elif a.status == "not_met":
            cost += 2.0
        elif a.status == "infeasible" and isinstance(a, EntranceAnchor):
            # a door that cannot reach its target still ranks by its frontage fallback: well below a compromise
            cost += FRONTAGE_COST.get(a.frontage_fallback or "", 0.0)
        if isinstance(a, RoomAnchor) and not a.exact_target_met and a.required_share_pct > 0:
            cost += max(0.0, 1.0 - a.target_share_pct / a.required_share_pct)
    rep.deviation_cost = round(cost, 3)
    rep.all_met = rep.total > 0 and rep.violations == 0
    # exact only when all three are exactly met; every reachable anchor met but one not reachable on this plot is the
    # best feasible layout, never called an exact match
    rep.label = ("exact_anchor_match" if rep.all_met and rep.met == rep.total
                 else "best_feasible" if rep.all_met else "anchor_compromise")
    if rep.entrance is not None and rep.entrance.status == "infeasible":
        rep.conflicts.append(rep.entrance.reason)
    for a in rep.rooms:
        if not a.exact_target_met and a.capacity_share_pct < 100 * float(pol.get("min_target_share", 0.5)) - 1:
            rep.conflicts.append(f"{a.room_name}: the {ZONE_NAMES[a.target_zone]} of this house holds at most "
                                 f"{a.capacity_share_pct:.0f}% of a room this size.")
    return rep


# Deviation cost of an unreachable entrance's frontage position (a compromise costs 1.0, a missed anchor 2.0).
FRONTAGE_COST = {"frontage_preferred": 0.0, "frontage_acceptable": 0.25, "frontage_poor": 0.5}


def anchor_sort_key(rep: AnchorReport | None) -> tuple[int, float]:
    """(feasible anchors missed, deviation cost): lower first. Plans without a report sort as if every anchor missed."""
    if rep is None:
        return (99, 99.0)
    return (rep.violations, rep.deviation_cost)


def anchor_summary_text(rep: AnchorReport | None) -> list[str]:
    """One plain line per anchor, for option cards, exports and the AI comparison."""
    if rep is None:
        return []
    out = []
    if rep.entrance is not None and rep.entrance.status != "not_evaluated":
        e = rep.entrance
        verdict = {"exact": "exact", "compromise": "compromise", "not_met": "not met", "infeasible": "not reachable"}[e.status]
        if e.entrance_rule == "facing_padas":
            out.append(f"Main entrance ({e.boundary_side} side, approved padas "
                       f"{', '.join(str(p) for p in e.approved_padas)} of {e.pada_count} from the "
                       f"{ZONE_NAMES.get(e.pada_counted_from or '', '?')}): {verdict} (door in pada {e.pada}, "
                       f"{ZONE_NAMES.get(e.actual_zone or 'C', '?')} of the house)")
        else:
            out.append(f"Main entrance {e.target_zone}: {verdict} (door in the {ZONE_NAMES.get(e.actual_zone or 'C', '?')}"
                       f"{', pada ' + str(e.pada) if e.pada else ''})")
    for a in rep.rooms:
        verdict = {"exact": "exact", "compromise": "compromise", "not_met": "not met"}.get(a.status, a.status)
        where = f"Level {a.level}" if a.level else "Ground"
        out.append(f"{a.room_name} ({where}{', ' + a.unit if a.unit else ''}) {a.target_zone}: {verdict} "
                   f"({a.target_share_pct:.0f}% in {a.target_zone}, mostly {a.dominant_zone})")
    return out
