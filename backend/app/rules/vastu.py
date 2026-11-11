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
import re
from functools import lru_cache
from pathlib import Path

from app.domain.findings import VastuOutcome, VastuReport
from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.orientation import (Direction, Zone, dominant_zone_in, edge_of_point_in, pada_of_point,
                                    point_zone_on_edge_in, zone_area_shares_in, zone_of_point_in, zone_rects_in)
from app.domain.plan import WallSegment
from app.domain.plan import BuildingPlan
from app.domain.units import format_area, format_length_with_unit

PROFILE_DIR = Path(__file__).parent / "vastu_profiles"
VALUE = {"met": 1.0, "partly_met": 0.5, "not_met": 0.0}
ZONE_NAMES = {"N": "north", "S": "south", "E": "east", "W": "west", "NE": "north-east", "NW": "north-west",
              "SE": "south-east", "SW": "south-west", "C": "centre"}
# The placements strict Vastu insists on: a plan that does not even reach an acceptable zone for one of them breaks it
KEY_RULES = frozenset({"V-ENTRANCE", "V-KITCHEN", "V-MASTER", "V-STAIR", "V-POOJA"})
STRICT_STRENGTHS = frozenset({"balanced", "high"})  # "low" stays a gentle preference

DEFAULT_GRADING = {"met": 0.85, "partly": 0.4, "acceptable_factor": 0.5, "full_credit_share": 0.6,
                   "stair_multi_storey_factor": 1.5, "avoid_penalty": 1.0}


@lru_cache
def load_profile(profile_id: str) -> dict:
    """A Vastu rule profile. After a "+", the placements the user marked as most important
    ("vastu-common+kitchen,master_bedroom"): their rules weigh FOCUS_FACTOR times as much."""
    base, _, focus = profile_id.partition("+")
    path = PROFILE_DIR / f"{base}.json"
    if not path.is_file() or path.parent != PROFILE_DIR:
        raise KeyError(profile_id)
    prof = json.loads(path.read_text(encoding="utf-8"))
    keys = {k for k in focus.split(",") if k}
    for rule in prof["rules"]:
        if rule["applies_to"] in keys:
            rule["weight"] = rule["weight"] * FOCUS_FACTOR
    return prof


FOCUS_FACTOR = 2.0  # how much more a placement the user marked as most important weighs


def available_profiles() -> list[dict]:
    out = []
    for p in sorted(PROFILE_DIR.glob("*.json")):
        d = json.loads(p.read_text(encoding="utf-8"))
        out.append({"id": d["profile_id"], "version": d["version"], "title": d["title"], "rules": len(d["rules"])})
    return out


def grading(profile: dict) -> dict:
    return {**DEFAULT_GRADING, **profile.get("grading", {})}


def entrance_grade(prof: dict, rule: dict, frame: Rect, x: float, y: float,
                   side: Direction | None) -> tuple[str, Zone, int | None, bool]:
    """(outcome, zone, pada, good pada) of a main door at (x, y) on the ``side`` edge of ``frame``. With a pada
    table in the profile the door's own segment decides: a good pada is met wherever it falls; any other spot is
    at best partly met (a door in a preferred zone but off its good padas)."""
    zone = point_zone_on_edge_in(frame, x, y)
    res = "met" if zone in rule["preferred"] else "partly_met" if zone in rule["acceptable"] else "not_met"
    table = prof.get("entrance_padas")
    if not table or side is None:
        return res, zone, None, False
    pada = pada_of_point(frame, x, y, side, table["count"])
    good = pada in table["good"].get(side, [])
    if good:
        res = "met"
    elif res == "met":
        res = "partly_met"
    return res, zone, pada, good


def _entrance_credit(res: str, zone: Zone, good: bool, rule: dict, g: dict) -> float:
    return -g["avoid_penalty"] if zone in rule.get("avoid", []) and not good else VALUE[res]


DOOR_STEP_MM = 100.0


