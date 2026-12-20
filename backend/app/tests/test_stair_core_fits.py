"""Two buildings that used to get no plan at all (BUG_REGISTER.md, F-015), and the two generic causes behind them.

1. A shallow footprint (a 60 x 40 ft west plot with an 8 ft front setback: 9.1 m from front to rear wall) with a flat on
   every floor round a shared stair core. The usual core is the lobby with a whole flight run back behind it; that,
   a passage and a bedroom row cannot fit the depth, so no floor could be planned. The core turned across the road
   (lobby beside the flight) is now tried first on such a footprint.
2. A triplex over a storage floor. The storage floor sized the stair core among shared rooms (thin inner walls); the
   floors above, pinned to the same cells, put a home's rooms against it (party walls), so the stairs came out one grid
   step short there and nothing fitted. The storage floor now sizes the core for the walls it gets upstairs."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.plan import WallSpec
from app.planning.generator import LayoutGenerator
from app.planning.solver import side_insets_mm
from app.planning.topology import _core_too_deep, _turn_core, auto_room
from app.planning.tree import Leaf, Split, split
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

SCENARIOS = Path(__file__).resolve().parents[2] / "scripts" / "scenarios"


def _run(name: str):
    req = RequirementsInput.model_validate(json.loads((SCENARIOS / name).read_text(encoding="utf-8")))
    return LayoutGenerator(validate_requirements(req).normalized, settings(generation_workers=4)).run()


def _core_rooms(level: int = 1):
    stair = auto_room(level, "staircase", "Staircase", "common")
    lobby = auto_room(level, "lobby", "Lobby", "common").model_copy(update={"id": f"f{level}_clobby"})
    return stair, lobby


def test_the_stair_core_is_turned_across_the_road_only_on_a_shallow_footprint():
    stair, lobby = _core_rooms()
    bed = auto_room(1, "bedroom", "Bedroom")
    rooms = [stair, lobby, bed]
    wall = WallSpec()
    # lobby 1.5 + flight 3.8 + passage 1.0 + bedroom 2.7 + walls 0.8 = 9.8 m
    assert _core_too_deep(rooms, 9144.0, wall)
    assert not _core_too_deep(rooms, 10363.0, wall)  # (the same plot with a 4 ft front setback: planned as before)
    tree = split("u", [split("v", [Leaf(lobby.id), Leaf(stair.id), Leaf(bed.id)]), Leaf("x")])
    turned = _turn_core(tree, lobby.id, stair.id, lobby_first=True)
    column = turned.children[0]
    assert isinstance(column, Split) and column.axis == "v"
    assert column.children[0] == Split("u", (Leaf(lobby.id), Leaf(stair.id))) and column.children[1] == Leaf(bed.id)


def test_a_storage_floor_sizes_its_stair_core_for_the_party_walls_upstairs():
    stair, lobby = _core_rooms(0)
    store = auto_room(0, "store", "Store", "common")
    tree = split("v", [Leaf(lobby.id), Leaf(stair.id), Leaf(store.id)])
    rooms = {r.id: r for r in (stair, lobby, store)}
    wall = WallSpec()
    plain = side_insets_mm(tree, rooms, wall, {})
    held = side_insets_mm(tree, rooms, wall, {}, core_party=True)
    assert plain[stair.id]["rear"] == pytest.approx(wall.interior_mm / 2)
    assert held[stair.id]["rear"] == pytest.approx(wall.party_mm / 2)
    assert held[store.id] == plain[store.id]  # (only the shared core's own cells)


@pytest.mark.parametrize("name", ["regression_60x40_west_flats_shallow.json", "regression_30x50_storage_triplex.json"])
def test_the_two_buildings_without_a_plan_are_now_planned(name):
    out = _run(name)
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        assert c.validation.valid
