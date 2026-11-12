"""Door pairs: a toilet door prefers a passage or lobby, then the living room, and only last the dining area."""
from __future__ import annotations

from app.domain.catalog import access_from
from app.domain.geometry import Rect
from app.domain.plan import Opening, WallSegment
from app.tests.test_layout_quality import plan_of, room
from app.validation.validator import validate_floor


def test_bath_prefers_living_over_dining():
    order = access_from("bathroom", "f0_bath1")
    assert order.index("living") < order.index("dining")
    assert order[:2] == ("passage", "lobby")
    assert "dining" in order  # never removed: a small plot's common bath may have no other neighbour


# ---------------------------------------------------------------- integration (generates a plan: about 20 s)
def test_west_30x45_bath_enters_the_dining_only_when_nothing_better_touches_it():
    # What the generator does today on this brief: the first option is the best-Vastu plan, and its common bath sits
    # between the second bedroom, the kitchen and the dining area. A bath cannot be entered from a bedroom or the
    # kitchen, so the dining is its only way in: the preference order cannot avoid it. The test therefore asserts the
    # plan is valid and that no bath enters from the dining while a more preferred hall touches it.
    from scripts import vastu_bench as VB

    from app.domain.catalog import access_from
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements
    from app.tests.conftest import settings

    norm = validate_requirements(RequirementsInput.model_validate(VB.request("30x45 G 2BHK+dining+park", "west"))).normalized
    out = LayoutGenerator(norm, settings()).run()
    plan = out.candidates[0].plan
    assert out.candidates[0].validation.valid
    order = access_from("bathroom", "x")
    for fl in plan.floors:
        types = {r.id: r.type for r in fl.rooms}
        touching: dict[str, set[str]] = {}
        for w in fl.walls:
            if len(w.rooms) == 2:
                a, b = w.rooms
                touching.setdefault(a, set()).add(types[b])
                touching.setdefault(b, set()).add(types[a])
        for e in fl.access:
            bath, other = (e.a, e.b) if types[e.a] == "bathroom" else (e.b, e.a)
            if types[bath] != "bathroom" or types[other] != "dining":
                continue
            better = [t for t in order[:order.index("dining")] if t in touching.get(bath, set())]
            assert not better, f"{bath} enters from the dining although a {better[0]} touches it"


# ---------------------------------------------------------------- toilet and kitchen doors facing each other
def _hall_with_doors(bath_y: float, kitchen_y: float):
    rooms = [room("B", "bathroom", 0, 0, 2000, 3000), room("P", "passage", 2000, 0, 1200, 6000),
             room("K", "kitchen", 3200, 0, 3000, 3000)]
    plan = plan_of(rooms, [("P", "B"), ("P", "K")], entrance="P")
    fl = plan.floors[0]
    for i, (wx, other, y) in enumerate(((2000, "B", bath_y), (3200, "K", kitchen_y))):
        fl.walls.append(WallSegment(id=f"w{i}", kind="interior", orientation="v", line=wx, start=0, end=3000, thickness=100,
                                    rect=Rect(x=wx - 50, y=0, w=100, h=3000), rooms=["P", other]))
        fl.openings.append(Opening(id=f"d{i}", kind="door", wall_id=f"w{i}", orientation="v", rooms=["P", other],
                                   center=(wx, y), width=800, swing_room=other))
    return [x for x in validate_floor(plan, fl, 1) if x.code == "TOILET_FACES_KITCHEN"]


def test_toilet_door_facing_the_kitchen_door_is_a_warning():
    found = _hall_with_doors(1000, 1800)
    assert [x.severity for x in found] == ["warning"]  # a preference, never a failure


def test_toilet_door_well_away_from_the_kitchen_door_is_not_flagged():
    assert _hall_with_doors(500, 2600) == []
