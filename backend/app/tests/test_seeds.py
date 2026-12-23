"""The seed library (planning/seeds): loader (unapproved seeds skipped, opt-in switch), retargeting of a seed's roles onto a
brief's rooms, and the seeds' own trees solving on their nominal plots. Tests that need approved seeds load a temporary
seed directory (a copy of a committed seed with ``approved_by`` set) or the opt-in switch: the committed seeds stay as
they are."""
from __future__ import annotations

import json
import logging
from pathlib import Path

import pytest

import app.planning.generator as G
import app.planning.topology as T
from app.planning.seeds import (
    ENV_INCLUDE_UNAPPROVED,
    SEEDS_DIR,
    SeedError,
    load_seed_file,
    load_seeds,
    map_seed,
    parse_seed,
    seed_variants,
    tree_roles,
)
from app.planning.seeds import loader as seed_loader
from app.planning.tree import Leaf, Split, leaves, signature
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts import seed_preview as SP

COMMITTED = sorted(SEEDS_DIR.glob("*.json"))
R = lambda t, **k: {"type": t, "count": 1, **k}  # noqa: E731


def _norm(data: dict):
    v = validate_requirements(RequirementsInput.model_validate(data))
    assert v.status == "ok", v.questions
    return v.normalized


def _rooms(data: dict, level: int = 0):
    return [f for f in _norm(data).floors if f.level == level][0].rooms


def _write(directory: Path, name: str, data: dict) -> None:
    (directory / f"{name}.json").write_text(json.dumps(data), encoding="utf-8")


def _tiny_seed(**over) -> dict:
    """A 1BHK-ish seed: living and kitchen in front, a bedroom with its bath behind; the utility is optional."""
    base = {"id": "t-tiny", "road": "south", "min_front_mm": 6000, "max_front_mm": 12000, "min_depth_mm": 6000,
            "max_depth_mm": 15000, "floors": 1, "program": {"living": 1, "kitchen": 1, "utility": "optional",
                                                            "bedroom": 1, "bathroom": 1},
            "tree": {"split": "v", "children": [
                {"split": "u", "children": [{"room": "living"},
                                            {"split": "v", "children": [{"room": "kitchen"}, {"room": "utility"}]}]},
                {"split": "u", "children": [{"room": "bedroom:master"}, {"room": "bath:master"}]}]},
            "approved_by": "", "approved_on": ""}
    return {**base, **over}


@pytest.fixture(autouse=True)
def _fresh_cache(monkeypatch):
    monkeypatch.delenv(ENV_INCLUDE_UNAPPROVED, raising=False)
    seed_loader._load_dir.cache_clear()
    yield
    seed_loader._load_dir.cache_clear()


# ------------------------------------------------------------------ loader
def test_loader_skips_unapproved(tmp_path):
    _write(tmp_path, "a", _tiny_seed(id="a"))
    _write(tmp_path, "b", _tiny_seed(id="b", approved_by="Test Reviewer", approved_on="2026-11-15"))
    assert [s.id for s in load_seeds(tmp_path)] == ["b"]
    assert [s.id for s in load_seeds(tmp_path, unapproved=True)] == ["a", "b"]


def test_opt_in_switch_includes_unapproved_and_defaults_off(tmp_path, monkeypatch):
    _write(tmp_path, "a", _tiny_seed(id="a"))
    assert load_seeds(tmp_path) == []  # default: off
    monkeypatch.setenv(ENV_INCLUDE_UNAPPROVED, "1")
    assert [s.id for s in load_seeds(tmp_path)] == ["a"]
    monkeypatch.setenv(ENV_INCLUDE_UNAPPROVED, "0")
    assert load_seeds(tmp_path) == []
    monkeypatch.delenv(ENV_INCLUDE_UNAPPROVED)
    assert load_seeds(tmp_path) == []


