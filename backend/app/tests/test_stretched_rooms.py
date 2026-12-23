"""F-022: spare floor area that piles into a bathroom or kitchen stretched along a whole row is cut off as a store."""
import pytest

from app.planning.stretched import trim_stretched
from app.planning.topology import snapshot
from app.schemas.requirements import RoomInstance

G = 100.0  # grid (mm)


def room(rid: str, rtype: str, attached_to: str | None = None) -> RoomInstance:
    return RoomInstance(id=rid, type=rtype, name=rid, level=1, spec=snapshot(rtype), attached_to=attached_to)


def test_long_attached_bath_cut_into_bath_and_store_off_its_bedroom():
    # a 1.9 x 5.2 m bath beside a 6.4 x 5.2 m bedroom (the 40x60 ft first floor of the bug report)
    rooms = [room("bed", "bedroom"), room("bath", "bathroom", attached_to="bed"), room("hall", "family_lounge")]
    rects = {"bath": (0, 0, 19, 52), "bed": (19, 0, 64, 52), "hall": (83, 0, 40, 52)}
    out = trim_stretched(rooms, rects, 123, 52, G)
    assert out is not None
    new_rooms, new_rects = out
    store = next(r for r in new_rooms if r.type == "store")
    assert store.attached_to == "bed"  # entered from the bedroom only, like the bath
    bx, by, bw, bh = new_rects["bath"]
    assert bw * bh * G * G / 1e6 <= 1.3 * snapshot("bathroom").target_area_m2
    assert bh * G >= snapshot("bathroom").min_long_mm
    # bath and store share the old cell exactly, and both still touch the bedroom
    sx, sy, sw, sh = new_rects[store.id]
    assert bw * bh + sw * sh == 19 * 52 and (bx, bw) == (sx, sw) == (0, 19)
    assert bx + bw == 19 and sx + sw == 19


def test_long_kitchen_keeps_a_pantry_opening_off_itself():
    rooms = [room("kit", "kitchen"), room("din", "dining")]
    rects = {"kit": (0, 0, 60, 30), "din": (0, 30, 60, 40)}  # a 6.0 x 3.0 m kitchen (18 m2, target 8)
    out = trim_stretched(rooms, rects, 60, 70, G)
    assert out is not None
    store = next(r for r in out[0] if r.type == "store")
    assert store.name == "Pantry" and store.attached_to == "kit"
    kx, ky, kw, kh = out[1]["kit"]
    assert kw * kh * G * G / 1e6 <= 1.3 * snapshot("kitchen").target_area_m2
    assert ky + kh == 30  # still on the dining room's wall


@pytest.mark.parametrize("cell", [(0, 0, 18, 24), (0, 0, 15, 30), (0, 0, 20, 34)])
def test_normal_baths_are_left_alone(cell):
    rooms = [room("bed", "bedroom"), room("bath", "bathroom", attached_to="bed")]
    rects = {"bath": cell, "bed": (cell[2], 0, 40, cell[3])}
    assert trim_stretched(rooms, rects, cell[2] + 40, cell[3], G) is None


def test_no_cut_when_the_bath_would_lose_its_bedroom_door():
    # the bedroom touches the bath only along its far 0.5 m: whatever is kept cannot reach it
    rooms = [room("bed", "bedroom"), room("bath", "bathroom", attached_to="bed"), room("hall", "passage")]
    rects = {"bath": (0, 0, 19, 52), "hall": (19, 0, 10, 47), "bed": (19, 47, 40, 5)}
    assert trim_stretched(rooms, rects, 59, 52, G) is None


def test_roomy_first_floor_gets_usual_baths_and_stays_valid_and_no_worse():
    # the bug report's 40x60 ft east house: four 1.9 x 5.2 m baths on its first floor (each over 2.5x its target)
    import json
    from pathlib import Path

    from app.planning.generator import LayoutGenerator
    from app.planning.stretched import STRETCH_STORE_SUFFIX
    from app.services.requirements import validate_requirements
    from app.schemas.requirements import RequirementsInput
    from app.tests.conftest import settings

    brief = json.loads((Path(__file__).parent / "data" / "f022_40x60_east_g1.json").read_text())
    v = validate_requirements(RequirementsInput.model_validate(brief))
    out = LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    stores = 0
    for k, c in enumerate(out.candidates):
        assert c.validation.valid
        for f in c.plan.floors:
            for r in f.rooms:
                if r.type == "bathroom" and k == 0:  # the option shown first (others may keep one where a cut costs)
                    assert r.rect.w * r.rect.h / 1e6 <= 2.5 * r.spec.target_area_m2, (f.level, r.name, r.rect)
                if r.id.endswith(STRETCH_STORE_SUFFIX):
                    stores += 1
                    # opens only off the bedroom whose bath it was cut from
                    doors = [o for o in f.openings if r.id in o.rooms and o.kind in ("door", "opening")]
                    assert [o.rooms for o in doors] and all(set(o.rooms) == {r.id, r.attached_to} for o in doors)
    assert stores


def test_no_cut_that_would_leave_a_room_sized_store():
    # a 12 x 4.2 m bath: cutting it to a usual bath would leave a 43 m2 "store", the same problem moved
    rooms = [room("bed", "bedroom"), room("bath", "bathroom", attached_to="bed")]
    rects = {"bath": (0, 0, 120, 42), "bed": (0, 42, 120, 50)}
    assert trim_stretched(rooms, rects, 120, 92, G) is None
