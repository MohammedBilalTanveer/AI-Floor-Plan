"""Typed edits of doors, windows and rooms for the 3D workspace's drag-and-drop.

* move_opening / resize_opening / flip_opening change one opening in place: the rooms and walls stay as they are, so
  the floor is not re-planned. An opening must stay on its host wall, inside the stretch its rooms share on that wall,
  clear of the wall's ends and of the other openings on it, at a width its kind allows.
* move_room moves a room as a whole: its two opposite walls move together (an atomic pair of wall moves), the rooms
  beside it grow or shrink to match, and the room keeps its size. A side on the footprint edge or at a T-junction
  cannot move, exactly as for move_wall.

Every edit is then validated like any other (app.services.edits.apply_edit): an edit that breaks a hard rule is
rejected with the reason and the plan is unchanged."""
from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from app.core.errors import AppError, ErrorCode
from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan, FloorPlan, Opening
from app.domain.units import TOL_MM

#: widths an opening of each kind may take (mm)
WIDTHS: dict[str, tuple[float, float]] = {
    "door": (700, 1200), "side_door": (750, 1200), "main_door": (900, 1800), "opening": (700, 3000),
    "window": (450, 3000), "ventilator": (300, 900),
}
#: clear distance from a wall's end and between openings on one wall (mm)
END_CLEAR = 150.0
BETWEEN = 100.0


class MoveOpening(BaseModel):
    type: Literal["move_opening"]
    level: int
    opening_id: str
    #: along the host wall: +x for a horizontal wall, +y for a vertical one
    delta_mm: float = Field(ge=-6000, le=6000)


class ResizeOpening(BaseModel):
    type: Literal["resize_opening"]
    level: int
    opening_id: str
    width_mm: float = Field(ge=300, le=3000)


class FlipOpening(BaseModel):
    type: Literal["flip_opening"]
    level: int
    opening_id: str
    #: "swing": the leaf opens into the other room / outward; "hinge": the hinge moves to the other jamb
    what: Literal["swing", "hinge"]


class MoveRoom(BaseModel):
    type: Literal["move_room"]
    level: int
    room_id: str
    dx_mm: float = Field(0, ge=-3000, le=3000)
    dy_mm: float = Field(0, ge=-3000, le=3000)


OPENING_COMMANDS = (MoveOpening, ResizeOpening, FlipOpening)


def _reject(message: str, ids: list[str], suggestion: str | None = None) -> AppError:
    return AppError(ErrorCode.EDIT_REJECTED, message, 422, object_ids=ids, suggestion=suggestion)


def _opening(fl: FloorPlan, opening_id: str) -> Opening:
    o = next((x for x in fl.openings if x.id == opening_id), None)
    if o is None:
        raise AppError(ErrorCode.NOT_FOUND, "Door or window not found.", 404)
    return o


def allowed_span(fl: FloorPlan, o: Opening) -> tuple[float, float]:
    """The stretch of the host wall (along its axis) an opening's whole width must stay within."""
    wall = next((w for w in fl.walls if w.id == o.wall_id), None)
    if wall is None:
        raise _reject("This opening's wall is no longer there.", [o.id])
    lo, hi = wall.start + END_CLEAR, wall.end - END_CLEAR
    for rid in o.rooms:
        r = fl.room(rid)
        if r is None:
            continue
        a, b = (r.rect.x, r.rect.x1) if o.orientation == "h" else (r.rect.y, r.rect.y1)
        lo, hi = max(lo, a + END_CLEAR), min(hi, b - END_CLEAR)
    return lo, hi


def _fits(fl: FloorPlan, o: Opening, centre: float, width: float) -> None:
    lo, hi = allowed_span(fl, o)
    if centre - width / 2 < lo - TOL_MM or centre + width / 2 > hi + TOL_MM:
        room_names = " and ".join(r.name for rid in o.rooms if (r := fl.room(rid)) is not None)
        raise _reject(f"It would run past the end of the wall it sits in ({room_names}).", [o.id],
                      "Keep it within the wall the rooms share, at least 150 mm from a corner.")
    for other in fl.openings:
        if other.id == o.id or other.wall_id != o.wall_id:
            continue
        oc = other.center[0] if o.orientation == "h" else other.center[1]
        if abs(oc - centre) < (other.width + width) / 2 + BETWEEN - TOL_MM:
            raise _reject("It would overlap another door or window in the same wall.", [o.id, other.id],
                          "Leave at least 100 mm between openings.")


