"""Typed plan edits. The client never mutates geometry directly: it sends a command,
the server applies it to the canonical model, rebuilds walls/openings, revalidates
and either returns a new version or rejects the edit with findings."""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

from app.core.errors import AppError, ErrorCode
from app.domain.findings import Candidate
from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan
from app.domain.units import TOL_MM
from app.planning.assemble import build_floor
from app.planning.metrics import analyse
from app.planning.scoring import score_candidate
from app.rules.vastu import evaluate_vastu, steered_rules
from app.schemas.requirements import Preferences, RoomInstance
from app.validation.validator import validate_plan


class RenameRoom(BaseModel):
    type: Literal["rename_room"]
    level: int
    room_id: str
    name: str = Field(min_length=1, max_length=40)


class SwapRooms(BaseModel):
    type: Literal["swap_rooms"]
    level: int
    room_a: str
    room_b: str


class MoveWall(BaseModel):
    type: Literal["move_wall"]
    level: int
    room_id: str
    side: Literal["north", "south", "east", "west"]
    delta_mm: float = Field(ge=-3000, le=3000)


EditCommand = Annotated[Union[RenameRoom, SwapRooms, MoveWall], Field(discriminator="type")]


class EditRequest(BaseModel):
    base_version: int = Field(ge=1)
    command: EditCommand


def _instances(plan: BuildingPlan, level: int) -> list[RoomInstance]:
    fl = plan.floor(level)
    assert fl is not None
    return [RoomInstance(id=r.id, type=r.type, name=r.name, level=r.level, spec=r.spec, attached_to=r.attached_to,
                         is_master=r.is_master, provenance=r.provenance, unit=r.unit, above=r.above) for r in fl.rooms]


def _move_wall(plan: BuildingPlan, cmd: MoveWall) -> dict[str, Rect]:
    fl = plan.floor(cmd.level)
    room = fl.room(cmd.room_id) if fl else None
    if fl is None or room is None:
        raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
    cells = {r.id: r.rect for r in fl.rooms}
    vertical = cmd.side in ("east", "west")
    line = {"east": room.rect.x1, "west": room.rect.x, "north": room.rect.y1, "south": room.rect.y}[cmd.side]
    fp = plan.plot.footprint
    if (vertical and (abs(line - fp.x) <= TOL_MM or abs(line - fp.x1) <= TOL_MM)) or \
       (not vertical and (abs(line - fp.y) <= TOL_MM or abs(line - fp.y1) <= TOL_MM)):
        raise AppError(ErrorCode.EDIT_REJECTED, "Exterior walls sit on the footprint edge and cannot be moved.", 422,
                       object_ids=[cmd.room_id], suggestion="Move an interior wall instead.")

    def span(r: Rect) -> tuple[float, float]:
        return (r.y, r.y1) if vertical else (r.x, r.x1)

    low = {rid: r for rid, r in cells.items() if abs((r.x1 if vertical else r.y1) - line) <= TOL_MM}
    high = {rid: r for rid, r in cells.items() if abs((r.x if vertical else r.y) - line) <= TOL_MM}
    run = list(span(room.rect))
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
        raise AppError(ErrorCode.EDIT_REJECTED, "This wall is part of a T-junction and cannot move on its own.", 422,
                       object_ids=[cmd.room_id], suggestion="Try the wall on the other side of the room.")
    d = cmd.delta_mm
    new = dict(cells)
    for k, r in lows.items():
        new[k] = Rect(x=r.x, y=r.y, w=r.w + d, h=r.h) if vertical else Rect(x=r.x, y=r.y, w=r.w, h=r.h + d)
    for k, r in highs.items():
        new[k] = Rect(x=r.x + d, y=r.y, w=r.w - d, h=r.h) if vertical else Rect(x=r.x, y=r.y + d, w=r.w, h=r.h - d)
    for k in list(lows) + list(highs):
        if new[k].w < 600 or new[k].h < 600:
            raise AppError(ErrorCode.EDIT_REJECTED, "The move would collapse a room.", 422, object_ids=[k])
    return new


def apply_edit(candidate: Candidate, cmd) -> Candidate:
    plan = candidate.plan.model_copy(deep=True)
    fl = plan.floor(cmd.level)
    if fl is None:
        raise AppError(ErrorCode.NOT_FOUND, "Floor not found.", 404)
    prefs = Preferences.model_validate(plan.preferences or {})
    rooms = _instances(plan, cmd.level)
    cells = {r.id: r.rect for r in fl.rooms}
    if isinstance(cmd, RenameRoom):
        target = next((r for r in rooms if r.id == cmd.room_id), None)
        if target is None:
            raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
        target.name = cmd.name.strip()
    elif isinstance(cmd, SwapRooms):
        if cmd.room_a not in cells or cmd.room_b not in cells:
            raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
        cells[cmd.room_a], cells[cmd.room_b] = cells[cmd.room_b], cells[cmd.room_a]
    elif isinstance(cmd, MoveWall):
        cells = _move_wall(plan, cmd)
    floors_total = sum(f.repeats for f in plan.floors if f.level >= 0)  # storeys above ground
    new_floor = build_floor(cmd.level, fl.name, rooms, cells, plan.plot, plan.wall_spec, floors=floors_total,
                            vastu=prefs.vastu_enabled, ventilation=prefs.ventilation_priority,
                            lowest=min(f.level for f in plan.floors),
                            steer=steered_rules(prefs.vastu_profile) if prefs.vastu_enabled else frozenset(),
                            vastu_profile=prefs.vastu_profile)
    new_floor.repeats = fl.repeats  # an apartment's typical floor stays the typical floor
    plan.floors = [new_floor if f.level == cmd.level else f for f in plan.floors]
    if plan.apartment is not None:  # the area statement follows the edited floor
        from app.planning.apartment import area_statement

        plan.apartment = area_statement(plan, plan.apartment)
    report = validate_plan(plan, plan.required_rooms)
    if not report.valid:
        raise AppError(ErrorCode.EDIT_REJECTED, "The edit breaks a hard constraint and was not applied.", 422,
                       details=[f.model_dump() for f in report.findings if f.severity == "fail"])
    vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
    metrics = analyse(plan, sum(1 for f in report.findings if f.code == "DOOR_BLOCKS_WAY"))
    score = score_candidate(plan, report, vastu, prefs, metrics=metrics)
    return Candidate(id=candidate.id, rank=candidate.rank, label=candidate.label, plan=plan, validation=report,
                     vastu=vastu, score=score, highlights=candidate.highlights, metrics=metrics,
                     compromises=[f.message for f in report.findings if f.severity == "warning"][:10])