def door_spot(frame: Rect, side: Direction, orientation: str, line: float, lo: float, hi: float,
              width: float = 1000.0, profile_id: str = "vastu-common",
              step: float = DOOR_STEP_MM) -> tuple[float, float] | None:
    """The best main-door position along an outside wall on the ``side`` edge (its free span ``lo``..``hi`` on the
    reference ``line``): (entrance credit there, -1..1, position along the wall). A good pada first, else the best
    zone the wall reaches; the middle of the best stretch. None when the wall is too short for the door."""
    if hi - lo < width:
        return None
    prof = load_profile(profile_id)
    rule = next((r for r in prof["rules"] if r["applies_to"] == "main_entrance"), None)
    if rule is None:
        return None
    g = grading(prof)
    best: list[float] = []
    top = credit = -9.0
    c = lo + width / 2
    while c <= hi - width / 2 + 1e-6:
        x, y = (c, line) if orientation == "h" else (line, c)
        res, zone, _, good = entrance_grade(prof, rule, frame, x, y, side)
        cr = _entrance_credit(res, zone, good, rule, g)
        score = cr + (0.25 if good else 0.0)
        if score > top + 1e-9:
            top, credit, best = score, cr, [c]
        elif abs(score - top) <= 1e-9:
            best.append(c)
        c += step
    return (credit, best[len(best) // 2]) if best else None


def main_door_target(frame: Rect, w: WallSegment, lo: float, hi: float, width: float = 1000.0,
                     profile_id: str = "vastu-common", good_only: bool = False) -> float | None:
    """Where along an outside wall (its free span ``lo``..``hi``) the main door best sits for Vastu (see
    ``door_spot``). None when the wall is too short to choose or has no outside direction; with ``good_only``, also
    when that spot is not on one of the side's traditionally good padas."""
    if w.exterior_direction is None:
        return None
    spot = door_spot(frame, w.exterior_direction, w.orientation, w.line, lo, hi, width, profile_id)
    if spot is None:
        return None
    if good_only:
        prof = load_profile(profile_id)
        rule = next(r for r in prof["rules"] if r["applies_to"] == "main_entrance")
        x, y = (spot[1], w.line) if w.orientation == "h" else (w.line, spot[1])
        if not entrance_grade(prof, rule, frame, x, y, w.exterior_direction)[3]:
            return None
    return spot[1]


SET_BACK_MM = 600.0  # a main door farther than this from every side of the house stands behind a car porch


def _set_back(frame: Rect, x: float, y: float) -> bool:
    return min(abs(y - frame.y), abs(frame.y1 - y), abs(x - frame.x), abs(frame.x1 - x)) > SET_BACK_MM


def _on_side(frame: Rect, x: float, y: float, side: str) -> tuple[float, float]:
    """The point on ``side`` of ``frame`` straight out from (x, y)."""
    x = min(max(x, frame.x), frame.x1)
    y = min(max(y, frame.y), frame.y1)
    return {"north": (x, frame.y1), "south": (x, frame.y), "east": (frame.x1, y), "west": (frame.x, y)}[side]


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
    homes = [u for u in units if u != COMMON]
    if len(homes) <= 1:
        # one home, its staircase in a common core or not: graded as one house, over the whole building
        outcomes = _outcomes(plan, prof, g, zone_frame(plan, prof), None, "")
    else:  # several homes (twin houses, flats): each is graded over its own part of the building
        outcomes = []
        for u in units:
            if u == COMMON:
                # the shared staircase and lobby stand where they stand in the building, never in a frame of their own
                # (the core alone would always have its staircase "in the centre")
                frame = zone_frame(plan, prof)
            else:  # graded over the floor where that home starts
                home = next(f for f in sorted(plan.floors, key=lambda x: x.level) if any(unit_of(r.unit) == u for r in f.rooms))
                cells = [r.rect for r in home.rooms if unit_of(r.unit) == u]
                frame = Rect.from_bounds(min(c.x for c in cells), min(c.y for c in cells),
                                         max(c.x1 for c in cells), max(c.y1 for c in cells))
            label = "Common parts" if u == COMMON else f"Home {u.upper()}" if len(u) == 1 else u[0].upper() + u[1:]
            outcomes += _outcomes(plan, prof, g, frame, u, f"{label}: ")
    _shared_stair_note(plan, outcomes)
    _road_side_notes(plan, outcomes)
    scored = [o for o in outcomes if o.outcome in VALUE]
    total_w = sum(o.weight for o in scored)
    score = round(max(0.0, 100 * sum((o.credit if o.credit is not None else VALUE[o.outcome]) * o.weight
                                     for o in scored) / total_w), 1) if total_w else None
    strict = strength in STRICT_STRENGTHS
    return VastuReport(enabled=True, profile_id=prof["profile_id"], profile_version=prof["version"],
                       strength=strength, score=score, outcomes=outcomes, strict=strict,
                       violations=[violation_text(o) for o in violations(outcomes)] if strict else [],
                       gaps=_gap_list(outcomes),
                       conflicts=list(dict.fromkeys(o.title.split(": ")[0] + ": " + o.conflict if ": " in o.title else o.conflict
                                                    for o in outcomes if o.conflict)))


# the zones along each side of the house: where a staircase that must stand at the entrance on that side can be
SIDE_ZONES: dict[str, tuple[str, ...]] = {"north": ("NW", "N", "NE"), "east": ("NE", "E", "SE"),
                                          "south": ("SE", "S", "SW"), "west": ("NW", "W", "SW")}


def _shared_stair_note(plan: BuildingPlan, outcomes: list[VastuOutcome]) -> None:
    """A staircase shared by separate homes stands at the entrance lobby, on the road side: on some roads Vastu's
    preferred stair zones cannot be reached there at all. Say so plainly on its outcome (and as a competing-corners
    note) instead of leaving a bare "not met". Mutates ``outcomes`` in place."""
    ground = plan.floor(0)
    if ground is None or not ground.entrance_room_id or not ground.entrance_room_id.endswith("_clobby"):
        return
    side = plan.plot.road_side
    reach = SIDE_ZONES.get(side, ())
    for o in outcomes:
        if o.rule_id != "V-STAIR" or o.outcome == "met" or not reach:
            continue
        best = next((z for z in o.preferred_zones if z in reach), None) or \
            next((z for z in o.acceptable_zones if z in reach), None)
        if best is None:
            continue
        here = "it is there" if o.actual_zone == best else f"the {ZONE_NAMES[best]} would be better"
        note = (f"Shared by separate homes, the staircase stands at the entrance on the {side} side, where it can only be "
                f"in the {zones_text(list(reach))}: the {ZONE_NAMES[best]} is the best Vastu allows there ({here}).")
        o.explanation += " " + note
        o.conflict = o.conflict or (f"Shared staircase at the entrance on a {side}-facing plot: the {ZONE_NAMES[best]} "
                                    f"is the best Vastu allows there.")


def _road_side_notes(plan: BuildingPlan, outcomes: list[VastuOutcome]) -> None:
    """Rooms the plan must put on the road side for the house to work: the living room when it is the entrance hall
    (the main door opens into it) and the car parking. Where Vastu prefers them elsewhere, say why plainly on their
    outcome (and as a competing-corners note). Mutates ``outcomes`` in place."""
    ground = plan.floor(0)
    side = plan.plot.road_side
    reach = SIDE_ZONES.get(side, ())
    if ground is None or not reach:
        return
    on_road = {r.id for r in ground.rooms if side in (r.exterior_sides or [])}
    for o in outcomes:
        if o.outcome == "met" or not o.room_ids or o.level not in (0, None) or o.room_ids[0] not in on_road:
            continue
        if o.rule_id == "V-LIVING" and ground.entrance_room_id == o.room_ids[0]:
            note = (f"The living room is the entrance hall here, so it stands on the road ({side}) side; Vastu prefers it "
                    f"in the {zones_text(o.preferred_zones)}. An entrance foyer would let it move to the rear.")
            conflict = f"Entrance hall on a {side}-facing plot: the living room faces the road."
        elif o.rule_id == "V-PARKING":
            best = next((z for z in o.preferred_zones if z in reach), None) or \
                next((z for z in o.acceptable_zones if z in reach), None)
            where = f"the {ZONE_NAMES[best]} is the best Vastu allows there" if best else "none of them is one Vastu prefers"
            note = (f"Car parking has to be on the road ({side}) side, where it can only be in the {zones_text(list(reach))}: "
                    f"{where}.")
            conflict = f"Parking on a {side}-facing plot: it must stand on the road side."
        else:
            continue
        o.explanation += " " + note
        o.conflict = o.conflict or conflict


def centre_contents(rooms, centre: Rect) -> str:
    """What the centre (Brahmasthan) of a floor holds, measured: each room's share of it and the rest (walls, gaps)."""
    parts = sorted(((r.name, r.clear.intersection_area(centre) / centre.area) for r in rooms), key=lambda x: -x[1])
    parts = [(n, s) for n, s in parts if s >= 0.01]
    rest = max(0.0, 1.0 - sum(s for _, s in parts))
    listed = ", ".join(f"{n.lower()} {100 * s:.0f}%" for n, s in parts)
    return f"In the centre: {listed}{', walls ' + format(100 * rest, '.0f') + '%' if rest >= 0.01 else ''}."


def violations(outcomes: list[VastuOutcome]) -> list[VastuOutcome]:
    """What strict Vastu does not accept: a room mostly in a zone its rule says to avoid (a north-east kitchen or
    toilet, a south-west entrance, a staircase in the centre ...), toilets / stairs / kitchen filling the centre of
    the house, and a key placement (entrance, kitchen, master bedroom, staircase, pooja) not even in an acceptable zone."""
    out = []
    for o in outcomes:
        if o.outcome == "not_evaluated":
            continue
        if o.actual_zone is not None and o.actual_zone in o.avoid_zones:
            out.append(o)
        elif o.rule_id == "V-CENTRE" and o.outcome == "not_met":
            out.append(o)
        elif o.rule_id in KEY_RULES and o.outcome == "not_met":
            out.append(o)
    return out


def violation_text(o: VastuOutcome) -> str:
    if o.rule_id == "V-CENTRE":
        return f"Vastu: {o.title.split(': ')[-1]} is taken up by {o.explanation.split(' take up')[0]}"
    return not_met_text(o)


def _outcomes(plan: BuildingPlan, prof: dict, g: dict, frame: Rect, unit: str | None, prefix: str) -> list[VastuOutcome]:
    """Every rule graded over ``frame`` for the rooms of ``unit`` (None = all rooms); titles get ``prefix``."""
    multi = len(plan.floors) > 1
    lowest = min((f.level for f in plan.floors), default=0)

    def mine(rooms):
        return [r for r in rooms if unit is None or unit_of(r.unit) == unit]

    outcomes: list[VastuOutcome] = []
    home_masters = _floor_home_masters(plan) if unit is None else set()
    for rule in prof["rules"]:
        target = rule["applies_to"]
        pref, acc, avoid = rule["preferred"], rule["acceptable"], rule.get("avoid", [])
        if target == "main_entrance" and unit is None:
            outcomes += _floor_front_doors(plan, prof, g, rule, frame, prefix)
        if target == "main_entrance":
            gf = plan.floor(0)
            if gf is not None and gf.gate is not None and unit in (None, COMMON):
                # an open stilt floor: the building is entered through its plot gate (the staircase opens off the
                # parking behind it), graded where people walk in
                x, y = gf.gate.entry
                res, zone, pada, good = entrance_grade(prof, rule, frame, x, y, gf.gate.side)
                expl = (f"The building is entered through the plot gate, at the {ZONE_NAMES[zone]} of its front; Vastu "
                        f"prefers {zones_text(pref)}.")
                if pada is not None:
                    table = prof["entrance_padas"]
                    fine = ", ".join(str(p) for p in table["good"].get(gf.gate.side, [])) or "none"
                    expl += (f" On the {gf.gate.side} side it is in pada {pada} of {table['count']} (counted clockwise "
                             f"from the north-east corner); padas {fine} on this side are traditionally good"
                             f"{' — the gate is on one' if good else ''}.")
                outcomes.append(VastuOutcome(
                    rule_id=rule["id"], title=f"{prefix}Main entrance", room_ids=[], level=0, outcome=res,  # type: ignore[arg-type]
                    preferred_zones=pref, acceptable_zones=acc, avoid_zones=[] if good else avoid, actual_zone=zone,
                    weight=rule["weight"], credit=_entrance_credit(res, zone, good, rule, g), room_name="Main entrance",
                    explanation=f"{expl} {rule['note']}"))
                continue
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
            if door is None and gf is None:
                continue  # an upper floor graded on its own (the search scores floors one by one)
            if door is None:
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=f"{prefix}Main entrance", room_ids=[], level=0,
                                             outcome="not_evaluated", preferred_zones=pref, acceptable_zones=acc,
                                             weight=rule["weight"], explanation="No main entrance was placed."))
                continue
            x, y = door.center
            # a flat's front door opens off the common lobby inside: only its zone counts, no outside pada
            side = edge_of_point_in(frame, x, y) if where == "house" else None
            porch = ""
            if where == "house" and _set_back(frame, x, y):
                # a narrow plot's front door in the wall behind the car porch: graded where the way in meets the road,
                # at the same point along that side
                side = plan.plot.road_side
                x, y = _on_side(frame, x, y, side)
                porch = " It opens from the car porch, so it is taken where the porch meets the road."
            res, zone, pada, good = entrance_grade(prof, rule, frame, x, y, side)
            expl = f"The main door is in the {ZONE_NAMES[zone]} part of the {where}; Vastu prefers {zones_text(pref)}.{porch}"
            if pada is not None and side is not None:
                table = prof["entrance_padas"]
                fine = ", ".join(str(p) for p in table["good"].get(side, [])) or "none"
                expl += (f" On the {side} side it is in pada {pada} of {table['count']} (counted clockwise from the "
                         f"north-east corner); padas {fine} on this side are traditionally good"
                         f"{' — this door is on one' if good else ''}.")
            outcomes.append(VastuOutcome(
                rule_id=rule["id"], title=f"{prefix}Main entrance", room_ids=[door.id], level=level, outcome=res,  # type: ignore[arg-type]
                preferred_zones=pref, acceptable_zones=acc, avoid_zones=[] if good else avoid, actual_zone=zone,
                weight=rule["weight"], credit=_entrance_credit(res, zone, good, rule, g), room_name="Main entrance",
                explanation=f"{expl} {rule['note']}"))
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
                expl += " " + centre_contents(mine(fl.rooms), centre)
                outcomes.append(VastuOutcome(rule_id=rule["id"], title=f"{prefix}Centre of the house ({fl.name})",
                                             room_ids=[r.id for r, _ in hits], level=fl.level, outcome=res,  # type: ignore[arg-type]
                                             preferred_zones=[], weight=rule["weight"] / len(plan.floors),
                                             credit=VALUE[res], explanation=f"{expl} {rule['note']}"))
            continue
        for fl in plan.floors:
            if target == "staircase" and fl.level != lowest:
                continue  # same stair on every floor: graded once for the building
            for r in mine(fl.rooms):
                if target == "kitchen" and getattr(r, "open_kitchen", False):
                    outcomes.append(_counter_outcome(r, fl, frame, rule, prefix, multi))
                    continue
                if not rule_targets(rule, r.type, r.is_master or r.id in home_masters):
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
    _why_not(plan, frame, outcomes, mine, lowest)
    return outcomes


