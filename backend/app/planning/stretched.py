"""F-022: a bathroom or kitchen stretched along a whole row of a roomy floor.

On a big floor with few rooms the sizing gives the spare area to whichever room spans the row, often a bath or the
kitchen (a 1.9 x 5.2 m bath beside a 6.4 x 5.2 m bedroom, a 37 m2 kitchen). Here such a room is cut back to a usual
size and the rest of its cell becomes a store: a dressing / store area off the bedroom of an attached bath, a pantry
off the kitchen, a store off the hall (or the bedroom) beside a common bath.

Applied to finished candidates, floor by floor: the floor is rebuilt (walls, doors, windows), the whole plan is
validated again and scored again. Of the ways to cut a room (either end kept) the best-scoring one is kept, and
only when the plan stays valid with no new strict Vastu break, no exact anchor lost, no new major layout flaw, the
Vastu score not lower and the total at most TOTAL_TOL lower. Otherwise the candidate is kept exactly as planned, so
no layout is ever lost to it, and the order of the options is not changed.
"""
from __future__ import annotations

import math

from app.domain.catalog import access_from
from app.domain.findings import Candidate
from app.domain.footprint import unit_of
from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan
from app.planning.assemble import build_floor
from app.planning.metrics import analyse
from app.planning.scoring import score_candidate
from app.planning.selection import compromises, highlights
from app.planning.topology import snapshot
from app.rules.vastu import evaluate_vastu, steered_rules
from app.schemas.requirements import Preferences, RoomInstance
from app.validation.validator import validate_plan

Cell = tuple[int, int, int, int]  # x, y, w, h in grid units from the footprint's corner

STRETCH_LONG_MM = {"bathroom": 3000.0, "kitchen": 4200.0}  # a room longer than this (wall centre lines) ...
STRETCH_AREA_FACTOR = 1.8  # ... and larger than this many times its target area is cut back
STRETCH_KEEP_FACTOR = 1.25  # to this many times its target area (and at least its own minimums)
STRETCH_STORE_MIN_MM = 1200.0  # the cut piece is at least this long (wall centre lines), or nothing is cut
STRETCH_STORE_MIN_M2 = 2.0
STRETCH_STORE_CLEAR = (900.0, 1.5)  # the store's own minimums, inside its walls (mm, m2)
# nor more than this: a cut leaving a store larger than a small room would only move the spare area into the store
STRETCH_STORE_MAX_M2 = 12.0
STRETCH_DOOR_MM = 900.0  # a shared edge at least this long can take a door
STRETCH_STORE_SUFFIX = "_st"  # id of the store cut off room <id>
SCORE_TOL = 0.05  # rounding noise allowed when comparing Vastu scores
# what the total may lose for a cut: the score sees a stretched bath only through "room size fit" (its largest
# deviation), so the small costs a cut can show (a wet wall no longer shared, one more door) may outweigh it there
TOTAL_TOL = 0.5


def _edge(a: Cell, b: Cell) -> int:
    """Length (grid units) of the edge two cells share."""
    ax, ay, aw, ah = a
    bx, by, bw, bh = b
    if ax + aw == bx or bx + bw == ax:
        return max(0, min(ay + ah, by + bh) - max(ay, by))
    if ay + ah == by or by + bh == ay:
        return max(0, min(ax + aw, bx + bw) - max(ax, bx))
    return 0


