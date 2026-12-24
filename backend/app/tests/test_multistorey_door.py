"""Multi-storey independent houses with strict Vastu: the one main door opens into the stair lobby, and that lobby no longer
has to stand in the corner next to the staircase (the door was in the north-west on a north road, 'partly met'). The
staircase stands along the road with the lobby beside it, so the door is in the north / north-east / east part of the
front while the stairs keep their own zone; a home's front door off the lobby opens into the entrance passage beside it
when there is one (it used to open into whichever hall came first by name, leaving the passage a dead end)."""
from __future__ import annotations

import pytest

import app.planning.generator as G
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

PREFERRED = {"N", "NE", "E"}


def _room(t, **kw):
    r = {"type": t, "count": 1, "attached_bathroom": False, "is_master": False, "target_area": None, "min_width": None,
         "priority": "medium", "required": True, "label": None}
    r.update(kw)
    return r


def _ground():
    return [_room("living"), _room("dining"), _room("kitchen"), _room("bedroom", is_master=True, attached_bathroom=True),
            _room("bedroom"), _room("bathroom"), _room("pooja")]


def _upper():
    return [_room("family_lounge"), _room("bedroom", count=2, attached_bathroom=True)]


def _brief(w: int, l: int, upper_floors: int = 1, facing: str = "north") -> dict:
    floors = [_ground()] + [_upper() for _ in range(upper_floors)]
    return {
        "project_name": None,
        "plot": {"width": w, "length": l, "unit": "ft", "shape": "rectangle", "facing": facing, "road_sides": [facing],
                 "stated_area": None, "setbacks": None, "setbacks_known": False},
        "building": {"floors": len(floors), "building_type": "residential", "parking": False, "parking_required": False,
                     "house_type": "independent", "units_per_floor": None, "stair_type": "internal", "side_entrance": None,
                     "lift": None, "basement": False},
        "floors": [{"level": i, "rooms": r} for i, r in enumerate(floors)],
        "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "high", "vastu_focus": [],
                        "ventilation_priority": "medium", "circulation_priority": "medium", "privacy_priority": "medium"},
        "provenance": {"building.floors": "default"},
        "confirmed_assumptions": ["provisional_footprint"],
    }


def _first(w: int, l: int, upper_floors: int = 1, facing: str = "north"):
    v = validate_requirements(RequirementsInput.model_validate(_brief(w, l, upper_floors, facing)))
    assert v.status == "ok"
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    return out.candidates[0]


