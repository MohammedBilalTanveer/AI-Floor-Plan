"""Twin houses whose two homes differ (Scenario C: a 2BHK beside a 1BHK). Each home is its own program, planned on its
own share of the frontage against one party wall, with its own entrance from the road; nothing joins the two homes,
Vastu is graded per home, and the legacy one-program twins (mirrored / repeated) are unchanged."""
from collections import Counter

import pytest

from app.core.errors import AppError
from app.domain.footprint import unit_of
from app.schemas.requirements import RequirementsInput
from app.services.edits import MoveWall, SwapRooms, apply_edit
from app.services.requirements import MIN_TWIN_HOME_WIDTH_MM, validate_requirements

from .conftest import generate, make_input

BHK2 = [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2},
                                {"type": "bathroom", "count": 2}]}]
BHK1 = [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]}]
PLOT = {"width": 50, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]}
PRIORITY = {"vastu_enabled": True, "vastu_profile": "vastu-planwright-priority"}


def twin(units, plot=PLOT, **kw):
    return make_input(plot=plot, building={"house_type": "twin", "floors": 1}, units=units, preferences=PRIORITY, **kw)


@pytest.fixture(scope="module")
def planned():
    inp = twin([{"id": "a", "floors": BHK2}, {"id": "b", "floors": BHK1}])
    v = validate_requirements(inp)
    assert v.status == "ok", (v.findings, v.questions)
    out = generate(inp)
    assert out.candidates, out.infeasibility
    return v.normalized, out


def homes(plan, level=0):
    fl = plan.floor(level)
    by: dict[str, Counter] = {}
    for r in fl.rooms:
        by.setdefault(unit_of(r.unit), Counter())[r.type] += 1
    return by


# ------------------------------------------------------------------------------------------------ the brief
def test_each_home_is_normalized_as_its_own_program(planned):
    norm, _ = planned
    assert [u.id for u in norm.units] == ["a", "b"] and [u.label for u in norm.units] == ["Home A", "Home B"]
    beds = {u.id: sum(r.type == "bedroom" for f in u.floors for r in f.rooms) for u in norm.units}
    assert beds == {"a": 2, "b": 1}
    masters = {u.id: [r.id for f in u.floors for r in f.rooms if r.is_master] for u in norm.units}
    assert all(len(m) == 1 for m in masters.values())  # each home has its own master bedroom
    twin_note = next(a.message for a in norm.assumptions if a.id == "twin")
    assert "Home A: 2 bedrooms, 2 bathrooms" in twin_note and "Home B: 1 bedroom, 1 bathroom" in twin_note


def test_a_brief_without_separate_homes_keeps_its_fingerprint():
    v = validate_requirements(make_input(plot=PLOT, building={"house_type": "twin", "floors": 1}))
    n = v.normalized
    assert n.units == []
    import hashlib  # the fingerprint as it was computed before homes could differ
    old = hashlib.sha256(n.model_dump_json(exclude={"provenance", "assumptions", "units"}).encode()).hexdigest()[:16]
    assert n.fingerprint() == old


def test_two_homes_alike_are_the_legacy_twin():
    v = validate_requirements(twin([{"id": "a", "floors": BHK1}, {"id": "b", "floors": BHK1}]))
    assert v.status == "ok" and v.normalized.units == []
    assert any(a.id == "twin_same_rooms" for a in v.assumptions)


@pytest.mark.parametrize("units,said", [
    ([{"id": "a", "floors": BHK2}], "two homes"),
    ([{"id": "a", "floors": BHK2}, {"id": "a", "floors": BHK1}], "two homes"),
    ([{"id": "a", "floors": BHK2, "share_pct": 60}, {"id": "b", "floors": BHK1, "share_pct": 50}], "add up to 110%"),
])
def test_malformed_homes_are_refused(units, said):
    v = validate_requirements(twin(units))
    assert v.status == "invalid" and any(said in f.message for f in v.findings)


def test_a_share_too_narrow_for_a_home_is_said_before_planning():
    v = validate_requirements(twin([{"id": "a", "floors": BHK2, "share_pct": 75}, {"id": "b", "floors": BHK1}],
                                   plot={**PLOT, "width": 40}))
    assert v.status == "invalid"
    msg = next(f.message for f in v.findings if f.code == "FOOTPRINT_TOO_SMALL")
    assert msg.startswith("Home B would be only") and "25%" in msg


def test_a_home_missing_its_rooms_is_asked_about_by_name():
    v = validate_requirements(twin([{"id": "a", "floors": BHK2}, {"id": "b", "floors": []}]))
    assert v.status == "needs_clarification"
    q = [q for q in v.questions if q.field.startswith("units.1.")]
    assert q and all(x.question.startswith("Home B: ") for x in q)


def test_separate_homes_on_a_house_that_is_not_a_twin_are_ignored_and_said():
    inp = make_input(units=[{"id": "a", "floors": BHK2}, {"id": "b", "floors": BHK1}])
    v = validate_requirements(inp)
    assert v.status == "ok" and v.normalized.units == []
    assert any("twin houses only" in f.message for f in v.findings)