COUNTER_ZONE_M2 = 3.0  # an open kitchen's counter and the space in front of it: the room must have this much in a zone


def counter_zone(room, frame: Rect, zones: list[str]) -> tuple[str | None, float]:
    """The zone (of ``zones``, best first) where an open kitchen's counter can stand in ``room``: the first one the
    room covers by at least a counter's area, and how much of the room is there (m²)."""
    rects = zone_rects_in(frame)
    for z in zones:
        a = room.rect.intersection_area(rects[z]) / 1e6
        if a >= COUNTER_ZONE_M2:
            return z, a
    return None, 0.0


def _counter_outcome(r, fl, frame: Rect, rule: dict, prefix: str, multi: bool) -> VastuOutcome:
    """An open kitchen: its counter goes in the part of the room Vastu prefers for cooking (the south-east) when the
    room reaches it, else in an acceptable part (the north-west); graded by where the counter can be, not the room."""
    pref, acc, avoid = rule["preferred"], rule["acceptable"], rule.get("avoid", [])
    z, area = counter_zone(r, frame, pref)
    res = "met" if z else None
    if z is None:
        z, area = counter_zone(r, frame, acc)
        res = "partly_met" if z else "not_met"
    actual = z or dominant_zone_in(r.rect, frame)
    credit = VALUE[res] if res != "not_met" else (-0.5 if actual in avoid else 0.0)
    hall = r.name.replace(" & Kitchen", "").lower()
    where = (f"The kitchen is an open kitchen in the {hall}: its cooking counter goes in the room's "
             f"{ZONE_NAMES[z]} part ({area:.0f} m² of the room is there)." if z else
             f"The kitchen is an open kitchen in the {hall}, which does not reach the "
             f"{zones_text(pref + acc)} of the house, where Vastu wants cooking.")
    return VastuOutcome(rule_id=rule["id"], title=prefix + (f"Kitchen counter ({fl.name})" if multi else "Kitchen counter"),
                        room_ids=[r.id], level=fl.level, outcome=res,  # type: ignore[arg-type]
                        preferred_zones=pref, acceptable_zones=acc, avoid_zones=avoid, actual_zone=actual,
                        weight=rule["weight"], credit=credit, room_name="Kitchen counter",
                        explanation=f"{where} Vastu prefers cooking in the {zones_text(pref)}. {rule['note']}")


