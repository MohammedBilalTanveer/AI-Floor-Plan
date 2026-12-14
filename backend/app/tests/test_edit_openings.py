"""Drag-and-drop edits of the 3D workspace: doors and windows moved, resized and flipped in place, rooms moved whole,
each checked and rejected with a reason when it would break the plan; stale edits refused; geometry undo by restore."""
import pytest
from fastapi.testclient import TestClient

from app.core.errors import AppError
from app.main import create_app
from app.services.edit_openings import allowed_span
from app.services.edits import apply_edit
from app.services.edit_openings import FlipOpening, MoveOpening, MoveRoom, ResizeOpening

from .conftest import app_settings


@pytest.fixture(scope="module")
def cand(single_floor_outcome):
    return single_floor_outcome.candidates[0]


def _door_with_room_to_move(cand):
    fl = cand.plan.floors[0]
    for o in fl.openings:
        if o.kind != "door":
            continue
        lo, hi = allowed_span(fl, o)
        along = o.center[0] if o.orientation == "h" else o.center[1]
        if hi - lo >= o.width + 300 and along - o.width / 2 - lo >= 150:
            return fl, o, along, lo, hi
    pytest.skip("no door with room to move in this plan")


def test_a_door_slides_along_its_wall_and_nothing_else_changes(cand):
    fl, o, along, lo, hi = _door_with_room_to_move(cand)
    new = apply_edit(cand, MoveOpening(type="move_opening", level=0, opening_id=o.id, delta_mm=-100))
    moved = next(x for x in new.plan.floors[0].openings if x.id == o.id)
    assert (moved.center[0] if o.orientation == "h" else moved.center[1]) == pytest.approx(along - 100)
    # rooms and walls untouched: nothing re-planned
    assert [r.rect for r in new.plan.floors[0].rooms] == [r.rect for r in fl.rooms]
    assert [w.id for w in new.plan.floors[0].walls] == [w.id for w in fl.walls]
    assert new.validation.valid


def test_a_door_cannot_leave_its_wall(cand):
    fl, o, along, lo, hi = _door_with_room_to_move(cand)
    with pytest.raises(AppError) as e:
        apply_edit(cand, MoveOpening(type="move_opening", level=0, opening_id=o.id, delta_mm=hi - along + 500))
    assert e.value.code == "EDIT_REJECTED" and "wall" in e.value.message
    # the candidate itself is never changed by a rejected edit
    assert next(x for x in cand.plan.floors[0].openings if x.id == o.id).center == o.center


def test_widths_are_kept_to_what_the_kind_of_opening_allows(cand):
    fl, o, *_ = _door_with_room_to_move(cand)
    with pytest.raises(AppError) as e:
        apply_edit(cand, ResizeOpening(type="resize_opening", level=0, opening_id=o.id, width_mm=2500))
    assert "700 to 1200" in e.value.message
    new = apply_edit(cand, ResizeOpening(type="resize_opening", level=0, opening_id=o.id, width_mm=max(700, o.width - 50)))
    assert next(x for x in new.plan.floors[0].openings if x.id == o.id).width == max(700, o.width - 50)


def test_a_door_swing_flips_to_the_other_room_and_a_window_has_none(cand):
    fl = cand.plan.floors[0]
    door = next(o for o in fl.openings if o.kind == "door" and len(o.rooms) == 2 and o.swing_sign)
    new = apply_edit(cand, FlipOpening(type="flip_opening", level=0, opening_id=door.id, what="swing"))
    d2 = next(x for x in new.plan.floors[0].openings if x.id == door.id)
    assert d2.swing_sign == -door.swing_sign and d2.swing_room != door.swing_room
    hinge = apply_edit(cand, FlipOpening(type="flip_opening", level=0, opening_id=door.id, what="hinge"))
    assert next(x for x in hinge.plan.floors[0].openings if x.id == door.id).hinge != door.hinge
    window = next(o for o in fl.openings if o.kind == "window")
    with pytest.raises(AppError):
        apply_edit(cand, FlipOpening(type="flip_opening", level=0, opening_id=window.id, what="swing"))


