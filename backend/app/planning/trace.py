"""Why an option looks the way it does: a short, data-backed planning trace.

Every sentence is built from the finished plan's measurements (``LayoutMetrics``), its Vastu outcomes and what the
search explored on each floor; nothing is asserted that the geometry does not show. The trace answers the questions a
reviewer asks of a layout: where the door is and why, how it reaches the stairs, where the stairs stand, why each
passage exists and what it serves, whether the search found a layout with less passage, and where the area goes.
"""
from __future__ import annotations

from dataclasses import dataclass

from app.domain.findings import Candidate
from app.domain.plan import FloorPlan
from app.planning.metrics import bucket

# a floor's explored layouts are compared on passage area; differences below this are not worth mentioning
PASSAGE_DIFF_M2 = 2.0


@dataclass(frozen=True)
class Explored:
    """One valid layout the search found for a floor: its tree, how the search scored it, its passage area."""
    signature: str
    score: float
    passage_m2: float


def passage_m2(fl: FloorPlan) -> float:
    return round(sum(r.clear_area_m2 for r in fl.rooms if r.type == "passage"), 2)


def _served(fl: FloorPlan, room_id: str) -> list[str]:
    """Names of the rooms (not halls or passages) a circulation space opens onto."""
    rooms = {r.id: r for r in fl.rooms}
    out = []
    for e in fl.access:
        other = e.b if e.a == room_id else e.a if e.b == room_id else None
        if other in rooms and bucket(rooms[other]) in ("habitable", "service"):
            out.append(rooms[other].name)
    return sorted(set(out))


def explain(c: Candidate, explored: dict[int, list[Explored]]) -> list[str]:
    plan, m = c.plan, c.metrics
    if m is None:
        return []
    out: list[str] = []
    entrance = next((o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE"), None) if c.vastu.enabled else None
    e = m.entrance
    if e is not None:
        where = f" ({entrance.explanation.split(';')[0].replace('The main door is in the ', '')})" if entrance else ""
        route = ("" if e.doors_to_stair is None else
                 f"; the stairs are {e.doors_to_stair} doorway{'s' if e.doors_to_stair != 1 else ''} and "
                 f"{e.walk_to_stair_m:.1f} m on from the door" if e.walk_to_stair_m is not None else "")
        out.append(f"Entrance: the main door{where} opens into the {(e.room_type or 'hall').replace('_', ' ')}{route}.")
    stair = next((o for o in c.vastu.outcomes if o.rule_id == "V-STAIR"), None) if c.vastu.enabled else None
    if stair is not None and stair.actual_zone:
        out.append(f"Stairs: mostly in the {stair.explanation.split('most of it is in the ')[-1].split('.')[0]} "
                   f"({stair.outcome.replace('_', ' ')} for Vastu).")
    by_level = {f.level: f for f in plan.floors}
    for s in m.circulation.segments:
        if s.kind != "passage":
            continue
        fl = by_level.get(s.level)
        served = _served(fl, s.room_id) if fl else []
        extra = f"; {s.unjustified_m2:.1f} m² of it is more than that needs" if s.unjustified_m2 >= 1.0 else ""
        out.append(f"{fl.name if fl else 'Floor'}: {s.name} {s.length_m:.1f} × {s.width_m:.1f} m ({s.area_m2:.1f} m², "
                   f"{s.purpose}) serves {', '.join(served) if served else 'no room directly'}{extra}.")
    for level, alts in sorted(explored.items()):
        fl = by_level.get(level)
        sig = plan.generator.tree_signatures.get(level)
        if fl is None or not alts or sig is None:
            continue
        mine = passage_m2(fl)
        least = min(alts, key=lambda a: (a.passage_m2, -a.score))
        own = max((a.score for a in alts if a.signature == sig), default=None)
        if mine - least.passage_m2 < PASSAGE_DIFF_M2 or own is None:
            continue
        verdict = (f"it scored {own - least.score:.1f} lower on this floor" if least.score < own else
                   f"it scored as well or better on this floor ({least.score - own:+.1f}) but lost in the whole-house ranking")
        out.append(f"{fl.name}: of {len(alts)} valid layouts explored, the one with the least passage had "
                   f"{least.passage_m2:.1f} m² (this one {mine:.1f} m²); {verdict}.")
    t = m.total
    if t.net_m2:
        out.append(f"Area: {100 * t.required_efficiency:.0f}% of the usable floor area is in the rooms asked for, "
                   f"{100 * t.circulation_ratio:.0f}% is passages and lobbies, {t.core_m2:.0f} m² is stairs and lift.")
    if c.vastu.enabled and c.vastu.strict:
        n = len(c.vastu.violations)
        out.append("Vastu: follows every key placement." if not n else
                   f"Vastu: breaks {n} key placement{'s' if n > 1 else ''} (see the Vastu tab for each and why).")
    return out
