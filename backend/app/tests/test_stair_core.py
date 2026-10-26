"""Where the staircase goes. An independent (or stilt) house of several floors has one main entrance: the front
door opens into an entrance lobby with the staircase, and every floor's home (the ground floor's too) is entered
through its own door off its lobby, so nobody walks through a home to reach the stairs. Only a duplex / triplex,
one home over several floors, keeps an inside staircase. A plot too tight for a stair lobby falls back to an inside
staircase and says so."""
import pytest

from app.domain.footprint import COMMON
from app.planning.generator import STAIR_INSIDE_NOTE
from app.planning.topology import CORE_LOBBY
from app.validation.validator import validate_plan

from .conftest import generate, make_input

TWO_FLOORS = [
    {"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                           {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]},
    {"level": 1, "rooms": [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]},
]


@pytest.fixture(scope="module")
def duplex():
    return generate(make_input(building={"floors": 2, "house_type": "duplex", "parking": False}, floors=TWO_FLOORS))


def neighbours(floor, room_id):
    return {x for e in floor.access if room_id in (e.a, e.b) for x in (e.a, e.b)} - {room_id}


def test_an_independent_house_has_one_entrance_into_the_stair_lobby(two_floor_outcome):
    plan = two_floor_outcome.candidates[0].plan
    # one way in: the main door, into the stair lobby; no second door anywhere
    assert [(e.role, e.unit) for e in plan.plot.footprint_spec().entrances] == [("main", COMMON)]
    for fl in plan.floors:
        stair = next(r for r in fl.rooms if r.type == "staircase")
        lobby = next(r for r in fl.rooms if r.id.endswith(CORE_LOBBY))
        assert stair.unit == COMMON and lobby.unit == COMMON
        # the staircase opens only into its own lobby, never into a room of a home
        assert neighbours(fl, stair.id) == {lobby.id}
    for fl in plan.floors:
        assert not any(o.kind == "side_door" for o in fl.openings)
    ground = plan.floors[0]
    entrances = [o for o in ground.openings if o.kind == "main_door"]
    assert len(entrances) == 1 and ground.room(entrances[0].rooms[0]).id.endswith(CORE_LOBBY)
    # on every floor, the home is entered through its own door off the stair lobby
    for fl in plan.floors:
        lobby = next(r for r in fl.rooms if r.id.endswith(CORE_LOBBY))
        assert any(fl.room(x).unit is None for x in neighbours(fl, lobby.id))
    assert validate_plan(plan).valid
    assert any("One main entrance" in a for a in plan.assumptions)


def test_a_duplex_keeps_its_staircase_inside_the_home(duplex):
    plan = duplex.candidates[0].plan
    assert plan.plot.context is None  # one front door, nothing else
    for fl in plan.floors:
        stair = next(r for r in fl.rooms if r.type == "staircase")
        assert stair.unit is None and not any(r.id.endswith(CORE_LOBBY) for r in fl.rooms)
        assert {fl.room(x).type for x in neighbours(fl, stair.id)} & {"living", "dining", "family_lounge", "lobby", "passage"}


def test_the_lift_opens_onto_the_stair_lobby_on_every_floor():
    out = generate(make_input(plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                              building={"floors": 3, "lift": True, "parking": False},
                              floors=[TWO_FLOORS[0], TWO_FLOORS[1], {**TWO_FLOORS[1], "level": 2}]))
    plan = out.candidates[0].plan
    for fl in plan.floors:
        lift = next(r for r in fl.rooms if r.type == "lift")
        assert {fl.room(x).id for x in neighbours(fl, lift.id)} == {next(r.id for r in fl.rooms if r.id.endswith(CORE_LOBBY))}


def test_a_tight_plot_gets_an_inside_staircase_and_says_so():
    out = generate(make_input(
        plot={"width": 20, "length": 30, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": 2, "parking": True, "parking_required": False},
        floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bathroom"}]},
                {"level": 1, "rooms": [{"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}]}],
        preferences={"vastu_enabled": False}))
    assert out.candidates
    plan = out.candidates[0].plan
    assert STAIR_INSIDE_NOTE in plan.assumptions
    assert not any(r.id.endswith(CORE_LOBBY) for f in plan.floors for r in f.rooms)
    assert validate_plan(plan).valid


def test_a_30x40_house_with_lift_and_parking_keeps_its_stair_lobby_at_the_front_door():
    """The case that used to fall back to an inside staircase: 30x40 ft on a north road, G+2, a lift, parking
    required, Vastu on. Across the front stand the parking, the stair lobby (lift beside it, staircase behind) and
    the home's entry; the one main door opens into the lobby and the stairs and lift open off it on every floor."""
    R = lambda t, **k: {"type": t, "count": 1, **k}  # noqa: E731
    out = generate(make_input(
        plot={"width": 30, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        building={"floors": 3, "lift": True, "parking": True, "parking_required": True},
        floors=[{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom")]},
                {"level": 1, "rooms": [R("living"), R("kitchen"), R("bedroom", count=2)]},
                {"level": 2, "rooms": [R("living"), R("kitchen"), R("bedroom", count=2)]}],
        preferences={"vastu_enabled": True}))
    assert out.candidates
    for c in out.candidates:
        plan = c.plan
        assert STAIR_INSIDE_NOTE not in plan.assumptions
        ground = plan.floors[0]
        doors = [o for f in plan.floors for o in f.openings if o.kind in ("main_door", "side_door")]
        assert len(doors) == 1 and ground.room(doors[0].rooms[0]).id.endswith(CORE_LOBBY)
        for fl in plan.floors:
            lobby = next(r.id for r in fl.rooms if r.id.endswith(CORE_LOBBY))
            for t in ("staircase", "lift"):
                room = next(r for r in fl.rooms if r.type == t)
                assert lobby in neighbours(fl, room.id), (fl.name, t)
        report = validate_plan(plan)
        assert report.valid
        # and no door stands open across a passage: a passage a door opens into is wide enough to walk past it
        assert not any(f.code == "DOOR_BLOCKS_WAY" for f in report.findings)
        for fl in plan.floors:
            for o in fl.openings:
                into = fl.room(o.swing_room) if o.swing_room else None
                if into is not None and into.type == "passage":
                    width = into.clear.h if o.orientation == "h" else into.clear.w
                    assert width >= o.width + 900 - 1, (fl.name, width)


def test_a_lift_that_opens_only_into_the_staircase_is_rejected(two_floor_outcome):
    plan = two_floor_outcome.candidates[0].plan.model_copy(deep=True)
    fl = plan.floors[1]
    stair = next(r for r in fl.rooms if r.type == "staircase")
    lift = fl.rooms[0].model_copy(update={"id": "f1_lift_x", "type": "lift", "name": "Lift"})
    fl.rooms.append(lift)
    op = next(o for o in fl.openings if stair.id in o.rooms).model_copy(update={"id": "op_lift_x", "rooms": [lift.id, stair.id]})
    fl.openings.append(op)
    fl.access.append(fl.access[0].model_copy(update={"a": lift.id, "b": stair.id, "opening_id": op.id}))
    report = validate_plan(plan)
    assert any(f.code == "LIFT_NO_HALL" and f.severity == "fail" for f in report.findings)


def test_a_door_standing_open_across_a_hall_is_flagged(two_floor_outcome):
    """The validator finds a door hinged part-way along a narrow hall, whose open leaf blocks the way."""
    plan = two_floor_outcome.candidates[0].plan.model_copy(deep=True)
    for fl in plan.floors:
        lobby = next(r for r in fl.rooms if r.id.endswith(CORE_LOBBY))
        door = next((o for o in fl.openings if o.swing_room == lobby.id and o.kind in ("door", "main_door")), None)
        if door is None:
            continue
        # a long hall only 0.5 m deeper than the leaf, the door hung half-way along it (no corner to fold against)
        along, deep = ("w", "h") if door.orientation == "h" else ("h", "w")
        hall = lobby.clear.model_copy(update={along: 3000.0, deep: door.width + 500})
        lobby.clear = hall
        mid = (hall.x + 1500, door.center[1]) if door.orientation == "h" else (door.center[0], hall.y + 1500)
        fl.openings[fl.openings.index(door)] = door.model_copy(update={"center": mid, "hinge": "start"})
        report = validate_plan(plan)
        assert any(f.code == "DOOR_BLOCKS_WAY" and f.level == fl.level for f in report.findings)
        return
    raise AssertionError("no door opens into a stair lobby in this plan")
