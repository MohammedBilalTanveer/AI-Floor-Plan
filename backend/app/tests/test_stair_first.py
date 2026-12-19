"""Stair-first search (generator._stair_first): staircase cells chosen for Vastu, each fixed on every floor of a
multi-storey house, added on top of the ground-first stacks."""
from __future__ import annotations

import pytest

import app.planning.generator as G
from app.domain.geometry import Rect
from app.domain.orientation import zone_area_shares_in
from app.rules.vastu import grading, load_profile, room_credit
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts import vastu_bench as VB

DUPLEX = "30x50 G+1 duplex+park"


def _norm(name: str, facing: str):
    # (vastu-common: the profile the staircase-first search was measured with)
    return validate_requirements(RequirementsInput.model_validate(VB.request(name, facing, "vastu-common"))).normalized


def _rule():
    prof = load_profile("vastu-common")
    return prof, next(r for r in prof["rules"] if r["applies_to"] == "staircase")


def test_candidate_cells_avoid_ne_and_centre():
    norm = _norm(DUPLEX, "north")
    gen = G.LayoutGenerator(norm, settings())
    stair = next(r for f in norm.floors if f.level == 0 for r in f.rooms if r.type == "staircase")
    cells = gen._stair_cells(stair, 60)
    assert len(cells) >= 8
    prof, rule = _rule()
    credits = []
    for x, y, w, h in cells:
        g = gen.grid
        assert 0 <= x and 0 <= y and x + w <= gen.W and y + h <= gen.D
        # the well meets at least one footprint side
        assert x == 0 or y == 0 or x + w == gen.W or y + h == gen.D
        rect = gen.frame.to_world_rect(Rect(x=gen.u0 + x * g, y=gen.v0 + y * g, w=w * g, h=h * g))
        shares = zone_area_shares_in(rect, gen.plot.footprint)
        assert max(shares, key=shares.get) not in rule["avoid"]
        credits.append(room_credit(rect, gen.plot.footprint, rule["preferred"], rule["acceptable"], grading(prof),
                                   rule["avoid"])[0])
    # best Vastu first
    assert all(round(a, 3) >= round(b, 3) for a, b in zip(credits, credits[1:]))


def test_cells_are_big_enough_for_the_well():
    norm = _norm(DUPLEX, "south")
    gen = G.LayoutGenerator(norm, settings())
    stair = next(r for f in norm.floors if f.level == 0 for r in f.rooms if r.type == "staircase")
    for x, y, w, h in gen._stair_cells(stair, 60):
        clear_w, clear_h = w * gen.grid - 2 * gen.wall.interior_mm, h * gen.grid - 2 * gen.wall.interior_mm
        assert min(clear_w, clear_h) >= stair.spec.min_short_mm
        assert max(clear_w, clear_h) >= stair.spec.min_long_mm


def test_duplex_south_stair_in_preferred_zone():
    # the ground-first search put the staircase in the north-east on this brief (Vastu 65.8); stair first moves it
    norm = _norm(DUPLEX, "south")
    out = G.LayoutGenerator(norm, settings(generation_workers=2)).run()
    assert out.candidates
    first = out.candidates[0]
    stair = [o for o in first.vastu.outcomes if o.rule_id == "V-STAIR"]
    assert stair and all(o.outcome in ("met", "partly_met") for o in stair)
    assert first.vastu.score >= 72.0


def test_single_floor_never_runs_the_stage(monkeypatch):
    calls = []
    monkeypatch.setattr(G.LayoutGenerator, "_stair_first", lambda *a, **k: calls.append(1) or [])
    norm = _norm("30x40 G 2BHK", "east")
    out = G.LayoutGenerator(norm, settings()).run()
    assert out.candidates and not calls


def test_stage_never_lowers_the_first_option(monkeypatch):
    # west: the staircase is already fine, so the stage finds nothing better and the first option is what it was
    norm = _norm(DUPLEX, "west")
    on = G.LayoutGenerator(norm, settings()).run().candidates[0]
    monkeypatch.setattr(G, "STAIR_FIRST_ENABLED", False)
    off = G.LayoutGenerator(norm, settings()).run().candidates[0]
    assert (on.vastu.score, round(on.score.total, 1)) == (off.vastu.score, round(off.score.total, 1))