def _home_floors(plan: BuildingPlan) -> list:
    """The upper floors that are homes of their own (a kitchen of their own, entered off a shared staircase or lobby):
    builder floors, a stilt building's floors. A family house's upper floors (no kitchen) are not."""
    out = []
    for fl in plan.floors:
        if fl.level < 1 or not any(r.type == "kitchen" or r.open_kitchen for r in fl.rooms):
            continue
        if any(unit_of(r.unit) == COMMON and r.type in ("staircase", "lobby") for r in fl.rooms):
            out.append(fl)
    return out


def _floor_home_masters(plan: BuildingPlan) -> set[str]:
    """Each upper home's main bedroom: the one marked master on that floor, else its largest bedroom."""
    out: set[str] = set()
    for fl in _home_floors(plan):
        beds = [r for r in fl.rooms if r.type == "bedroom" and unit_of(r.unit) != COMMON]
        if beds and not any(r.is_master for r in beds):
            out.add(max(beds, key=lambda r: (r.rect.area, r.id)).id)
    return out


def _floor_front_doors(plan: BuildingPlan, prof: dict, g: dict, rule: dict, frame: Rect, prefix: str) -> list[VastuOutcome]:
    """Each upper home's front door, off the shared staircase (its landing) or the stair lobby: Vastu reads a flat's
    door like a house's main door, by where it stands in the building (no pada: it is inside the building)."""
    out = []
    pref, acc, avoid = rule["preferred"], rule["acceptable"], rule.get("avoid", [])
    for fl in _home_floors(plan):
        common = {r.id for r in fl.rooms if unit_of(r.unit) == COMMON}
        home = {r.id for r in fl.rooms if unit_of(r.unit) != COMMON}
        door = next((o for o in fl.openings if o.kind in ("door", "opening") and len(o.rooms) == 2
                     and len(common & set(o.rooms)) == 1 and len(home & set(o.rooms)) == 1), None)
        if door is None:
            continue
        x, y = door.center
        zone = zone_of_point_in(frame, x, y)
        res = "met" if zone in pref else "partly_met" if zone in acc else "not_met"
        credit = -g["avoid_penalty"] if zone in avoid else VALUE[res]
        out.append(VastuOutcome(
            rule_id=rule["id"], title=f"{prefix}Front door ({fl.name})", room_ids=[door.id], level=fl.level, outcome=res,  # type: ignore[arg-type]
            preferred_zones=pref, acceptable_zones=acc, avoid_zones=avoid, actual_zone=zone, weight=rule["weight"],
            credit=credit, room_name="Front door",
            explanation=(f"This floor's home is entered from the shared staircase, through a door in the {ZONE_NAMES[zone]} "
                         f"of the building; Vastu prefers a home's front door in the {zones_text(pref)}. {rule['note']}")))
    return out


