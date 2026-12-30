"""Planwright's three critical Vastu anchors (vastu-planwright-priority): main entrance NE, kitchen SE, master bedroom
SW. The profile, the zone-first entrance grade, the anchor report, anchor-first ranking and the fixes that came with it
(phantom centre floors, the profile endpoint's deep copy, idempotent selection)."""
import copy

import pytest

from app.domain.geometry import Rect
from app.domain.orientation import point_zone_on_edge_in
from app.rules.vastu import door_spot
from app.planning.selection import anchor_tier, anchors_active, select_final
from app.rules.anchors import anchor_policy, ranks_by_anchors
from app.rules.vastu import available_profiles, entrance_grade, entrance_rule, load_profile, pada_overrides
from app.tests.conftest import generate, make_input

PRIORITY = "vastu-planwright-priority"
FRAME = Rect(x=0, y=0, w=9000, h=9000)


def rule(prof: dict, rid: str) -> dict:
    return next(r for r in prof["rules"] if r["id"] == rid)


# ------------------------------------------------------------------------------------------------ the profile
def test_priority_profile_is_listed_and_declares_the_three_anchors():
    assert PRIORITY in {p["id"] for p in available_profiles()}
    prof = load_profile(PRIORITY)
    pol = anchor_policy(prof)
    assert ranks_by_anchors(prof) and pol["ranking"] == "lexicographic"
    targets = {a["id"] if "id" in a else k: a for k, a in pol["anchors"].items()} if isinstance(pol["anchors"], dict) \
        else {a["anchor"]: a for a in pol["anchors"]}
    assert {k: v["target"] for k, v in targets.items()} == {"main_entrance": "NE", "kitchen": "SE", "master_bedroom": "SW"}
    assert rule(prof, "V-ENTRANCE")["preferred"] == ["NE"]


def test_legacy_profiles_keep_pada_override_and_do_not_rank_by_anchors():
    for pid in ("vastu-common", "vastu-detailed"):
        prof = load_profile(pid)
        assert pada_overrides(prof) and not ranks_by_anchors(prof)
    # (the priority profile grades its main door by the facing-aware nine-pada rule; the legacy profiles keep their own
    # 32-pada table and never take the nine-pada one)
    assert entrance_rule(load_profile(PRIORITY)) is not None
    assert all(entrance_rule(load_profile(pid)) is None for pid in ("vastu-common", "vastu-detailed"))


# ------------------------------------------------------------------------------------------------ entrance grade
def test_the_priority_profile_grades_a_north_door_by_its_own_padas():
    """Facing-aware entrance rule (1.2.0): the north side is split into nine padas counted from its north-east corner and
    the door is graded by its own pada, not by the north-east zone. (Before it the zone decided: the middle of the north
    side was only acceptable and a door at the north-east corner met, which marked every south- and west-facing house
    down for a door that could not reach the north-east.)"""
    common, prio = load_profile("vastu-common"), load_profile(PRIORITY)
    x, y = 4500.0, 9000.0  # the middle of the north side: zone N, the fifth of nine padas from the north-east
    res_c, zone_c, _, good_c = entrance_grade(common, rule(common, "V-ENTRANCE"), FRAME, x, y, "north")
    res_p, zone_p, pada_p, good_p = entrance_grade(prio, rule(prio, "V-ENTRANCE"), FRAME, x, y, "north")
    assert zone_c == zone_p == "N" and good_c and good_p
    assert res_c == "met"  # legacy behaviour kept for saved plans
    assert (res_p, pada_p) == ("met", 5)  # an approved north pada
    # the north-east corner (pada 1 of 9) is in the north-east zone but only a conditional pada: its zone alone does not
    # make it met
    res_ne, zone_ne, pada_ne, _ = entrance_grade(prio, rule(prio, "V-ENTRANCE"), FRAME, 8200.0, 9000.0, "north")
    assert (zone_ne, pada_ne, res_ne) == ("NE", 1, "partly_met")


def test_a_SW_door_is_never_rescued_by_a_pada_under_the_priority_profile():
    prio = load_profile(PRIORITY)
    res, zone, _, _ = entrance_grade(prio, rule(prio, "V-ENTRANCE"), FRAME, 600.0, 0.0, "south")
    assert zone == "SW" and res == "not_met"