def trim_options(rooms: list[RoomInstance], rects: dict[str, Cell], W: int, D: int, grid: float,
                 ) -> list[tuple[str, list[RoomInstance], dict[str, Cell]]]:
    """Each way of cutting back one stretched bathroom or kitchen of the floor (either end kept): (room id, the floor's
    rooms, its cells). Empty when none is stretched or none can be cut (see the module)."""
    by_id = {r.id: r for r in rooms}
    door = math.ceil(STRETCH_DOOR_MM / grid - 1e-9)
    out = []
    for r in rooms:
        if r.type not in STRETCH_LONG_MM or r.id not in rects or r.id + STRETCH_STORE_SUFFIX in by_id:
            continue
        x, y, w, h = rects[r.id]
        along_x = w >= h
        long_u, short_u = (w, h) if along_x else (h, w)
        long_mm, short_mm = long_u * grid, short_u * grid
        if long_mm <= STRETCH_LONG_MM[r.type] or long_mm * short_mm / 1e6 <= STRETCH_AREA_FACTOR * r.spec.target_area_m2:
            continue
        keep_mm = max(r.spec.min_long_mm, r.spec.min_area_m2 * 1e6 / short_mm,
                      STRETCH_KEEP_FACTOR * r.spec.target_area_m2 * 1e6 / short_mm)
        keep_u = math.ceil(keep_mm / grid - 1e-9)
        cut_u = long_u - keep_u
        store_m2 = cut_u * short_u * grid * grid / 1e6
        if cut_u * grid < STRETCH_STORE_MIN_MM or not STRETCH_STORE_MIN_M2 <= store_m2 <= STRETCH_STORE_MAX_M2:
            continue
        parent = r.attached_to if r.type == "bathroom" else r.id  # who the store opens off (None: decided below)
        own_parents = [r.attached_to] if r.attached_to else \
            [k for k, q in by_id.items() if q.type in access_from(r.type, r.id) and k in rects]
        others = {k: c for k, c in rects.items() if k != r.id}
        for far_end in (True, False):
            if along_x:
                kept = (x, y, keep_u, h) if far_end else (x + cut_u, y, keep_u, h)
                cut = (x + keep_u, y, cut_u, h) if far_end else (x, y, cut_u, h)
            else:
                kept = (x, y, w, keep_u) if far_end else (x, y + cut_u, w, keep_u)
                cut = (x, y + keep_u, w, cut_u) if far_end else (x, y, w, cut_u)
            # the room itself must still be entered as before
            if not any(_edge(kept, others[p]) >= door for p in own_parents if p in others):
                continue
            opens_off, ok = parent, False
            if parent is not None:
                ok = _edge(cut, kept) >= door if parent == r.id else \
                    (parent in others and _edge(cut, others[parent]) >= door)
            else:  # a common bath's: onto a hall beside it, else (entered only from it) the bedroom it backs onto
                ok = any(_edge(cut, others[k]) >= door for k, q in by_id.items()
                         if k in others and q.type in access_from("store", k))
                if not ok:
                    opens_off = next((k for k, q in by_id.items() if q.type == "bedroom" and k in others
                                      and _edge(cut, others[k]) >= door), None)
                    ok = opens_off is not None
            # a bath or kitchen that had an outside wall keeps one (its window or ventilator)
            outside = lambda c: c[0] == 0 or c[1] == 0 or c[0] + c[2] == W or c[1] + c[3] == D  # noqa: E731
            if not ok or (outside(rects[r.id]) and not outside(kept)):
                continue
            name = "Pantry" if r.type == "kitchen" else ("Dress / Store" if r.attached_to else "Store")
            if r.unit and r.name.endswith(f"({unit_of(r.unit).upper()})"):  # a twin's rooms carry their home's tag
                name += f" ({unit_of(r.unit).upper()})"
            spec = snapshot("store").model_copy(update={
                "min_short_mm": STRETCH_STORE_CLEAR[0], "min_long_mm": STRETCH_STORE_CLEAR[0],
                "min_area_m2": STRETCH_STORE_CLEAR[1], "max_aspect": 20.0})
            sid = r.id + STRETCH_STORE_SUFFIX
            store = RoomInstance(id=sid, type="store", name=name, level=r.level, provenance="inferred", spec=spec,
                                 unit=r.unit, attached_to=opens_off)
            out.append((r.id, [*rooms, store], {**rects, r.id: kept, sid: cut}))
    return out


def trim_stretched(rooms: list[RoomInstance], rects: dict[str, Cell], W: int, D: int,
                   grid: float) -> tuple[list[RoomInstance], dict[str, Cell]] | None:
    """The floor with its first stretched room cut back (the first way it can be), or None: for checks and tests."""
    opts = trim_options(rooms, rects, W, D, grid)
    return (opts[0][1], opts[0][2]) if opts else None


def _instances(plan: BuildingPlan, level: int) -> list[RoomInstance]:
    fl = plan.floor(level)
    assert fl is not None
    return [RoomInstance(id=r.id, type=r.type, name=r.name, level=r.level, spec=r.spec, attached_to=r.attached_to,
                         is_master=r.is_master, open_kitchen=r.open_kitchen, provenance=r.provenance, unit=r.unit,
                         above=r.above) for r in fl.rooms]


def _anchors_exact(c: Candidate) -> set[tuple]:
    """The anchors this candidate meets exactly (entrances and key rooms, per home)."""
    a = c.vastu.anchors
    if a is None:
        return set()
    out = {("door", e.unit, e.level) for e in ([a.entrance] if a.entrance else []) + list(a.unit_entrances)
           if e.status == "exact"}
    return out | {("room", r.anchor, r.unit, r.level) for r in a.rooms
                  if r.status == "exact"}


def _no_worse(new: Candidate, old: Candidate) -> bool:
    if len(new.vastu.violations) > len(old.vastu.violations):
        return False
    if (new.vastu.score or 0.0) < (old.vastu.score or 0.0) - SCORE_TOL:
        return False
    if new.score.total < old.score.total - TOTAL_TOL:
        return False
    if not _anchors_exact(old) <= _anchors_exact(new):
        return False
    return not (new.metrics is not None and old.metrics is not None and len(new.metrics.major) > len(old.metrics.major))