# The key rooms whose placement decides a Vastu plan; when one misses its zone, say what holds that zone
ANCHOR_RULES = ("V-MASTER", "V-KITCHEN", "V-STAIR", "V-POOJA")
HOLDS_ZONE = 0.3  # a room holding at least this share of a zone is what stands there


def _why_not(plan: BuildingPlan, frame: Rect, outcomes: list[VastuOutcome], mine, lowest: int) -> None:
    """For each room not fully in its preferred zone, say why, in the room's own words: the zone is too small for it on
    this house, or another room stands there (another key room Vastu wants there too: an anchor conflict, both cannot
    have the corner; the staircase: its place is set by the ground floor). And for a main door off its side's good
    padas, what stands in front of them. Mutates ``outcomes`` (explanations, why_not, conflict) in place."""
    zones = zone_rects_in(frame)
    anchors = {rid: o for o in outcomes if o.rule_id in ANCHOR_RULES for rid in o.room_ids}
    unit = plan.plot.original_unit
    for o in outcomes:
        if o.outcome in ("met", "not_evaluated") or not o.room_ids:
            continue
        if o.room_name == "Kitchen counter":
            continue  # (its explanation says where the counter can stand)
        if o.room_name == "Main entrance":
            why = _entrance_why_not(plan, frame, o, mine)
            if why:
                o.why_not = why
                o.explanation += " " + why
            continue
        if not o.preferred_zones or o.rule_id == "V-CENTRE":
            continue
        fl = plan.floor(o.level if o.level is not None else lowest)
        room = fl.room(o.room_ids[0]) if fl is not None else None
        if fl is None or room is None:
            continue
        name = (o.room_name or "room").lower()
        if room.type == "parking" and fl.level == 0:
            road = plan.plot.road_side
            if not set(o.preferred_zones) & set(SIDE_ZONES.get(road, ())):
                o.why_not = (f"Why not the {zones_text(o.preferred_zones)}: the car parking must stand on the road side "
                             f"of the house (the {road} here), where the cars come in.")
                o.explanation += " " + o.why_not
                continue
        too_small = None if room.type == "parking" else _zone_too_small(room, zones, o.preferred_zones, unit)
        if too_small:
            o.why_not = f"Why not the {zones_text(o.preferred_zones)}: {too_small}"
            o.explanation += " " + o.why_not
            continue
        # (the parking: only its zones on the road side count, and its own other part is no rival)
        check = ([z for z in o.preferred_zones if z in SIDE_ZONES.get(plan.plot.road_side, ())]
                 if room.type == "parking" else o.preferred_zones)
        for z in check:
            zr = zones[z]
            share, occ = max(((r.rect.intersection_area(zr) / zr.area, r) for r in mine(fl.rooms)
                              if r.id not in o.room_ids and r.rect.intersection_area(zr) > 0
                              and not (room.type == "parking" and r.type == "parking")),
                             default=(0.0, None), key=lambda x: x[0])
            if occ is None or share < HOLDS_ZONE:
                continue
            rival = anchors.get(occ.id)
            if o.rule_id in ANCHOR_RULES and rival is not None and z in rival.preferred_zones:
                o.why_not = (f"Why not the {ZONE_NAMES[z]}: the {occ.name.lower()} is there, and Vastu wants it "
                             f"there too, so the two compete for that corner.")
                o.conflict = f"The {name} and the {occ.name.lower()} both prefer the {ZONE_NAMES[z]}; the {occ.name.lower()} has it."
            elif occ.type == "staircase":
                o.why_not = (f"Why not the {ZONE_NAMES[z]}: the staircase takes it, and it stands in the same place on "
                             f"every floor (where the ground floor leaves room for it).")
            elif occ.type == "parking":
                o.why_not = f"Why not the {ZONE_NAMES[z]}: the car parking takes it (it must stand on the road side)."
            else:
                o.why_not = f"Why not the {ZONE_NAMES[z]}: the {occ.name.lower()} takes it."
            o.explanation += " " + o.why_not
            break


