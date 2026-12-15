"""A narrow independent house of separate homes that the usual search cannot plan: placed freely, with every relaxation said.

The usual search arranges the ground floor from slicing patterns, with the stair lobby, a home's rooms and the
staircase side by side. On a 16-17 ft wide plot those patterns leave no valid ground floor, yet one exists: the
staircase beside a narrow entrance passage, the home's rooms placed freely round them (``planning/free_place.py``, in its
exact mode: fine cells, the sizer's own wall allowances), and every upper home entered straight off the stair landing.

This module builds the brief that the free proposer plans (the same requirements, with exactly these changes, each one
told to the user as a plain sentence on every option):

* the rooms at the building-code minimum sizes (``sizing.compact_rooms``, code minimum);
* each upper home opens off the stair landing, with no stair lobby (``generator.landing_stair``);
* the ground-floor entrance lobby is a passage about 1.2 m wide (a front door and a person's width);
* an optional car parking is left out (it cannot stand beside the staircase on this width);
* the staircase keeps its standard dimensions (175 mm risers, 250 mm treads, 0.9 m flights): nothing is relaxed there;
* an open kitchen that does not fit is planned as a room (the usual ``closed_kitchen`` note).

It runs only after the normal search, its retries and the free proposer's own refusal rules have been through, so a brief
that plans today is never touched. Plans pass the same validator as every other plan.
"""
from __future__ import annotations

import math
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import Settings
from app.domain.footprint import COMMON, unit_of
from app.domain.units import format_length
from app.planning import free_place as FP
from app.planning.assemble import stair_min_long_mm
from app.planning.generator import (
    GenerationCancelled,
    LayoutGenerator,
    landing_stair,
    separate_homes,
)
from app.planning.sizing import closed_kitchen, compact_rooms
from app.planning.topology import PORCH_MAX_WIDTH_MM
from app.schemas.requirements import Assumption, NormalizedRequirements

NARROW_FREE_SECONDS = 45.0  # the most a failing narrow job is made to wait for this fallback (all its tries together)
ENTRY_PASSAGE_MM = 1200.0  # the entrance passage's clear width: a 1.0 m front door with room beside it
STAIR_SHORT_MM = 1825.0  # two 0.9 m flights
SCAN_STEP_MM = 152.4  # the width scan of the failure message: half a foot
SCAN_STEPS = 12
TRY_SHARES = (0.6, 0.4)  # of the time: the brief as asked, then its kitchen as a room

NOTE_ID = FP.NARROW_NOTE_ID
BASE_NOTE = ("Placed freely, because the usual layout patterns find no arrangement on this narrow plot: the staircase stands "
             "beside a narrow entrance passage (about 1.2 m wide) on the ground floor, the rooms are placed freely round them "
             "at the building-code minimum sizes, and each home above opens straight off the stair landing. The staircase "
             "itself is the standard one (175 mm risers, 250 mm treads, 0.9 m flights).")
PARKING_NOTE = "Car parking is left out: a car bay does not fit beside the staircase on this width."
SHORT_LABEL = "Placed freely: stairs beside a narrow passage, rooms at code-minimum sizes"


@dataclass
class NarrowResult:
    candidates: list
    note: str  # one sentence on what was relaxed (also on every option's trade-offs)
    seconds: float
    kitchen_closed: bool = False
    stats: dict | None = None  # the search statistics of the run that planned


def eligible(req: NormalizedRequirements) -> bool:
    """A brief this fallback may try: an independent house of separate homes (a kitchen on two or more floors, each its
    own home sharing the staircase) on a rectangular plot no wider than a car-porch plot, up to a ground floor and two
    floors above it, with no basement, lift, stilt floor or irregular shape."""
    sb = req.setbacks_mm or {"left": 0.0, "right": 0.0}
    if req.house_type != "independent" or req.apartment is not None or req.footprint_cuts_mm or req.basement_parking:
        return False
    if req.frontage_mm - sb.get("left", 0.0) - sb.get("right", 0.0) > PORCH_MAX_WIDTH_MM:
        return False
    if any(f.level < 0 or f.use == "parking" for f in req.floors) or any(r.type == "lift" for f in req.floors for r in f.rooms):
        return False
    if not separate_homes(req) or sum(1 for f in req.floors if f.level >= 0) > FP.MAX_FLOORS:
        return False
    if any(r.type == "parking" and r.spec.required for f in req.floors for r in f.rooms):
        return False  # (a parking that must be there cannot be left out)
    return True


def _spec(r, **kw):
    requested = r.spec.requested_min_width_mm
    if requested is not None:
        kw["min_short_mm"] = max(requested, kw.get("min_short_mm", r.spec.min_short_mm))
        kw["min_long_mm"] = max(kw["min_short_mm"], kw.get("min_long_mm", r.spec.min_long_mm))
    return r.model_copy(update={"spec": r.spec.model_copy(update=kw)})


