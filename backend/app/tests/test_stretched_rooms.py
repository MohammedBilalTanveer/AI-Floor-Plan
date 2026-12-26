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


def test_long_pooja_room_is_cut_back_and_its_rest_opens_off_the_hall():
    # a 3.7 x 1.8 m pooja room (6.7 m2, target 2.5) along the living room
    rooms = [room("pooja", "pooja"), room("liv", "living")]
    rects = {"pooja": (0, 0, 37, 18), "liv": (0, 18, 37, 40)}
    from app.planning.stretched import trim_options

    opts = trim_options(rooms, rects, 37, 58, G)
    assert opts
    for _, new_rooms, new_rects in opts:
        px, py, pw, ph = new_rects["pooja"]
        assert pw * ph * G * G / 1e6 <= 1.3 * snapshot("pooja").target_area_m2
        store = next((r for r in new_rooms if r.type == "store"), None)
        if store is not None:  # a store off the living room beside it, not through the pooja room
            assert store.attached_to == "liv"
            sx, sy, sw, sh = new_rects[store.id]
            assert sy + sh == 18


def test_oversized_stair_lobby_gives_its_spare_area_to_the_room_beside_it():
    from app.planning.stretched import trim_options

    # a 3.1 x 3.4 m stair lobby (10.5 m2, target 4) between the stairs and a bedroom of the same depth
    rooms = [room("stair", "staircase"), room("lobby", "lobby"), room("bed", "bedroom")]
    rects = {"stair": (0, 0, 24, 34), "lobby": (24, 0, 31, 34), "bed": (55, 0, 35, 34)}
    opts = trim_options(rooms, rects, 90, 34, G)
    joined = [o for o in opts if len(o[1]) == len(rooms)]
    assert joined
    _, _, new_rects = joined[0]
    lx, ly, lw, lh = new_rects["lobby"]
    assert lw * lh * G * G / 1e6 <= 1.55 * snapshot("lobby").target_area_m2
    bx, by, bw, bh = new_rects["bed"]
    assert bw * bh == 35 * 34 + (31 - lw) * 34  # the bedroom took exactly what the lobby gave up
    assert lx == 24 or bx == lx + lw  # the lobby still meets the stairs or the bedroom keeps the join


def test_a_room_open_to_the_floor_above_never_takes_the_spare_area():
    from app.planning.stretched import trim_options

    rooms = [room("lobby", "lobby"), room("liv", "living"),
             RoomInstance(id="void", type="void", name="void", level=1, spec=snapshot("void"), above="liv")]
    rects = {"lobby": (0, 0, 31, 34), "liv": (31, 0, 40, 34), "void": (0, 40, 10, 10)}
    assert all(o[2]["liv"] == rects["liv"] for o in trim_options(rooms, rects, 71, 50, G))


def test_store_names_follow_the_room_they_were_cut_from():
    from app.planning.stretched import trim_options

    # a 4.8 x 3.4 m entrance lobby with nothing to join: its store opens off it and is a plain store
    rooms = [room("lobby", "lobby"), room("stair", "staircase")]
    rects = {"lobby": (0, 0, 48, 34), "stair": (0, 34, 48, 30)}
    names = {r.name for _, rs, _ in trim_options(rooms, rects, 48, 64, G) for r in rs if r.type == "store"}
    assert names == {"Store"}
    # a pooja room whose far end meets no hall: the store for its puja things opens off it
    rooms = [room("pooja", "pooja"), room("din", "dining"), room("st", "store")]
    rects = {"pooja": (0, 0, 47, 23), "din": (47, 0, 30, 40), "st": (0, 23, 47, 17)}
    stores = [r for _, rs, _ in trim_options(rooms, rects, 77, 40, G) for r in rs if r.id == "pooja_st"]
    assert stores and all(r.name == "Pooja Store" and r.attached_to == "pooja" for r in stores)


def test_oversized_store_gives_its_strip_to_the_room_beside_it_and_makes_no_new_store():
    from app.planning.stretched import trim_options

    # a 3.0 x 5.0 m store (15 m2, target 3 m2) off the dining room, a study at its far end
    rooms = [room("st", "store"), room("din", "dining"), room("study", "study")]
    rects = {"din": (0, 0, 30, 30), "st": (0, 30, 30, 50), "study": (0, 80, 30, 30)}
    opts = trim_options(rooms, rects, 30, 110, G)
    assert opts
    for _, rs, cells in opts:
        assert {r.id for r in rs} == {"st", "din", "study"}  # nothing new: the strip only joins a room
        x, y, w, h = cells["st"]
        assert w * h * G * G / 1e6 <= 1.5 * 3.0 + 0.4
        assert y == 30  # the kept part still meets the dining room it opens off
    assert any(cells["study"][2] * cells["study"][3] > 30 * 30 for _, _, cells in opts)