MET_SHARE = 0.85  # about this share of a room in its zone counts as met


def _zone_too_small(room, zones: dict[str, Rect], preferred: list[str], unit) -> str | None:
    """Why the room cannot stand (mostly) in any preferred zone of this house, or None when one is big enough: each
    preferred zone alone, or two side by side that are both preferred, is compared with the room's minimum size."""
    spec = getattr(room, "spec", None)
    if spec is None:
        return None
    cands = [zones[z] for z in preferred]
    for a in preferred:
        for b in preferred:
            if a >= b:
                continue
            ra, rb = zones[a], zones[b]
            if (abs(ra.x1 - rb.x) < 1 or abs(rb.x1 - ra.x) < 1) and abs(ra.y - rb.y) < 1:
                cands.append(Rect(x=min(ra.x, rb.x), y=ra.y, w=ra.w + rb.w, h=ra.h))
            if (abs(ra.y1 - rb.y) < 1 or abs(rb.y1 - ra.y) < 1) and abs(ra.x - rb.x) < 1:
                cands.append(Rect(x=ra.x, y=min(ra.y, rb.y), w=ra.w, h=ra.h + rb.h))

    def fits(r: Rect) -> bool:
        # (a room counts as in its zone with about 85% inside it: it may stand a little beyond the zone's edges)
        w, h = r.w / MET_SHARE, r.h / MET_SHARE
        return min(w, h) >= spec.min_short_mm and max(w, h) >= spec.min_long_mm and w * h / 1e6 >= spec.min_area_m2
    if any(fits(r) for r in cands):
        return None
    big = max(cands, key=lambda r: min(r.w, r.h))
    size = f"{format_length_with_unit(big.w, unit)} × {format_length_with_unit(big.h, unit)}"
    return (f"on this house that part is only about {size}, and a {room.name.lower()} needs at least "
            f"{format_length_with_unit(spec.min_short_mm, unit)} on its short side "
            f"({format_area(spec.min_area_m2, unit)}), so most of it cannot stand there.")