def test_the_homes_survive_a_save_and_reload_of_the_brief():
    inp = twin([{"id": "a", "label": "Owner", "floors": BHK2, "share_pct": 55}, {"id": "b", "floors": BHK1}])
    again = RequirementsInput.model_validate_json(inp.model_dump_json())
    assert again == inp and again.units[0].label == "Owner" and again.units[0].share_pct == 55


# ------------------------------------------------------------------------------------------------ the plan
def test_each_home_gets_exactly_its_own_rooms(planned):
    _, out = planned
    for c in out.candidates:
        h = homes(c.plan)
        assert {k: (v["bedroom"], v["bathroom"], v["kitchen"], v["living"]) for k, v in h.items()} == \
            {"a": (2, 2, 1, 1), "b": (1, 1, 1, 1)}
        assert all(r.id.startswith(unit_of(r.unit) + "_") for r in c.plan.floor(0).rooms)
        assert all(r.name.endswith(f"({unit_of(r.unit).upper()})") for r in c.plan.floor(0).rooms)


def test_nothing_joins_the_two_homes_and_one_party_wall_divides_them(planned):
    _, out = planned
    for c in out.candidates:
        fl = c.plan.floor(0)
        unit = {r.id: unit_of(r.unit) for r in fl.rooms}
        for o in fl.openings:
            assert len({unit[r] for r in o.rooms if r in unit}) == 1, o
        party = [w for w in fl.walls if w.kind == "party"]
        assert party and all({unit.get(r) for r in w.rooms} == {"a", "b"} for w in party)
        assert not any(o.wall_id in {w.id for w in party} for o in fl.openings)


def test_each_home_has_its_own_entrance_from_the_road_and_its_own_master(planned):
    _, out = planned
    for c in out.candidates:
        fl = c.plan.floor(0)
        unit = {r.id: unit_of(r.unit) for r in fl.rooms}
        mains = Counter(unit[o.rooms[0]] for o in fl.openings if o.kind == "main_door")
        assert mains == {"a": 1, "b": 1}
        masters = Counter(unit_of(r.unit) for r in fl.rooms if r.is_master)
        assert masters == {"a": 1, "b": 1}


def test_vastu_anchors_are_graded_per_home_in_its_own_frame(planned):
    _, out = planned
    best = out.candidates[0]
    rooms = best.vastu.anchors.rooms
    assert {(a.unit, a.anchor) for a in rooms} >= {("a", "kitchen"), ("b", "kitchen"), ("a", "master_bedroom"),
                                                   ("b", "master_bedroom")}
    frames = {f["unit"]: f for f in best.vastu.frames}
    assert {"a", "b"} <= set(frames) and frames["a"]["x"] != frames["b"]["x"]


def test_both_sides_and_both_splits_are_searched(planned):
    _, out = planned
    tried = out.stats["twin"]["configs"]
    assert {c["home_a_side"] for c in tried} == {"left", "right"}
    assert len({c["home_a_width_mm"] for c in tried}) == 2  # in proportion to the rooms, and even
    assert out.stats["twin"]["valid"] >= len(out.candidates)


def test_an_edit_never_moves_the_other_home(planned):
    _, out = planned
    c = out.candidates[0]
    fl = c.plan.floor(0)
    a_room = next(r for r in fl.rooms if unit_of(r.unit) == "a" and r.type == "bedroom")
    b_room = next(r for r in fl.rooms if unit_of(r.unit) == "b" and r.type == "bedroom")
    with pytest.raises(AppError) as e:
        apply_edit(c, SwapRooms(type="swap_rooms", level=0, room_a=a_room.id, room_b=b_room.id))
    assert "two different homes" in e.value.message
    party = next(w for w in fl.walls if w.kind == "party")
    room = fl.room(party.rooms[0]).rect
    if party.orientation == "v":  # the room's side on the party wall
        side = "east" if abs(room.x1 - party.line) < abs(room.x - party.line) else "west"
    else:
        side = "north" if abs(room.y1 - party.line) < abs(room.y - party.line) else "south"
    with pytest.raises(AppError) as e:
        apply_edit(c, MoveWall(type="move_wall", level=0, room_id=party.rooms[0], side=side, delta_mm=300))
    assert e.value.code.value == "EDIT_REJECTED"


def test_a_twin_of_different_homes_completes_as_a_job():
    """Full-coverage campaign F-001: twin homes with different programs keep their statistics under "twin" (no
    "floors"), and the job's completed-log line read stats["floors"]: the plans were saved, then the job was marked
    failed with INTERNAL_ERROR. The log line now reads every shape."""
    from app.services.jobs import stats_summary

    assert stats_summary({"twin": {"programs": "different", "configs": [], "valid": 3}}) == {
        "twin": {"programs": "different", "configs": [], "valid": 3}}
    assert stats_summary({"floors": {0: {"valid_floor_layouts": 7}}}) == {0: 7}
    assert stats_summary({}) == {}
