"""F-022: a bathroom, kitchen, pooja room, lobby, store or utility room stretched along a whole row of a roomy floor.

On a big floor with few rooms the sizing gives the spare area to whichever room spans the row, often a bath, the
kitchen, the pooja room or a lobby (a 1.9 x 5.2 m bath beside a 6.4 x 5.2 m bedroom, a 37 m2 kitchen, a 4.8 x 2.3 m
pooja room). Here such a room is cut back to a usual size and the rest of its cell either joins a room beside it
(a living, dining, lounge, bedroom or study of the same home, when the two make a rectangle) or becomes a store: a
dressing / store area off the bedroom of an attached bath, a pantry off the kitchen, a store off the lobby, a store
off the hall beside a common bath or pooja room (else off the bath's bedroom, or the pooja room's own Pooja Store).
A store or utility room's strip is only ever given to a room beside it. Where the room it opens off meets only part
of its side, the kept part is lengthened just enough to keep that door; a strip that lines up with a room along the
side may go to that room, the rest borrowing what it needs from the room across its other end.

F-023: a living room, dining room or family lounge swollen far past its size is cut back too. Its rest joins a bedroom
or study beside it (within twice that room's size), or, on a top floor with nothing built over it, becomes an open
court off the hall, with a gallery along one or both sides where rooms opened off the part cut away.

Applied to finished candidates, floor by floor: the floor is rebuilt (walls, doors, windows), the whole plan is
validated again and scored again. Of the ways to cut a room (either side, either end kept) the best-scoring one is kept, and
only when the plan stays valid with no new strict Vastu break, no exact anchor lost, no new major layout flaw, the
Vastu score not lower and the total at most TOTAL_TOL lower. Otherwise the candidate is kept exactly as planned, so
no layout is ever lost to it, and the order of the options is not changed.
"""
from __future__ import annotations

import math

from app.domain.catalog import CATALOG, access_from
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

# a room of these types longer than this (wall centre lines) ...
STRETCH_LONG_MM = {"bathroom": 3000.0, "kitchen": 4200.0, "pooja": 2400.0, "lobby": 2700.0, "store": 2400.0,
                   "utility": 2400.0}
# ... and larger than this many times its target area is cut back (a lobby's cap allows twice its target: it is cut
# only beyond 2.5 times, a 10 m2 hall where 4 m2 is asked for)
STRETCH_AREA_FACTOR = {"bathroom": 1.8, "kitchen": 1.8, "pooja": 1.8, "lobby": 2.5, "store": 2.0, "utility": 2.0}
# to this many times its target area (and at least its own minimums)
STRETCH_KEEP_FACTOR = {"bathroom": 1.25, "kitchen": 1.25, "pooja": 1.25, "lobby": 1.5, "store": 1.5, "utility": 1.5}
# who a store cut off each type opens off: the room's own bedroom ("attached"), the room itself ("self"), or a hall
# beside it ("hall"); a hall-less common bath's may open off the bedroom it backs onto
# a store or utility room is only cut back where its strip can join a room beside it (a store off a store helps nobody)
STORE_OPENS_OFF = {"bathroom": "attached", "kitchen": "self", "pooja": "hall", "lobby": "self", "store": None,
                   "utility": None}