def _rescored(old: Candidate, plan: BuildingPlan, prefs: Preferences) -> Candidate | None:
    report = validate_plan(plan, plan.required_rooms)
    if not report.valid:
        return None
    vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
    m = analyse(plan, sum(1 for f in report.findings if f.code == "DOOR_BLOCKS_WAY"))
    score = score_candidate(plan, report, vastu, prefs, metrics=m)
    # the notes the generator added (not derived from the plan) are carried over; the derived ones are recomputed
    om = old.metrics
    old_derived_h = set(highlights(old.plan, old.vastu, old.score, om))
    old_derived_c = set(compromises(old.plan, old.validation, old.vastu, [], om))
    notes = [h for h in old.highlights if h not in old_derived_h]
    dropped = [c for c in old.compromises if c not in old_derived_c]
    return old.model_copy(update={
        "plan": plan, "validation": report, "vastu": vastu, "score": score, "metrics": m,
        "highlights": [*notes, *highlights(plan, vastu, score, m)],
        "compromises": compromises(plan, report, vastu, dropped, m)})


def _cells(fl, fp: Rect, grid: float) -> dict[str, Cell]:
    """The floor's rooms in grid units from the footprint's corner, or {} when one is off the grid (left as it is)."""
    cells: dict[str, Cell] = {}
    for r in fl.rooms:
        q = (round((r.rect.x - fp.x) / grid), round((r.rect.y - fp.y) / grid),
             round(r.rect.w / grid), round(r.rect.h / grid))
        if abs(q[0] * grid + fp.x - r.rect.x) > 1 or abs(q[1] * grid + fp.y - r.rect.y) > 1 or \
                abs(q[2] * grid - r.rect.w) > 1 or abs(q[3] * grid - r.rect.h) > 1:
            return {}
        cells[r.id] = q
    return cells


def _with_floor(c: Candidate, level: int, rooms: list[RoomInstance], cells: dict[str, Cell], grid: float,
                prefs: Preferences) -> Candidate | None:
    """``c`` with floor ``level`` rebuilt from these rooms and cells, validated and scored (None when invalid)."""
    plan = c.plan.model_copy(deep=True)
    fp = plan.plot.footprint
    world = {k: Rect(x=fp.x + x * grid, y=fp.y + y * grid, w=w * grid, h=h * grid) for k, (x, y, w, h) in cells.items()}
    old = plan.floor(level)
    new_floor = build_floor(level, old.name, rooms, world, plan.plot, plan.wall_spec,
                            floors=sum(f.repeats for f in plan.floors if f.level >= 0),
                            vastu=prefs.vastu_enabled, ventilation=prefs.ventilation_priority,
                            lowest=min(f.level for f in plan.floors),
                            steer=steered_rules(prefs.vastu_profile) if prefs.vastu_enabled else frozenset(),
                            vastu_profile=prefs.vastu_profile)
    # what was put on the floor after it was built (a typical floor's count, the car lift, the plot gate) stays
    new_floor.repeats, new_floor.car_lift = old.repeats, old.car_lift
    if old.gate is not None and new_floor.gate is None:
        new_floor.gate = old.gate
    plan.floors = [new_floor if f.level == level else f for f in plan.floors]
    if plan.apartment is not None:  # the area statement follows the floor
        from app.planning.apartment import area_statement

        plan.apartment = area_statement(plan, plan.apartment)
    return _rescored(c, plan, prefs)


def trim_candidate(c: Candidate, grid: float) -> Candidate:
    """``c`` with its stretched baths and kitchens cut back where that keeps the plan valid and no worse (else ``c``).
    Room by room: of the ways to cut it (either end kept), the best-scoring one that is no worse is kept."""
    fp = c.plan.plot.footprint
    W, D = round(fp.w / grid), round(fp.h / grid)
    prefs = Preferences.model_validate(c.plan.preferences or {})
    best = c
    for level in sorted(f.level for f in c.plan.floors):
        tried: set[str] = set()
        while True:
            fl = best.plan.floor(level)
            cells = _cells(fl, fp, grid)
            opts = [o for o in trim_options(_instances(best.plan, level), cells, W, D, grid) if o[0] not in tried] \
                if cells else []
            if not opts:
                break
            room_id = opts[0][0]
            tried.add(room_id)
            found = [x for x in (_with_floor(best, level, rooms, new_cells, grid, prefs)
                                 for rid, rooms, new_cells in opts if rid == room_id) if x is not None]
            found = [x for x in found if _no_worse(x, best)]
            if found:
                best = max(found, key=lambda x: (-len(x.vastu.violations), x.score.total, x.vastu.score or 0.0))
    return best