def _entrance_why_not(plan: BuildingPlan, frame: Rect, o: VastuOutcome, mine) -> str | None:
    """A main door off its side's good padas: where those padas lie along that side, and what stands in front of
    them on the ground floor instead of the room the door opens into."""
    gf = plan.floor(0)
    door = next((x for x in gf.openings if x.id in o.room_ids), None) if gf else None
    side = plan.plot.road_side
    good = load_profile("vastu-common")["entrance_padas"]["good"].get(side, []) if door is not None else []
    if door is None or not good or o.outcome == "met":
        return None
    count = load_profile("vastu-common")["entrance_padas"]["count"]
    horizontal = side in ("north", "south")
    lo, hi = (frame.x, frame.x1) if horizontal else (frame.y, frame.y1)
    step = (hi - lo) / count

    def span(p: int) -> tuple[float, float]:  # pada p's stretch along the side (padas run clockwise from the NE)
        a = lo + (p - 1) * step if side in ("north", "west") else hi - p * step
        return a, a + step
    g0 = min(span(p)[0] for p in good)
    g1 = max(span(p)[1] for p in good)
    entry = next((gf.room(r) for r in door.rooms if gf.room(r) is not None and gf.room(r).type != "parking"), None)
    if entry is None:
        return None
    e0, e1 = (entry.rect.x, entry.rect.x1) if horizontal else (entry.rect.y, entry.rect.y1)
    k0, k1 = (entry.rect.y, entry.rect.y1) if horizontal else (entry.rect.x, entry.rect.x1)
    blockers = []  # the rooms in the entrance room's row that stand across the good padas
    for r in mine(gf.rooms):
        if r.id == entry.id or r.type == "parking":
            continue
        r0, r1 = (r.rect.x, r.rect.x1) if horizontal else (r.rect.y, r.rect.y1)
        c0, c1 = (r.rect.y, r.rect.y1) if horizontal else (r.rect.x, r.rect.x1)
        if min(r1, g1) - max(r0, g0) > 0.3 * (g1 - g0) and min(c1, k1) - max(c0, k0) > 0:
            blockers.append(r.name.lower())
    unit = plan.plot.original_unit
    corner = {"north": "north-west", "south": "south-east", "east": "north-east", "west": "south-west"}[side]
    near, far = (g0 - lo, g1 - lo) if side in ("north", "west") else (hi - g1, hi - g0)
    where = (f"padas {good[0]}-{good[-1]} of the {side} side, about {format_length_with_unit(near, unit)} to "
             f"{format_length_with_unit(far, unit)} from the {corner} corner")
    if blockers:
        return (f"Why not a good pada: {where}, lie in front of the {' and '.join(blockers)}; the door opens into the "
                f"{entry.name.lower()} beside {'it' if len(blockers) == 1 else 'them'}.")
    if min(e1, g1) - max(e0, g0) <= 0:
        return f"Why not a good pada: {where}, and the {entry.name.lower()} the door opens into does not reach them."
    return None


