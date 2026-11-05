"""A home off a common stair lobby has one front door, into its living room, and every room of it is reached from
inside the home; a staircase shared by separate homes is never moved inside one of them. Both briefs were reported
with wrong plans: a bedroom opening off the stair lobby (31x40), and the staircase at the far end of the ground-floor
home, away from the entrance (39x28)."""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.domain.footprint import COMMON, unit_of
from app.planning import generator as gen
from app.planning.generator import SHARED_STAIR_FAILED, GenerationOutcome, LayoutGenerator, separate_homes
from app.schemas.requirements import RequirementsInput
from app.services.alternatives import proposals
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from app.validation.validator import validate_plan

SCENARIOS = Path(__file__).resolve().parents[2] / "scripts" / "scenarios"
BRIEFS = {"31x40": "reported_31x40_lobby_door.json", "39x28": "reported_39x28_shared_stair.json"}


def brief(key: str) -> RequirementsInput:
    return RequirementsInput.model_validate(json.loads((SCENARIOS / BRIEFS[key]).read_text(encoding="utf-8")))


@pytest.fixture(scope="module")
def outcomes() -> dict[str, GenerationOutcome]:
    return {k: LayoutGenerator(validate_requirements(brief(k)).normalized, settings(generation_workers=4)).run()
            for k in BRIEFS}


def front_doors(floor) -> dict[str, list[str]]:
    """Per home on the floor: the rooms of it that a door from the common parts opens into."""
    unit = {r.id: unit_of(r.unit) for r in floor.rooms}
    out: dict[str, list[str]] = {}
    for e in floor.access:
        if COMMON in (unit[e.a], unit[e.b]) and unit[e.a] != unit[e.b]:
            home_side = e.b if unit[e.a] == COMMON else e.a
            out.setdefault(unit[home_side], []).append(home_side)
    return out


@pytest.mark.parametrize("key", list(BRIEFS))
def test_every_home_has_one_front_door_into_its_living_room(outcomes, key):
    out = outcomes[key]
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        for fl in c.plan.floors:
            doors = front_doors(fl)
            assert list(doors) == ["home"], f"{c.label} {fl.name}: {doors}"
            assert [fl.room(d).type for d in doors["home"]] == ["living"], f"{c.label} {fl.name}"


@pytest.mark.parametrize("key", list(BRIEFS))
def test_no_room_of_a_home_is_reached_from_the_stair_lobby(outcomes, key):
    for c in outcomes[key].candidates:
        rep = validate_plan(c.plan, c.plan.required_rooms)
        assert rep.valid, [f.code for f in rep.failures]
        assert not [f for f in rep.findings if f.code in ("HOME_ENTERED_TWICE", "ROOM_OUTSIDE_HOME")]


@pytest.mark.parametrize("key", list(BRIEFS))
def test_the_shared_staircase_stands_at_the_entrance_lobby(outcomes, key):
    for c in outcomes[key].candidates:
        g = c.plan.floor(0)
        lobby = g.room(g.entrance_room_id)
        assert lobby.type == "lobby" and unit_of(lobby.unit) == COMMON, c.label
        for fl in c.plan.floors:
            stair = next(r for r in fl.rooms if r.type == "staircase")
            assert unit_of(stair.unit) == COMMON, f"{c.label} {fl.name}: the staircase is inside the home"
            assert any({e.a, e.b} == {stair.id, fl.room(e.a if e.b == stair.id else e.b).id}
                       and fl.room(e.a if e.b == stair.id else e.b).type == "lobby"
                       for e in fl.access if stair.id in (e.a, e.b)), f"{c.label} {fl.name}"


@pytest.mark.parametrize("key", list(BRIEFS))
def test_the_stairs_start_right_inside_the_main_door(outcomes, key):
    """The stairs' first step is by the main door: the staircase's way in from the lobby at its end nearer the road
    (the same end on every floor, so the flights stack), and the main door on the lobby's front next to it."""
    for c in outcomes[key].candidates:
        # (was 3.5-3.9 m before the fix; at most the 2.4 m deep lobby plus its walls now, as for every house)
        assert c.metrics.entrance.walk_to_stair_m <= 3.0, c.label
        assert c.metrics.stairs_aligned, c.label


@pytest.mark.parametrize("key", list(BRIEFS))
def test_vastu_grades_the_stair_core_where_it_stands_in_the_house(outcomes, key):
    """One home with a common stair core is graded as one house: the core is never framed on its own (where its
    staircase would always fill "the centre of the house")."""
    for c in outcomes[key].candidates:
        assert not [o for o in c.vastu.outcomes if o.title.startswith("Common parts")], c.label
        stair = [o for o in c.vastu.outcomes if o.rule_id != "V-CENTRE" and "Staircase" in o.title]
        assert stair and all(o.actual_zone != "C" for o in stair)


def test_the_validator_rejects_a_bedroom_entered_from_the_stair_lobby(outcomes):
    plan = outcomes["31x40"].candidates[0].plan.model_copy(deep=True)
    g = plan.floor(0)
    lobby = g.entrance_room_id
    bed = next(r.id for r in g.rooms if r.type == "bedroom" and not r.is_master)
    edge = next(e for e in g.access if bed in (e.a, e.b))
    op = next(o for o in g.openings if o.id == edge.opening_id)
    hall = edge.a if edge.b == bed else edge.b
    op.rooms = [lobby if x == hall else x for x in op.rooms]
    edge.a, edge.b = (lobby, bed)
    codes = {f.code for f in validate_plan(plan, plan.required_rooms).failures}
    assert {"HOME_ENTERED_TWICE", "ROOM_OUTSIDE_HOME"} <= codes


def test_separate_homes_never_get_the_staircase_inside_a_home(monkeypatch):
    req = validate_requirements(brief("39x28")).normalized
    assert separate_homes(req)
    nothing = GenerationOutcome([], {"code": "NO_FEASIBLE_LAYOUT", "message": "no layout"}, {"floors": {}}, [])
    monkeypatch.setattr(LayoutGenerator, "_run_house", lambda self: nothing)
    monkeypatch.setattr(gen, "compact_stair", lambda r: None)
    retries: list[dict] = []
    out = LayoutGenerator(req, settings(), progress=lambda stage, info: retries.append(info)).run()
    assert not out.candidates
    assert out.infeasibility["message"] == SHARED_STAIR_FAILED
    assert {"retry": "staircase inside the home"} not in retries


def test_one_family_over_the_floors_may_still_have_its_staircase_inside():
    data = brief("39x28").model_dump(mode="json")
    for f in data["floors"]:
        if f["level"] > 0:
            f["rooms"] = [r for r in f["rooms"] if r["type"] != "kitchen"]
    assert not separate_homes(validate_requirements(RequirementsInput.model_validate(data)).normalized)


def test_living_and_dining_as_one_hall_is_the_first_fix_offered_to_separate_homes():
    keys = [p.key for p in proposals(brief("39x28"))]
    assert keys[0] == "living_dining"
    alt = next(p for p in proposals(brief("39x28")) if p.key == "living_dining").data
    assert not any(r["type"] == "dining" for f in alt["floors"] for r in f["rooms"])
    assert all(any(r["type"] == "kitchen" for r in f["rooms"]) for f in alt["floors"] if f["level"] in (0, 1, 2))
