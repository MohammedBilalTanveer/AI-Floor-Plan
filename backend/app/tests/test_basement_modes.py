"""A basement is asked where (below ground / at ground level) and what for (parking / storage)."""
from __future__ import annotations

import pytest

from app.domain.catalog import BASEMENT_PARKING_ID
from app.planning.assemble import off_landing
from app.services.requirements import validate_requirements
from app.tests.conftest import generate, make_input

HOME = [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "attached_bathroom": True}]},
        {"level": 1, "rooms": [{"type": "family_lounge"}, {"type": "bedroom", "count": 2}, {"type": "bathroom"}]}]


def basement(level: str, use: str, w: int = 50, d: int = 40, facing: str = "north"):
    return make_input(plot={"width": w, "length": d, "unit": "ft", "facing": facing, "road_sides": [facing]},
                      building={"floors": 2, "basement": True, "basement_level": level, "basement_use": use},
                      preferences={"vastu_enabled": False},
                      floors=[{"level": -1, "rooms": [{"type": "store"}]}, *HOME])


@pytest.mark.parametrize("use", ["parking", "storage"])
def test_a_basement_at_ground_level_is_the_ground_floor_with_the_home_above(use):
    v = validate_requirements(basement("ground", use))
    n = v.normalized
    assert n.house_type == "stilt" and [f.level for f in n.floors] == [0, 1, 2]
    ground = {r.type for r in n.floors[0].rooms}
    assert ("parking" in ground) == (use == "parking")
    assert {r.type for r in n.floors[1].rooms} >= {"living", "kitchen", "bedroom"}  # the home moved up a floor
    assert any(a.id == "basement_ground" for a in v.assumptions)


def test_storage_at_ground_level_is_planned_and_reachable():
    out = generate(basement("ground", "storage", 30, 40, "east"))
    assert out.candidates
    for c in out.candidates:
        names = [r.name for r in c.plan.floor(0).rooms]
        assert "Open Storage" in names and not any(r.type == "parking" for r in c.plan.floor(0).rooms)
        assert c.metrics.circulation.unreachable_rooms == []


def test_parking_below_ground_comes_down_a_car_lift():
    v = validate_requirements(basement("below", "parking"))
    assert not [f for f in v.findings if f.severity == "fail"] and v.normalized.basement_parking
    out = generate(basement("below", "parking"))
    assert out.candidates
    for c in out.candidates:
        base, ground = c.plan.floor(-1), c.plan.floor(0)
        assert base.car_lift is not None and base.car_lift == ground.car_lift  # one lift, both floors
        park = base.room(BASEMENT_PARKING_ID)
        assert park.rect.contains(base.car_lift, tol=5.0)  # the cars come down onto the parking floor
        assert any(r.type == "parking" and r.rect.contains(ground.car_lift, tol=5.0) for r in ground.rooms)
        assert c.metrics.circulation.unreachable_rooms == []
        assert all(off_landing(f) == [] for f in c.plan.floors)


def test_storage_below_ground_is_the_basement_as_before():
    v = validate_requirements(basement("below", "storage"))
    n = v.normalized
    assert not n.basement_parking and n.floors[0].level == -1
    assert not any(r.type == "parking" for r in n.floors[0].rooms)