def test_loader_skips_a_broken_seed_and_keeps_the_others(tmp_path, caplog):
    _write(tmp_path, "good", _tiny_seed(id="good", approved_by="x"))
    (tmp_path / "bad.json").write_text("{not json", encoding="utf-8")
    _write(tmp_path, "worse", {**_tiny_seed(id="worse", approved_by="x"), "tree": {"room": "spaceship"}})
    with caplog.at_level(logging.WARNING):
        assert [s.id for s in load_seeds(tmp_path)] == ["good"]
    with pytest.raises(SeedError):
        load_seed_file(tmp_path / "worse.json")


def test_committed_seeds_are_valid_and_consistent():
    assert len(COMMITTED) >= 8
    ids = set()
    for path in COMMITTED:
        s = load_seed_file(path)
        assert s.id == path.stem and s.id not in ids
        ids.add(s.id)
        assert bool(s.approved_by.strip()) == bool(s.approved_on.strip()), "approved_by and approved_on go together"
        for node, program in ((s.tree, s.program), (s.upper_tree, s.upper_program)):
            if node is None:
                continue
            roles = tree_roles(node)
            assert len(roles) == len(set(roles)), f"{s.id}: a role appears twice"
            types = {r.split(":")[0] for r in roles}
            # every room kind the program counts (not the optional ones: small rooms may be added beside others) is in the tree
            counted = {k for k, v in program.items() if ":" not in k and v != "optional"} - {"bathroom"}
            assert counted <= types | {"bath"}, f"{s.id}: program names a room not in the tree"


# ------------------------------------------------------------------ mapping
def test_mapping_removes_optional_and_inserts_small_rooms():
    seed = parse_seed(_tiny_seed())
    base = {"plot": {"width": 24, "length": 36, "unit": "ft", "facing": "south", "road_sides": ["south"]},
            "building": {"floors": 1, "parking": False}, "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common"},
            "confirmed_assumptions": ["provisional_footprint"]}

    def brief(rooms):
        return {**base, "floors": [{"level": 0, "rooms": rooms}]}

    plain = _rooms(brief([R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True)]))
    tree, extra = map_seed(seed, plain, 0, None)
    assert extra == []
    assert not any("util" in x for x in leaves(tree)), "the optional utility is gone"
    assert set(leaves(tree)) == {r.id for r in plain}
    assert isinstance(tree, Split) and tree.axis == "v"

    with_utility = _rooms(brief([R("living"), R("kitchen"), R("utility"), R("bedroom", is_master=True, attached_bathroom=True)]))
    tree, _ = map_seed(seed, with_utility, 0, None)
    assert any("util" in x for x in leaves(tree)) and set(leaves(tree)) == {r.id for r in with_utility}

    # a pooja the seed lacks goes beside the living room (inside its cell), a utility beside the kitchen
    seed2 = parse_seed(_tiny_seed(program={"living": 1, "kitchen": 1, "bedroom": 1, "bathroom": 1}, tree={
        "split": "v", "children": [{"split": "u", "children": [{"room": "living"}, {"room": "kitchen"}]},
                                   {"split": "u", "children": [{"room": "bedroom:master"}, {"room": "bath:master"}]}]}))
    rooms = _rooms(brief([R("living"), R("kitchen"), R("pooja"), R("utility"),
                          R("bedroom", is_master=True, attached_bathroom=True)]))
    tree, _ = map_seed(seed2, rooms, 0, None)
    by_type = {r.id: r.type for r in rooms}

    def sibling_types(node, target):
        if isinstance(node, Leaf):
            return None
        for c in node.children:
            if isinstance(c, Split) and any(isinstance(k, Leaf) and k.room == target for k in c.children):
                return {by_type[x] for x in leaves(c)}
            found = sibling_types(c, target)
            if found:
                return found
        return None
    pooja = next(r.id for r in rooms if r.type == "pooja")
    utility = next(r.id for r in rooms if r.type == "utility")
    assert "living" in sibling_types(tree, pooja) and "kitchen" in sibling_types(tree, utility)