# F-023: a hall (living, dining, lounge) that took a roomy floor's spare area, far past its size. It is cut back too:
# the cut piece joins a bedroom or study beside it, or (on a floor nothing is built over) becomes an open court off the
# hall itself, the spare area open to the sky instead of inside one room
HALL_TYPES = ("living", "dining", "family_lounge")
STRETCH_LONG_MM.update({t: 6000.0 for t in HALL_TYPES})
STRETCH_AREA_FACTOR.update({t: 2.5 for t in HALL_TYPES})
STRETCH_KEEP_FACTOR.update({t: 1.6 for t in HALL_TYPES})
STORE_OPENS_OFF.update({t: "court" for t in HALL_TYPES})
HALL_ABSORB_FACTOR = 2.0  # a bedroom or study taking a hall's cut piece stays within this many times its target area
COURT_MIN_M2 = 6.0  # an open court is at least this large (else the cut piece is not cut)
COURT_MIN_SIDE_MM = 2000.0  # and at least this wide
COURT_SUFFIX = "_court"
GALLERY_SUFFIX = "_gal"
# a hall cut back may lower the Vastu score by at most this much (no rule to a worse outcome, no anchor lost): a hall
# swollen over much of the house covers more of its preferred zone than one of a usual size does
HALL_VASTU_TOL = 1.0
HALL_WALL_MM = 450.0  # a hall's centre-line size over its clear size where it meets an outside wall
# a gallery only for a hall over this many times its target: a passage on a compact floor whose rooms open off its hall
# is wasted floor (test_privacy_passage, a reported 30 x 40 ft G+2 house), worth it only where the hall is far too big
GALLERY_FROM_FACTOR = 3.0
# what a court cut from a bath, kitchen or store opens off (F-038): a hall, a bedroom, or the open court beside it
COURT_FROM = frozenset({"family_lounge", "living", "dining", "lobby", "passage", "bedroom", "terrace"})
GALLERY_MM = 1200.0  # a gallery beside an open court, keeping the way through a cut hall (clear width)
# rooms the cut piece may join instead, when the two make a rectangle: the spare area goes to a room that can use it
ABSORB_TYPES = frozenset({"living", "dining", "family_lounge", "bedroom", "study"})
STRETCH_STORE_MIN_MM = 1200.0  # the cut piece is at least this long (wall centre lines), or nothing is cut
STRETCH_STORE_MIN_M2 = 2.0
STRETCH_STORE_CLEAR = (900.0, 1.5)  # the store's own minimums, inside its walls (mm, m2)
# nor more than this: a cut leaving a store larger than a small room would only move the spare area into the store
STRETCH_STORE_MAX_M2 = 12.0
STRETCH_DOOR_MM = 900.0  # a shared edge at least this long can take a door
STRETCH_WALL_MM = 250.0  # a room's centre-line size over its clear size (a wall's thickness, with rounding)
STRETCH_STORE_SUFFIX = "_st"  # id of the store cut off room <id>
TRIM_STEPS = 12  # trims tried on one floor at most (a floor changed by one is looked at again)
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


def _absorbs(cut: Cell, cell: Cell) -> Cell | None:
    """The rectangle ``cut`` and ``cell`` make together, or None when they do not make one."""
    cx, cy, cw, ch = cut
    x, y, w, h = cell
    if cy == y and ch == h and (x + w == cx or cx + cw == x):
        return (min(x, cx), y, w + cw, h)
    if cx == x and cw == w and (y + h == cy or cy + ch == y):
        return (x, min(y, cy), w, h + ch)
    return None


def trim_options(rooms: list[RoomInstance], rects: dict[str, Cell], W: int, D: int, grid: float,
                 court_ok: bool = False, halls_ok: bool = True,
                 ) -> list[tuple[str, list[RoomInstance], dict[str, Cell]]]:
    """Each way of cutting back one stretched bathroom, kitchen, pooja room or lobby of the floor (either end kept, the
    rest a store or joined to a room beside it): (room id, the floor's rooms, its cells). Empty when none is stretched
    or none can be cut (see the module)."""
    by_id = {r.id: r for r in rooms}
    door = math.ceil(STRETCH_DOOR_MM / grid - 1e-9)
    voided = {r.above for r in rooms if r.above}  # rooms open to the floor above keep their outline
    out = []
    for r in rooms:
        if r.type not in STRETCH_LONG_MM or r.id not in rects or r.id + STRETCH_STORE_SUFFIX in by_id or \
                r.id + COURT_SUFFIX in by_id or GALLERY_SUFFIX in r.id or \
                (r.type in HALL_TYPES and (not halls_ok or r.double_height or r.id in voided)):
            continue
        x, y, w, h = rects[r.id]
        if w * h * grid * grid / 1e6 <= STRETCH_AREA_FACTOR[r.type] * r.spec.target_area_m2:
            continue
        for along_x in (True, False):  # cut along either side that is long enough
            out += _cuts(r, along_x, rooms, by_id, rects, W, D, grid, door, voided, court_ok)
            out += _side_joins(r, along_x, rooms, by_id, rects, W, D, grid, door, voided)
    return out


