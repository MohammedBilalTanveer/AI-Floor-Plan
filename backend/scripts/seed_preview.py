"""Preview one seed of the library so a person can approve it: the seed's own arrangement sized to a plot by the CP-SAT
sizer, drawn as SVG, with its Vastu outcome and how it compares with the generator's own first option.

    python -m scripts.seed_preview <seed-id> <front_ft> <depth_ft> [--out DIR] [--setbacks 5,3,3,3] [--strength high]
                                   [--drop utility,pooja] [--dir SEED_DIR] [--no-compare]

``front_ft`` x ``depth_ft`` is the plot (the road runs along ``front_ft``); without ``--setbacks`` the footprint is the
plot itself (what a brief without setbacks gets). Writes ``<seed-id>.svg`` (ground floor; ``<seed-id>-f1.svg`` for a
duplex's upper floor) and ``<seed-id>.txt`` into ``--out`` (default ``docs/seed_previews``).

Three runs: only the seed's arrangements (the seed's own plan), the generator as shipped (seeds off), and the generator
with the whole library on (``PLANWRIGHT_SEEDS_INCLUDE_UNAPPROVED=1``): does the seed's plan win the first place there.
"""
from __future__ import annotations

import argparse
import logging
import os
import sys
import time
from pathlib import Path

from app.planning.seeds import ENV_INCLUDE_UNAPPROVED, SEEDS_DIR, Seed, load_seeds, seed_variants, tree_roles
from app.planning.seeds.loader import role_type
from app.planning.tree import mirror

FT = 304.8


def _rooms_of(roles: list[str]) -> list[dict]:
    """The brief's rooms for a floor holding these roles (the staircase, passage and verandah come with the planner)."""
    r = lambda t, **k: {"type": t, "count": 1, **k}  # noqa: E731
    have = set(roles)
    out: list[dict] = []
    master = "bedroom:master" in have
    if master:
        out.append(r("bedroom", is_master=True, attached_bathroom="bath:master" in have))
    for role in sorted(x for x in have if x.startswith("bedroom:") and x != "bedroom:master"):
        k = role.split(":", 1)[1]
        out.append(r("bedroom", attached_bathroom=f"bath:{k}" in have))
    for role in sorted(x for x in have if x.startswith("bath:common")):
        out.append(r("bathroom"))
    for t in ("living", "dining", "kitchen", "pooja", "utility", "store", "study", "family_lounge"):
        if t in have:
            out.append(r(t))
    return out


def brief_for(seed: Seed, front_ft: float, depth_ft: float, setbacks: tuple[float, ...] | None, strength: str,
              drop: set[str], floors_total: int = 0) -> dict:
    floors = []
    for node in (seed.tree, seed.upper_tree):
        if node is not None:
            roles = [x for x in tree_roles(node) if role_type(x) not in drop and x not in drop]
            floors.append(_rooms_of(roles))
    while len(floors) < floors_total:  # a seed drawn for the ground floor only: the floors above get a lounge and two bedrooms
        floors.append(_rooms_of(["family_lounge", "bedroom:1", "bath:1", "bedroom:2", "bath:2"]))
    plot = {"width": front_ft, "length": depth_ft, "unit": "ft", "facing": seed.road, "road_sides": [seed.road]}
    if setbacks:
        plot["setbacks"] = dict(zip(("front", "rear", "left", "right"), setbacks))
        plot["setbacks_known"] = True
    n = len(floors)
    data = {"project_name": f"seed {seed.id}", "plot": plot,
            "building": {"floors": n, "parking": "parking" in {role_type(x) for x in tree_roles(seed.tree)},
                         "house_type": "duplex" if n > 1 else "independent"},
            "floors": [{"level": i, "rooms": rooms} for i, rooms in enumerate(floors)],
            # (vastu-common: the profile the seeds were drawn and approved against; it grades a good-pada door as met)
            "preferences": {"vastu_enabled": True, "vastu_strength": strength, "vastu_profile": "vastu-common"}}
    if not setbacks:
        data["confirmed_assumptions"] = ["provisional_footprint"]
    return data


def _normalize(data: dict):
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements
    v = validate_requirements(RequirementsInput.model_validate(data))
    if v.status != "ok":
        raise SystemExit("the brief needs answers: " + "; ".join(q.question for q in v.questions))
    return v.normalized


