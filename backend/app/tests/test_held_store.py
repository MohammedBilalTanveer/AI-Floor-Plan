"""F-022: an option shown whose store or utility room the sizing left far over its target. The same arrangement is
sized again with it held to a usual size, after the options are chosen; the held version takes the option's place only
where the floor and the whole building are no worse (score, Vastu, key placements, no other room oversized), so the
options shown and their order stay as they are."""
from app.planning.generator import STORE_HELD_OVER, STORE_HELD_TO, LayoutGenerator
from app.planning.solver import SizingResult
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings

# 40 x 60 ft, east road, single storey 3BHK with parking, pooja, study and store (Vastu, low strength): its first option
# had a 2.8 x 3.0 m store, nearly three times the 3 m2 asked for
HOUSE = {"plot": {"width": 40, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
         "building": {"floors": 1, "house_type": "independent", "parking": True, "parking_required": False,
                      "lift": False, "stair_type": "internal"},
         "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
                                           {"type": "bedroom", "is_master": True, "attached_bathroom": True},
                                           {"type": "bedroom", "count": 2}, {"type": "bathroom"}, {"type": "pooja"},
                                           {"type": "study"}, {"type": "store"}]}],
         "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "low"},
         "confirmed_assumptions": ["provisional_footprint"]}


def _req():
    v = validate_requirements(RequirementsInput.model_validate(HOUSE))
    assert v.status == "ok"
    return v.normalized


def _stores(c) -> list[float]:
    return [r.rect.w * r.rect.h / 1e6 for f in c.plan.floors for r in f.rooms
            if r.type in ("store", "utility") and not r.id.endswith("_st")]


def test_only_a_store_far_over_its_target_is_sized_again():
    gen = LayoutGenerator(_req(), settings())
    rooms = {r.id: r for f in gen.req.floors for r in f.rooms}
    sid = next(k for k, r in rooms.items() if r.type == "store")
    g = gen.grid
    target = rooms[sid].spec.target_area_m2
    side = lambda m2: round((m2 * 1e6) ** 0.5 / g)  # noqa: E731  (a square cell of about this area)
    assert gen._store_caps(rooms, SizingResult("OPTIMAL", rects={sid: (0, 0, side(2 * target), side(2 * target))})) == {}
    caps = gen._store_caps(rooms, SizingResult("OPTIMAL", rects={sid: (0, 0, side(3.4 * target), side(3.4 * target))}))
    assert caps == {"store": (STORE_HELD_TO * target, None)} and STORE_HELD_TO < STORE_HELD_OVER


def test_the_40x60_east_house_keeps_its_options_and_its_first_has_a_usual_store(monkeypatch):
    req = _req()
    # the same search without the step, for comparison (it is the last thing the house search does)
    monkeypatch.setattr(LayoutGenerator, "_held", lambda self, c, *a: c)
    before = LayoutGenerator(req, settings()).run().candidates
    monkeypatch.undo()
    after = LayoutGenerator(req, settings()).run().candidates
    assert len(after) == len(before) and [c.label for c in after] == [c.label for c in before]
    assert all(c.validation.valid for c in after)
    # (F-026: since the search ranks floors with the linear room-size measure, this house's first option is a better plan,
    # Vastu 84.8 -> 93.6, whose store is already a usual size, so the step may have nothing to cut back; where it does,
    # the first option's store ends a usual size, as it must either way)
    assert all(a <= STORE_HELD_OVER * 3.0 for a in _stores(after[0]))
    assert after[0].vastu.score >= before[0].vastu.score
    assert after[0].score.total >= before[0].score.total
    status = lambda c: {r.anchor: r.status for r in c.vastu.anchors.rooms}  # noqa: E731
    assert status(after[0]) == status(before[0])
