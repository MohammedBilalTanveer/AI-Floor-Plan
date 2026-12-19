"""Regressions for defects the full-coverage test campaign found (docs/full-test-campaign, CAMPAIGN_SUMMARY.md)."""
import pytest

from app.domain.geometry import Rect
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.validation.validator import validate_plan

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]
UPPER = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]
VASTU = {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "balanced"}


def _run(raw: dict):
    v = validate_requirements(RequirementsInput.model_validate(raw))
    assert v.status == "ok", [f.message for f in v.findings]
    return LayoutGenerator(v.normalized, settings()).run()


@pytest.fixture(scope="module")
def basement_car_lift():
    return _run({
        "plot": {"width": 40, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
        "building": {"floors": 2, "house_type": "independent", "parking": True, "parking_required": False, "lift": True,
                     "basement": True, "basement_level": "below", "basement_use": "parking"},
        "floors": [{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": UPPER}],
        "preferences": VASTU, "confirmed_assumptions": ["provisional_footprint"]})


def test_f002_every_option_keeps_its_car_lift_on_the_ground_floor(basement_car_lift):
    """F-002: merging a strip passage into the living room rebuilt the ground floor without its car lift, so the
    top option drew the car lift in the basement only."""
    assert basement_car_lift.candidates
    for c in basement_car_lift.candidates:
        below, ground = c.plan.floor(-1), c.plan.floor(0)
        assert below.car_lift is not None and ground.car_lift == below.car_lift, c.label


def test_f002_the_validator_refuses_a_car_lift_on_one_floor_only(basement_car_lift):
    plan = basement_car_lift.candidates[0].plan
    assert validate_plan(plan, plan.required_rooms).valid
    floors = [f.model_copy(update={"car_lift": None}) if f.level == 0 else f for f in plan.floors]
    broken = plan.model_copy(update={"floors": floors})
    assert "CAR_LIFT_MISALIGNED" in {f.code for f in validate_plan(broken, plan.required_rooms).failures}
    moved = [f.model_copy(update={"car_lift": Rect(x=f.car_lift.x + 500, y=f.car_lift.y, w=f.car_lift.w, h=f.car_lift.h)})
             if f.level == 0 else f for f in plan.floors]
    assert "CAR_LIFT_MISALIGNED" in {f.code for f in validate_plan(plan.model_copy(update={"floors": moved}),
                                                                   plan.required_rooms).failures}


def test_f003_an_identical_twin_with_a_lift_plans_both_homes():
    """F-003: identical twin homes, G+1 with a lift, 50 x 40 ft north. The half could only be planned by a retry, and
    the retries dropped the half's party-wall side: its bedroom windows landed on the future party wall and no joined
    pair passed (HABITABLE_NO_WINDOW). The retries now keep the half's surroundings."""
    out = _run({
        "plot": {"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        "building": {"floors": 2, "house_type": "twin", "parking": False, "parking_required": False, "lift": True},
        "floors": [{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": UPPER}],
        "preferences": VASTU, "confirmed_assumptions": ["provisional_footprint"]})
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        assert c.validation.valid
        for f in c.plan.floors:
            assert {r.unit for r in f.rooms if r.unit in ("a", "b")} == {"a", "b"}, f.level
            party = {w.id for w in f.walls if w.kind == "party"}
            assert party
            assert not [o for o in f.openings if o.wall_id in party], f.level


def test_f003_a_retry_keeps_the_half_s_party_wall():
    """A generator planning one half of a twin hands its surroundings to every retry it runs."""
    from app.domain.footprint import Entrance, FootprintSpec
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": 25, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
        "building": {"floors": 1}, "floors": [{"level": 0, "rooms": TWO_BHK}],
        "confirmed_assumptions": ["provisional_footprint"]}))
    ctx = FootprintSpec(sides={"west": "party"}, entrances=[Entrance(direction="north")])
    assert LayoutGenerator(v.normalized, settings(), context=ctx)._passed_context() == ctx
    assert LayoutGenerator(v.normalized, settings())._passed_context() is None