# ------------------------------------------------------------------------------------------------ API copy (VASTU-10)
def test_profile_endpoint_payload_cannot_mutate_the_cached_profile():
    from app.api.routes import vastu_profile

    before = copy.deepcopy(load_profile(PRIORITY))
    payload = vastu_profile(PRIORITY)
    payload["rules"][0]["weight"] = 999
    payload["anchor_policy"]["anchors"]["kitchen"]["target"] = "NW"
    assert load_profile(PRIORITY) == before


# ------------------------------------------------------------------------------------------------ generation
def _brief(facing: str):
    return make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": facing, "road_sides": [facing]},
                      preferences={"vastu_enabled": True, "vastu_profile": PRIORITY, "vastu_strength": "high"})


@pytest.fixture(scope="module")
def north_outcome():
    return generate(_brief("north"))


@pytest.fixture(scope="module")
def east_outcome():
    return generate(_brief("east"))


def test_north_facing_2bhk_puts_door_NE_kitchen_SE_master_SW(north_outcome):
    best = north_outcome.candidates[0]
    a = best.vastu.anchors
    assert a is not None and a.ranking_active
    assert a.entrance.actual_zone == "NE" and a.entrance.status == "exact" and a.entrance.accessible_from_road
    assert {r.anchor: r.dominant_zone for r in a.rooms} == {"kitchen": "SE", "master_bedroom": "SW"}
    assert a.label == "exact_anchor_match" and a.met == a.total == 3


def test_options_are_ordered_anchor_first(east_outcome):
    main = [c for c in east_outcome.candidates if c.group == "main"]
    tiers = [anchor_tier(c) for c in main]
    assert tiers == sorted(tiers)  # never a plan missing more anchors above one missing fewer
    assert main[0].vastu.anchors.all_met


def test_a_better_scoring_plan_missing_an_anchor_never_leads(east_outcome):
    cands = [c.model_copy(deep=True) for c in east_outcome.candidates if c.group == "main"]
    assert len(cands) >= 2 and all(anchors_active(c) for c in cands)
    spoiled = cands[-1]
    spoiled.score.total = 100.0
    spoiled.vastu.anchors.violations = 1
    spoiled.vastu.anchors.deviation_cost = 1.5
    spoiled.vastu.anchors.all_met = False
    picked = select_final(cands, 4)
    assert picked[0] is not spoiled
    mains = [c for c in picked if c.group == "main"]
    assert spoiled not in mains[:-1] or all(anchor_tier(c) >= (1, 0) for c in mains[mains.index(spoiled):])


def test_selecting_the_same_plans_twice_adds_each_note_once(east_outcome):
    """I-8: select_final runs again on held arrangements; its notes must not pile up."""
    cands = [c.model_copy(deep=True) for c in east_outcome.candidates]
    once = select_final(cands, 4)
    snap = [(c.label, list(c.highlights), list(c.ranking), list(c.compromises)) for c in once]
    twice = select_final(list(once), 4)
    assert [(c.label, list(c.highlights), list(c.ranking), list(c.compromises)) for c in twice] == snap


def test_a_west_road_entrance_is_graded_by_the_west_padas_not_the_north_east():
    """A west-only plot cannot reach the north-east from its road; under the facing-aware rule its door is graded by the
    west side's own padas (3-6 from the north-west approved), never marked down for the north-east."""
    out = generate(_brief("west"))
    e = out.candidates[0].vastu.anchors.entrance
    assert e.entrance_rule == "facing_padas" and e.boundary_side == "west"
    assert e.approved_padas == [3, 4, 5, 6] and e.pada in e.approved_padas
    assert e.status == "exact" and e.target_accessible
    assert e.in_ne_zone is False