def test_oversized_store_with_no_room_to_join_is_left_alone():
    from app.planning.stretched import trim_options

    rooms = [room("st", "store"), room("din", "dining"), room("bath", "bathroom")]
    rects = {"din": (0, 0, 50, 30), "st": (0, 30, 30, 50), "bath": (30, 30, 20, 50)}
    assert trim_options(rooms, rects, 50, 80, G) == []


def test_kept_part_is_lengthened_just_enough_to_keep_its_door():
    from app.planning.stretched import trim_options

    # a 3.0 x 5.6 m store entered from a dining room that meets only part of its long side; a study at the far end
    rooms = [room("st", "store"), room("din", "dining"), room("liv", "living"), room("study", "study")]
    rects = {"st": (0, 0, 30, 56), "liv": (30, 0, 40, 10), "din": (30, 10, 40, 30), "study": (0, 56, 30, 30)}
    opts = trim_options(rooms, rects, 70, 86, G)
    assert opts
    for _, rs, cells in opts:
        x, y, w, h = cells["st"]
        assert min(y + h, 40) - max(y, 10) >= 9  # still a door's width onto the dining room
        assert w * h * G * G / 1e6 <= 2.0 * 3.0 + 1e-9  # and no longer stretched
        assert (x, y) == (0, 0) and cells["study"] == (0, y + h, 30, 86 - y - h)  # the study takes the rest


def test_store_strip_joins_the_living_room_beside_it_and_borrows_a_little_from_the_study():
    from app.planning.stretched import trim_options

    # the 40x60 ft case: a 3.05 x 5.59 m store, the living room along its top 4.47 m, its door onto the dining room
    # only along its last 1.12 m, a study across its far end (grid 50.8 mm)
    g = 50.8
    rooms = [room("st", "store"), room("liv", "living"), room("din", "dining"), room("study", "study")]
    rects = {"st": (0, 0, 60, 110), "liv": (60, 0, 120, 88), "din": (60, 88, 120, 272), "study": (0, 110, 60, 88)}
    opts = [cells for _, rs, cells in trim_options(rooms, rects, 180, 360, g) if len(rs) == 4]
    assert opts
    cells = opts[0]
    assert cells["liv"] == (0, 0, 180, 88)  # the living room takes the strip
    x, y, w, h = cells["st"]
    assert y == 88 and w * h * g * g / 1e6 <= 2.0 * 3.0  # no longer stretched, still on the dining room
    assert min(y + h, 360) - max(y, 88) >= 18
    sx, sy, sw, sh = cells["study"]
    assert sy == y + h and sy + sh == 198 and sw == 60  # the study gave up only what the store needed


# ---------------------------------------------------------------------------------------------------- F-023 halls
def test_a_swollen_hall_on_the_top_floor_opens_its_spare_area_as_a_court_with_galleries_beside_it():
    from app.planning.stretched import COURT_SUFFIX, GALLERY_SUFFIX, trim_options

    # a 5.4 x 11.6 m dining room (63 m2, target 10) with bedrooms opening off both long sides, the living room at
    # its end: cut off, the rest must keep the way through to every room
    rooms = [room("din", "dining"), room("liv", "living"), room("b1", "bedroom"), room("b2", "bedroom")]
    rects = {"liv": (0, 0, 134, 40), "b1": (0, 40, 40, 116), "din": (40, 40, 54, 116), "b2": (94, 40, 40, 116)}
    opts = trim_options(rooms, rects, 134, 156, G, court_ok=True)
    both = [(rs, c) for _, rs, c in opts if "din" + GALLERY_SUFFIX + "2" in c]
    assert both
    for rs, c in both:
        court = next(r for r in rs if r.id == "din" + COURT_SUFFIX)
        assert court.type == "terrace" and court.attached_to == "din"
        g1, g2, cr = c["din" + GALLERY_SUFFIX], c["din" + GALLERY_SUFFIX + "2"], c[court.id]
        assert g1[0] == 40 and g2[0] + g2[2] == 94  # one gallery along each bedroom
        x, y, w, h = c["din"]
        assert w * h * G * G / 1e6 <= 2.5 * snapshot("dining").target_area_m2  # no longer swollen
        assert sum(q[2] * q[3] for q in (g1, g2, cr, c["din"])) == 54 * 116  # the old cell, exactly


