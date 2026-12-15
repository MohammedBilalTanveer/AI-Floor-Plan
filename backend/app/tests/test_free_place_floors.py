"""Free placement on briefs of several floors (planning/free_place.py, ``LayoutGenerator(..., free_place=True)``): every floor is
placed by the proposer, the staircase is the fixed element every floor above the ground gets in the same cells."""
import pytest

from app.planning import free_place as FP
from app.planning.generator import LayoutGenerator

from .conftest import make_input, settings
from .test_free_place import P2, norm_of

UP = [{"type": "family_lounge"}, {"type": "bedroom", "attached_bathroom": True}, {"type": "bedroom", "attached_bathroom": True}]
PLOT = {"width": 30, "length": 40, "unit": "ft", "facing": "north", "road_sides": ["north"]}


def brief(floors, house_type="independent", plot=None, **building):
    return make_input(plot=plot or PLOT, building={"house_type": house_type, "floors": len(floors), "parking": False, **building},
                      floors=[{"level": i, "rooms": rooms} for i, rooms in enumerate(floors)])


def run(inp, seconds):
    gen = LayoutGenerator(norm_of(inp), settings(generation_timeout_seconds=seconds), free_place=True)
    return gen, gen.run()


def stair_cells(plan):
    return [next(r.rect for r in fl.rooms if r.type == "staircase") for fl in plan.floors]


def assert_stacked_and_valid(out, floors):
    assert out.candidates
    for c in out.candidates:
        assert c.validation.valid and not [f for f in c.validation.findings if f.severity == "fail"]
        assert len(c.plan.floors) == floors
        assert c.plan.generator.family == FP.FAMILY
        cells = stair_cells(c.plan)  # the staircase stands in the same cells on every floor
        assert all(r == cells[0] for r in cells), cells


@pytest.fixture(scope="module")
def g1():
    return run(brief([P2, UP]), 45.0)


@pytest.fixture(scope="module")
def g2():
    return run(brief([P2, UP, UP]), 60.0)


@pytest.fixture(scope="module")
def rental():
    """A kitchen on every floor: each floor a home of its own off the shared staircase (the brief the first version refused)."""
    return run(brief([P2, P2], plot={**PLOT, "width": 31}), 45.0)


def test_a_home_over_two_floors_gets_valid_plans_with_the_stair_stacked(g1):
    gen, out = g1
    assert_stacked_and_valid(out, 2)
    assert len(gen.free_reports) >= 2  # the ground floor and (at least one staircase position of) the floor above


def test_a_home_over_three_floors_gets_valid_plans_with_the_stair_stacked(g2):
    _gen, out = g2
    assert_stacked_and_valid(out, 3)


def test_floors_that_each_have_a_kitchen_now_give_plans(rental):
    gen, out = rental
    assert_stacked_and_valid(out, 2)
    assert FP.free_place_unsupported(gen) is None
    for c in out.candidates:
        assert [sum(1 for r in fl.rooms if r.type == "kitchen") for fl in c.plan.floors] == [1, 1]


# ---------------------------------------------------------------- what is still refused, in plain words
@pytest.mark.parametrize("inp, words", [
    (brief([P2, UP, UP, UP]), "up to 2 floors above"),
    (brief([P2, UP], plot={**PLOT, "width": 40, "length": 50}, basement=True, basement_use="parking", basement_level="below",
           parking=True), "basement or another kind of floor"),
    (make_input(plot={"width": 40, "length": 60, "unit": "ft", "facing": "east", "road_sides": ["east"]},
                building={"house_type": "twin", "floors": 1, "parking": False}), "different kind of building"),
])
def test_what_free_placement_cannot_do_gets_a_plain_message(inp, words):
    v = norm_of(inp)
    gen = LayoutGenerator(v, settings(generation_timeout_seconds=30.0), free_place=True)
    assert words in (FP.free_place_unsupported(gen) or "")
    out = gen.run()
    assert not out.candidates and words in out.infeasibility["message"]
    assert gen.free_reports == []  # (it never started a search)


def test_a_house_with_a_lift_is_refused_in_words():
    inp = brief([P2, UP], plot={**PLOT, "width": 40, "length": 50}, lift=True)
    gen = LayoutGenerator(norm_of(inp), settings(generation_timeout_seconds=30.0), free_place=True)
    assert "lift" in (FP.free_place_unsupported(gen) or "")


# ---------------------------------------------------------------- the staircase cells
def test_fixed_cells_keep_the_sides_a_pinned_rectangle_touches():
    gen = LayoutGenerator(norm_of(brief([P2, UP])), settings(), free_place=True)
    c = FP._cell_mm(gen.wfp, gen.dfp)
    W, D = round(gen.wfp / c), round(gen.dfp / c)
    g = gen.grid
    for rect in ((0, 0, 93, 180), (gen.W - 93, 70, 93, 160), (60, gen.D - 170, 90, 170), (70, 80, 95, 160)):
        cells = FP.fixed_cells(gen, {"s": rect}, c, W, D)["s"]
        x, y, w, h = rect
        for lo, size, total_g, clo, csize, total_c in ((x, w, gen.W, cells[0], cells[2], W), (y, h, gen.D, cells[1], cells[3], D)):
            assert (clo == 0) == (lo == 0)
            assert (clo + csize == total_c) == (lo + size == total_g)
            assert csize >= 1
        assert abs(cells[2] * c - w * g) <= 1.1 * c


WALL = 60.0


def test_the_proposer_places_every_room_round_a_fixed_staircase():
    gen = LayoutGenerator(norm_of(brief([P2, UP])), settings(), free_place=True)
    ground = [f for f in gen.req.floors if f.level == 0][0].rooms
    # a generous wall-clock stop: the solver's deterministic budget decides the result on any machine (the default
    # 3 s stop cut every solve short, so a slower CI runner found nothing)
    first, _ = FP.free_place_variants(gen, ground, 0, None, solves=1, wall_time=WALL)
    assert first
    fc = gen.solve_floor(0, ground, 2, only=first)
    assert fc
    core = gen._core(fc[0])
    upper = [f for f in gen.req.floors if f.level == 1][0].rooms
    fixed = gen._pins(upper, core)
    variants, rep = FP.free_place_variants(gen, upper, 1, None, solves=2, fixed=fixed, det_time=0.4, wall_time=WALL)
    assert rep.proposals
    stair = next(r.id for r in upper if r.type == "staircase")
    cells = FP.fixed_cells(gen, fixed, rep.grid[2], rep.grid[0], rep.grid[1])[stair]
    W, D, _c = rep.grid
    for p in rep.proposals:
        assert p.cells[stair] == cells
        grid = [[0] * W for _ in range(D)]  # still an exact tiling
        for x, y, w, h in p.cells.values():
            for yy in range(y, y + h):
                for xx in range(x, x + w):
                    grid[yy][xx] += 1
        assert all(v == 1 for row in grid for v in row)
    # no staircase to place round: nothing is proposed for a floor above the ground
    assert FP.free_place_variants(gen, upper, 1, None, solves=1)[0] == []


# ---------------------------------------------------------------- default generation is untouched
def test_default_mode_of_a_several_floor_house_never_calls_the_proposer(monkeypatch):
    def boom(*a, **k):
        raise AssertionError("the proposer must not run in default mode")
    monkeypatch.setattr(FP, "free_place_variants", boom)
    gen = LayoutGenerator(norm_of(brief([P2, UP], house_type="duplex")), settings(generation_timeout_seconds=40.0))
    out = gen.run()
    assert out.candidates and gen.free_place is False and gen.free_reports == []
    assert all(c.plan.generator.family != FP.FAMILY for c in out.candidates)
