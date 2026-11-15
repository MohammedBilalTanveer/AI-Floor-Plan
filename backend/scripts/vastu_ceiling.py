"""Vastu ceiling for one bench brief: the best Vastu any arrangement of the ground floor's rooms reaches on that
footprint, so a brief already at its limit can be left alone.

Two searches over every arrangement of the room groups, merged and ranked by the search's own Vastu estimate:
  * two bands across the plot: each hub / room group in the front or the rear band (the entrance room in front),
    every order inside a band, every bedroom/bath orientation, with and without a passage band between the bands;
  * two columns running back from the road: an entrance foyer at the front of the hall column (the living room
    behind it), every other room in either column, every order and orientation.
The top N are solved through the generator (its own enumerate_layouts is replaced by this list) and each valid floor
is graded with the Vastu engine. The 5 best by (strict breaks, -Vastu) are printed next to the shipped first option.

Single-floor briefs, or the ground floor of a multi-storey brief (optional parking dropped, upper floors ignored:
the ceiling is for the ground floor only).

    python -m scripts.vastu_ceiling "<bench name>" <facing> [--top 400] [--cap 20000] [--no-shipped]
"""
from __future__ import annotations

import argparse
import logging
import time

import app.planning.generator as G
import app.planning.topology as T
from app.planning.ceiling import TREE_CAP, Budget, two_band, two_column  # (the arrangement searches live there)
from app.planning.prerank import VastuEstimator
from app.planning.tree import signature
from app.rules.vastu import evaluate_vastu
from app.schemas.requirements import RequirementsInput, RoomInstance
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts import vastu_bench as VB


def main() -> None:
    logging.disable(logging.CRITICAL)
    ap = argparse.ArgumentParser()
    ap.add_argument("name")
    ap.add_argument("facing")
    ap.add_argument("--top", type=int, default=400)
    ap.add_argument("--cap", type=int, default=TREE_CAP)
    ap.add_argument("--no-shipped", action="store_true")
    a = ap.parse_args()

    norm = validate_requirements(RequirementsInput.model_validate(VB.request(a.name, a.facing))).normalized
    n_floors = len([f for f in norm.floors if f.level >= 0])

    shipped = None
    if not a.no_shipped:
        t0 = time.time()
        out = G.LayoutGenerator(norm, settings()).run()
        if out.candidates:
            c = out.candidates[0]
            shipped = (c.vastu.score, len(c.vastu.violations), time.time() - t0)

    gen = G.LayoutGenerator(norm, settings())
    rooms = [f for f in norm.floors if f.level == 0][0].rooms
    rooms = [r for r in rooms if r.type != "parking" or r.spec.required]
    groups = T._groups(rooms, set(), gen.wall)
    hubs = [r for r in rooms if r.type in T.HUB_TYPES]
    passage = T.auto_room(0, "passage", "Passage", None)
    foyer = RoomInstance(id=f"f0{T.FOYER_SUFFIX}", type="lobby", name="Entrance Foyer", level=0, provenance="inferred",
                         spec=T.snapshot("lobby").model_copy(update={"min_short_mm": T.FOYER_MIN_MM,
                                                                     "target_area_m2": 3.5, "max_aspect": 2.5}))
    entry = T.entrance_room(rooms)

    print(f"{a.name} {a.facing}: ground floor only ({n_floors} floor(s) in the brief), "
          f"{len(hubs)} hubs + {len(groups)} room groups")
    budget = Budget(a.cap)
    bands = two_band(hubs, groups, entry, passage, budget)
    cols = two_column(hubs, groups, foyer, budget)
    print(f"{len(bands)} two-band + {len(cols)} two-column arrangements"
          + (f"  (capped at {a.cap}: the search is incomplete)" if budget.hit else ""))

    est = VastuEstimator("vastu-common", gen.frame, gen.u0, gen.v0, gen.wfp, gen.dfp, gen.plot.footprint, 1, ground=True)
    ranked = []
    for tree, extra in bands + cols:
        allr = rooms + extra
        rm = {r.id: r for r in allr}
        if T.structural_check(tree, allr, 0, gen.open_sides, gen.entry_side):
            continue
        _, why = T.access_requirements(allr, tree, 0, gen.wall, G.ground_roots(allr, T.entrance_room(allr)))
        if why:
            continue
        ranked.append((max(est.estimate(tree, rm, m) for m in (False, True)), tree, extra))
    ranked.sort(key=lambda x: -x[0])
    print(f"{len(ranked)} pass the structural and door checks")

    variants = [T.LayoutVariant(t, "ceiling", e) for _, t, e in ranked[:a.top]]
    G.enumerate_layouts = lambda *args, **kw: variants
    t0 = time.time()
    fcs = gen.solve_floor(0, rooms, n_floors, enough=None)
    print(f"{len(fcs)} valid layouts from the top {len(variants)} in {time.time() - t0:.0f}s")

    res = []
    for fc in fcs:
        v = evaluate_vastu(gen._plan([fc.floor], G.GeneratorInfo(), []), True, "vastu-common", "high")
        res.append((len(v.violations), -(v.score or 0), signature(fc.variant.tree), fc, v))
    res.sort(key=lambda x: (x[0], x[1]))
    for b, s, sig, fc, v in res[:5]:
        print(f"breaks {b} vastu {-s}  {sig.replace('f0_', '')} m={fc.mirrored}")
        print("    ", " ".join(f"{r.name.replace(' ', '')[:10]}:{r.zone}" for r in fc.floor.rooms))
        print("     miss:", [f"{o.room_name}:{o.actual_zone}:{o.outcome[:4]}" for o in v.outcomes if o.outcome != "met"])
    if res:
        print(f"\nCEILING (ground floor): vastu {-res[0][1]} with {res[0][0]} strict break(s)")
        top_v = min(res, key=lambda x: x[1])
        print(f"Highest Vastu whatever the breaks: {-top_v[1]} with {top_v[0]} strict break(s)")
    else:
        print("\nCEILING: no valid layout")
    if shipped:
        note = "whole building" if n_floors > 1 else "same floor"
        print(f"SHIPPED first option ({note}): vastu {shipped[0]} with {shipped[1]} strict break(s)  [{shipped[2]:.0f}s]")


if __name__ == "__main__":
    main()