def test_a_room_moves_whole_and_its_neighbours_follow(cand):
    fl = cand.plan.floors[0]
    moved = None
    for r in fl.rooms:
        for dx, dy in ((100, 0), (-100, 0), (0, 100), (0, -100)):
            try:
                new = apply_edit(cand, MoveRoom(type="move_room", level=0, room_id=r.id, dx_mm=dx, dy_mm=dy))
            except AppError:
                continue
            moved = (r, new, dx, dy)
            break
        if moved:
            break
    assert moved, "no room of the sample plan could move 100 mm"
    r, new, dx, dy = moved
    r2 = new.plan.floors[0].room(r.id)
    assert (r2.rect.w, r2.rect.h) == (r.rect.w, r.rect.h)
    assert (r2.rect.x - r.rect.x, r2.rect.y - r.rect.y) == (dx, dy)
    # the floor still tiles the same footprint
    assert sum(x.rect.w * x.rect.h for x in new.plan.floors[0].rooms) == pytest.approx(sum(x.rect.w * x.rect.h for x in fl.rooms))


def test_a_room_on_the_footprint_edge_cannot_move_past_it(cand):
    fl = cand.plan.floors[0]
    fp = cand.plan.plot.footprint
    edge = next(r for r in fl.rooms if abs(r.rect.x - fp.x) < 1)
    with pytest.raises(AppError) as e:
        apply_edit(cand, MoveRoom(type="move_room", level=0, room_id=edge.id, dx_mm=-100))
    assert "footprint" in e.value.message or "T-junction" in e.value.message


@pytest.fixture(scope="module")
def api(single_floor_outcome):
    app = create_app(app_settings(rate_limit_per_minute=1000, auth_rate_limit_per_minute=1000))
    with TestClient(app) as c:
        r = c.post("/api/v1/auth/signup", json={"name": "Kiran", "email": "kiran@example.com", "password": "Plan2026x"})
        user = r.json()["user"]
        c.headers["Authorization"] = f"Bearer {r.json()['access_token']}"
        cand = single_floor_outcome.candidates[0]
        app.state.store.save_plan_version("p3d", cand.model_dump(mode="json"), project_id=None, job_id=None, note="generated", owner_id=user["id"])
        yield c, cand


def test_an_edit_from_a_stale_screen_is_refused_and_undo_restores(api):
    c, cand = api
    fl = cand.plan.floors[0]
    door = next(o for o in fl.openings if o.kind == "door" and len(o.rooms) == 2 and o.swing_sign)
    flip = {"type": "flip_opening", "level": 0, "opening_id": door.id, "what": "hinge"}
    r = c.post("/api/v1/plans/p3d/edits", json={"base_version": 1, "command": flip, "expect_latest": True})
    assert r.status_code == 200, r.text
    assert r.json()["version"] == 2
    # the same edit again from version 1 (a stale screen) is refused, not forked
    r = c.post("/api/v1/plans/p3d/edits", json={"base_version": 1, "command": flip, "expect_latest": True})
    assert r.status_code == 409 and r.json()["error"]["code"] == "CONFLICT"
    # undo: version 1 restored as version 3, history kept
    r = c.post("/api/v1/plans/p3d/restore", json={"from_version": 1, "base_version": 2})
    assert r.status_code == 200 and r.json()["version"] == 3
    restored = next(o for o in r.json()["candidate"]["plan"]["floors"][0]["openings"] if o["id"] == door.id)
    assert restored["hinge"] == door.hinge
    assert [v["note"] for v in r.json()["versions"]][-1] == "restored version 1"
    # a restore from a stale screen is refused too
    assert c.post("/api/v1/plans/p3d/restore", json={"from_version": 2, "base_version": 2}).status_code == 409


def test_a_rejected_drag_says_why_and_saves_nothing(api):
    c, cand = api
    latest = c.get("/api/v1/plans/p3d").json()["version"]
    fl = cand.plan.floors[0]
    door = next(o for o in fl.openings if o.kind == "door")
    r = c.post("/api/v1/plans/p3d/edits", json={"base_version": latest, "command": {"type": "resize_opening", "level": 0, "opening_id": door.id, "width_mm": 2900}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "EDIT_REJECTED"
    assert "wide" in r.json()["error"]["message"]
    assert c.get("/api/v1/plans/p3d").json()["version"] == latest
