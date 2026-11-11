"""Upper floors cut round the staircase the ground floor fixed, and strict Vastu breaks weighed by how much they matter
(a 30 x 50 ft north duplex led with its master bedroom in the north-west, one 'break', over a plan with the master
bedroom in the south-west and two attached baths reaching into that corner)."""
from __future__ import annotations

import pytest

from app.planning.around_core import FAMILY, around_core
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings


def _duplex(facing: str):
    from scripts import vastu_bench as VB

    return validate_requirements(RequirementsInput.model_validate(VB.request("30x50 G+1 duplex+park", facing))).normalized


def test_an_upper_floor_is_cut_round_a_staircase_in_the_middle_of_a_wall():
    n = _duplex("west")
    gen = LayoutGenerator(n, settings())
    upper = [r for f in n.floors if f.level == 1 for r in f.rooms]
    cell = (126, 243, 162, 93)  # the middle of the south wall, as a ground floor fixed it
    variants = around_core(upper, 1, cell, gen.W, gen.D, gen.grid, gen.wall)
    assert variants and all(v.family == FAMILY and v.alternative for v in variants)
    stair = next(r.id for r in upper if r.type == "staircase")
    assert all(gen._pinned_mismatch(v.tree, {stair: cell}) is None for v in variants)
    # a floor with a lift (its core is more than the staircase) is left to the usual families
    assert around_core(upper, 0, cell, gen.W, gen.D, gen.grid, gen.wall) == []


@pytest.mark.parametrize("facing", ["north", "west"])
def test_the_master_bedroom_in_the_wrong_quarter_outweighs_two_toilet_corners(facing):
    out = LayoutGenerator(_duplex(facing), settings(generation_workers=2)).run()
    c = out.candidates[0]
    assert c.validation.valid
    # was 77.4 (north) and 54.1 (west): the plans with the fewest breaks led, however much each break mattered
    assert c.vastu.score >= {"north": 80, "west": 58}[facing], c.vastu.score
    stair = next(o for o in c.vastu.outcomes if o.rule_id == "V-STAIR")
    assert stair.actual_zone != "NE"
