"""Typed plan edits. The client never mutates geometry directly: it sends a command,
the server applies it to the canonical model, rebuilds walls/openings, revalidates
and either returns a new version or rejects the edit with findings."""
from __future__ import annotations

from typing import Annotated, Literal, Union

from pydantic import BaseModel, Field

from app.core.errors import AppError, ErrorCode
from app.domain.findings import Candidate
from app.domain.footprint import COMMON, unit_of
from app.domain.geometry import Rect
from app.domain.plan import BuildingPlan
from app.domain.units import TOL_MM
from app.planning.assemble import build_floor
from app.planning.metrics import analyse
from app.planning.scoring import score_candidate
from app.rules.vastu import evaluate_vastu, steered_rules
from app.schemas.requirements import Preferences, RoomInstance
from app.services.edit_openings import (OPENING_COMMANDS, FlipOpening, MoveOpening, MoveRoom, ResizeOpening, apply_opening_edit,
                                        move_room_cells, move_wall_cells)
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


EditCommand = Annotated[Union[RenameRoom, SwapRooms, MoveWall, MoveOpening, ResizeOpening, FlipOpening, MoveRoom],
                        Field(discriminator="type")]


class EditRequest(BaseModel):
    base_version: int = Field(ge=1)
    command: EditCommand
    #: refuse (409) when base_version is not the plan's latest version, so an edit made on a stale screen never forks
    expect_latest: bool = False


def _instances(plan: BuildingPlan, level: int) -> list[RoomInstance]:
    fl = plan.floor(level)
    assert fl is not None
    return [RoomInstance(id=r.id, type=r.type, name=r.name, level=r.level, spec=r.spec, attached_to=r.attached_to,
                         is_master=r.is_master, open_kitchen=r.open_kitchen, provenance=r.provenance, unit=r.unit, above=r.above) for r in fl.rooms]


def _move_wall(plan: BuildingPlan, cmd: MoveWall) -> dict[str, Rect]:
    fl = plan.floor(cmd.level)
    room = fl.room(cmd.room_id) if fl else None
    if fl is None or room is None:
        raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
    return move_wall_cells(plan, {r.id: r.rect for r in fl.rooms}, cmd.room_id, cmd.side, cmd.delta_mm)


def _one_home(fl, room_ids: list[str]) -> None:
    """An edit stays inside one home: in a building of several homes (twins, flats) no change may move a room of
    another home, so the party wall and the neighbour's rooms stay where they are (the shared stair and lobby may
    follow a home's wall)."""
    homes = {unit_of(fl.room(r).unit) for r in room_ids if fl.room(r) is not None} - {COMMON}
    if len(homes) > 1:
        raise AppError(ErrorCode.EDIT_REJECTED, "This change would move rooms of two different homes; the wall "
                       "between them stays where it is.", 422, object_ids=room_ids,
                       suggestion="Change rooms within one home at a time.")


def apply_edit(candidate: Candidate, cmd) -> Candidate:
    plan = candidate.plan.model_copy(deep=True)
    fl = plan.floor(cmd.level)
    if fl is None:
        raise AppError(ErrorCode.NOT_FOUND, "Floor not found.", 404)
    prefs = Preferences.model_validate(plan.preferences or {})
    if isinstance(cmd, OPENING_COMMANDS):
        # a door or window changed in place: the rooms and walls are as they were, nothing is re-planned
        apply_opening_edit(plan, cmd)
        return _scored(candidate, plan, prefs)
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
        _one_home(fl, [cmd.room_a, cmd.room_b])
    elif isinstance(cmd, MoveWall):
        cells = _move_wall(plan, cmd)
    elif isinstance(cmd, MoveRoom):
        if cmd.room_id not in cells:
            raise AppError(ErrorCode.NOT_FOUND, "Room not found.", 404)
        cells = move_room_cells(plan, cells, cmd)
    _one_home(fl, [rid for rid, c in cells.items() if fl.room(rid) is not None and fl.room(rid).rect != c])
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
    return _scored(candidate, plan, prefs)


def _scored(candidate: Candidate, plan: BuildingPlan, prefs: Preferences) -> Candidate:
    """The edited plan validated (a hard-rule failure rejects the edit) and scored."""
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