def variant(req: NormalizedRequirements, passage_mm: float = ENTRY_PASSAGE_MM) -> NormalizedRequirements | None:
    """The brief the free proposer plans (see the module doc), or None when the changes do not apply (no stair lobby)."""
    parked = any(r.type == "parking" for f in req.floors for r in f.rooms)
    floors = [f.model_copy(update={"rooms": [r for r in f.rooms if r.type != "parking"]}) for f in req.floors]
    base = req.model_copy(update={"floors": floors})
    tight = compact_rooms(base, code_minimum=True) or base
    long_mm = stair_min_long_mm(tight.wall_spec.floor_to_floor_mm)

    def shape(r):
        if r.type == "staircase":
            area = round(STAIR_SHORT_MM * long_mm / 1e6 - 0.005, 2)
            return _spec(r, min_short_mm=STAIR_SHORT_MM, min_long_mm=long_mm, min_area_m2=area,
                         target_area_m2=round(area + 0.8, 2), max_aspect=2.6)
        if r.type == "lobby" and unit_of(r.unit) == COMMON:
            return _spec(r, min_short_mm=passage_mm, min_long_mm=1500.0, min_area_m2=round(passage_mm * 1.5e-3, 2),
                         target_area_m2=3.0, max_aspect=8.0)
        return r
    floors = [f.model_copy(update={"rooms": [shape(r) for r in f.rooms]}) for f in tight.floors]
    tight = tight.model_copy(update={"floors": floors})
    landed = landing_stair(tight)
    if landed is None:
        return None
    # the home-to-stair walls are built as ordinary inner walls (115 mm); the sizer reserves a "party" wall for them
    # unless told they are no thicker: with one home to a floor there is no wall between two homes at all
    wall = landed.wall_spec.model_copy(update={"party_mm": landed.wall_spec.interior_mm})
    notes = [*landed.assumptions, Assumption(id=NOTE_ID, message=BASE_NOTE + (" " + PARKING_NOTE if parked else ""),
                                             field="floors")]
    return landed.model_copy(update={"wall_spec": wall, "assumptions": notes})


def _try(req: NormalizedRequirements, settings: Settings, seconds: float, cancel: Callable[[], bool],
         progress: Callable[[str, dict], None]):
    s = settings.model_copy(update={"generation_timeout_seconds": max(5.0, seconds)})
    gen = LayoutGenerator(req, s, cancel, progress, fallbacks=False, free_place=True)
    if FP.free_place_unsupported(gen):
        return None
    return gen.run()


def run(req: NormalizedRequirements, settings: Settings, cancel: Callable[[], bool] = lambda: False,
        progress: Callable[[str, dict], None] | None = None, seconds: float = NARROW_FREE_SECONDS) -> NarrowResult | None:
    """Plans for ``req`` placed freely with the relaxations of ``variant`` (None when the brief is not eligible or nothing
    plans). The brief as asked first, then with its open kitchens as rooms; all tries within ``seconds``."""
    progress = progress or (lambda stage, info: None)
    if not eligible(req):
        return None
    t0 = time.monotonic()
    parked = any(r.type == "parking" for f in req.floors for r in f.rooms)
    tries = [("", variant(req))]
    closed = closed_kitchen(req)
    if closed is not None:
        tries.append(("kitchen", variant(closed)))
    for (kind, v), share in zip(tries, TRY_SHARES if len(tries) > 1 else (1.0,)):
        if v is None:
            continue
        left = seconds - (time.monotonic() - t0)
        if left < 5.0 or cancel():
            break
        progress("generating_candidates", {"retry": "placed freely round a narrow passage" + (" (kitchen as a room)" if kind else "")})
        out = _try(v, settings, min(left, seconds * share), cancel, progress)
        if out is None or not out.candidates:
            continue
        note = BASE_NOTE + (" " + PARKING_NOTE if parked else "")
        if kind:
            note += " The open kitchen is planned as a kitchen room: no free layout keeps it open."
        for c in out.candidates:
            c.plan.requirements_fingerprint = req.fingerprint()
            c.plan.generator = c.plan.generator.model_copy(update={"family": FP.FAMILY})  # (the web app badges it)
            c.compromises = [SHORT_LABEL, *c.compromises][:10]
        return NarrowResult(out.candidates, note, time.monotonic() - t0, bool(kind), out.stats)
    return None


def threshold_hint(req: NormalizedRequirements, settings: Settings, cancel: Callable[[], bool] = lambda: False,
                   budget: float = 12.0) -> str | None:
    """For a narrow brief that no arrangement fits, the width at which its ground floor first does (in half-foot steps, the
    plot's length kept), in plain words: ``works from 16 ft wide``. The proposer's own quick answer for the ground floor
    at the code-minimum sizes (a floor above can need more, which the sentence says). None when no width up to
    SCAN_STEPS half-feet wider fits or the brief is not eligible."""
    if not eligible(req) or req.unit != "ft":
        return None
    t0 = time.monotonic()
    sb = req.setbacks_mm or {"left": 0.0, "right": 0.0, "front": 0.0, "rear": 0.0}
    for k in range(0, SCAN_STEPS + 1):
        if cancel() or time.monotonic() - t0 > budget:
            return None
        extra = k * SCAN_STEP_MM
        for as_room, kitchens in ((False, req), (True, closed_kitchen(req))):
            if kitchens is None:
                continue
            v = variant(kitchens.model_copy(update={"frontage_mm": req.frontage_mm + extra}))
            if v is None:
                continue
            gen = LayoutGenerator(v, settings, cancel, fallbacks=False, free_place=True)
            if FP.free_place_unsupported(gen):
                return None
            ground = [f for f in v.floors if f.level == 0][0]
            variants, rep = FP.free_place_variants(gen, list(ground.rooms), 0, time.monotonic() + 4.0, 1, None, 2.0, 3.0)
            if rep.solutions and k == 0:
                return None  # (fits at this width: the failure is on another floor, no width to name)
            if rep.solutions:
                width = req.frontage_mm - sb.get("left", 0) - sb.get("right", 0) + extra
                kitchen = " (with the kitchen as a room of its own)" if as_room and closed_kitchen(req) is not None else ""
                return (f"Placed freely at the code-minimum sizes, the ground floor of this brief first fits from about "
                        f"{format_length(width, 'ft')} wide at this length{kitchen}; the floors above may need a little more.")
    return None
