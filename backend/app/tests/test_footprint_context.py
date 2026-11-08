"""Footprint context: sides shared with a neighbour (party) or against earth, several homes on one floor,
extra entrances, and rooms that stack on every floor. Today's houses use none of it (proved plan-for-plan by
scripts/plan_snapshot.py); these tests exercise the groundwork directly."""
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.domain.footprint import Entrance, FootprintSpec
from app.domain.geometry import Rect
from app.domain.orientation import LocalFrame
from app.domain.plan import WallSpec
from app.planning import generator as gen
from app.planning.generator import LayoutGenerator
from app.planning.openings import OpeningPlanner, RoomInfo
from app.planning.walls import build_walls, clear_rects, exterior_sides
from app.services.requirements import validate_requirements
from app.validation.validator import validate_plan

from .conftest import generate, make_input

SPEC = WallSpec()
FP = Rect(x=0, y=0, w=8000, h=6000)


def test_default_context_is_four_open_sides_and_one_road_door():
    spec = FootprintSpec.default("east")
    assert spec.entrances == [Entrance(direction="east")] and spec.kind("west") == "open"
    assert spec.is_default_for("east") and not spec.is_default_for("north")


def test_one_floor_house_carries_no_context(single_floor_outcome):
    # (a house of several floors carries its stair lobby's own entrance: see test_stair_core.py)
    plan = single_floor_outcome.candidates[0].plan
    assert plan.plot.context is None and plan.plot.footprint_spec() == FootprintSpec.default(plan.plot.road_side)
    assert all(r.unit is None for f in plan.floors for r in f.rooms)
    assert {w.kind for f in plan.floors for w in f.walls} <= {"exterior", "interior"}


def test_party_side_gets_a_party_wall_and_no_daylight():
    cells = {"a": Rect(x=0, y=0, w=4000, h=6000), "p": Rect(x=4000, y=0, w=4000, h=6000)}
    walls = build_walls(0, cells, {"a": "bedroom", "p": "parking"}, FP, SPEC, sides={"west": "party", "east": "party"})
    west = [w for w in walls if w.exterior_direction == "west"]
    # the shared wall is centred on the party edge: this home holds half of it (twin homes lost 115 mm when each
    # half kept a whole one)
    assert [w.kind for w in west] == ["party"] and west[0].thickness == SPEC.party_mm / 2
    # an open space on a party side still gets the shared wall
    assert any(w.exterior_direction == "east" and w.rooms == ["p"] and w.kind == "party" for w in walls)
    assert exterior_sides(cells["a"], FP, {"west": "party"}) == ["south", "north"]
    planner = OpeningPlanner(0, [RoomInfo(r, t, cells[r], clear_rects(cells, walls)[r], None)
                                 for r, t in (("a", "bedroom"), ("p", "parking"))], walls)
    planner.plan_windows("high")
    used = {o.wall_id for o in planner.openings}
    assert used and not used & {w.id for w in walls if w.kind == "party"}


def test_two_homes_side_by_side_get_their_own_doors_and_no_door_between_them():
    cells = {"l1": Rect(x=0, y=0, w=4000, h=6000), "l2": Rect(x=4000, y=0, w=4000, h=6000)}
    types = {"l1": "living", "l2": "living"}
    walls = build_walls(0, cells, types, FP, SPEC, units={"l1": "A", "l2": "B"})
    between = [w for w in walls if sorted(w.rooms) == ["l1", "l2"]]
    assert [w.kind for w in between] == ["party"] and between[0].thickness == SPEC.party_mm
    clears = clear_rects(cells, walls)
    assert clears["l1"].x1 == pytest.approx(4000 - SPEC.party_mm / 2)
    planner = OpeningPlanner(0, [RoomInfo(r, t, cells[r], clears[r], None) for r, t in types.items()], walls)
    assert planner.links("l1", "l2") == []
    planner.plan_doors(None, [("l1", "south", "main_door"), ("l2", "south", "main_door")], vastu=False)
    mains = [o for o in planner.openings if o.kind == "main_door"]
    assert sorted(o.rooms[0] for o in mains) == ["l1", "l2"] and not planner.access


@pytest.fixture(scope="module")
def plain_plan():
    out = generate(make_input())
    return out.candidates[0].plan


def _fails(plan) -> set[str]:
    return {f.code for f in validate_plan(plan, plan.required_rooms).findings if f.severity == "fail"}