def test_mapping_skips_what_it_cannot_hold():
    seed = parse_seed(_tiny_seed())
    base = {"plot": {"width": 24, "length": 36, "unit": "ft", "facing": "south", "road_sides": ["south"]},
            "building": {"floors": 1, "parking": False}, "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common"},
            "confirmed_assumptions": ["provisional_footprint"]}

    def rooms(*r):
        return _rooms({**base, "floors": [{"level": 0, "rooms": list(r)}]})

    master = R("bedroom", is_master=True, attached_bathroom=True)
    assert map_seed(seed, rooms(R("living"), R("kitchen"), master, R("bedroom")), 0, None) is None  # a second bedroom
    assert map_seed(seed, rooms(R("living"), R("kitchen"), R("study"), master), 0, None) is None  # a study (not small)
    assert map_seed(seed, rooms(R("living"), master), 0, None) is None  # no kitchen: not optional
    assert map_seed(seed, rooms(R("living"), R("kitchen"), R("bedroom")), 0, None) is None  # no master with a bath
    assert map_seed(seed, rooms(R("living"), R("kitchen"), master), 1, None) is None  # no tree for an upper floor


def test_seed_variants_select_by_road_floors_and_size(tmp_path):
    _write(tmp_path, "t", _tiny_seed(approved_by="x"))
    seeds = load_seeds(tmp_path)
    rooms = _rooms({"plot": {"width": 24, "length": 36, "unit": "ft", "facing": "south", "road_sides": ["south"]},
                    "building": {"floors": 1, "parking": False}, "preferences": {"vastu_enabled": True, "vastu_profile": "vastu-common"},
                    "confirmed_assumptions": ["provisional_footprint"],
                    "floors": [{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom", is_master=True,
                                                                                      attached_bathroom=True)]}]})
    ok = seed_variants(rooms, 0, 7300, 11000, "south", True, 1, None, seeds=seeds)
    assert [v.family for v in ok] == ["seed:t-tiny"] and ok[0].alternative
    assert seed_variants(rooms, 0, 7300, 11000, "north", True, 1, None, seeds=seeds) == []  # another road
    assert seed_variants(rooms, 0, 7300, 11000, "south", True, 2, None, seeds=seeds) == []  # another number of floors
    assert seed_variants(rooms, 0, 3000, 11000, "south", True, 1, None, seeds=seeds) == []  # too narrow
    assert seed_variants(rooms, 0, 7300, 11000, "south", False, 1, None, seeds=seeds) == []  # Vastu off
    assert seed_variants(rooms, -1, 7300, 11000, "south", True, 1, None, seeds=seeds) == []  # a basement


# ------------------------------------------------------------------ the hook
def _brief_30x40_east() -> dict:
    return {"plot": {"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
            "building": {"floors": 1, "parking": False}, "preferences": {"vastu_enabled": True, "vastu_strength": "high", "vastu_profile": "vastu-common"},
            "confirmed_assumptions": ["provisional_footprint"],
            "floors": [{"level": 0, "rooms": [R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True),
                                              R("bedroom"), R("bathroom")]}]}


def _families(monkeypatch=None, on: bool = False):
    norm = _norm(_brief_30x40_east())
    gen = G.LayoutGenerator(norm, settings())
    rooms = [f for f in norm.floors if f.level == 0][0].rooms
    seeds = (gen.frame.world_direction("front"), gen.frame.world_direction("left"), "vastu-common")
    return T.enumerate_layouts(rooms, 0, gen.wfp, gen.dfp, gen.wall, 140, include_mirrors=False, vastu=True, seeds=seeds)


APPROVED_ON = {"s-duplex-30x50": "2026-11-15", "w-2bhk-30x40": "2026-11-15", "w-duplex-30x50": "2026-11-15",
               "s-duplex-30x50-setback": "2026-11-16"}
APPROVED_IDS = sorted(APPROVED_ON)


def test_default_loader_loads_exactly_the_approved_committed_seeds():
    assert sorted(s.id for s in load_seeds()) == APPROVED_IDS
    committed_approved = sorted(p.stem for p in COMMITTED if load_seed_file(p).approved)
    assert committed_approved == APPROVED_IDS
    assert all(s.approved_by == "project owner" and s.approved_on == APPROVED_ON[s.id] for s in load_seeds())