def _cuts(r: RoomInstance, along_x: bool, rooms: list[RoomInstance], by_id: dict[str, RoomInstance],
          rects: dict[str, Cell], W: int, D: int, grid: float, door: int, voided: set[str], court_ok: bool = False,
          ) -> list[tuple[str, list[RoomInstance], dict[str, Cell]]]:
    """The ways to cut ``r`` back along one side (x or y): each end kept, the rest joined to a room or a store (a hall's:
    joined to a bedroom or study, or an open court off the hall where ``court_ok``)."""
    hall = r.type in HALL_TYPES
    out: list[tuple[str, list[RoomInstance], dict[str, Cell]]] = []
    x, y, w, h = rects[r.id]
    long_u, short_u = (w, h) if along_x else (h, w)
    long_mm, short_mm = long_u * grid, short_u * grid
    if long_mm <= STRETCH_LONG_MM[r.type]:
        return out
    sp = r.spec
    # the room's minimum sizes are inside its walls; the cells are measured on the walls' centre lines
    wall = HALL_WALL_MM if hall else STRETCH_WALL_MM
    min_short, min_long = sp.min_short_mm + wall, sp.min_long_mm + wall
    if short_mm < min_short:
        return out
    # the side kept: the target-based length, and what the room's own minimum sizes and proportion ask of it
    keep_mm = max(sp.min_area_m2 * 1e6 / short_mm, STRETCH_KEEP_FACTOR[r.type] * sp.target_area_m2 * 1e6 / short_mm,
                  min_short, min_long if short_mm < min_long else 0.0, short_mm / sp.max_aspect)
    keep_u = math.ceil(keep_mm / grid - 1e-9)
    # ... lengthened, where its door edge needs it, up to the size at which it would count as stretched again
    max_keep_u = min(math.floor(STRETCH_AREA_FACTOR[r.type] * sp.target_area_m2 * 1e6 / short_mm / grid + 1e-9),
                     math.floor(short_mm * sp.max_aspect / grid + 1e-9),
                     long_u - math.ceil(STRETCH_STORE_MIN_MM / grid - 1e-9))
    if keep_u > max_keep_u:
        return out
    mode = STORE_OPENS_OFF[r.type]
    parent = r.attached_to if mode == "attached" else (r.id if mode == "self" else None)
    # the room must still be entered as before (a lobby: checked by validating the rebuilt floor)
    own_parents = None if r.type == "lobby" or hall else ([r.attached_to] if r.attached_to else
                                                          [k for k, q in by_id.items()
                                                           if q.type in access_from(r.type, r.id) and k in rects])
    others = {k: c for k, c in rects.items() if k != r.id}
    # a room that needs a window or ventilator and had an outside wall keeps one
    needs_outside = CATALOG[r.type].exterior != "none"
    outside = lambda c: c[0] == 0 or c[1] == 0 or c[0] + c[2] == W or c[1] + c[3] == D  # noqa: E731
    tag = f" ({unit_of(r.unit).upper()})" if r.unit and r.name.endswith(f"({unit_of(r.unit).upper()})") else ""
    for far_end in (True, False):
        for k_u in range(keep_u, max_keep_u + 1):  # the shortest kept part that is still entered as before
            c_u = long_u - k_u
            if along_x:
                kept = (x, y, k_u, h) if far_end else (x + c_u, y, k_u, h)
                cut = (x + k_u, y, c_u, h) if far_end else (x, y, c_u, h)
            else:
                kept = (x, y, w, k_u) if far_end else (x, y + c_u, w, k_u)
                cut = (x, y + k_u, w, c_u) if far_end else (x, y, w, c_u)
            if (own_parents is None or any(_edge(kept, others[p]) >= door for p in own_parents if p in others)) \
                    and not (needs_outside and outside(rects[r.id]) and not outside(kept)):
                break
        else:
            continue
        store_m2 = c_u * short_u * grid * grid / 1e6
        # the cut piece joins a room beside it (same home, not open to the floor above)
        for k, q in by_id.items():
            if k not in others or q.type not in ABSORB_TYPES or unit_of(q.unit) != unit_of(r.unit) or \
                    q.double_height or k in voided or (hall and q.type in HALL_TYPES):
                continue
            joined = _absorbs(cut, others[k])
            if joined is not None and hall and joined[2] * joined[3] * grid * grid / 1e6 > \
                    HALL_ABSORB_FACTOR * q.spec.target_area_m2:
                continue  # (a hall's spare area moved into a bedroom would only swell the bedroom instead)
            if joined is not None:
                out.append((r.id, list(rooms), {**rects, r.id: kept, k: joined}))
        if mode == "court":
            # or an open court off the hall, on a floor with nothing built over it
            if court_ok and _edge(cut, kept) >= door:
                cid, pid = r.id + COURT_SUFFIX, r.id + GALLERY_SUFFIX

                def gallery_room(gid: str) -> RoomInstance:
                    pspec = snapshot("passage").model_copy(update={"max_aspect": 40.0})
                    return RoomInstance(id=gid, type="passage", name="Gallery" + tag, level=r.level,
                                        provenance="inferred", spec=pspec, unit=r.unit)

                def court_room(cell: Cell) -> RoomInstance:
                    spec = snapshot("terrace").model_copy(update={
                        "target_area_m2": round(cell[2] * cell[3] * grid * grid / 1e6, 1), "max_aspect": 30.0})
                    return RoomInstance(id=cid, type="terrace", name="Open Court" + tag, level=r.level,
                                        provenance="inferred", spec=spec, unit=r.unit, attached_to=r.id)
                if store_m2 >= COURT_MIN_M2:  # the whole cut piece open
                    out.append((r.id, [*rooms, court_room(cut)], {**rects, r.id: kept, cid: cut}))
                if w * h * grid * grid / 1e6 <= GALLERY_FROM_FACTOR * sp.target_area_m2:
                    continue  # (a gallery is passage the floor did not have: only for a hall far past its size)
                # ... or, where the hall led on to rooms beyond the cut piece, a gallery along one side of the court
                # keeps the way through
                p_u = math.ceil((GALLERY_MM + STRETCH_WALL_MM) / grid - 1e-9)
                cx, cy, cw, ch = cut
                for low in (True, False):
                    if along_x:  # the cut runs along x: the gallery a band across y
                        if ch - p_u <= 0:
                            continue
                        gal = (cx, cy, cw, p_u) if low else (cx, cy + ch - p_u, cw, p_u)
                        crt = (cx, cy + p_u, cw, ch - p_u) if low else (cx, cy, cw, ch - p_u)
                    else:
                        if cw - p_u <= 0:
                            continue
                        gal = (cx, cy, p_u, ch) if low else (cx + cw - p_u, cy, p_u, ch)
                        crt = (cx + p_u, cy, cw - p_u, ch) if low else (cx, cy, cw - p_u, ch)
                    if crt[2] * crt[3] * grid * grid / 1e6 < COURT_MIN_M2:
                        continue
                    out.append((r.id, [*rooms, court_room(crt), gallery_room(pid)],
                                {**rects, r.id: kept, cid: crt, pid: gal}))
                # ... or a gallery along each side, the court between them (rooms on both sides open off the hall)
                if along_x and ch - 2 * p_u > 0:
                    g1, g2, crt = (cx, cy, cw, p_u), (cx, cy + ch - p_u, cw, p_u), (cx, cy + p_u, cw, ch - 2 * p_u)
                elif not along_x and cw - 2 * p_u > 0:
                    g1, g2, crt = (cx, cy, p_u, ch), (cx + cw - p_u, cy, p_u, ch), (cx + p_u, cy, cw - 2 * p_u, ch)
                else:
                    continue
                if crt[2] * crt[3] * grid * grid / 1e6 >= COURT_MIN_M2 and \
                        min(crt[2], crt[3]) * grid >= COURT_MIN_SIDE_MM:
                    out.append((r.id, [*rooms, court_room(crt), gallery_room(pid), gallery_room(pid + "2")],
                                {**rects, r.id: kept, cid: crt, pid: g1, pid + "2": g2}))
            continue
        # (F-038) a piece too big for a store, on a floor with nothing built over it: an open court off a bedroom, hall
        # or court beside it (a 3.3 x 8.2 m bath upstairs kept 27 m2, as no room beside the cut piece could take it)
        if court_ok and store_m2 > STRETCH_STORE_MAX_M2 and store_m2 >= COURT_MIN_M2 and \
                min(cut[2], cut[3]) * grid >= COURT_MIN_SIDE_MM:
            opens = next((k for k, q in sorted(by_id.items()) if k in others and q.unit == r.unit
                          and q.type in COURT_FROM and _edge(cut, others[k]) >= door), None)
            if opens is not None:
                cid = r.id + COURT_SUFFIX
                spec = snapshot("terrace").model_copy(update={
                    "target_area_m2": round(store_m2, 1), "max_aspect": 30.0})
                court = RoomInstance(id=cid, type="terrace", name="Open Court" + tag, level=r.level,
                                     provenance="inferred", spec=spec, unit=r.unit, attached_to=opens)
                out.append((r.id, [*rooms, court], {**rects, r.id: kept, cid: cut}))
        # or becomes a store
        if mode is None or not STRETCH_STORE_MIN_M2 <= store_m2 <= STRETCH_STORE_MAX_M2:
            continue
        opens_off, ok = parent, False
        if parent is not None:
            ok = _edge(cut, kept) >= door if parent == r.id else \
                (parent in others and _edge(cut, others[parent]) >= door)
        else:  # onto a hall beside it, else (a common bath's, entered only from it) the bedroom it backs onto
            ok = any(_edge(cut, others[k]) >= door for k, q in by_id.items()
                     if k in others and q.type in access_from("store", k) and unit_of(q.unit) == unit_of(r.unit))
            if not ok and r.type != "bathroom":  # a pooja room's: entered only from a hall the room opens off
                opens_off = next((k for k, q in by_id.items() if k in others and q.type in access_from(r.type, r.id)
                                  and unit_of(q.unit) == unit_of(r.unit) and _edge(cut, others[k]) >= door), None)
                ok = opens_off is not None
            if not ok and r.type == "pooja":  # else a store for the puja things, off the pooja room itself
                opens_off = r.id
                ok = _edge(cut, kept) >= door
            if not ok and r.type == "bathroom":
                opens_off = next((k for k, q in by_id.items() if q.type == "bedroom" and k in others
                                  and _edge(cut, others[k]) >= door), None)
                ok = opens_off is not None
        if not ok:
            continue
        name = {"kitchen": "Pantry", "pooja": "Pooja Store" if opens_off == r.id else "Store",
                "bathroom": "Dress / Store" if r.attached_to else "Store"}.get(r.type, "Store")
        spec = snapshot("store").model_copy(update={
            "min_short_mm": STRETCH_STORE_CLEAR[0], "min_long_mm": STRETCH_STORE_CLEAR[0],
            "min_area_m2": STRETCH_STORE_CLEAR[1], "max_aspect": 20.0})
        sid = r.id + STRETCH_STORE_SUFFIX
        store = RoomInstance(id=sid, type="store", name=name + tag, level=r.level, provenance="inferred",
                             spec=spec, unit=r.unit, attached_to=opens_off)
        out.append((r.id, [*rooms, store], {**rects, r.id: kept, sid: cut}))
    return out