def test_validator_rejects_doors_and_windows_on_party_walls(plain_plan):
    assert not _fails(plain_plan)
    plan = plain_plan.model_copy(deep=True)
    g = plan.floors[0]
    door = next(o for o in g.openings if o.kind == "door")
    next(w for w in g.walls if w.id == door.wall_id).kind = "party"
    assert "DOOR_THROUGH_PARTY_WALL" in _fails(plan)
    plan = plain_plan.model_copy(deep=True)
    g = plan.floors[0]
    window = next(o for o in g.openings if o.kind == "window")
    next(w for w in g.walls if w.id == window.wall_id).kind = "party"
    assert "OPENING_INVALID" in _fails(plan)


def test_validator_rejects_a_door_between_two_homes(plain_plan):
    plan = plain_plan.model_copy(deep=True)
    g = plan.floors[0]
    edge = g.access[0]
    g.room(edge.b).unit = "B"  # the room behind the first door now belongs to another home
    assert "HOMES_CONNECTED" in _fails(plan)


def _normalized(**over):
    v = validate_requirements(make_input(**over))
    assert v.status == "ok", v.questions
    return v.normalized


def test_a_party_side_is_planned_without_windows_or_doors_on_it():
    """Half of a twin house: the left side (seen from the road) is shared with the neighbour."""
    req = _normalized(plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"],
                            "setbacks_known": True, "setbacks": {"front": 0, "rear": 0, "left": 0, "right": 0}})
    shared = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm).world_direction("left")
    ctx = FootprintSpec(sides={shared: "party"}, entrances=[Entrance(direction=req.road_side)])
    out = LayoutGenerator(req, Settings(_env_file=None, auth_store="memory"), context=ctx).run()
    assert out.candidates
    for c in out.candidates:
        plan = c.plan
        assert plan.plot.context == ctx and not plan.generator.mirrored
        assert c.validation.valid
        g = plan.floors[0]
        party = {w.id for w in g.walls if w.kind == "party"}
        assert party and all(w.exterior_direction == shared for w in g.walls if w.id in party)
        assert not any(o.wall_id in party for o in g.openings)
        assert all(shared not in r.exterior_sides for r in g.rooms)


def test_a_corner_plot_can_have_a_second_entrance():
    req = _normalized(plot={"width": 40, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east", "north"],
                            "setbacks_known": True, "setbacks": {"front": 0, "rear": 0, "left": 0, "right": 0}})
    ctx = FootprintSpec(entrances=[Entrance(direction="east"), Entrance(direction="north", role="secondary")])
    out = LayoutGenerator(req, Settings(_env_file=None, auth_store="memory"), context=ctx).run()
    assert out.candidates and all(c.validation.valid for c in out.candidates)
    sides = []
    for c in out.candidates:
        g = c.plan.floors[0]
        walls = {w.id: w for w in g.walls}
        sides += [walls[o.wall_id].exterior_direction for o in g.openings if o.kind == "side_door"]
        assert [walls[o.wall_id].exterior_direction for o in g.openings if o.kind == "main_door"] == ["east"]
    assert "north" in sides


def test_rooms_that_stack_are_pinned_as_a_set(monkeypatch):
    """With a second stacking room type (a lift, later), every one of them is pinned on the next floor."""
    monkeypatch.setattr(gen, "VERTICAL_TYPES", ("staircase", "store"))
    lg = LayoutGenerator(_normalized(), Settings(_env_file=None, auth_store="memory"))
    R = lambda rid, t: SimpleNamespace(id=rid, type=t)  # noqa: E731
    ground = SimpleNamespace(rooms=[R("g_st", "staircase"), R("g_s1", "store"), R("g_s2", "store"), R("g_l", "living")],
                             cells_g={"g_st": (0, 0, 10, 20), "g_s1": (10, 0, 5, 5), "g_s2": (15, 0, 5, 5), "g_l": (0, 20, 30, 10)},
                             mirrored=True)
    core = lg._core(ground)
    assert core == (("staircase", 0, (lg.W - 10, 0, 10, 20)), ("store", 0, (lg.W - 15, 0, 5, 5)),
                    ("store", 1, (lg.W - 20, 0, 5, 5)))
    upper = [R("u_st", "staircase"), R("u_s1", "store"), R("u_s2", "store"), R("u_b", "bedroom")]
    assert lg._pins(upper, core) == {"u_st": core[0][2], "u_s1": core[1][2], "u_s2": core[2][2]}
    assert lg._pins(upper[:2], core) is None  # a floor missing one of them cannot stack