def apply_opening_edit(plan: BuildingPlan, cmd) -> None:
    """Changes one opening of ``plan`` (a copy) in place, or raises the reason it cannot."""
    fl = plan.floor(cmd.level)
    if fl is None:
        raise AppError(ErrorCode.NOT_FOUND, "Floor not found.", 404)
    o = _opening(fl, cmd.opening_id)
    along = 0 if o.orientation == "h" else 1
    centre = o.center[along]
    if isinstance(cmd, MoveOpening):
        new = centre + cmd.delta_mm
        _fits(fl, o, new, o.width)
        o.center = (new, o.center[1]) if along == 0 else (o.center[0], new)
    elif isinstance(cmd, ResizeOpening):
        lo_w, hi_w = WIDTHS.get(o.kind, (450, 3000))
        if not lo_w - TOL_MM <= cmd.width_mm <= hi_w + TOL_MM:
            raise _reject(f"A {o.kind.replace('_', ' ')} can be {lo_w:.0f} to {hi_w:.0f} mm wide.", [o.id])
        _fits(fl, o, centre, cmd.width_mm)
        o.width = cmd.width_mm
    elif isinstance(cmd, FlipOpening):
        if o.kind in ("window", "ventilator", "opening"):
            raise _reject("Only doors have a leaf to turn.", [o.id])
        if cmd.what == "hinge":
            o.hinge = "end" if o.hinge == "start" else "start"
        else:
            if o.swing_sign is None:
                raise _reject("This door has no swing to turn.", [o.id])
            o.swing_sign = -o.swing_sign  # type: ignore[assignment]
            if len(o.rooms) == 2 and o.swing_room in o.rooms:
                o.swing_room = o.rooms[1] if o.swing_room == o.rooms[0] else o.rooms[0]
            elif len(o.rooms) == 1:
                # an outside door opening outward stops at the threshold step: keep it opening inward
                raise _reject("An outside door opens into the house.", [o.id], "Move its hinge to the other side instead.")


def move_wall_cells(plan: BuildingPlan, cells: dict[str, Rect], room_id: str, side: str, d: float) -> dict[str, Rect]:
    """The rooms' rectangles after moving one side of a room by ``d`` (mm), with every room sharing that wall line
    following; raises when the wall is on the footprint edge, at a T-junction, or a room would collapse."""
    room = cells.get(room_id)
    if room is None:
        raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
    vertical = side in ("east", "west")
    line = {"east": room.x1, "west": room.x, "north": room.y1, "south": room.y}[side]
    fp = plan.plot.footprint
    if (vertical and (abs(line - fp.x) <= TOL_MM or abs(line - fp.x1) <= TOL_MM)) or \
       (not vertical and (abs(line - fp.y) <= TOL_MM or abs(line - fp.y1) <= TOL_MM)):
        raise _reject("Exterior walls sit on the footprint edge and cannot be moved.", [room_id], "Move an interior wall instead.")

    def span(r: Rect) -> tuple[float, float]:
        return (r.y, r.y1) if vertical else (r.x, r.x1)

    low = {rid: r for rid, r in cells.items() if abs((r.x1 if vertical else r.y1) - line) <= TOL_MM}
    high = {rid: r for rid, r in cells.items() if abs((r.x if vertical else r.y) - line) <= TOL_MM}
    run = list(span(room))
    changed = True
    while changed:
        changed = False
        for r in list(low.values()) + list(high.values()):
            a, b = span(r)
            if a < run[1] - TOL_MM and b > run[0] + TOL_MM and (a < run[0] - TOL_MM or b > run[1] + TOL_MM):
                run = [min(run[0], a), max(run[1], b)]
                changed = True
    lows = {k: r for k, r in low.items() if span(r)[0] >= run[0] - TOL_MM and span(r)[1] <= run[1] + TOL_MM}
    highs = {k: r for k, r in high.items() if span(r)[0] >= run[0] - TOL_MM and span(r)[1] <= run[1] + TOL_MM}
    cover = lambda rs: sum(span(r)[1] - span(r)[0] for r in rs.values())  # noqa: E731
    if abs(cover(lows) - (run[1] - run[0])) > 1 or abs(cover(highs) - (run[1] - run[0])) > 1:
        raise _reject("This wall is part of a T-junction and cannot move on its own.", [room_id],
                      "Try the wall on the other side of the room.")
    new = dict(cells)
    for k, r in lows.items():
        new[k] = Rect(x=r.x, y=r.y, w=r.w + d, h=r.h) if vertical else Rect(x=r.x, y=r.y, w=r.w, h=r.h + d)
    for k, r in highs.items():
        new[k] = Rect(x=r.x + d, y=r.y, w=r.w - d, h=r.h) if vertical else Rect(x=r.x, y=r.y + d, w=r.w, h=r.h - d)
    for k in list(lows) + list(highs):
        if new[k].w < 600 or new[k].h < 600:
            raise _reject("The move would collapse a room.", [k])
    return new


def move_room_cells(plan: BuildingPlan, cells: dict[str, Rect], cmd: MoveRoom) -> dict[str, Rect]:
    """Both walls of each moved axis, leading wall first, so the room keeps its size and its neighbours adjust."""
    if abs(cmd.dx_mm) < 1 and abs(cmd.dy_mm) < 1:
        raise _reject("The room was not moved.", [cmd.room_id])
    out = dict(cells)
    for d, lead, trail in ((cmd.dx_mm, "east", "west"), (cmd.dy_mm, "north", "south")):
        if abs(d) < 1:
            continue
        first, second = (lead, trail) if d > 0 else (trail, lead)
        out = move_wall_cells(plan, out, cmd.room_id, first, d)
        out = move_wall_cells(plan, out, cmd.room_id, second, d)
    before, after = cells[cmd.room_id], out[cmd.room_id]
    if abs(before.w - after.w) > 1 or abs(before.h - after.h) > 1:  # pragma: no cover - guarded by the wall moves
        raise _reject("The room could not keep its size.", [cmd.room_id])
    return out