def _fits(spec, a_u: int, b_u: int, grid: float) -> bool:
    """A rectangle of a_u x b_u cells meets a room type's own minimum sizes (inside its walls) and proportion."""
    short, long_ = sorted((a_u * grid, b_u * grid))
    return short >= spec.min_short_mm + STRETCH_WALL_MM and long_ >= spec.min_long_mm + STRETCH_WALL_MM and \
        short * long_ / 1e6 >= spec.min_area_m2 and long_ <= short * spec.max_aspect


def _side_joins(r: RoomInstance, along_x: bool, rooms: list[RoomInstance], by_id: dict[str, RoomInstance],
                rects: dict[str, Cell], W: int, D: int, grid: float, door: int, voided: set[str],
                ) -> list[tuple[str, list[RoomInstance], dict[str, Cell]]]:
    """The ways to cut ``r`` back where the strip at one end lines up with a room along its side (the two make a
    rectangle, so that room takes it) and, when what is left is then too short, ``r`` takes the little it needs from
    the room at its other end (which keeps its own minimum sizes). Worked with the long side along y: along x, the
    cells are transposed and transposed back."""
    hall = r.type in HALL_TYPES
    T = (lambda c: (c[1], c[0], c[3], c[2])) if along_x else (lambda c: c)  # noqa: E731
    cells = {k: T(c) for k, c in rects.items()}
    x, y, w, h = cells[r.id]
    sp = r.spec
    if h * grid <= STRETCH_LONG_MM[r.type] or w * grid < sp.min_short_mm + STRETCH_WALL_MM:
        return []
    min_u = math.ceil(max(sp.min_area_m2 * 1e6 / (w * grid), STRETCH_KEEP_FACTOR[r.type] * sp.target_area_m2 * 1e6
                          / (w * grid), sp.min_short_mm + STRETCH_WALL_MM, sp.min_long_mm + STRETCH_WALL_MM
                          if w * grid < sp.min_long_mm + STRETCH_WALL_MM else 0.0, w * grid / sp.max_aspect) / grid - 1e-9)
    max_u = math.floor(STRETCH_AREA_FACTOR[r.type] * sp.target_area_m2 * 1e6 / (w * grid) / grid + 1e-9)
    if min_u > max_u:
        return []
    own_parents = None if r.type == "lobby" or hall else ([r.attached_to] if r.attached_to else
                                                          [k for k, q in by_id.items()
                                                           if q.type in access_from(r.type, r.id) and k in rects])
    needs_outside = CATALOG[r.type].exterior != "none"
    outside = lambda c: c[0] == 0 or c[1] == 0 or c[0] + c[2] == W or c[1] + c[3] == D  # noqa: E731
    ok_room = lambda k: k in by_id and k != r.id and by_id[k].type in ABSORB_TYPES and \
        unit_of(by_id[k].unit) == unit_of(r.unit) and not by_id[k].double_height and k not in voided and \
        not (hall and by_id[k].type in HALL_TYPES)  # noqa: E731
    out = []
    for k, (qx, qy, qw, qh) in cells.items():
        if not ok_room(k) or not (qx + qw == x or qx == x + w):
            continue
        for at_start in (True, False):  # the strip at the start (low y) or the end (high y) of r
            if (qy != y) if at_start else (qy + qh != y + h):
                continue
            if qh >= h or qh * grid < STRETCH_STORE_MIN_MM:
                continue
            kept_u = h - qh
            need = max(0, min_u - kept_u)
            if kept_u + need > max_u:
                continue
            new = dict(cells)
            new[k] = (min(qx, x), qy, qw + w, qh)
            if hall and (qw + w) * qh * grid * grid / 1e6 > HALL_ABSORB_FACTOR * by_id[k].spec.target_area_m2:
                continue
            if need:  # borrowed from the room at the other end, across r's whole width
                far_y = y + h if at_start else y
                b = next((j for j, (bx, by, bw, bh) in cells.items() if ok_room(j) and j != k and bx == x and bw == w
                          and (by == far_y if at_start else by + bh == far_y)), None)
                if b is None:
                    continue
                bx, by, bw, bh = cells[b]
                if not _fits(by_id[b].spec, bw, bh - need, grid):
                    continue
                new[b] = (bx, by + need, bw, bh - need) if at_start else (bx, by, bw, bh - need)
            new[r.id] = (x, y + qh, w, kept_u + need) if at_start else (x, y - need, w, kept_u + need)
            back = {j: T(c) for j, c in new.items()}
            kept = back[r.id]
            if own_parents is not None and not any(_edge(kept, back[p]) >= door for p in own_parents
                                                   if p in back and p != r.id):
                continue
            if needs_outside and outside(rects[r.id]) and not outside(kept):
                continue
            out.append((r.id, list(rooms), back))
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