def run_seed_only(norm, seed: Seed):
    """The generator with every floor's arrangements replaced by the seed's (a floor the seed has no tree for keeps its usual
    arrangements): the seed's own plan."""
    import app.planning.generator as G
    from app.tests.conftest import settings

    real = G.enumerate_layouts

    def only_seed(rooms, level, fp_w, fp_d, wall, max_trees=140, include_mirrors=False, rank=None, vastu=False,
                  use="home", seeds=None, n_floors=1, zone_family=False, **more):
        mine = seed_variants(rooms, level, fp_w, fp_d, seeds[0], True, n_floors, G.floor_unit(rooms), seeds=[seed]) \
            if use == "home" and seeds else []
        if not mine:  # (``more``: the enumerator's newer keywords, such as zone_diagnostics, passed through as they are)
            return real(rooms, level, fp_w, fp_d, wall, max_trees, include_mirrors, rank, vastu, use, seeds, n_floors,
                        zone_family, **more)
        if include_mirrors:
            mine = mine + [type(v)(mirror(v.tree), v.family, v.extra_rooms, alternative=True) for v in mine]
        return mine

    G.enumerate_layouts = only_seed
    gen = G.LayoutGenerator(norm, settings())
    gen._anchor_jobs = lambda *a, **k: []  # the seed's plan only: no anchor-first arrangements beside it
    try:
        return gen.run()
    finally:
        G.enumerate_layouts = real


def run_generator(norm, with_seeds: bool):
    import app.planning.generator as G
    from app.planning.seeds import loader
    from app.tests.conftest import settings

    old = os.environ.pop(ENV_INCLUDE_UNAPPROVED, None)
    if with_seeds:
        os.environ[ENV_INCLUDE_UNAPPROVED] = "1"
    loader._load_dir.cache_clear()
    try:
        return G.LayoutGenerator(norm, settings()).run()
    finally:
        os.environ.pop(ENV_INCLUDE_UNAPPROVED, None)
        if old is not None:
            os.environ[ENV_INCLUDE_UNAPPROVED] = old


def _ft(mm: float) -> str:
    return f"{mm / FT:.1f}"


def describe(c) -> list[str]:
    from app.rules.vastu import grouped
    lines = [f"Vastu {c.vastu.score:.1f}, strict breaks {len(c.vastu.violations)}, plan score {c.score.total:.1f}, "
             f"valid {c.validation.valid}, family {c.plan.generator.family}"]
    for fl in c.plan.floors:
        lines.append(f"  floor {fl.level}:")
        for r in fl.rooms:
            lines.append(f"    {r.name:22s} {r.type:12s} {_ft(r.clear.w)} x {_ft(r.clear.h)} ft clear  "
                         f"{r.clear_area_m2:5.1f} m2  zone {r.zone}")
    lines.append("  strict breaks: " + ("; ".join(c.vastu.violations) if c.vastu.violations else "none"))
    miss = [f"{o.outcome[:4]}: {o.title} in {o.actual_zone}" for o in grouped(c.vastu.outcomes)
            if o.outcome in ("not_met", "partly_met")]
    lines.append("  placements not (fully) met: " + ("; ".join(miss) if miss else "none"))
    return lines


def verdict(seed_c, base_c) -> str:
    sb, bb = len(seed_c.vastu.violations), len(base_c.vastu.violations)
    sv, bv = seed_c.vastu.score or 0.0, base_c.vastu.score or 0.0
    if sb < bb or (sb == bb and sv >= bv + 1.0):
        return "BEATS"
    if sb > bb or (sb == bb and sv <= bv - 1.0):
        return "LOSES"
    return "TIES"


