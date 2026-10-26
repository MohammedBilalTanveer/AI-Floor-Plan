"""Generation + independent validation. Every returned candidate must pass all hard
constraints; mutated plans must fail with the right codes."""
from hypothesis import HealthCheck, given, settings
from hypothesis import strategies as st

from app.domain.geometry import Rect
from app.planning.tree import Leaf, Split, canonical_signature, mirror, potential_adjacencies, touching
from app.validation.validator import validate_plan

from .conftest import generate, make_input


def fail_codes(report):
    return {f.code for f in report.findings if f.severity == "fail"}


# ---------------------------------------------------------------- tree


def test_tree_touching_and_adjacency():
    t = Split("v", (Split("u", (Leaf("a"), Leaf("b"))), Leaf("c")))
    tc = touching(t)
    assert tc["a"] == {"front", "left"} and tc["b"] == {"front", "right"}
    assert tc["c"] == {"rear", "left", "right"}
    pairs = {(p.a, p.b, p.line) for p in potential_adjacencies(t)}
    assert ("a", "b", "v") in pairs and ("a", "c", "h") in pairs and ("b", "c", "h") in pairs
    assert canonical_signature(t) == canonical_signature(mirror(t))


# ---------------------------------------------------------------- generation


def test_single_floor_candidates_are_valid(single_floor_outcome):
    out = single_floor_outcome
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        rep = validate_plan(c.plan, c.plan.required_rooms)
        assert rep.valid, fail_codes(rep)
        fl = c.plan.floors[0]
        assert any(o.kind == "main_door" for o in fl.openings)
        fp = c.plan.plot.footprint
        assert abs(sum(r.rect.area for r in fl.rooms) - fp.area) < 1.0  # exact tiling
    scores = [c.score.total for c in out.candidates]
    assert scores == sorted(scores, reverse=True)
    assert [c.rank for c in out.candidates] == list(range(1, len(out.candidates) + 1))


def test_generation_is_deterministic(single_floor_outcome):
    again = generate(make_input())
    a = [(c.plan.generator.tree_signatures, c.plan.generator.mirrored, c.score.total) for c in single_floor_outcome.candidates]
    b = [(c.plan.generator.tree_signatures, c.plan.generator.mirrored, c.score.total) for c in again.candidates]
    assert a == b


def test_two_floor_stair_alignment(two_floor_outcome):
    out = two_floor_outcome
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        assert len(c.plan.floors) == 2
        s0 = next(r for r in c.plan.floors[0].rooms if r.type == "staircase").rect
        s1 = next(r for r in c.plan.floors[1].rooms if r.type == "staircase").rect
        assert s0 == s1
        assert validate_plan(c.plan, c.plan.required_rooms).valid


def test_g_plus_two_with_a_flat_on_each_upper_floor():
    """Regression: upper floors with a living room + kitchen used to find no layout at all."""
    flat = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "attached_bathroom": True, "is_master": True},
            {"type": "bedroom", "attached_bathroom": True}]
    out = generate(make_input(
        plot={"width": 30, "length": 40, "unit": "ft", "facing": "north"},
        building={"floors": 3, "parking": True, "parking_required": True},
        floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]},
                {"level": 1, "rooms": flat}, {"level": 2, "rooms": flat}]), max_candidates=2)
    assert out.candidates, out.infeasibility
    for c in out.candidates:
        assert validate_plan(c.plan, c.plan.required_rooms).valid
        stairs = [next(r for r in f.rooms if r.type == "staircase").rect for f in c.plan.floors]
        assert len(stairs) == 3 and stairs[0] == stairs[1] == stairs[2]
        for f in c.plan.floors[1:]:
            assert {"living", "kitchen"} <= {r.type for r in f.rooms}
        assert any(r.type == "parking" for r in c.plan.floors[0].rooms)


def test_every_facing_gets_road_side_entrance():
    for facing in ("north", "south", "west"):
        out = generate(make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": facing}))
        assert out.candidates, facing
        c = out.candidates[0]
        fl = c.plan.floors[0]
        door = next(o for o in fl.openings if o.kind == "main_door")
        wall = next(w for w in fl.walls if w.id == door.wall_id)
        assert wall.exterior_direction == facing


def test_metric_plot_with_setbacks():
    out = generate(make_input(plot={"width": 12, "length": 15, "unit": "m", "facing": "north", "setbacks_known": True,
                                    "setbacks": {"front": 2, "rear": 1.5, "left": 1, "right": 1}}))
    assert out.candidates
    plan = out.candidates[0].plan
    fp = plan.plot.footprint
    assert abs(fp.w - 10000) < 1 and abs(fp.h - 11500) < 1
    for r in plan.floors[0].rooms:
        assert fp.contains(r.rect)


def test_infeasible_program_returns_report():
    out = generate(make_input(plot={"width": 16, "length": 20, "unit": "ft", "facing": "east"},
                              floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                                             {"type": "bedroom", "count": 3}, {"type": "bathroom", "count": 3},
                                                             {"type": "study"}]}]))
    assert not out.candidates
    rep = out.infeasibility
    assert rep["code"] == "NO_FEASIBLE_LAYOUT" and rep["suggestions"] and rep["per_floor"]


def test_optional_parking_dropped_when_it_cannot_fit():
    out = generate(make_input(plot={"width": 24, "length": 36, "unit": "ft", "facing": "east"},
                              building={"floors": 1, "parking": True, "parking_required": False},
                              floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "dining"},
                                                             {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 2}]}]))
    if out.candidates and not any(r.type == "parking" for r in out.candidates[0].plan.floors[0].rooms):
        assert any("Parking" in d for d in out.dropped_rooms)


