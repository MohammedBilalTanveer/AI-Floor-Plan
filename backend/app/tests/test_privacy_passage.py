"""A compact home's bedroom may open off its hall: a passage built only to avoid that is wasted floor.

Regression for a reported 30 x 40 ft north-facing G+2 house with a lift and one bedroom per floor. Every floor could
open the bedroom and the kitchen straight off the living room; the generator found that layout (with better Vastu) but
ranked a plan with a 5 m^2 passage on two floors first, because the privacy score charged the same trade-off once for
every floor."""
from __future__ import annotations

import pytest

from app.planning.scoring import SOLE_BEDROOM_PENALTY, privacy
from app.tests.conftest import generate, make_input

ONE_BED = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "attached_bathroom": True}]


@pytest.fixture(scope="module")
def stacked():
    inp = make_input(plot={"width": 30, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]},
                     building={"floors": 3, "house_type": "independent", "lift": True, "stair_type": "internal"},
                     floors=[{"level": i, "rooms": ONE_BED} for i in range(3)],
                     preferences={"vastu_enabled": True, "vastu_profile": "vastu-common", "vastu_strength": "high",
                                  "ventilation_priority": "high", "circulation_priority": "high",
                                  "privacy_priority": "high"})
    return generate(inp)


def test_one_bedroom_floors_lead_without_a_passage(stacked):
    lead = stacked.candidates[0]
    for fl in lead.plan.floors:
        assert not [r for r in fl.rooms if r.type == "passage"], fl.name
        types = {r.id: r.type for r in fl.rooms}
        off_living = {types[o] for e in fl.access for o in (e.a, e.b) if types.get(e.a) == "living" or types.get(e.b) == "living"}
        assert {"bedroom", "kitchen"} <= off_living, fl.name


def test_the_passage_plan_is_still_offered(stacked):
    """The passage layout is not discarded: it stays an option for whoever prefers the bedroom off a passage."""
    assert any(r.type == "passage" for c in stacked.candidates[1:] for f in c.plan.floors for r in f.rooms)


def test_privacy_is_graded_per_floor_not_summed(stacked):
    plan = next(c.plan for c in stacked.candidates if all(
        not any(r.type == "passage" for r in f.rooms) for f in c.plan.floors))
    one = plan.model_copy(update={"floors": plan.floors[:1]})
    score_one, _ = privacy(one)
    score_all, _ = privacy(plan)
    assert score_one == pytest.approx(100 - SOLE_BEDROOM_PENALTY)
    assert score_all == pytest.approx(score_one)  # the same trade-off on three floors is not three times worse


def test_a_bedroom_among_several_off_the_hall_still_costs_full(stacked):
    plan = stacked.candidates[0].plan
    fl = plan.floors[0]
    bed = next(r for r in fl.rooms if r.type == "bedroom")
    twin = bed.model_copy(update={"id": bed.id + "_b"})
    edge = next(e for e in fl.access if bed.id in (e.a, e.b))
    more = fl.model_copy(update={"rooms": [*fl.rooms, twin],
                                 "access": [*fl.access, edge.model_copy(update={"a": twin.id, "b": edge.b if edge.a == bed.id else edge.a})]})
    score, text = privacy(plan.model_copy(update={"floors": [more]}))
    assert score == pytest.approx(60.0)  # two bedrooms on the hall, 20 each
    assert "a bedroom opens directly off the living room" in text


def test_plans_that_differ_only_in_exact_anchor_deviation_are_both_options(stacked):
    """Grouping options by the anchors' exact (decimal) deviation left one plan in the top group; the better plan of the
    old code dropped out and a far weaker one filled the second slot. The deviation only orders plans in a group."""
    from app.planning.selection import select_final, selection_tier

    a = stacked.candidates[0].model_copy(deep=True)
    b = stacked.candidates[0].model_copy(deep=True)
    b.plan = b.plan.model_copy(update={"id": "other"})
    b.plan.floors[0].rooms[0].rect = b.plan.floors[0].rooms[0].rect.model_copy(update={"w": b.plan.floors[0].rooms[0].rect.w - 1})
    for c in (a, b):  # (this house is graded with vastu-common; rank these two anchor-first)
        c.vastu.anchors.ranking_active = True
    a.vastu.anchors.deviation_cost, b.vastu.anchors.deviation_cost = 1.25, 1.75
    b.score.total = a.score.total + 3  # better overall, a little further from the anchors' targets
    assert selection_tier(a) == selection_tier(b)
    picked = select_final([a, b], 3)
    assert {id(c) for c in picked if c.group == "main"} == {id(a), id(b)}


def test_a_flat_planned_alone_is_not_ranked_on_its_flaws(stacked):
    """An apartment plans each flat on its own first. Alone, a flat's entry hall can read as excess passage that the
    finished building does not have; ranking flats on that flaw dropped the flat with the south-east kitchen and the
    building's lead fell from Vastu 62.0 to 25.4. Flats are judged on the finished building instead."""
    from app.domain.footprint import Entrance, FootprintSpec
    from app.domain.metrics import Deficiency
    from app.planning.selection import flaw_tier

    c = stacked.candidates[0].model_copy(deep=True)
    c.vastu.anchors.ranking_active = True
    c.metrics.deficiencies = [*c.metrics.deficiencies,
                              Deficiency(code="CIRCULATION_EXCESS", severity="major", message="29% passages", level=0)]
    assert flaw_tier(c) == len(c.metrics.major) >= 1  # a house: its flaws rank it
    c.plan.plot = c.plan.plot.model_copy(update={"context": FootprintSpec(sides={"south": "corridor"},
                                                                          entrances=[Entrance(direction="south")])})
    assert flaw_tier(c) == 0  # one flat of a building: judged once it is joined to the corridor
