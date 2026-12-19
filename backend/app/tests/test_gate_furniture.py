"""A narrow stilt house behind a plot gate (no walled entrance lobby, the gate graded as the main entrance), the home
floors choosing where the staircase stands; furniture drawn in every room; stairs filling their well."""
from __future__ import annotations

import pytest

from app.drawing.furniture import FURNISHED, room_furniture
from app.drawing.primitives import LAYERS, build_drawing
from app.drawing.stairs import stair_layout
from app.planning.generator import GATED_STILT_NOTE_ID, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts.scenarios.common import P3, R, plot, req


def _stilt_15x30():
    home = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]
    sc = req("15x30 stilt", "works", plot(15, 30, facing="north"), [[], home, home, home], vastu=True, strength="high",
             profile="vastu-common")  # (the profile this was measured with)
    sc["data"]["building"]["house_type"] = "stilt"
    return validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized


@pytest.fixture(scope="module")
def stilt():
    return LayoutGenerator(_stilt_15x30(), settings(generation_workers=2)).run()


def test_a_narrow_stilt_is_open_behind_a_gate_with_the_entrance_graded_there(stilt):
    assert stilt.candidates
    c = stilt.candidates[0]
    assert c.validation.valid
    assert any(GATED_STILT_NOTE_ID in a or "plot gate" in a for a in c.plan.assumptions)
    ground = c.plan.floor(0)
    assert ground.gate is not None and ground.gate.side == "north"
    assert not any(r.type == "lobby" for r in ground.rooms)
    entrance = next(o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE" and o.level == 0)
    assert entrance.outcome == "met", entrance.explanation
    # each home's main bedroom in the south-west (it was the north-east, beside the stair lobby's south door)
    beds = [o for o in c.vastu.outcomes if o.rule_id == "V-MASTER"]
    assert beds and all(o.actual_zone == "SW" for o in beds), [(o.level, o.actual_zone) for o in beds]
    assert c.vastu.score >= 55, c.vastu.score  # was 39.5
    # the drawing shows the gate, not a door arrow into the stairs
    texts = [p.text for p in build_drawing(c.plan, ground).prims if hasattr(p, "text")]
    assert "MAIN GATE" in texts and "MAIN ENTRANCE" not in texts


def test_every_furnished_room_gets_furniture_inside_it(stilt):
    sc = req("3bhk", "works", plot(30, 40, facing="east"), [P3 + [R("pooja")]], vastu=True)
    out = LayoutGenerator(validate_requirements(RequirementsInput.model_validate(sc["data"])).normalized,
                          settings(generation_workers=2)).run()
    for plan in (out.candidates[0].plan, stilt.candidates[0].plan):
        for fl in plan.floors:
            for r in fl.rooms:
                if r.type not in FURNISHED or r.is_open:
                    continue
                got = room_furniture(fl, r)
                assert got.pieces, (fl.level, r.name)
                for p in got.pieces:
                    assert r.clear.contains(p.rect, tol=5.0), (r.name, p.kind, p.rect, r.clear)
        d = build_drawing(plan, plan.floors[-1])
        assert "FURNITURE" in LAYERS and any(p.layer == "FURNITURE" for p in d.prims)


def test_the_flights_fill_the_stair_well(stilt):
    for fl in stilt.candidates[0].plan.floors:
        lay = stair_layout(fl.stair)
        across = lay.cross_hi - lay.cross_lo
        assert across - 2 * lay.flight_width <= 101.0  # only the gap for the handrail between the two flights