def _entrance(c):
    return next(o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE" and o.level in (0, None))


def _stairs(c):
    return {f.level: [(round(r.rect.x), round(r.rect.y), round(r.rect.w), round(r.rect.h)) for r in f.rooms if r.type == "staircase"]
            for f in c.plan.floors}


@pytest.mark.parametrize("w,l", [(30, 40), (40, 50)])
def test_north_road_door_is_in_a_preferred_zone(w, l):
    c = _first(w, l)
    ent = _entrance(c)
    assert ent.actual_zone in PREFERRED, (ent.actual_zone, ent.outcome)
    assert ent.outcome == "met"
    # the door still opens into the stair lobby (one way in), and the staircase is the same cell on every floor
    ground = c.plan.floor(0)
    assert ground.entrance_room_id and ground.entrance_room_id.endswith("_clobby")
    stairs = _stairs(c)
    assert all(len(v) == 1 for v in stairs.values())
    assert len({tuple(v) for v in stairs.values()}) == 1
    assert c.validation.valid


def test_door_in_preferred_zone_on_three_floors():
    c = _first(40, 50, upper_floors=2)
    assert _entrance(c).actual_zone in PREFERRED
    stairs = _stairs(c)
    assert len(stairs) == 3 and len({tuple(v) for v in stairs.values()}) == 1
    assert c.validation.valid


def test_the_staircase_keeps_a_zone_vastu_accepts():
    c = _first(30, 40)
    stair = next(o for o in c.vastu.outcomes if o.rule_id == "V-STAIR")
    assert stair.outcome in ("met", "partly_met")
    assert not c.vastu.violations


def test_front_door_off_the_lobby_opens_into_the_entrance_passage_not_a_dead_end():
    c = _first(40, 50)
    for fl in c.plan.floors:
        for p in (r for r in fl.rooms if r.type == "passage"):
            doors = [o for o in fl.openings if p.id in o.rooms and o.kind in ("door", "opening")]
            assert len(doors) >= 2 or fl.entrance_room_id == p.id, f"{p.name} on level {fl.level} is a dead end"


def test_east_road_door_still_in_a_preferred_zone_where_one_was_found():
    # the other road directions use the same arrangements (turned to the road): never worse than before
    c = _first(40, 50, facing="east")
    ent = _entrance(c)
    assert ent.outcome in ("met", "partly_met")
    assert c.validation.valid


# ---------------------------------------------------------------- a basement below the ground floor
def _basement_brief(w: int, l: int, upper_floors: int = 1) -> dict:
    b = _brief(w, l, upper_floors)
    b["building"].update(basement_level="below", basement_use="storage")
    b["floors"].insert(0, {"level": -1, "rooms": [_room("store")]})
    return b


def _first_basement(w: int, l: int, upper_floors: int = 1):
    v = validate_requirements(RequirementsInput.model_validate(_basement_brief(w, l, upper_floors)))
    assert v.status == "ok"
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    return out.candidates[0]


@pytest.mark.parametrize("w,l", [(30, 40), (40, 50)])
def test_basement_below_ground_keeps_the_door_in_a_preferred_zone(w, l):
    # the basement used to have no layout under a staircase in the road-side corner, so those houses fell back to the
    # staircase behind its lobby in the corner, and the door in the north-west
    c = _first_basement(w, l)
    assert [f.level for f in c.plan.floors][0] == -1
    ent = _entrance(c)
    assert ent.actual_zone in PREFERRED, (ent.actual_zone, ent.outcome)
    assert ent.outcome == "met"
    stairs = _stairs(c)
    assert all(len(v) == 1 for v in stairs.values())
    assert len({tuple(v) for v in stairs.values()}) == 1  # the same cell from the basement up
    assert c.validation.valid


# ---------------------------------------------------------------- stilt houses (open parking floor, the home above)
def _stilt_brief(w: int, l: int, upper_floors: int = 1, facing: str = "north", lift: bool = False) -> dict:
    b = _brief(w, l, upper_floors, facing)
    b["building"].update(house_type="stilt", floors=upper_floors + 1)
    if lift:
        b["building"]["lift"] = True
    b["floors"] = [{"level": 0, "rooms": []}] + [{"level": i + 1, "rooms": _ground() if i == 0 else _upper()}
                                                   for i in range(upper_floors)]
    return b


def _first_stilt(w: int, l: int, upper_floors: int = 1, **kw):
    v = validate_requirements(RequirementsInput.model_validate(_stilt_brief(w, l, upper_floors, **kw)))
    assert v.status == "ok", v.findings
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    return out.candidates[0]


def _doors(c):
    """(the building's main entrance, the first home floor's front door off the lobby) outcomes."""
    ents = [o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE"]
    return next(o for o in ents if o.level == 0), next(o for o in ents if o.level == 1)


@pytest.mark.parametrize("w,l", [(30, 40), (40, 50)])
def test_stilt_house_door_is_on_a_good_north_pada(w, l):
    # the stair and its lobby stood in the north-west corner of the stilt floor, the lobby door in pada 1-2 ('partly met')
    c = _first_stilt(w, l)
    main, front = _doors(c)
    assert main.outcome == "met" and front.outcome == "met", (main.actual_zone, main.outcome)
    assert front.actual_zone in PREFERRED
    assert c.plan.generator.family == "core-door"
    assert c.validation.valid
    stairs = _stairs(c)
    assert len(stairs) == 2 and len({tuple(v) for v in stairs.values()}) == 1  # one staircase cell on both floors
    assert c.plan.floor(0).entrance_room_id.endswith("_clobby")


def test_stilt_door_arrangement_never_costs_vastu_or_score():
    # the door arrangement is only kept where it is no worse than the best usual one (G._door_guard)
    c = _first_stilt(30, 40, upper_floors=2)
    main, front = _doors(c)
    assert main.outcome == "met" and front.actual_zone in PREFERRED
    assert c.vastu.score >= 78.4 and c.score.total >= 78.4  # the usual north-west arrangement scored 73.8 Vastu / 78.4


# ---------------------------------------------------------------- a lift in the core
def _first_lift(w: int, l: int, upper_floors: int = 1):
    b = _brief(w, l, upper_floors)
    b["building"]["lift"] = True
    v = validate_requirements(RequirementsInput.model_validate(b))
    assert v.status == "ok", v.findings
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    return out.candidates[0]


def test_lift_house_door_is_on_a_good_north_pada():
    # the lift's core stood in the north-west corner (lobby door in pada 1-2, 'partly met'): the staircase, lobby and lift
    # now stand side by side across the front, the lobby off the corner
    c = _first_lift(40, 50)
    ent = _entrance(c)
    assert ent.outcome == "met", (ent.actual_zone, ent.outcome)
    assert c.plan.generator.family == "core-door"
    assert c.validation.valid
    stairs = _stairs(c)
    assert len({tuple(v) for v in stairs.values()}) == 1
    lifts = {f.level: [(round(r.rect.x), round(r.rect.y), round(r.rect.w), round(r.rect.h)) for r in f.rooms if r.type == "lift"]
             for f in c.plan.floors}
    assert all(len(v) == 1 for v in lifts.values()) and len({tuple(v) for v in lifts.values()}) == 1
    assert c.score.total >= 79.5 and c.vastu.score >= 79.7  # the usual north-west core scored 79.5 / 79.7


# ---------------------------------------------------------------- a lift on a stilt house
def test_stilt_house_with_a_lift_has_its_door_on_a_good_north_pada():
    # the stilt floor's door arrangement only took a stair and its lobby: with a lift the core stood in the north-west
    # corner (lobby door in pada 1, 'partly met'); the staircase, lobby and lift now stand side by side across the front
    c = _first_stilt(40, 50, lift=True)
    main, front = _doors(c)
    assert main.outcome == "met" and front.outcome == "met", (main.actual_zone, main.outcome)
    assert front.actual_zone in PREFERRED
    assert c.plan.generator.family == "core-door"
    assert c.validation.valid
    assert len({tuple(v) for v in _stairs(c).values()}) == 1
    lifts = {f.level: [(round(r.rect.x), round(r.rect.y), round(r.rect.w), round(r.rect.h)) for r in f.rooms if r.type == "lift"]
             for f in c.plan.floors}
    assert all(len(v) == 1 for v in lifts.values()) and len({tuple(v) for v in lifts.values()}) == 1
    assert c.score.total >= 79.1 and c.vastu.score >= 80.0  # the usual north-west core scored 79.1 / 80.0


# ---------------------------------------------------------------- a basement parking below a stilt house
def _first_stilt_basement_parking(w: int, l: int, upper_floors: int = 1):
    b = _stilt_brief(w, l, upper_floors)
    b["building"].update(floors=upper_floors + 1, basement=True, basement_level="below", basement_use="parking")
    b["floors"].insert(0, {"level": -1, "rooms": []})
    v = validate_requirements(RequirementsInput.model_validate(b))
    assert v.status == "ok", v.findings
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    return out.candidates[0]


def test_stilt_house_with_a_basement_parking_keeps_its_door_off_the_corner():
    # the car lift needs a parking at the road as deep as the lift, which the stilt floor's door arrangement (the stair
    # row with a shallow parking beside it) did not have: its houses were dropped and the door stood in the corner
    c = _first_stilt_basement_parking(30, 40, upper_floors=2)
    assert [f.level for f in c.plan.floors][:2] == [-1, 0]
    main, front = _doors(c)
    assert main.outcome == "met" and front.actual_zone in PREFERRED, (main.actual_zone, main.outcome, front.actual_zone)
    assert c.validation.valid
    assert len({tuple(v) for v in _stairs(c).values()}) == 1  # one staircase cell from the basement up
    assert c.vastu.score >= 72.0 and c.score.total >= 75.8  # the usual arrangement scored 72.0 Vastu / 75.8

# ---------------------------------------------------------------- a door house of a sized try never hides the whole plot
def test_door_houses_of_a_sized_try_do_not_stand_in_for_the_whole_plot_search():
    # a 60 x 40 plot is larger than the rooms need, so a house sized to them is tried first; there only the door
    # arrangement planned (Vastu 62.0 / score 71.0) and was returned at once, so the whole plot was never searched, where
    # the usual arrangement plans at 83.2 / 81.9. The door houses of a sized try now stand beside the whole plot's houses.
    b = _brief(60, 40, upper_floors=3)
    b["building"].update(lift=True, basement=True, basement_level="ground", basement_use="parking")
    b["floors"].insert(0, {"level": -1, "rooms": []})
    v = validate_requirements(RequirementsInput.model_validate(b))
    assert v.status == "ok", v.findings
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    c = out.candidates[0]
    assert c.validation.valid
    # the whole plot's house, not the sized try's (a smaller footprint): its Vastu, and its footprint. Its total, 81.9 when
    # this test was written, is 80.0 since the room-size measure weighs rooms swollen past twice their size more (F-023);
    # the sized try's door house scored 71.0 then, and lower now
    assert c.vastu.score >= 83.2, (c.vastu.score, c.score.total)
    fp = c.plan.plot.footprint
    assert fp.w * fp.h >= 0.95 * v.normalized.frontage_mm * v.normalized.depth_mm, (fp.w, fp.h)
