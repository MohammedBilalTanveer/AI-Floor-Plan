"""An apartment building's one entrance (the entrance lobby on the stilt floor, in front of the common core) stands on a
good pada of the road side. With two flats a floor the core sits in a corner of the rear row, and so did the lobby (door
in pada 1-2, 'partly met'); the open stilt floor lets the lobby reach toward the middle of the frontage."""
from __future__ import annotations

import pytest

import app.planning.generator as G
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from app.tests.test_multistorey_door import _brief, _room


def _apartment(w: int, l: int, units: int, facing: str = "north") -> dict:
    b = _brief(w, l, 1, facing)
    b["building"].update(house_type="apartment", floors=5, units_per_floor=units)
    b["floors"] = [{"level": 0, "rooms": []},
                   {"level": 1, "rooms": [_room("living"), _room("kitchen"), _room("bedroom"), _room("bathroom")]}]
    return b


def _common_entrance(c):
    return next(o for o in c.vastu.outcomes if o.rule_id == "V-ENTRANCE" and o.title.startswith("Common parts"))


@pytest.mark.parametrize("w,l,units", [(50, 80, 2), (60, 100, 4)])
def test_building_entrance_is_on_a_good_pada(w, l, units):
    v = validate_requirements(RequirementsInput.model_validate(_apartment(w, l, units)))
    assert v.status == "ok", v.findings
    out = G.LayoutGenerator(v.normalized, settings()).run()
    assert out.candidates
    c = out.candidates[0]
    assert c.validation.valid
    assert _common_entrance(c).outcome == "met"
    ground = c.plan.floor(0)
    assert ground.entrance_room_id.endswith("elob")
