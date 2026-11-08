"""A lift with the staircase: open to the stairs' foot, never walled off behind their half landing; a narrow house with
a lift and its home on the ground floor (and a basement under it) is planned; the lift drawn without a box that reads
as a wall; no door's open leaf stands across another doorway. Briefs as users sent them (scripts/scenarios)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.plan import BuildingPlan, FloorPlan, Opening
from app.drawing.primitives import LineP, build_drawing
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

SCENARIOS = Path(__file__).resolve().parents[2] / "scripts" / "scenarios"


def _run(name: str):
    data = json.loads((SCENARIOS / name).read_text(encoding="utf-8"))
    req = validate_requirements(RequirementsInput.model_validate(data)).normalized
    return LayoutGenerator(req, settings(generation_workers=4)).run()


@pytest.fixture(scope="module")
def stilt():
    return _run("reported_40x40_lift_stilt.json")


@pytest.fixture(scope="module")
def stores():
    return _run("reported_40x40_lift_basement_store.json")


def _room(fl: FloorPlan, kind: str):
    return next(r for r in fl.rooms if r.type == kind)


def test_the_lift_stands_at_the_foot_of_the_stairs_on_every_floor(stilt):
    """It stood behind the staircase, against its half landing: a wall between them, the lift doors far from the
    stairs. Now the stairs start at the lift's end, so the lift doors and the first step open onto the same spot."""
    assert stilt.candidates
    for c in stilt.candidates:
        for fl in c.plan.floors:
            st, lift = fl.stair, _room(fl, "lift").rect
            assert st is not None
            r = st.rect
            if st.axis == "y":
                end, beyond = (r.y1, lift.y - r.y1) if st.start_end == "high" else (r.y, r.y - lift.y1)
                in_line = min(r.x1, lift.x1) - max(r.x, lift.x) > 0.5 * min(r.w, lift.w)
            else:
                end, beyond = (r.x1, lift.x - r.x1) if st.start_end == "high" else (r.x, r.x - lift.x1)
                in_line = min(r.y1, lift.y1) - max(r.y, lift.y) > 0.5 * min(r.h, lift.h)
            assert in_line and 0 <= beyond <= 400, (fl.name, st.start_end, r, lift)


def test_a_narrow_house_with_a_lift_and_a_basement_is_planned(stores):
    """25 ft wide, the home from the ground floor, basement stores: no arrangement fitted before. The lift, the lobby
    and the stairs now stand in a row across the front, every floor (and the basement) entered from that lobby."""
    assert stores.candidates
    for c in stores.candidates:
        assert c.validation.valid
        assert {fl.level for fl in c.plan.floors} == {-1, 0, 1, 2}
        for fl in c.plan.floors:
            lobby = next(r for r in fl.rooms if r.id.endswith("_clobby"))
            for kind in ("lift", "staircase"):
                rid = _room(fl, kind).id
                assert any(set(o.rooms) == {rid, lobby.id} for o in fl.openings), (fl.name, kind)


def _lift_lines(plan: BuildingPlan, fl: FloorPlan) -> list[LineP]:
    lift = _room(fl, "lift").clear
    d = build_drawing(plan, fl)
    return [p for p in d.prims if isinstance(p, LineP) and p.style == "stair_line"
            and all(lift.x - 1 <= q[0] <= lift.x1 + 1 and lift.y - 1 <= q[1] <= lift.y1 + 1 for q in (p.a, p.b))]


def test_a_lift_is_drawn_as_its_car_alone(stilt):
    """The car (a crossed box) centred in the shaft: no counterweight box beside it, which read as a wall."""
    plan = stilt.candidates[0].plan
    for fl in plan.floors:
        lines = _lift_lines(plan, fl)
        assert len(lines) == 6  # four sides and two diagonals
        lift = _room(fl, "lift").clear
        xs = [q[0] for p in lines for q in (p.a, p.b)]
        ys = [q[1] for p in lines for q in (p.a, p.b)]
        assert abs((min(xs) - lift.x) - (lift.x1 - max(xs))) < 1.0
        assert abs((min(ys) - lift.y) - (lift.y1 - max(ys))) < 1.0


def _leaf_covers(fl: FloorPlan, o: Opening) -> bool:
    """Whether the door's leaf, opened back against the wall beside its hinge, stands across the lift's doors or the
    stairs' way in."""
    walls = {w.id: w for w in fl.walls}
    w = walls[o.wall_id]
    depth = w.thickness if len(w.rooms) == 1 else w.thickness / 2
    face = w.line + o.swing_sign * depth
    leaf = sorted((face, face + o.swing_sign * o.width))
    along = o.center[0] if o.orientation == "h" else o.center[1]
    p = along - o.width / 2 if o.hinge == "start" else along + o.width / 2
    for q in fl.openings:
        if q is o or q.kind in ("window", "ventilator") or q.orientation == o.orientation or o.swing_room not in q.rooms:
            continue
        if not any((r := fl.room(x)) is not None and r.type in ("lift", "staircase") for x in q.rooms):
            continue  # (a store's door in a tight lobby may be covered: the lift and stairs never)
        q_line = q.center[0] if q.orientation == "v" else q.center[1]
        if abs(q_line - p) > walls[q.wall_id].thickness / 2 + 150.0:
            continue
        qa = q.center[1] if q.orientation == "v" else q.center[0]
        if min(leaf[1], qa + q.width / 2) - max(leaf[0], qa - q.width / 2) > 50.0:
            return True
    return False


def test_no_open_door_stands_across_the_lift_or_the_stairs(stilt, stores):
    """The main door into a narrow stair lobby was hung so its open leaf lay across the lift doors (or the stairs'
    opening): it is hung from its other jamb, or the other way in moves clear of its sweep."""
    for out in (stilt, stores):
        for c in out.candidates:
            for fl in c.plan.floors:
                core = {r.id for r in fl.rooms if r.type in ("lift", "staircase")}
                for o in fl.openings:
                    if o.hinge is None or o.swing_room is None or o.swing_sign is None:
                        continue
                    if any(q is not o and core & set(q.rooms) and o.swing_room in q.rooms for q in fl.openings):
                        assert not _leaf_covers(fl, o), (fl.name, o.id)
