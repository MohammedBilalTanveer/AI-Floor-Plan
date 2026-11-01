"""Stilt houses (open parking floor + entrance core, the home above), basements (retaining walls, the staircase
continues down) and twin houses (two homes sharing one party wall)."""
import pytest

from app.domain.footprint import unit_of
from app.drawing.primitives import TextP, build_drawing, car_bays
from app.services.requirements import validate_requirements

from .conftest import generate, make_input

P2 = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
      {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
UP = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


# ---------------------------------------------------------------- stilt
def stilt(ground=(), **building):
    return make_input(plot={"width": 30, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                      building={"house_type": "stilt", "floors": 3, **building},
                      floors=[{"level": 0, "rooms": list(ground)}, {"level": 1, "rooms": P2}, {"level": 2, "rooms": UP}])


def test_stilt_floor_needs_no_rooms_and_refuses_living_rooms():
    v = validate_requirements(stilt())
    assert v.status == "ok"
    g = v.normalized.floors[0]
    assert g.use == "parking" and {r.type for r in g.rooms} == {"parking", "staircase", "lobby"}
    bad = validate_requirements(stilt(ground=[{"type": "bedroom"}]))
    assert bad.status == "invalid" and any("kept for parking" in f.message for f in bad.findings)


@pytest.fixture(scope="module")
def stilt_plan():
    out = generate(stilt())
    assert out.candidates, out.infeasibility
    return out.candidates[0].plan


def test_stilt_ground_is_parking_with_an_entrance_core(stilt_plan):
    g = stilt_plan.floors[0]
    parking = [r for r in g.rooms if r.type == "parking"]
    assert len(parking) == 2 and sum(r.clear_area_m2 for r in parking) > 0.55 * stilt_plan.plot.footprint.area / 1e6
    lobby = next(r for r in g.rooms if r.type == "lobby")
    main = next(o for o in g.openings if o.kind == "main_door")
    assert main.rooms == [lobby.id]
    assert {r.type for r in stilt_plan.floors[1].rooms} >= {"living", "kitchen", "bedroom"}
    texts = [p.text for p in build_drawing(stilt_plan, g).prims if isinstance(p, TextP)]
    assert any(t.startswith("about ") and "cars" in t for t in texts)


def test_car_bays_tile_a_parking_area():
    from app.domain.geometry import Rect
    assert len(car_bays(Rect(x=0, y=0, w=8200, h=10500), "south")) == 3 * 2
    assert len(car_bays(Rect(x=0, y=0, w=3000, h=5500), "south")) == 1


# ---------------------------------------------------------------- basement
def with_basement(rooms, floors=1):
    return make_input(plot={"width": 40, "length": 50, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                      building={"floors": floors, "basement": True},
                      floors=[{"level": -1, "rooms": rooms}, {"level": 0, "rooms": P2}]
                      + [{"level": lvl, "rooms": UP} for lvl in range(1, floors)])


def test_basement_asks_for_rooms_and_plans_parking_with_a_car_lift():
    v = validate_requirements(make_input(building={"floors": 1, "basement": True}))
    assert [q.id for q in v.questions] == ["floors.-1.rooms"]
    # parking below ground: no ramp fits most plots, so the cars come down a car lift (no longer refused)
    cars = validate_requirements(with_basement([{"type": "parking"}]))
    assert not [f for f in cars.findings if f.severity == "fail"] and cars.normalized.basement_parking
    assert any(a.id == "basement_parking" and "car lift" in a.message for a in cars.assumptions)
    dark = validate_requirements(with_basement([{"type": "bedroom"}, {"type": "bathroom"}]))
    assert any(f.code == "BASEMENT_DAYLIGHT" for f in dark.findings)


def test_basement_is_below_ground_with_retaining_walls():
    out = generate(with_basement([{"type": "family_lounge", "label": "Home Theatre"}, {"type": "store"}]))
    assert out.candidates
    plan = out.candidates[0].plan
    b = plan.floors[0]
    assert b.level == -1 and b.name == "Basement" and out.candidates[0].validation.valid
    assert {w.kind for w in b.walls if len(w.rooms) == 1} == {"retaining"}
    assert not [o for o in b.openings if o.kind in ("window", "ventilator", "main_door")]
    assert b.stair.connects == [-1, 0] and plan.floors[1].stair.goes_down
    assert b.room(next(r.id for r in b.rooms if r.type == "staircase")).rect == \
        plan.floors[1].room(next(r.id for r in plan.floors[1].rooms if r.type == "staircase")).rect
    assert any(r.name == "Open Storage" for r in b.rooms)  # spare space below ground


# ---------------------------------------------------------------- twins
def twin(width=40, **building):
    return make_input(plot={"width": width, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                      building={"house_type": "twin", "floors": 2, **building},
                      floors=[{"level": 0, "rooms": P2[:1] + P2[2:]}, {"level": 1, "rooms": UP}])


def test_twin_needs_room_for_two_homes():
    v = validate_requirements(twin(width=30))
    assert v.status == "invalid" and any("Each twin home" in f.message for f in v.findings)
    assert any(a.id == "twin" for a in validate_requirements(twin()).assumptions)


@pytest.fixture(scope="module")
def twin_out():
    out = generate(twin())
    assert out.candidates, out.infeasibility
    return out


def test_twin_homes_share_one_party_wall_and_never_connect(twin_out):
    for c in twin_out.candidates:
        plan = c.plan
        assert c.validation.valid and plan.house_type == "twin" and c.highlights[0].endswith(("party wall", "round"))
        for f in plan.floors:
            units = {r.id: unit_of(r.unit) for r in f.rooms}
            assert set(units.values()) == {"a", "b"}
            assert any(w.kind == "party" for w in f.walls)
            assert all(units[e.a] == units[e.b] for e in f.access)
            party = {w.id for w in f.walls if w.kind == "party"}
            assert not any(o.wall_id in party for o in f.openings)
        g = plan.floors[0]
        mains = [o for o in g.openings if o.kind == "main_door"]
        assert sorted(unit_of(g.room(o.rooms[0]).unit) for o in mains) == ["a", "b"]
        assert len([s for s in [g.stair, *g.extra_stairs] if s]) == 2


def test_twin_vastu_is_graded_per_home(twin_out):
    titles = [o.title for o in twin_out.candidates[0].vastu.outcomes]
    assert any(t.startswith("Home A: ") for t in titles) and any(t.startswith("Home B: ") for t in titles)