def gap_text(o: VastuOutcome) -> str:
    """One plain line for a placement that is not, or only partly, met (no "Vastu:" prefix). Named by the rule's title,
    which carries the floor and the home, so a kitchen on each floor reads as three different lines."""
    who = o.title
    zone = ZONE_NAMES[o.actual_zone] if o.actual_zone else None
    pref = zones_text(o.preferred_zones) if o.preferred_zones else "its preferred zones"
    if o.room_name == "Main entrance" and zone:
        if o.outcome == "partly_met" and o.actual_zone in o.preferred_zones:
            return f"{who} is in the {zone} but not on one of that side's traditionally good padas"
        if o.outcome == "partly_met":
            return f"{who} is in the {zone}, an acceptable spot but not a preferred one (preferred: {pref})"
        return f"{who} is in the {zone} (preferred: {pref})"
    if o.room_name and zone:
        if o.outcome == "not_met":
            avoided = ", a zone Vastu advises against" if o.actual_zone in o.avoid_zones else ""
            return f"{who} is mostly in the {zone}{avoided} (preferred: {pref})"
        share = f"only {o.share_pct:.0f}% of it is" if o.share_pct is not None else "it is only partly"
        return f"{who}: {share} in the {pref}; most of it is in the {zone}"
    return f"{who}: {o.explanation.split('. ')[0]}"


FLOOR_SUFFIX = re.compile(r" \(([^()]*)\)$")  # "Bedroom 2 (First Floor)" -> "First Floor"


def grouped(outcomes: list[VastuOutcome]) -> list[VastuOutcome]:
    """One outcome per design decision: the same room with the same result on floors that repeat each other reads as
    one, titled "(all floors)" (or the floors it is on), instead of once per floor."""
    levels = sorted({o.level for o in outcomes if o.level is not None})
    groups: dict[tuple, list[VastuOutcome]] = {}
    for o in outcomes:
        m = FLOOR_SUFFIX.search(o.title) if o.level is not None else None
        key = (o.rule_id, o.outcome, o.actual_zone, o.title[:m.start()], o.share_pct) if m else (id(o),)
        groups.setdefault(key, []).append(o)
    out = []
    for key, same in groups.items():
        o = same[0]
        if len(same) > 1:
            same.sort(key=lambda x: x.level)
            where = ("all floors" if [x.level for x in same] == levels
                     else ", ".join(FLOOR_SUFFIX.search(x.title).group(1) for x in same))  # type: ignore[union-attr]
            o = o.model_copy(update={"title": f"{key[3]} ({where})", "room_ids": [i for x in same for i in x.room_ids]})
        out.append(o)
    return out


def outcome_counts(outcomes: list[VastuOutcome]) -> dict[str, int]:
    """Placements met / partly met / not met, a placement repeated on every floor counted once (as listed)."""
    g = grouped(outcomes)
    return {"met": sum(1 for o in g if o.outcome == "met"), "partly_met": sum(1 for o in g if o.outcome == "partly_met"),
            "not_met": sum(1 for o in g if o.outcome == "not_met"), "total": len(g)}


def _gap_list(outcomes: list[VastuOutcome]) -> list[dict[str, str]]:
    gaps = [o for o in grouped(outcomes) if o.outcome in ("not_met", "partly_met")]
    gaps.sort(key=lambda o: (o.outcome != "not_met", -o.weight, o.title))
    return [{"outcome": o.outcome, "title": o.title, "text": gap_text(o) + (f". {o.why_not}" if o.why_not else "")}
            for o in gaps]


def vastu_gaps(report: VastuReport) -> list[dict[str, str]]:
    """Every placement not met, then every one partly met (heaviest rules first), each as {outcome, title, text}: what a
    plan must state openly next to its Vastu score (recomputed, so plans saved before the field existed have it too)."""
    return report.gaps or _gap_list(report.outcomes)


def not_met_text(o: VastuOutcome) -> str:
    """One plain sentence for an option's trade-off list."""
    if o.room_name == "Main entrance" and o.actual_zone:
        return f"Vastu: main entrance is in the {ZONE_NAMES[o.actual_zone]} (preferred: {zones_text(o.preferred_zones)})"
    if o.room_name and o.actual_zone:
        avoided = " (a zone Vastu advises against)" if o.actual_zone in o.avoid_zones else ""
        return (f"Vastu: {o.room_name} is mostly in the {ZONE_NAMES[o.actual_zone]}{avoided} "
                f"(preferred: {zones_text(o.preferred_zones)})")
    return f"Vastu: {o.title} — {o.explanation.split('. ')[0]}"