def test_unapproved_committed_seeds_are_not_loaded_by_default(monkeypatch):
    default_ids = {s.id for s in load_seeds()}
    unapproved = {p.stem for p in COMMITTED} - set(APPROVED_IDS)
    assert unapproved and not (unapproved & default_ids)
    monkeypatch.setenv(ENV_INCLUDE_UNAPPROVED, "1")
    seed_loader._load_dir.cache_clear()
    assert {s.id for s in load_seeds()} == {p.stem for p in COMMITTED}


def test_hook_adds_nothing_for_a_brief_no_approved_seed_fits():
    # 30x40 east: the only approved 2BHK seed is for a west road, so no approved seed has a variant here
    assert not any(v.family.startswith("seed:") for v in _families())


def test_hook_adds_seed_arrangements_first_and_only_adds(monkeypatch):
    off = _families()
    monkeypatch.setenv(ENV_INCLUDE_UNAPPROVED, "1")
    seed_loader._load_dir.cache_clear()
    on = _families()
    seeded = [v for v in on if v.family.startswith("seed:")]
    assert seeded and all(v.alternative for v in seeded)
    assert on[:len(seeded)] == seeded, "seeds are solved first"
    assert [signature(v.tree) for v in on[len(seeded):]] == [signature(v.tree) for v in off], "everything else is unchanged"


# ------------------------------------------------------------------ the seeds themselves
def seed_break_allowance(seed) -> int:
    """Strict breaks a seed's own plan may have: none, except the setback duplex, the best whole building found on its
    24 x 42 ft footprint (its entrance verandah misses the good padas of the south side by a few inches)."""
    return 1 if seed.id == "s-duplex-30x50-setback" else 0


@pytest.mark.parametrize("path", COMMITTED, ids=lambda p: p.stem)
def test_seed_tree_solves(path):
    seed = load_seed_file(path)
    ft = seed.nominal_ft
    assert ft is not None, "a seed names the plot it was drawn for (nominal_ft)"
    data = SP.brief_for(seed, ft[0], ft[1], seed.nominal_setbacks_ft, "high", set())
    norm = _norm(data)
    out = SP.run_seed_only(norm, seed)
    assert out.candidates, f"{seed.id} gives no plan on {ft[0]} x {ft[1]} ft"
    first = out.candidates[0]
    assert first.plan.generator.family.startswith(f"seed:{seed.id}"), "the plan comes from the seed's own tree"
    assert first.validation.valid
    assert len(first.vastu.violations) <= seed_break_allowance(seed),         f"{seed.id}: strict Vastu breaks {first.vastu.violations}"


@pytest.mark.parametrize("path", COMMITTED, ids=lambda p: p.stem)
def test_seed_first_option_not_worse_than_seed(path, monkeypatch):
    """With the library on, the generator's first option is at least as good as the seed's own plan (fewer strict
    breaks, or Vastu within one point)."""
    seed = load_seed_file(path)
    ft = seed.nominal_ft
    norm = _norm(SP.brief_for(seed, ft[0], ft[1], seed.nominal_setbacks_ft, "high", set()))
    # the seed's plan as the search finds it: the stretched-room cut (F-022) runs only on the options a run returns,
    # so it is not applied to this reference either (on s-2bhk-30x40 it would cut the seed's 5 m baths, 89.7 -> 98.5,
    # while the seed's layout among the search's own does not get it)
    with monkeypatch.context() as m:
        m.setattr(G, "trim_candidate", lambda c, grids: c)
        own = SP.run_seed_only(norm, seed).candidates[0]
    monkeypatch.setenv(ENV_INCLUDE_UNAPPROVED, "1")
    seed_loader._load_dir.cache_clear()
    first = G.LayoutGenerator(norm, settings()).run().candidates[0]
    b1, b0 = len(first.vastu.violations), len(own.vastu.violations)
    assert b1 < b0 or (b1 == b0 and first.vastu.score >= own.vastu.score - 1.0), \
        f"{seed.id}: first option {first.vastu.score}/{b1} breaks vs the seed's {own.vastu.score}/{b0}"