@settings(max_examples=6, deadline=None, suppress_health_check=[HealthCheck.too_slow])
@given(st.integers(28, 45), st.integers(36, 60), st.sampled_from(["north", "south", "east", "west"]),
       st.integers(1, 3))
def test_property_any_returned_candidate_is_valid(w, l, facing, beds):
    out = generate(make_input(plot={"width": w, "length": l, "unit": "ft", "facing": facing},
                              floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                                             {"type": "bedroom", "count": beds},
                                                             {"type": "bathroom", "count": 1}]}]),
                   max_layout_trees=60)
    for c in out.candidates:
        assert validate_plan(c.plan, c.plan.required_rooms).valid
    if not out.candidates:
        assert out.infeasibility is not None


# ---------------------------------------------------------------- validator mutations


def _mutate_room(plan, room_id, rect):
    p = plan.model_copy(deep=True)
    fl = p.floors[0]
    for r in fl.rooms:
        if r.id == room_id:
            r.rect = rect
            r.clear = rect
    return p


def test_overlap_and_outside_rejected(single_floor_outcome):
    plan = single_floor_outcome.candidates[0].plan
    rooms = plan.floors[0].rooms
    a, b = rooms[0], rooms[1]
    bad = _mutate_room(plan, a.id, Rect(x=b.rect.x, y=b.rect.y, w=a.rect.w, h=a.rect.h))
    assert "GEOMETRY_OVERLAP" in fail_codes(validate_plan(bad))
    fp = plan.plot.footprint
    bad = _mutate_room(plan, a.id, Rect(x=fp.x1 - 100, y=fp.y, w=a.rect.w, h=a.rect.h))
    assert "ROOM_OUTSIDE_FOOTPRINT" in fail_codes(validate_plan(bad))


def test_min_dimension_rejected(single_floor_outcome):
    plan = single_floor_outcome.candidates[0].plan.model_copy(deep=True)
    bed = next(r for r in plan.floors[0].rooms if r.type == "bedroom")
    bed.clear = Rect(x=bed.clear.x, y=bed.clear.y, w=1500, h=bed.clear.h)
    bed.clear_area_m2 = bed.clear.area / 1e6
    assert "MIN_DIMENSION" in fail_codes(validate_plan(plan))


def test_opening_off_wall_rejected(single_floor_outcome):
    plan = single_floor_outcome.candidates[0].plan.model_copy(deep=True)
    op = next(o for o in plan.floors[0].openings if o.kind == "door")
    op.center = (op.center[0] + 50000, op.center[1] + 50000)
    assert "OPENING_INVALID" in fail_codes(validate_plan(plan))


def test_unreachable_room_rejected(single_floor_outcome):
    plan = single_floor_outcome.candidates[0].plan.model_copy(deep=True)
    fl = plan.floors[0]
    bed = next(r for r in fl.rooms if r.type == "bedroom")
    fl.access = [e for e in fl.access if bed.id not in (e.a, e.b)]
    assert "ROOM_UNREACHABLE" in fail_codes(validate_plan(plan))


def test_misaligned_stair_rejected(two_floor_outcome):
    plan = two_floor_outcome.candidates[0].plan.model_copy(deep=True)
    st_ = next(r for r in plan.floors[1].rooms if r.type == "staircase")
    st_.rect = Rect(x=st_.rect.x + 300, y=st_.rect.y, w=st_.rect.w, h=st_.rect.h)
    assert "MULTI_FLOOR_ALIGNMENT_FAILED" in fail_codes(validate_plan(plan))


def test_professional_items_always_unverified(single_floor_outcome):
    rep = single_floor_outcome.candidates[0].validation
    unverified = {f.code for f in rep.findings if f.severity == "unverified"}
    assert {"STRUCTURE_UNVERIFIED", "BYELAWS_UNVERIFIED", "FOOTPRINT_PROVISIONAL"} <= unverified


# ---------------------------------------------------------------- vastu


def test_vastu_reported_individually_and_never_overrides_validity(single_floor_outcome):
    for c in single_floor_outcome.candidates:
        assert c.validation.valid
        assert c.vastu.enabled and c.vastu.outcomes
        assert all(o.outcome in ("met", "partly_met", "not_met", "not_evaluated") for o in c.vastu.outcomes)
        assert {o.rule_id for o in c.vastu.outcomes} >= {"V-ENTRANCE", "V-KITCHEN", "V-MASTER"}
        assert any(comp.key == "vastu" for comp in c.score.components)


def test_vastu_disabled_has_no_component():
    out = generate(make_input(preferences={"vastu_enabled": False}))
    c = out.candidates[0]
    assert not c.vastu.enabled and not c.vastu.outcomes
    assert all(comp.key != "vastu" for comp in c.score.components)


def test_plans_carry_the_heights_every_view_uses(two_floor_outcome):
    """The 3D model and its export read storey, slab, door and plinth heights from the plan, never their own."""
    plan = two_floor_outcome.candidates[0].plan
    w = plan.model_dump(mode="json")["wall_spec"]
    assert {k: w[k] for k in ("floor_to_floor_mm", "slab_mm", "door_head_mm", "plinth_mm")} == {
        "floor_to_floor_mm": 3000.0, "slab_mm": 150.0, "door_head_mm": 2100.0, "plinth_mm": 450.0}
    doors = [o for f in plan.floors for o in f.openings if o.kind in ("door", "main_door")]
    windows = [o for f in plan.floors for o in f.openings if o.kind == "window"]
    assert all(o.head_mm == w["door_head_mm"] for o in doors)
    assert all(0 < o.sill_mm < o.head_mm <= w["floor_to_floor_mm"] - w["slab_mm"] for o in windows)