# ------------------------------------------------------------------------------------------------ B14
def test_a_flat_masters_attached_bath_is_named_master_bath():
    from app.services.requirements import validate_requirements

    floor = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]
    inp = make_input(plot={"width": 40, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                     building={"floors": 2, "house_type": "flats_per_floor"},
                     floors=[{"level": 0, "rooms": floor}, {"level": 1, "rooms": floor}])
    v = validate_requirements(inp)
    assert v.normalized is not None, (v.questions, v.findings)
    for f in v.normalized.floors:
        master = next(r for r in f.rooms if r.is_master)
        baths = [r for r in f.rooms if r.attached_to == master.id]
        assert baths and all(b.name == "Master Bath" for b in baths)


def test_priority_door_can_use_last_legal_centre_on_wall():
    frame = Rect(x=0, y=0, w=9000, h=9000)
    spot = door_spot(frame, "north", "h", frame.y1, 5450, 6520, profile_id="vastu-planwright-priority")
    assert spot is not None
    credit, centre = spot
    assert 5950 <= centre <= 6020
    assert point_zone_on_edge_in(frame, centre, frame.y1) == "NE"
    assert credit == 1.0


@pytest.mark.parametrize("house_type,width,expected", [("independent", 25, 1), ("twin", 50, 2)])
def test_worktop_survives_assembly_export_and_rename(house_type, width, expected):
    from app.drawing.primitives import counter_box
    from app.services.edits import RenameRoom, apply_edit

    inp = make_input(plot={"width": width, "length": 40, "unit": "ft", "facing": "north"},
                     building={"house_type": house_type, "floors": 1},
                     preferences={"vastu_enabled": True, "vastu_profile": PRIORITY},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "bedroom"}, {"type": "bathroom"},
                                                    {"type": "kitchen", "open_kitchen": True}]}])
    candidate = generate(inp).candidates[0]
    room = candidate.plan.floor(0).rooms[0]
    edited = apply_edit(candidate, RenameRoom(type="rename_room", level=0, room_id=room.id, name="Renamed"))
    for c in (candidate, edited):
        kitchens = [r for r in c.plan.floor(0).rooms if r.open_kitchen]
        assert len(kitchens) == expected
        assert len([a for a in c.vastu.anchors.rooms if a.anchor == "kitchen"]) == expected
        for r in kitchens:
            assert r.counter and counter_box(r, c.plan.plot.footprint)[0] == r.counter.rect
            assert r.clear.intersection_area(r.counter.rect) == pytest.approx(r.counter.rect.area)
            a = next(a for a in c.vastu.anchors.rooms if a.room_id == r.id)
            assert a.counter_zone == a.dominant_zone


def test_compact_fallback_preserves_explicit_minimum_width():
    from app.planning.sizing import compact_rooms
    from app.services.requirements import validate_requirements

    req = make_input(floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                   {"type": "bedroom", "min_width": 12}, {"type": "bathroom"}]}])
    norm = validate_requirements(req).normalized
    compact = compact_rooms(norm)
    bedroom = next(r for r in compact.floors[0].rooms if r.type == "bedroom")
    assert bedroom.spec.min_short_mm == pytest.approx(3657.6)
    assert bedroom.spec.min_long_mm >= bedroom.spec.min_short_mm


def test_a_south_road_twin_plans_each_home_in_its_own_vastu_frame():
    """F-012: identical twins were the first home and its mirror image or repeated copy. On a south road the mirror put
    Home B's kitchen in its south-west corner and the copy put B's windowed rooms against the party wall, so neither home
    kept its kitchen anchor. Home B is now also planned on its own half; its anchors are measured in its own frame."""
    inp = make_input(plot={"width": 50, "length": 44, "unit": "ft", "facing": "south", "road_sides": ["south"]},
                     building={"house_type": "twin", "floors": 1},
                     preferences={"vastu_enabled": True, "vastu_profile": PRIORITY},
                     floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
                                                    {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                                    {"type": "bedroom"}, {"type": "bathroom"}]}])
    out = generate(inp)
    assert out.stats["twin"]["own_frame"] > 0
    best = out.candidates[0]
    assert best.validation.valid and best.plan.generator.family.startswith("twin-units:")
    by_home = {}
    for a in best.vastu.anchors.rooms:
        by_home.setdefault(a.unit, []).append(a.status)
    assert set(by_home) == {"a", "b"}
    assert all("not_met" not in statuses for statuses in by_home.values())  # (each home's kitchen and master in place
    # or a near compromise; before, both homes' kitchens missed)
