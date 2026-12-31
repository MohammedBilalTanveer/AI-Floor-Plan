"""The geometry-aware Vastu-zone family (planning/zone_assign.py): rooms assigned to zones by a small CP-SAT model that
knows how wide and deep each band and cell can be, then turned into row and column arrangements."""
from __future__ import annotations

import pytest

import app.planning.generator as G
import app.planning.topology as T
import app.planning.zone_assign as Z
from app.planning.tree import leaves
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts import vastu_bench as VB


def _gen(name: str, facing: str):
    norm = validate_requirements(RequirementsInput.model_validate(VB.request(name, facing))).normalized
    gen = G.LayoutGenerator(norm, settings())
    rooms = [f for f in norm.floors if f.level == 0][0].rooms
    rooms = [r for r in rooms if r.type != "parking" or r.spec.required]
    seeds = (gen.frame.world_direction("front"), gen.frame.world_direction("left"), "vastu-common")
    return gen, rooms, seeds


@pytest.fixture(scope="module")
def west():
    return _gen("30x40 G 2BHK", "west")


@pytest.fixture(scope="module")
def west_assignments(west):
    gen, rooms, seeds = west
    entry = T.entrance_room(rooms)
    items, ctx = Z.build_items(rooms, 0, gen.wall, seeds, entry.id)
    out = {axis: Z.assign(items, ctx, gen.wfp, gen.dfp, gen.wall, axis) for axis in ("rows", "cols")}
    return items, out


def test_assignment_respects_capacity(west, west_assignments):
    gen, _rooms, _seeds = west
    items, by_axis = west_assignments
    by_key = {it.key: it for it in items}
    assert by_axis["rows"]  # (a 24 ft plot has no valid column arrangement of these rooms: three columns are too narrow)
    for axis, assignments in by_axis.items():
        for a in assignments:
            assert sum(a.thickness) == round(gen.dfp if axis == "rows" else gen.wfp) // 100 * 100
            stacks: dict[tuple, list] = {}
            for key, cell in a.cells.items():
                stacks.setdefault(cell, []).append(key)
            for (b, k), keys in stacks.items():
                depths = 0
                for key in keys:
                    w, d = a.placed[key]
                    if axis == "rows":
                        assert a.lengths[b][k] >= w, (axis, key)  # the cell is as wide as the room needs
                        depths += d
                    else:
                        assert a.thickness[b] >= w and a.lengths[b][k] >= d, (axis, key)
                if axis == "rows":
                    assert a.thickness[b] >= depths  # the stack fits the row's depth
                else:
                    assert len(keys) == 1
            assert set(a.cells) >= {it.key for it in items if not it.optional}
            assert by_key  # (every room placed)


def test_entrance_in_front(west, west_assignments):
    _gen_, rooms, _seeds = west
    items, by_axis = west_assignments
    living = next(it for it in items if it.rtype == "living")
    assert living.front_only
    for axis, assignments in by_axis.items():
        for a in assignments:
            band, cell = a.cells[living.key]
            assert (band == 0) if axis == "rows" else (cell == 0), (axis, a.cells[living.key])


def test_assignment_is_deterministic(west):
    gen, rooms, seeds = west
    entry = T.entrance_room(rooms)
    items, ctx = Z.build_items(rooms, 0, gen.wall, seeds, entry.id)
    first = Z.assign(items, ctx, gen.wfp, gen.dfp, gen.wall, "rows", keep=3)
    again = Z.assign(items, ctx, gen.wfp, gen.dfp, gen.wall, "rows", keep=3)
    assert [(a.score, a.cells) for a in first] == [(a.score, a.cells) for a in again]


def test_some_tree_is_valid(west, monkeypatch):
    """The zone family alone plans the 24 ft west plot (the greedy vastu-grid family had no valid tree there)."""
    gen, rooms, seeds = west
    real = T.enumerate_layouts

    def only_zones(*a, **kw):
        return [v for v in real(*a, **kw) if v.family == Z.FAMILY]
    monkeypatch.setattr(G, "enumerate_layouts", only_zones)
    variants = only_zones(rooms, 0, gen.wfp, gen.dfp, gen.wall, 20, include_mirrors=False, vastu=True, seeds=seeds, zone_family=True)
    assert variants and all(v.alternative for v in variants)
    assert all(set(leaves(v.tree)) >= {r.id for r in rooms if r.type != "parking"} for v in variants)
    fcs = gen.solve_floor(0, rooms, 1, enough=None)
    assert fcs, "no valid layout from the zone family"


def test_east_2bhk_unchanged():
    """With the family on, the 30x40 east bench brief still offers its 100 Vastu plan, behind no plan that misses an
    anchor or a strict Vastu rule.

    (F-028) It no longer has to come first. With the door graded by the east side's own padas the search also finds a
    plan with every anchor exact and the door on approved pada 3, Vastu 97.7 (only Bedroom 2 partly met), whose rooms fit
    their sizes better (room-size fit 85.6 against 73.3: the 100 plan's passage is 10.9 m2 against 2.5). It scores 93.5
    against 92.3 overall, 1.2 points ahead: outside the 1.0-point near tie in which Vastu decides (selection.NEAR_TIE),
    so by the ranking rules it is shown first and the 100 plan second. Before, that plan was not found and the 100 plan
    led at 92.5."""
    norm = validate_requirements(RequirementsInput.model_validate(VB.request("30x40 G 2BHK", "east"))).normalized
    out = G.LayoutGenerator(norm, settings()).run()
    lead = out.candidates[0]
    assert any(c.vastu.score == 100.0 for c in out.candidates[:2]), [(c.label, c.vastu.score) for c in out.candidates]
    assert lead.vastu.score >= 95.0 and lead.vastu.anchors.violations == 0
    assert lead.vastu.anchors.entrance.pada_class == "preferred"

def test_zone_assignment_diagnostics_survive_cache(west):
    gen, rooms, seeds = west
    entry = T.entrance_room(rooms)
    first, second = [], []
    for records in (first, second):
        variants = Z.zone_assign_family(rooms, 0, gen.wfp, gen.dfp, gen.wall, seeds, entry.id, diagnostics=records)
        assert variants and records
        assert all(r["status"] in {"OPTIMAL", "FEASIBLE", "INFEASIBLE", "UNKNOWN"} for r in records)
        assert all(r["seconds"] >= 0 and r["branches"] >= 0 for r in records)
    assert first == second