def test_no_court_where_a_floor_is_built_over_the_hall():
    from app.planning.stretched import COURT_SUFFIX, trim_options

    rooms = [room("din", "dining"), room("liv", "living"), room("b1", "bedroom"), room("b2", "bedroom")]
    rects = {"liv": (0, 0, 134, 40), "b1": (0, 40, 40, 116), "din": (40, 40, 54, 116), "b2": (94, 40, 40, 116)}
    assert not any("din" + COURT_SUFFIX in c for _, _, c in trim_options(rooms, rects, 134, 156, G))


def test_a_halls_spare_area_never_moves_into_another_hall_or_swells_a_bedroom():
    from app.planning.stretched import trim_options

    # a 4 x 14 m lounge with the living room at its end and a bedroom at its other end: neither may take its rest
    rooms = [room("lou", "family_lounge"), room("liv", "living"), room("bed", "bedroom")]
    rects = {"liv": (0, 0, 40, 40), "lou": (0, 40, 40, 140), "bed": (0, 180, 40, 30)}
    for _, rs, c in trim_options(rooms, rects, 40, 210, G):
        assert c["liv"] == rects["liv"]
        x, y, w, h = c["bed"]
        assert w * h * G * G / 1e6 <= 2.0 * snapshot("bedroom").target_area_m2


def test_f023_the_40x60_ft_south_house_no_longer_has_an_863_sq_ft_dining_room():
    from app.domain.catalog import CATALOG
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements
    from app.validation.validator import validate_plan

    from .conftest import settings

    # the plan the user asked about (campaign case B-VASTU-P-40x60-S-IND-G-L0-PK10-B0-SB-UNK-VPP-3BHK+PSS)
    raw = {"plot": {"width": 40, "length": 60, "unit": "ft", "facing": "south", "road_sides": ["south"]},
           "building": {"floors": 1, "house_type": "independent", "parking": True, "parking_required": False,
                        "lift": False, "stair_type": "internal"},
           "floors": [{"level": 0, "rooms": [
               {"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
               {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom", "count": 2},
               {"type": "bathroom"}, {"type": "pooja"}, {"type": "study"}, {"type": "store"}]}],
           "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority",
                           "vastu_strength": "balanced"},
           "confirmed_assumptions": ["provisional_footprint"]}
    req = validate_requirements(RequirementsInput.model_validate(raw)).normalized
    out = LayoutGenerator(req, settings()).run()
    assert out.candidates
    for c in out.candidates:
        assert validate_plan(c.plan, c.plan.required_rooms).valid
    halls = [r.rect.w * r.rect.h / 1e6 / CATALOG[r.type].target_area_m2 for c in out.candidates
             for f in c.plan.floors for r in f.rooms if r.type in ("living", "dining", "family_lounge")]
    assert max(halls) <= 2.6  # were 3.8x, 6.5x and 7.9x (an 863 sq ft dining room, 8.4x, before F-023's first step)


def test_no_court_on_a_typical_floor_that_stands_for_several():
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements

    from .conftest import settings

    # an 80x60 ft G+4 apartment, three 2BHK flats a floor: its first floor stands for four
    raw = {"plot": {"width": 80, "length": 60, "unit": "ft", "facing": "south", "road_sides": ["south"]},
           "building": {"floors": 5, "house_type": "apartment", "units_per_floor": 3, "parking": None,
                        "parking_required": False, "lift": False, "stair_type": "internal"},
           "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
                                             {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                             {"type": "bedroom"}, {"type": "bathroom"}]}],
           "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "balanced"},
           "confirmed_assumptions": ["provisional_footprint"]}
    v = validate_requirements(RequirementsInput.model_validate(raw))
    assert v.status == "ok", [f.message for f in v.findings]
    out = LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    assert any(f.repeats > 1 for c in out.candidates for f in c.plan.floors)
    for c in out.candidates:
        for f in c.plan.floors:
            if f.repeats > 1:
                assert not any(r.type == "terrace" and r.id.endswith("_court") for r in f.rooms)
