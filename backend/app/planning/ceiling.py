"""Vastu ceiling of a brief's ground floor: the best Vastu any two-band / two-column arrangement of its rooms reaches on
the footprint. Used by the job runner after the plans are saved (a note: "this is the best found" or "another arrangement
reaches more") and by scripts/vastu_ceiling.py.

Two searches over every arrangement of the room groups, merged and ranked by the search's own Vastu estimate:
  * two bands across the plot: each hub / room group in the front or the rear band (the entrance room in front),
    every order inside a band, every bedroom/bath orientation, with and without a passage band between the bands;
  * two columns running back from the road: an entrance foyer at the front of the hall column (the living room
    behind it), every other room in either column, every order and orientation.
The top N are sized by the generator (``solve_floor(only=...)``, nothing else about it changes) and each valid floor is
graded with the Vastu engine. A lower bound on what the footprint allows: the shipped families (vastu-grid, foyer pairs,
corridor...) are not in these searches.
"""
from __future__ import annotations

import itertools
import time
from dataclasses import dataclass

import app.planning.generator as G
import app.planning.topology as T
from app.planning.prerank import VastuEstimator
from app.planning.tree import Leaf, canonical_signature, signature, split
from app.rules.vastu import evaluate_vastu
from app.schemas.requirements import NormalizedRequirements, RoomInstance

TREE_CAP = 20000  # generated arrangements, both searches together (the script's default)
CEILING_MARGIN = 3.0  # points of Vastu another arrangement needs, at no more breaks, to be called better


def forms(g):
    """The ways a room group can be drawn: bedroom/bath in either order, side by side or stacked."""
    if g.kind == "bed":
        b, t = Leaf(g.ids[0]), Leaf(g.ids[1])
        return [split("u", [b, t]), split("u", [t, b]), split("v", [b, t]), split("v", [t, b])]
    return [T._group_node(g, False)]


class Budget:
    def __init__(self, cap: int):
        self.cap, self.n, self.hit = cap, 0, False

    def take(self) -> bool:
        if self.n >= self.cap:
            self.hit = True
            return False
        self.n += 1
        return True


def two_band(hubs, groups, entry, passage, budget):
    items = [[Leaf(h.id)] for h in hubs] + [forms(g) for g in groups]
    ids = [h.id for h in hubs] + [g.ids[0] for g in groups]
    seen, out = set(), []
    for with_pass in (False, True):
        for mask in range(1 << len(items)):
            front = [i for i in range(len(items)) if mask >> i & 1]
            rear = [i for i in range(len(items)) if not mask >> i & 1]
            if not front or not rear or ids.index(entry.id) not in front:
                continue
            for fp in itertools.permutations(front):
                for rp in itertools.permutations(rear):
                    for choice in itertools.product(*[items[i] for i in fp + rp]):
                        fn = split("u", list(choice[:len(fp)]))
                        rn = split("u", list(choice[len(fp):]))
                        bands = [fn, Leaf(passage.id), rn] if with_pass else [fn, rn]
                        tree = split("v", bands)
                        sig = canonical_signature(tree)
                        if sig in seen:
                            continue
                        if not budget.take():
                            return out
                        seen.add(sig)
                        out.append((tree, [passage] if with_pass else []))
    return out


def two_column(hubs, groups, foyer, budget):
    living = next((r for r in hubs if r.type == "living"), None)
    if living is None:
        return []
    others = [[Leaf(h.id)] for h in hubs if h is not living] + [forms(g) for g in groups]
    seen, out = set(), []
    for mask in range(1 << len(others)):
        a_items = [i for i in range(len(others)) if mask >> i & 1]
        b_items = [i for i in range(len(others)) if not mask >> i & 1]
        if not b_items:
            continue
        for ap in itertools.permutations(a_items + ["L"]):
            for bp in itertools.permutations(b_items):
                a_choices = [[Leaf(living.id)] if i == "L" else others[i] for i in ap]
                for ac in itertools.product(*a_choices):
                    for bc in itertools.product(*[others[i] for i in bp]):
                        col_a = split("v", [Leaf(foyer.id)] + list(ac))
                        col_b = split("v", list(bc))
                        for tree in (split("u", [col_a, col_b]), split("u", [col_b, col_a])):
                            sig = canonical_signature(tree)
                            if sig in seen:
                                continue
                            if not budget.take():
                                return out
                            seen.add(sig)
                            out.append((tree, [foyer]))
    return out


@dataclass
class Ceiling:
    best_vastu: float  # of the arrangement with the fewest strict breaks (ties: highest Vastu)
    best_breaks: int
    max_vastu: float  # the highest Vastu whatever the breaks
    max_breaks: int  # ... and its breaks
    arrangements: int  # generated, passing the structural and door checks
    solved: int  # sized and validated
    seconds: float
    signature: str = ""
    complete: bool = True  # False: the arrangement cap or the time limit cut the search short


def ground_vastu(plan, strength: str, profile: str = "vastu-common"):
    """The Vastu report of a plan's ground floor alone (what the ceiling grades)."""
    ground = plan.model_copy(update={"floors": [f for f in plan.floors if f.level == 0]})
    return evaluate_vastu(ground, True, profile, strength)


def supported(norm: NormalizedRequirements) -> bool:
    """One home on a rectangular footprint: what the two-band / two-column searches describe."""
    return (norm.apartment is None and norm.house_type != "twin" and not G.separate_homes(norm)
            and not norm.footprint_cuts_mm and norm.preferences.vastu_enabled
            and any(f.level == 0 for f in norm.floors))


