"""Vastu and generation upgrade (docs/vastu-generation-upgrade): one default profile, anchor-first selection for every
profile, and the anchor-aware topology family that pins the entrance, kitchen and master bedroom to their target
corners before the slicing trees are sized.

The plots below are the campaign's Category-B probes (a layout meeting all three critical anchors existed but the
standard search never produced one) and its Category-E probe (a two-anchor option was shown but a zero-anchor option
was selected). Their inputs are copied from docs/full-test-campaign/raw/test_cases.jsonl.
"""
import pytest

from app.planning.anchor_family import ANCHOR_FAMILY
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import DEFAULT_VASTU_PROFILE, Preferences, RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

TWO_BHK = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
           {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"}, {"type": "bathroom"}]


def _brief(width: int, depth: int, facing: str, profile: str | None = DEFAULT_VASTU_PROFILE) -> dict:
    prefs = {"vastu_enabled": True, "vastu_strength": "balanced"}
    if profile:
        prefs["vastu_profile"] = profile
    return {"plot": {"width": width, "length": depth, "unit": "ft", "facing": facing, "road_sides": [facing]},
            "building": {"floors": 1, "house_type": "independent", "parking": False, "parking_required": False,
                         "lift": False, "stair_type": "internal"},
            "floors": [{"level": 0, "rooms": TWO_BHK}], "preferences": prefs,
            "confirmed_assumptions": ["provisional_footprint"]}


def _run(raw: dict):
    v = validate_requirements(RequirementsInput.model_validate(raw))
    assert v.status == "ok", [f.message for f in v.findings]
    return LayoutGenerator(v.normalized, settings()).run()


def _main(res):
    return [c for c in res.candidates if c.group == "main"] or res.candidates


# ------------------------------------------------------------------------------------------- one default profile
def test_the_schema_default_is_the_anchor_first_profile():
    assert DEFAULT_VASTU_PROFILE == "vastu-planwright-priority"
    assert Preferences().vastu_profile == DEFAULT_VASTU_PROFILE
    raw = _brief(30, 40, "north", profile=None)
    v = validate_requirements(RequirementsInput.model_validate(raw))
    assert v.normalized.preferences.vastu_profile == DEFAULT_VASTU_PROFILE


def test_an_explicitly_chosen_profile_is_kept():
    v = validate_requirements(RequirementsInput.model_validate(_brief(30, 40, "north", profile="vastu-common")))
    assert v.normalized.preferences.vastu_profile == "vastu-common"


def test_the_frontend_and_the_api_agree_on_the_default():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[3] / "frontend" / "src" / "lib" / "requirements.ts")
    if not src.exists():
        pytest.skip("frontend sources not present")
    assert DEFAULT_VASTU_PROFILE in src.read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------- anchor-aware family
@pytest.mark.parametrize("width,depth,facing", [(29, 30, "north"), (30, 27, "east"), (42, 50, "east")])
def test_category_b_plots_now_meet_all_three_anchors(width, depth, facing):
    """Before the upgrade the selected plan met two of three anchors; a three-anchor arrangement existed."""
    res = _run(_brief(width, depth, facing))
    best = _main(res)[0]
    assert best.validation.valid
    assert best.vastu.anchors.met == 3, best.vastu.anchors
    assert best.vastu.anchors.entrance.status == "exact"


def test_the_anchor_family_does_not_run_without_vastu():
    raw = _brief(29, 30, "north")
    raw["preferences"] = {"vastu_enabled": False}
    res = _run(raw)
    assert res.candidates and all(c.validation.valid for c in res.candidates)
    assert all(c.plan.generator.family != ANCHOR_FAMILY for c in res.candidates)


def test_the_anchor_family_does_not_run_for_a_profile_that_does_not_rank_by_anchors():
    res = _run(_brief(29, 30, "north", profile="vastu-common"))
    assert res.candidates and all(c.plan.generator.family != ANCHOR_FAMILY for c in res.candidates)


# ------------------------------------------------------------------------------------------- Category E ranking
def test_category_e_the_default_profile_selects_the_option_with_the_most_anchors():
    """30 x 60 ft south: under vastu-detailed a shown option met two anchors while the selected one met none."""
    main = _main(_run(_brief(30, 60, "south")))
    assert main[0].validation.valid
    assert main[0].vastu.anchors.met == max(c.vastu.anchors.met for c in main) >= 2


def test_category_e_a_detailed_profile_records_the_anchor_trade_off():
    """vastu-detailed ranks by its own score (a different preference mode the user chose): when it leads with a plan
    meeting fewer critical anchors than another option, that plan says so instead of staying silent."""
    from app.planning.selection import ANCHOR_MODE_PREFIX
    main = _main(_run(_brief(30, 60, "south", profile="vastu-detailed")))
    lead = main[0]
    assert lead.validation.valid
    if lead.vastu.anchors.met < max(c.vastu.anchors.met for c in main):
        assert any(r.startswith(ANCHOR_MODE_PREFIX) for r in lead.ranking)
        assert any(x.startswith(ANCHOR_MODE_PREFIX) for x in lead.compromises)
    else:
        assert not any(r.startswith(ANCHOR_MODE_PREFIX) for r in lead.ranking)


def test_the_anchor_family_runs_on_several_storeys_within_its_time_share():
    """F-013 follow-up: multi-storey ground floors get anchor-first trees too (stacked only after the usual ones, in
    LayoutGenerator._attempt), until the job's shared anchor clock spends its share."""
    from app.planning.generator import ANCHOR_TIME_SHARE, FloorStats

    v = validate_requirements(RequirementsInput.model_validate(_brief(29, 30, "north")))
    gen = LayoutGenerator(v.normalized, settings())
    rooms = list(v.normalized.floors[0].rooms)

    def make_job(variant, count=True):
        return variant, rooms + variant.extra_rooms, None  # (as LayoutGenerator.solve_floor builds it)

    assert gen._anchor_jobs(0, rooms, 1, False, make_job, FloorStats(0))
    assert gen._anchor_jobs(0, rooms, 2, False, make_job, FloorStats(0))
    gen._anchor_clock[0] = ANCHOR_TIME_SHARE * gen.s.generation_timeout_seconds
    assert gen._anchor_jobs(0, rooms, 2, False, make_job, FloorStats(0)) == []
    assert gen._anchor_jobs(0, rooms, 1, False, make_job, FloorStats(0))  # (one storey: no share to spend)