_RANK = {"met": 2, "partly_met": 1, "not_met": 0}


def _no_worse(new: Candidate, old: Candidate, vastu_tol: float = SCORE_TOL) -> bool:
    if len(new.vastu.violations) > len(old.vastu.violations):
        return False
    if (new.vastu.score or 0.0) < (old.vastu.score or 0.0) - vastu_tol:
        return False
    if vastu_tol > SCORE_TOL:  # a small loss is allowed only within rules: none may fall to a worse outcome
        was = {(o.rule_id, tuple(o.room_ids), o.level): _RANK.get(o.outcome) for o in old.vastu.outcomes}
        for o in new.vastu.outcomes:
            k = (o.rule_id, tuple(o.room_ids), o.level)
            if was.get(k) is not None and _RANK.get(o.outcome) is not None and _RANK[o.outcome] < was[k]:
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


def trim_candidate(c: Candidate, grids: tuple[float, ...]) -> Candidate:
    """``c`` with its stretched baths, kitchens, pooja rooms and lobbies cut back where that keeps the plan valid and no
    worse (else ``c``). Room by room: of the ways to cut it, the best-scoring one that is no worse is kept. ``grids``:
    the grids a floor may have been laid out on (a run's own, and the finer base grid its sub-searches may use); each
    floor is read on the first one all its rooms sit on."""
    fp = c.plan.plot.footprint
    prefs = Preferences.model_validate(c.plan.preferences or {})
    best = c
    for level in sorted(f.level for f in c.plan.floors):
        tried: set[str] = set()
        for _ in range(TRIM_STEPS):
            fl = best.plan.floor(level)
            grid, cells = next(((g, q) for g in grids if (q := _cells(fl, fp, g))), (0.0, {}))
            if not cells:
                break
            W, D = round(fp.w / grid), round(fp.h / grid)
            # (nothing built over it: the top floor, and not a typical floor standing for several)
            court_ok = level >= 0 and level == max(f.level for f in best.plan.floors) and fl.repeats == 1
            # a floor that repeats the one below keeps its layout: its halls are left as they are
            repeated = (best.plan.generator.solver.get(level) or {}).get("status") == "REPEATED" \
                if best.plan.generator is not None else False
            opts = [o for o in trim_options(_instances(best.plan, level), cells, W, D, grid, court_ok,
                                            not repeated) if o[0] not in tried]
            if not opts:
                break
            room_id = opts[0][0]
            by_type = {r.id: r.type for r in fl.rooms}
            tried.add(room_id)
            found = [x for x in (_with_floor(best, level, rooms, new_cells, grid, prefs)
                                 for rid, rooms, new_cells in opts if rid == room_id) if x is not None]
            tol = HALL_VASTU_TOL if by_type.get(room_id) in HALL_TYPES else SCORE_TOL
            found = [x for x in found if _no_worse(x, best, tol)]
            if found:
                best = max(found, key=lambda x: (-len(x.vastu.violations), x.score.total, x.vastu.score or 0.0))
                # (F-038) the floor changed round the rooms tried before: they may be cut now (a piece that touched
                # nothing it could join may touch the court just cut from a hall). Bounded by TRIM_STEPS
                tried = {room_id}
    return best