def vastu_ceiling(norm: NormalizedRequirements, settings, top: int = 200, cap: int = 4000, time_limit: float = 60.0,
                  cancel=None) -> Ceiling | None:
    """The ceiling for the ground floor of ``norm`` (None when the brief is not one home on a plain footprint, or
    nothing validates). Stops at ``time_limit`` seconds and whenever ``cancel()`` is true: then ``complete`` is False."""
    if not supported(norm):
        return None
    t0 = time.monotonic()
    end = t0 + time_limit
    gen = G.LayoutGenerator(norm, settings, cancel=cancel or (lambda: False))
    if gen.cuts or gen.wings:
        return None
    n_floors = len([f for f in norm.floors if f.level >= 0])
    rooms = [f for f in norm.floors if f.level == 0][0].rooms
    rooms = [r for r in rooms if r.type != "parking" or r.spec.required]
    groups = T._groups(rooms, set(), gen.wall)
    hubs = [r for r in rooms if r.type in T.HUB_TYPES]
    if not hubs:
        return None
    passage = T.auto_room(0, "passage", "Passage", None)
    foyer = RoomInstance(id=f"f0{T.FOYER_SUFFIX}", type="lobby", name="Entrance Foyer", level=0, provenance="inferred",
                         spec=T.snapshot("lobby").model_copy(update={"min_short_mm": T.FOYER_MIN_MM,
                                                                     "target_area_m2": 3.5, "max_aspect": 2.5}))
    entry = T.entrance_room(rooms)
    budget = Budget(cap)
    bands = two_band(hubs, groups, entry, passage, budget)
    cols = two_column(hubs, groups, foyer, budget)
    complete = not budget.hit

    # (the user's own profile ranks the candidates: a fixed one would rank them by other zones than the plans are graded on)
    est = VastuEstimator(norm.preferences.vastu_profile, gen.frame, gen.u0, gen.v0, gen.wfp, gen.dfp, gen.plot.footprint, 1,
                         ground=True)
    ranked = []
    for tree, extra in bands + cols:
        if time.monotonic() > t0 + 0.4 * time_limit or (cancel and cancel()):
            complete = False
            break
        allr = rooms + extra
        rm = {r.id: r for r in allr}
        if T.structural_check(tree, allr, 0, gen.open_sides, gen.entry_side):
            continue
        _, why = T.access_requirements(allr, tree, 0, gen.wall, G.ground_roots(allr, T.entrance_room(allr)))
        if why:
            continue
        ranked.append((max(est.estimate(tree, rm, m) for m in (False, True)), tree, extra))
    ranked.sort(key=lambda x: -x[0])
    variants = [T.LayoutVariant(t, "ceiling", e) for _, t, e in ranked[:top]]
    if not variants:
        return None
    gen.deadline = end
    fcs = gen.solve_floor(0, rooms, n_floors, enough=None, only=variants)
    if (cancel and cancel()) or time.monotonic() >= end:
        complete = False
    res = []
    for fc in fcs:
        v = evaluate_vastu(gen._plan([fc.floor], G.GeneratorInfo(), []), True, norm.preferences.vastu_profile,
                           norm.preferences.vastu_strength)
        res.append((len(v.violations), -(v.score or 0.0), signature(fc.variant.tree)))
    if not res:
        return None
    res.sort()
    top_v = min(res, key=lambda x: x[1])
    return Ceiling(best_vastu=-res[0][1], best_breaks=res[0][0], max_vastu=-top_v[1], max_breaks=top_v[0],
                   arrangements=len(ranked), solved=len(res), seconds=time.monotonic() - t0, signature=res[0][2],
                   complete=complete)


def ceiling_note(norm: NormalizedRequirements, settings, shown, time_limit: float = 60.0, cancel=None) -> dict | None:
    """The note for a job's result, from the first option shown: whether another arrangement of the ground floor
    reaches more Vastu (fewer strict breaks, or 3 points more with no more breaks) or this is the best the search found.
    None when the search does not apply or found no valid arrangement."""
    c = vastu_ceiling(norm, settings, time_limit=time_limit, cancel=cancel)
    if c is None:
        return None
    rep = ground_vastu(shown.plan, norm.preferences.vastu_strength, norm.preferences.vastu_profile)
    have, breaks = rep.score or 0.0, len(rep.violations)
    better = c.best_breaks < breaks or (c.best_breaks <= breaks and c.best_vastu >= have + CEILING_MARGIN)
    where = "the ground floor of this plot" if len([f for f in norm.floors if f.level >= 0]) > 1 else "this plot"
    if better:
        text = (f"Another arrangement of these rooms reaches Vastu {c.best_vastu:.0f} with {c.best_breaks} strict "
                f"break(s) on {where} (the first option: {have:.0f}, {breaks}); it is not among the options shown.")
    else:  # (found, not proved: the search covers two-band and two-column arrangements, up to its limits)
        text = (f"This is the best Vastu arrangement found for {where} and its room list "
                f"({c.solved} sized arrangements searched; none does better than {have:.0f} with {breaks} strict break(s)).")
    return {"better": better, "note": text, "ceiling_vastu": round(c.best_vastu, 1), "ceiling_breaks": c.best_breaks,
            "shown_vastu": round(have, 1), "shown_breaks": breaks, "arrangements": c.solved, "complete": c.complete,
            "seconds": round(c.seconds, 1)}