def test_a_committed_seed_copied_with_approval_loads(tmp_path):
    """The fixture other tests use: a copy of a committed seed with ``approved_by`` set (the committed file is untouched)."""
    data = json.loads(COMMITTED[0].read_text(encoding="utf-8"))
    _write(tmp_path, "copy", {**data, "approved_by": "Test Reviewer", "approved_on": "2026-11-15"})
    assert [s.id for s in load_seeds(tmp_path)] == [data["id"]]


# ------------------------------------------------------------------ the setback duplex (30 x 50 ft plot, 24 x 42 ft footprint)
def _bench_duplex(facing: str) -> dict:
    """The 30x50 duplex of scripts/vastu_bench.py: set-backs 5/3/3/3, parking asked for (it does not fit the footprint)."""
    return {"plot": {"width": 30, "length": 50, "unit": "ft", "facing": facing, "road_sides": [facing],
                     "setbacks": {"front": 5, "rear": 3, "left": 3, "right": 3}, "setbacks_known": True},
            "building": {"floors": 2, "parking": True, "house_type": "duplex"},
            "preferences": {"vastu_enabled": True, "vastu_strength": "high", "vastu_profile": "vastu-common"},
            "floors": [{"level": 0, "rooms": [R("living"), R("dining"), R("kitchen"),
                                              R("bedroom", is_master=True, attached_bathroom=True), R("bathroom")]},
                       {"level": 1, "rooms": [R("family_lounge"), R("bedroom", attached_bathroom=True),
                                              R("bedroom", attached_bathroom=True)]}]}


def test_setback_seed_range_is_in_footprint_terms():
    seed = next(s for s in load_seeds() if s.id == "s-duplex-30x50-setback")
    assert seed.nominal_ft == (30, 50) and seed.nominal_setbacks_ft == (5, 3, 3, 3)
    fp_w, fp_d = (30 - 3 - 3) * 304.8, (50 - 5 - 3) * 304.8  # 24 x 42 ft
    assert seed.min_front_mm * 0.9 <= fp_w <= seed.max_front_mm * 1.1 and seed.min_depth_mm * 0.9 <= fp_d <= seed.max_depth_mm * 1.1
    assert not (seed.min_front_mm * 0.9 <= 30 * 304.8 <= seed.max_front_mm * 1.1), "the full plot is not its footprint"


def test_setback_seed_serves_the_south_brief_once_the_car_park_is_dropped():
    norm = _norm(_bench_duplex("south"))
    rooms = [f for f in norm.floors if f.level == 0][0].rooms
    assert any(r.type == "parking" for r in rooms)
    fp_w, fp_d = 24 * 304.8, 42 * 304.8
    seeds = [s for s in load_seeds() if s.id == "s-duplex-30x50-setback"]
    assert seed_variants(rooms, 0, fp_w, fp_d, "south", True, 2, None, seeds=seeds) == [], "with the optional car park asked for"
    no_car = [r for r in rooms if r.type != "parking"]
    got = seed_variants(no_car, 0, fp_w, fp_d, "south", True, 2, None, seeds=seeds)
    assert [v.family for v in got] == ["seed:s-duplex-30x50-setback"]
    for road in ("north", "east", "west"):
        assert seed_variants(no_car, 0, fp_w, fp_d, road, True, 2, None, seeds=seeds) == []


def test_setback_seed_leads_the_south_duplex_and_no_other_road_changes(monkeypatch):
    """The bench brief on a south road: the first option comes from the seed (it was a generator plan at Vastu 76.7)."""
    first = G.LayoutGenerator(_norm(_bench_duplex("south")), settings()).run().candidates[0]
    assert first.plan.generator.family == "seed:s-duplex-30x50-setback"
    assert first.validation.valid and first.vastu.score >= 79.0 and len(first.vastu.violations) <= 1