def main() -> None:
    logging.disable(logging.CRITICAL)
    sys.path.insert(0, ".")
    ap = argparse.ArgumentParser()
    ap.add_argument("seed")
    ap.add_argument("front_ft", type=float)
    ap.add_argument("depth_ft", type=float)
    ap.add_argument("--out", default="docs/seed_previews")
    ap.add_argument("--setbacks", default="")
    ap.add_argument("--strength", default="high")
    ap.add_argument("--drop", default="")
    ap.add_argument("--floors", type=int, default=0, help="storeys of the brief (default: the most the seed serves)")
    ap.add_argument("--dir", default=str(SEEDS_DIR))
    ap.add_argument("--no-compare", action="store_true")
    a = ap.parse_args()

    seed = next((s for s in load_seeds(a.dir, unapproved=True) if s.id == a.seed), None)
    if seed is None:
        raise SystemExit(f"no seed {a.seed!r} in {a.dir}")
    setbacks = tuple(float(x) for x in a.setbacks.split(",")) if a.setbacks else seed.nominal_setbacks_ft
    data = brief_for(seed, a.front_ft, a.depth_ft, setbacks, a.strength, {x for x in a.drop.split(",") if x}, a.floors or max(seed.floors))
    norm = _normalize(data)
    out_dir = Path(a.out)
    out_dir.mkdir(parents=True, exist_ok=True)
    lines = [f"seed {seed.id}: {seed.title}",
             f"approved_by: {seed.approved_by or '(not approved)'}",
             f"plot {a.front_ft:g} x {a.depth_ft:g} ft, road {seed.road}, setbacks {setbacks or 'none (footprint = plot)'}, "
             f"footprint {_ft(norm.frontage_mm - (norm.setbacks_mm or {}).get('left', 0) - (norm.setbacks_mm or {}).get('right', 0))}"
             f" x {_ft(norm.depth_mm - (norm.setbacks_mm or {}).get('front', 0) - (norm.setbacks_mm or {}).get('rear', 0))} ft",
             f"seed range: front {_ft(seed.min_front_mm)}-{_ft(seed.max_front_mm)} ft, depth {_ft(seed.min_depth_mm)}-"
             f"{_ft(seed.max_depth_mm)} ft (plus 10 %), floors {list(seed.floors)}",
             f"brief rooms: {[(r['type'], r.get('is_master', False)) for f in data['floors'] for r in f['rooms']]}", ""]
    t0 = time.time()
    seed_out = run_seed_only(norm, seed)
    lines.append(f"SEED'S OWN PLAN ({time.time() - t0:.0f}s, {len(seed_out.candidates)} option(s) from the seed's arrangements)")
    first = seed_out.candidates[0] if seed_out.candidates else None
    if first is None:
        lines.append("  no valid plan from this seed on this plot")
    else:
        lines += describe(first)
        from app.drawing.svg import render_floor_svg
        for fl in first.plan.floors:
            name = f"{seed.id}.svg" if fl.level == 0 else f"{seed.id}-f{fl.level}.svg"
            (out_dir / name).write_text(render_floor_svg(first.plan, fl.level, title=True), encoding="utf-8")
    base = alt = None
    if not a.no_compare:
        t0 = time.time()
        base_out = run_generator(norm, False)
        base = base_out.candidates[0] if base_out.candidates else None
        lines += ["", f"GENERATOR AS SHIPPED, seeds off ({time.time() - t0:.0f}s, {len(base_out.candidates)} options), first option"]
        lines += describe(base) if base else ["  no plan"]
        lines.append("  options (Vastu/breaks/family): " + ", ".join(
            f"{c.vastu.score:.1f}/{len(c.vastu.violations)}/{c.plan.generator.family}" for c in base_out.candidates))
        t0 = time.time()
        alt_out = run_generator(norm, True)
        alt = alt_out.candidates[0] if alt_out.candidates else None
        lines += ["", f"GENERATOR WITH THE LIBRARY ON ({time.time() - t0:.0f}s, {len(alt_out.candidates)} options), first option"]
        lines += describe(alt) if alt else ["  no plan"]
        lines.append("  options (Vastu/breaks/family): " + ", ".join(
            f"{c.vastu.score:.1f}/{len(c.vastu.violations)}/{c.plan.generator.family}" for c in alt_out.candidates))
    if first is not None and base is not None:
        lines += ["", f"VERDICT: the seed's plan {verdict(first, base)} the generator's first option "
                      f"(seed {first.vastu.score:.1f}/{len(first.vastu.violations)} breaks/score {first.score.total:.1f} vs "
                      f"generator {base.vastu.score:.1f}/{len(base.vastu.violations)}/{base.score.total:.1f})"]
        if alt is not None:
            lines.append(f"With the library on the first option is from family {alt.plan.generator.family} "
                         f"(Vastu {alt.vastu.score:.1f}, {len(alt.vastu.violations)} breaks).")
    text = "\n".join(lines)
    (out_dir / f"{seed.id}.txt").write_text(text, encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
