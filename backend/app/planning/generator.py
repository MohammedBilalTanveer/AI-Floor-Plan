"""Candidate generation pipeline (deterministic, LLM-free).

  normalized requirements
    -> footprint (local road frame, solver grid)
    -> per floor: topology enumeration -> structural pruning -> CP-SAT sizing
       (parallel) -> mirror variants -> walls/openings -> floor validation
    -> upper floors solved around the ground-floor staircase (pinned)
    -> full building validation -> Vastu -> explainable scoring -> ranking
    -> optional rooms dropped (lowest priority first) only if nothing is valid
    -> infeasibility report when no valid candidate exists
"""
from __future__ import annotations

import dataclasses
import itertools
import math
import time
import uuid
from contextvars import ContextVar
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.catalog import BASEMENT_PARKING_ID, BATH_CAP_M2, CAR_LIFT_MM, CATALOG, PASSAGE_MAX_WIDTH_MM, lobby_cap_m2
from app.domain.findings import Candidate, ValidationReport
from app.domain.geometry import Rect
from app.domain.footprint import COMMON, HOME, SIDE_PATH_MIN_MM, VERTICAL_TYPES, Entrance, FootprintSpec, unit_of
from app.domain.orientation import LocalFrame, zone_area_shares_in
from app.domain.plan import BuildingPlan, FloorPlan, GeneratorInfo, PlotGeometry
from app.domain.units import (floor_units, format_area, format_length, format_length_with_unit, snap_step_units,
                              solver_grid_mm)
from app.planning.fitbound import fits
from app.planning.anchor_family import ANCHOR_FAMILY, ANCHOR_RESERVE, AnchorCounter, anchor_variants, rank_anchor_variants
from app.planning.around_core import around_core
from app.planning.assemble import build_floor, stair_min_long_mm
from app.planning.free_place import free_place_unsupported
from app.planning.halls import merge_strip_passages, name_wide_halls
from app.planning.trace import Explored, explain, passage_m2
from app.planning.prerank import (
    WASTED_PASSAGE_RANK,
    AnchorEstimator,
    VastuEstimator,
    adjacency_prior,
    approx_cells,
    wasted_passages,
)
from app.planning.scoring import score_candidate
from app.planning.selection import LEAD_NOTE, assemble_candidate, diverse, reorder, select_final
from app.planning.solver import (CORE_LOBBY_DEPTH_CAP, ROOM_GROWTH_CAP, STAIR_SOFT_WIDTH, STAIR_WASTE, JointPart, SizingResult,
                                 solve_joint, solve_tree)
from app.planning.stretched import trim_candidate
from app.planning.swap import swap_candidate
from app.planning.workclock import CURRENT, WorkClock
from app.planning.topology import (
    LINEAR,
    LINEAR_RATIO,
    LayoutVariant,
    access_requirements,
    auto_room,
    entrance_room,
    enumerate_layouts,
    floor_unit,
    CELL_POS,
    BASEMENT_DOOR_FAMILY,
    CORE_DOOR_FAMILY,
    DOOR_FAMILIES,
    CORE_LOBBY,
    PORCH_MAX_WIDTH_MM,
    REAR_CORE,
    STILT_PORCH,
    ZoneSeeds,
    _group_node,
    _groups,
    rooms_type,
    side_entry,
    _core_too_deep,
    stair_lobby,
    structural_check,
)
from app.planning.sizing import (COMPACT, OPEN_HALLS, SIZED_HOUSE_FACTORS, SIZED_NOTE_ID, closed_kitchen, compact_rooms,
                                 has_kitchen, sized_footprint)
from app.planning.shape import compose, cut_cells, outside_rooms, wing_plan, with_cuts
from app.planning.tree import Leaf, group_node, is_outside, leaves, mirror, relabel, signature, swap_nodes, touching
from app.rules.anchors import ranks_by_anchors
from app.rules.vastu import STRICT_STRENGTHS, evaluate_vastu, grading, load_profile, room_credit, parent_profile_id, steered_rules, violations
from app.schemas.requirements import Assumption, NormalizedRequirements, RoomInstance
from app.services.requirements import MAX_FLOORS_SUPPORTED, MIN_TWIN_HOME_WIDTH_MM, floor_name
from app.validation.validator import validate_floor, validate_plan, wall_alignment_ratio

log = get_logger("generator")
GENERATOR_VERSION = "1.2.0"
# extra weight (per upper floor) on a well-placed ground-floor staircase when Vastu is selected: the
# ground stair fixes the stair on every floor above, so it should steer which stacks are built first
STAIR_VASTU_BONUS = {"low": 4.0, "balanced": 8.0, "high": 14.0}
# distinct ground-floor staircase positions to try for multi-storey houses (each costs one upper-floor search)
MAX_STAIR_POSITIONS = 40
# On several storeys the anchor-first ground floors (planning/anchor_family.py) are stacked only after the usual walk,
# as extra options: at most this many, each with its own staircase position, and only while this share of the time
# budget is still left. They can add houses, never take the usual ones' places or their time (F-013).
STORE_HELD_OVER = 2.5  # (F-022) a store or utility room sized over this many times its target ...
STORE_HELD_TO = 2.0  # ... is sized again held to this many times it, kept only where no worse in every respect
HELD_WATCH = ("store", "utility", "bathroom", "toilet", "kitchen", "pooja", "lobby")  # none of these grows oversized
ANCHOR_STACKS = 6
ANCHOR_TIME_SHARE = 0.08  # of the generation time limit, for anchor-first trees per job on several storeys
ANCHOR_STACK_RESERVE = 0.35
DOOR_TOTAL_SLACK = 1.0  # points of overall score a door arrangement may give up against the best usual one
DOOR_STACKS = 8  # houses built on the ground floors of the stair-row-with-entry-lobby arrangements, on top of the usual ones
# stair-first search (multi-storey houses, strict Vastu): staircase cells tried, the share of the remaining time the stage
# may use, the ground layouts stacked per cell, and the places along a footprint side a cell is tried at
STAIR_FIRST_ENABLED = True
STAIR_FIRST_CELLS = 2  # cells that give a house, at most
STAIR_FIRST_TRIES = 48  # cells looked at (a cell no ground floor fits round costs a tenth of a second)
STAIR_FIRST_SHARE = 0.35
STAIR_FIRST_PER_CELL = 1
STAIR_FIRST_SPOTS = (0.0, 0.25, 0.5, 0.75, 1.0)
AROUND_CORE_MAX = 40  # upper-floor arrangements cut round the fixed staircase, solved on top of the usual ones
# how much the anchor estimate (stairs near the door, off its hall; kitchen off the dining) weighs in the
# pre-ranking, next to the Vastu estimate (-1..1) and the wasted-passage penalty
ANCHOR_RANK = 0.6
# Door-pair prior of real homes (ResPlan) in the ranker: a tie-breaker next to the Vastu estimate, which spans -1..1
# (0.1 = 5 % of that range; 0 switches it off)
ADJ_RANK = 0.1
# above this many solver-grid units along the longer footprint side, the grid is coarsened
MAX_GRID_UNITS = 600
# stop searching ground-floor arrangements once this many valid layouts exist
GROUND_ENOUGH_SINGLE = 48
GROUND_ENOUGH_MULTI = 120
GROUND_TIME_SHARE = 0.5  # the most of the time left a ground floor of several storeys takes once it has layouts
# floors fitted around a staircase chosen by another floor (upper-led fallback) need only a few layouts each
PINNED_ENOUGH = 12
# upper floors solved around a ground-floor staircase: enough good layouts to pick the best-aligned one
UPPER_ENOUGH = 24
# F-004 (wide, shallow multi-storey footprints): a shallow ground floor holding the shared staircase and its lobby has
# very few workable arrangements (2 of 1,676 on a 63 x 23 ft plot), and the usual tree budget can end before the first.
# On such a footprint, when the whole chain of searches and retries has found no plan, one last search runs with this
# many times the layout trees (up to WIDE_SEARCH_TREES_MAX) in the time the job has left. Only then: plans found today
# cost nothing more (measured: widening the first search instead made such houses 2-4x slower and lost one to the
# deadline).
# (F-021) a house stacked only with the linear rows still lets the retries run, with this
# share of the time limit (never past the job's end): they planned such houses before the linear rows existed (73 x 30
# ft, two storeys: 57.9 Vastu against 11.4), and took that long to (90-290 s); a quarter of it found none of them
LINEAR_FALLBACK_SHARE = 1.0
# (F-027) ... and the whole plot's search with those retries ends this share of the time limit after it began: where the
# search itself took its whole limit (58 x 25, 74 x 24, 79 x 25 ft stilt houses) a further full limit of retries found
# nothing better, while where they did (79 x 32, 78 x 29 ft stilt, 73 x 30 ft) the search had ended early
LINEAR_TOTAL_SHARE = 1.6
MIN_LINEAR_RETRY_S = 10.0  # a retry after linear houses runs only with at least this much time left
USUAL_AFTER_LINEAR_MAX = 3  # (F-027) times in a row the usual search may fail where the linear rows went first and found
# nothing, before a wide, shallow upper floor stops trying it there (it planned 3 of 558 such stair positions on the 35 wide
# multi-storey benchmark cases, none of them over a stilt floor, at about 1.3 s for each failure)
LINEAR_FIRST_AFTER = 2  # stair positions a wide, shallow upper floor's usual search may fail round before the linear rows go first (F-021)
WIDE_SEARCH_FACTOR = 4
WIDE_SEARCH_TREES_MAX = 960
MIN_WIDE_SEARCH_S = 20.0  # the last, wider search only runs with at least this much time left
WIDE_SHALLOW_RATIO = 2.0  # footprint width along the road / depth at or above which a footprint is wide and shallow
# the upper-led fallback tries at most this many staircase positions, from a lighter lead-floor search
LEAD_STAIR_POSITIONS = 16
LEAD_ENOUGH = 60
# arrangements are solved in batches of this size; early stopping is only checked between batches
SOLVE_BATCH = 8
EXPLAIN_TREES = 5  # a floor with no layout: its best-ranked arrangements are re-solved to find what clashes
EXPLAIN_TREE_S = 2.0  # ... each for at most this long
EXPLAIN_BUDGET_S = 8.0  # ... and the whole explanation for at most this long
# last-resort joint solve (ground + one upper floor sharing one staircase): pairs tried, solver time each
# a dog-leg staircase and a house lift never need more than this: a bigger cell is wasted floor (on a stilt
# floor the parking takes the rest; elsewhere the halls and rooms do)
STAIR_CAP_M2 = 12.0
STAIR_MAX_SHORT_MM = 2300.0  # a dog-leg's well: two flights of about 1.1 m and the gap between them, no wider
# a staircase cell this much wider than that (a stair stretched under the lift and its lobby, 3.6 m across) is a wide
# empty well: such layouts are dropped whenever the search found others (soft in the solver, so no brief is lost)
STAIR_OVERSIZED_MM = STAIR_MAX_SHORT_MM + 600.0
# no room grows past this many times its standard (target) area: (living / dining / lounge, every other room)
ROOM_GROWTH = (2.0, 1.6)
SIZED_TIME_SHARE = 0.35  # of the time limit, for each try of a house sized to its rooms ...
SIZING_BUDGET_SHARE = 0.5  # ... and for all of them together
FREE_SIZED_SHARE = 0.6  # a free-placement run's one try of a house sized to its rooms (its time limit is hard)
MIN_SIZING_TRY_S = 10.0
ROOM_GROWTH_LOOSE = (3.0, 2.5)  # ... and when a ground floor finds no layout within that
# with a lift beside the stair lobby, the staircase behind them is as wide as both (about 3.1 m by 3.8 m and more):
# a 12 m2 cap ruled out every lift core on most plots
STAIR_CAP_LIFT_M2 = 15.0
LIFT_CAP_M2 = 4.0
TWIN_NOTES = {
    "mirrored": "Mirrored twins: the two homes are mirror images, meeting at the party wall",
    "repeated": "Repeated twins: both homes are laid out the same way round",
}
TWIN_PAIR_K = 3  # twins with different homes: each home's best plans, every one tried beside each of the other's
SIDE_PATH_FOR = {"south": "east", "west": "north"}  # the road -> the side whose walkway reaches the north-east
SIDE_PATH_RESERVE_MM = 1000.0  # the walkway kept when the user asks for one where the setback is narrower
MIN_SIDE_PATH_S = 10.0  # the least time left for the side-path plans to be tried
MIN_OTHER_ROAD_S = 10.0  # the least time left for a corner plot's plans with the main door on its other road
MIN_TWIN_RUN_S = 8.0  # ... and the least time one home's search gets, the job's time shared between them
BASEMENT_ROOM_CAP = 2.0  # x the room's usual target area
MAX_JOINT_PAIRS = 60
# below this buildable width a lift (which stands behind the staircase) is the usual reason nothing fits
LIFT_NARROW_MM = 9000.0
JOINT_DETERMINISTIC_TIME = 0.5
# strict Vastu: a floor layout loses this much of its ranking score per placement Vastu rules out, so the stacks built
# first (and the single-floor options kept) follow Vastu. (A wider second search when every option still broke Vastu
# was measured on the scenario matrix: it cost time and found no better plan, so there is none.)
STRICT_FLOOR_PENALTY = 15.0
# a stair lobby with its staircase right behind it: at most this deep, so the stairs start just inside the main door
CORE_LOBBY_DEPTH_MM = 2400.0
# with strict Vastu the plans built first all follow Vastu; this many more are built from the floor layouts that work best,
# Vastu aside, so a clearly better layout can be shown beside them as an alternative
LAYOUT_FIRST_STACKS = 3
# strict Vastu: houses built beyond the usual number while one could still break fewer placements than the best so far
STRICT_EXTRA_STACKS = 12
STRICT_EXTRA_RESERVE = 0.5  # ... and only while at least this share of the time budget is left
STAIR_RULE = "V-STAIR"
# Strict Vastu: the solver pulls each room towards its preferred zone (cost per grid unit of the room outside it, per unit
# of the rule's weight; a kitchen's rule weighs 3). Measured over the Vastu scenarios, weaker pulls changed nothing (room
# sizes outweigh them) and in Balanced mode a pull this strong cost one plan nine Vastu points, so only Strict uses it.
VASTU_PULL = {"low": 0.0, "balanced": 0.0, "high": 40000.0}
# Vastu: after the search, the best layouts are tried again with two rooms swapped (the most promising swaps by the Vastu
# estimate only). The entrance hall, staircase, lobbies, parking and passages stay put.
PULL_TIME_SHARE = 0.5  # of a solve's time budget, for the pulled re-solve (a refinement of a layout already sized)
MAIN_SNAP_MM = 300.0  # the main rectangle of an irregular house snaps to an outline or cut edge this close
WING_FILLERS = 6  # what may stand in one wing (rooms of the program, parking, open space)
WING_ASSIGNMENTS = 12  # combinations of those across the wings
WING_TREES = 40  # arrangements of the main rectangle per combination
SWAPPABLE = frozenset({"bedroom", "bathroom", "kitchen", "dining", "study", "pooja", "store", "utility", "family_lounge"})
SWAP_BASES = 5
SWAPS_PER_BASE = 2
SWAP_MAX = 10
# Vastu at "high", one-storey houses: swaps tried on more of the best layouts (scripts/vastu_bench.py: +8 on a west road,
# +3 on a 3BHK). Not for taller houses, whose search runs to its time limit: there the time is better spent stacking.
SWAP_LIMITS_HIGH = (8, 3, 20)
SWAP_MIN_GAIN = 0.02  # the estimated Vastu gain (on a -1..1 scale) a swap must promise to be solved


PRIORITY_RANK = {"low": 0, "medium": 1, "high": 2}


def removal_hint(rooms) -> list:
    """The one room a "Try without ..." hint names (I-1): an optional room before a required one, then the lowest
    priority (by rank, never alphabetically: "high" sorts before "low"), then the largest target area. Only rooms of the
    kinds a family can do without or shrink; none when there is no such room."""
    pool = [r for r in rooms if r.type in ("bedroom", "study", "pooja", "store", "utility")]
    return sorted(pool, key=lambda r: (bool(getattr(r.spec, "required", True)),
                                       PRIORITY_RANK.get(getattr(r.spec, "priority", "medium"), 1),
                                       -r.spec.target_area_m2, r.id))[:1]


class GenerationCancelled(Exception):
    pass


@dataclass
class FloorCandidate:
    level: int
    variant: LayoutVariant
    mirrored: bool
    rooms: list[RoomInstance]
    cells_g: dict[str, tuple[int, int, int, int]]
    floor: FloorPlan
    objective: float
    status: str
    score: float = 0.0  # what the search ranks floor layouts by (with strict Vastu, its breaks cost)
    functional: float = 0.0  # how well the floor works, before any preference
    # strict Vastu breaks of this floor alone: its rooms', and its staircase's (graded once for the whole building)
    room_breaks: int = 0
    stair_breaks: int = 0
    anchor_key: tuple[int, float] | None = None
    exact_anchors: tuple[str, ...] = ()
    vastu_score: float | None = None  # this floor alone (Vastu on)
    loosened: bool = False  # (F-017) an upper floor found only once its rooms could grow further (the cap's retry)
    resize: object = None  # (F-022) the same arrangement sized again with extra caps (None: not available)
    all_rooms: list | None = None  # the rooms it was sized with (the program and what the topology added)
    anchor_states: tuple[tuple[str, str], ...] = ()  # (anchor, status) of this floor alone, ranked by or not

    def with_car_lift(self, at: Rect) -> "FloorCandidate":
        """This floor with a car lift's platform at ``at`` (world mm): a copy, the floor may be shared."""
        return dataclasses.replace(self, floor=self.floor.model_copy(update={"car_lift": at}))


@dataclass
class FloorStats:
    level: int
    trees: int = 0
    pruned: Counter = field(default_factory=Counter)
    solver: Counter = field(default_factory=Counter)
    invalid: Counter = field(default_factory=Counter)
    valid: int = 0
    zone_diagnostics: list = field(default_factory=list)
    seconds: float = 0.0
    pulled: int = 0  # strict Vastu: arrangements also sized with the rooms pulled towards their zones
    swaps: int = 0  # Vastu: layouts tried again with two rooms swapped
    held: int = 0  # (F-022) options shown whose oversized store or utility room was sized again to a usual size
    anchor_trees: int = 0  # anchor-first arrangements solved on top of the usual search (planning/anchor_family.py)
    # the last call that gave this floor no layout: (job, fixed, caps, contain, sides) of its best-ranked arrangements,
    # kept so the report can say what clashed (``_explain``)
    top_jobs: list = field(default_factory=list)


VASTU_GRADE = {"met": 2, "partially_met": 1, "partly_met": 1}


def _vastu_no_worse(new, old) -> bool:
    """Every Vastu placement graded at least as well as before (met / partly met / not met, per rule, floor and the
    room the rule is about), and none more broken: a room's share of its zone may shift a little, its grade may not."""
    def grades(rep):
        out: dict[tuple, list[int]] = {}
        for o in rep.outcomes:
            key = (o.rule_id, o.level, o.title)
            out.setdefault(key, []).append(VASTU_GRADE.get(str(getattr(o.outcome, "value", o.outcome)), 0))
        return {k: sorted(v) for k, v in out.items()}
    g_new, g_old = grades(new), grades(old)
    if set(g_new) != set(g_old):
        return False
    return all(len(g_new[k]) == len(g_old[k]) and all(a >= b for a, b in zip(g_new[k], g_old[k])) for k in g_old)


def _stair_oversized(floor: FloorPlan) -> bool:
    """A staircase cell far wider than its flights need (its short side past STAIR_OVERSIZED_MM)."""
    return any(r.type == "staircase" and min(r.rect.w, r.rect.h) > STAIR_OVERSIZED_MM for r in floor.rooms)


@dataclass
class GenerationOutcome:
    candidates: list[Candidate]
    infeasibility: dict | None
    stats: dict
    dropped_rooms: list[str]


def program(rooms: list[RoomInstance]) -> list[tuple]:
    """What a floor asks for, independent of its level (room ids carry the level)."""
    index = {r.id: i for i, r in enumerate(rooms)}
    # a flat on each floor has its own unit name; "the floor's own home" vs "common" is what must match
    own = {r.unit for r in rooms if unit_of(r.unit) not in (COMMON, HOME)}
    # a building's common lobby is the same room on every floor, whatever the ground floor's is called
    return [(r.type, "common lobby" if r.type == "lobby" and unit_of(r.unit) == COMMON else r.name, r.is_master,
             "own" if r.unit in own else r.unit, index.get(r.attached_to) if r.attached_to else None, r.spec)
            for r in rooms]


_RUN_DEPTH: ContextVar[int] = ContextVar("_RUN_DEPTH", default=0)  # run() calls under way in this context

COMPACT_STAIR_NOTE = ("On this plot the staircase is compact: there is no room for a landing at the foot of the stairs, "
                      "so the flights start at the wall. A larger plot, or fewer or smaller rooms, gives it that landing.")
COMPACT_STAIR_MM = (3000.0, 6.0, 6.0)  # the compact staircase's minimum length, minimum and target area


def compact_stair(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """The same request with a compact staircase (no floor landing at its foot): the fallback for a plot too tight
    for a proper one. None when the request has no staircase or already asks for a compact one."""
    long_mm, area, target = COMPACT_STAIR_MM
    stairs = [r for f in req.floors for r in f.rooms if r.type == "staircase"]
    if not stairs or all(r.spec.min_long_mm <= long_mm for r in stairs):
        return None
    floors = []
    for f in req.floors:
        rooms = [r.model_copy(update={"spec": r.spec.model_copy(update={"min_long_mm": long_mm, "min_area_m2": area, "target_area_m2": target})})
                 if r.type == "staircase" else r for r in f.rooms]
        floors.append(f.model_copy(update={"rooms": rooms}))
    notes = [*req.assumptions, Assumption(id="compact_stair", message=COMPACT_STAIR_NOTE, field="floors")]
    return req.model_copy(update={"floors": floors, "assumptions": notes})


STAIR_INSIDE_NOTE = ("On this plot the staircase could not stand in an entrance lobby of its own, so it is inside the "
                     "home, joining the floors as in a duplex. A larger plot, or fewer or smaller rooms, leaves room "
                     "for the stair lobby.")


SHARED_STAIR_FAILED = ("Every floor has its own kitchen, so each floor is a separate home and the staircase must be "
                       "shared: reached from the entrance lobby, never through the ground-floor home. No arrangement fits "
                       "that stair lobby and these rooms on this plot. Remove or shrink a room (a separate dining room is "
                       "the usual one), or, for one family over all the floors, choose a duplex or triplex, whose "
                       "staircase is inside the home.")


STILT_HOMES_SUGGESTION = ("What does not fit is the staircase, its lobby and a home's rooms on every floor of a plot this "
                          "narrow. Open stilt parking on the ground floor with each home one storey up (one more storey) "
                          "takes the home off the ground floor: the car and the staircase share it, and every home opens "
                          "straight off the stair landing. Pick the stilt option above when it is offered, or choose the "
                          "stilt house type with the ground floor left for parking.")


CAR_LIFT_WITH_LIFT = ("On this {width} wide front, the car lift's bay for the basement parking (about 2.8 m wide, on the road), "
                      "the stair lobby with the passenger lift (about 3.4 m) and the home's living room cannot stand side by "
                      "side. Parking at ground level (an open stilt floor, the homes from the first floor up) needs no car "
                      "lift and keeps the passenger lift; or plan the house without the lift.")


SHAPE_FALLBACK_NOTE = ("No arrangement of these rooms followed the plot's shape, so the house uses the largest rectangle "
                       "that fits inside it; the rest of the plot stays open. Fewer or smaller rooms let it follow "
                       "the shape.")


def rect_footprint(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """An irregular plot's house in its largest single rectangle: the fallback when no arrangement follows the plot's
    shape. None when the house is a rectangle already."""
    if not req.footprint_cuts_mm or req.rect_setbacks_mm is None:
        return None
    notes = [a for a in req.assumptions if a.id != "irregular_plot"]
    notes.append(Assumption(id="irregular_plot", message=SHAPE_FALLBACK_NOTE, field="plot.outline"))
    return req.model_copy(update={"footprint_cuts_mm": [], "setbacks_mm": req.rect_setbacks_mm, "rect_setbacks_mm": None,
                                  "assumptions": notes})


def separate_homes(req: NormalizedRequirements) -> bool:
    """Whether the floors are separate homes (family or rental floors): two or more floors each have a kitchen. Their
    staircase is shared, so it can never move inside one of the homes."""
    return sum(1 for f in req.floors if f.level >= 0 and f.use != "parking"
               and has_kitchen(f.rooms)) >= 2


def stilt_homes_fit(req: NormalizedRequirements) -> bool:
    """Whether the answer for this brief is an open stilt parking floor with the separate homes one storey up: an
    independent house on a rectangular plot narrow enough for a car-porch ground floor (PORCH_MAX_WIDTH_MM between the
    setbacks), every floor its own home (``separate_homes``), no basement, no lift, no parking floor yet, and room
    for one more storey. The failure page and ``services.alternatives`` both ask this, so they agree."""
    sb = req.setbacks_mm or {}
    if req.house_type != "independent" or req.apartment is not None or req.footprint_cuts_mm or req.basement_parking:
        return False
    if req.frontage_mm - sb.get("left", 0.0) - sb.get("right", 0.0) > PORCH_MAX_WIDTH_MM:
        return False
    if any(f.level < 0 or f.use == "parking" for f in req.floors) or any(r.type == "lift" for f in req.floors for r in f.rooms):
        return False
    return separate_homes(req) and max(f.level for f in req.floors) + 2 <= MAX_FLOORS_SUPPORTED


def stair_inside(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """The same request with the staircase inside the home, as in a duplex: the fallback for a plot too tight for
    a stair core of its own. None when the request has no such core."""
    if not any(r.id.endswith(CORE_LOBBY) for f in req.floors for r in f.rooms if f.use != "parking"):
        return None
    floors = []
    for f in req.floors:
        # the core's lobbies go (a stilt floor keeps its entrance lobby); everything is the one home again
        rooms = [r.model_copy(update={"unit": None}) for r in f.rooms
                 if not (r.id.endswith(CORE_LOBBY) and f.use != "parking")]
        floors.append(f.model_copy(update={"rooms": rooms}))
    notes = []
    for a in req.assumptions:
        if a.id == "separate_entry":
            continue
        if a.id.startswith("stair_f"):
            a = a.model_copy(update={"message": a.message.replace("in the entrance lobby, outside the home", "inside the home")})
        notes.append(a)
    notes.append(Assumption(id="stair_inside", message=STAIR_INSIDE_NOTE, field="building.house_type"))
    return req.model_copy(update={"floors": floors, "assumptions": notes})


def _solved(floor_report: dict) -> bool:
    """Whether a floor of an infeasibility report had any layout sized."""
    return any(k in ("OPTIMAL", "FEASIBLE") and n > 0 for k, n in floor_report.get("solver", {}).items())


def _floors_solved(rep: dict | None) -> int:
    """How far a failed attempt got: the floors that had a layout."""
    return sum(1 for f in (rep or {}).get("per_floor", []) if _solved(f))


def _join_plain(items: list[str]) -> str:
    return items[0] if len(items) == 1 else ", ".join(items[:-1]) + " and " + items[-1]


def _join(names: list[str]) -> str:
    names = [n.lower() for n in names]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]


LANDING_NOTE = ("On this narrow plot each floor's home opens straight off the staircase landing, without a separate "
                "stair lobby (as in most 15-20 ft buildings), and the rooms are at the building-code minimum sizes. A "
                "wider plot, or fewer rooms per floor, leaves room for a stair lobby and roomier spaces.")
LANDING_NOTE_ID = "landing_entry"
NARROW_STAIR_MM = (1825.0, 5.4)  # a narrow plot's staircase: a 6 ft well (two 0.9 m flights), and its least area


def landing_stair(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """A separate home on each floor of a narrow plot: the upper floors without their stair lobby, each home's front
    door off the staircase landing (the stair lobby and the staircase beside it take over a third of a 15 ft floor).
    None when the floors are not separate homes or have no stair lobby upstairs."""
    if not separate_homes(req) or any(a.id == LANDING_NOTE_ID for a in req.assumptions):
        return None
    lobbies = {r.id for f in req.floors if f.level > 0 for r in f.rooms if r.id.endswith(CORE_LOBBY)}
    if not lobbies:
        return None
    short, area = NARROW_STAIR_MM

    def narrow(r: RoomInstance) -> RoomInstance:
        """The staircase with 0.9 m flights (a 6 ft well), so the room beside it has the rest of a 15 ft front."""
        if r.type != "staircase":
            return r
        s = r.spec
        return r.model_copy(update={"spec": s.model_copy(update={
            "min_short_mm": min(s.min_short_mm, short), "min_area_m2": min(s.min_area_m2, area),
            "target_area_m2": min(s.target_area_m2, max(area, s.min_area_m2))})})
    floors = [f.model_copy(update={"rooms": [narrow(r) for r in f.rooms if r.id not in lobbies]}) for f in req.floors]
    notes = [*req.assumptions, Assumption(id=LANDING_NOTE_ID, message=LANDING_NOTE, field="floors")]
    return req.model_copy(update={"floors": floors, "assumptions": notes})


GATED_STILT_NOTE_ID = "gated_stilt"
GATED_STILT_NOTE = ("Ground floor: an open stilt behind the plot gate, as on most narrow plots. There is no walled "
                    "entrance lobby: the gate across the front is the way in for cars and people, the car parks in front, "
                    "and the staircase at the back opens straight off the parking, with two-wheeler parking beside it. "
                    "The home starts on the first floor.")


def gated_stilt(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """A narrow plot's stilt floor without its entrance lobby: open behind the plot gate, the staircase entered from
    the parking (the lobby and the staircase side by side took the whole rear of a 15-20 ft plot, and the lobby's door
    stood in the south). None when the house has no stilt floor, is wider than a car porch plot, has a lift (its doors
    need the lobby) or keeps other rooms on the stilt floor, or is gated already."""
    if req.apartment is not None or req.footprint_cuts_mm or any(a.id == GATED_STILT_NOTE_ID for a in req.assumptions):
        return None
    sb = req.setbacks_mm or {"left": 0.0, "right": 0.0}
    if req.frontage_mm - sb.get("left", 0.0) - sb.get("right", 0.0) > PORCH_MAX_WIDTH_MM:
        return None
    ground = next((f for f in req.floors if f.level == 0), None)
    if ground is None or ground.use != "parking" or min(f.level for f in req.floors) < 0:
        return None
    if any(r.type == "lift" for f in req.floors for r in f.rooms):
        return None
    lobby = stair_lobby(ground.rooms) or next((r for r in ground.rooms if r.type == "lobby"), None)
    if lobby is None or any(r.type not in ("parking", "staircase", "lobby") for r in ground.rooms):
        return None
    rooms = []
    for r in ground.rooms:
        if r.id == lobby.id:
            continue
        if r.type == "parking" and r.id != "f0_park1":
            r = r.model_copy(update={"name": "Two-wheeler Parking"})
        rooms.append(r)
    floors = [f.model_copy(update={"rooms": rooms}) if f.level == 0 else f for f in req.floors]
    notes = [a for a in req.assumptions if a.id != "stilt"]
    notes.append(Assumption(id=GATED_STILT_NOTE_ID, message=GATED_STILT_NOTE, field="floors.0.rooms"))
    return req.model_copy(update={"floors": floors, "assumptions": notes})


def _swapped(tree, rmap: dict[str, RoomInstance], a: str, b: str) -> list:
    """Arrangements with rooms ``a`` and ``b`` exchanged. A bedroom moves with its attached bath (the two as one
    block, where the tree holds them as one); and two bedrooms may trade roles where they stand: each takes the other's
    place and the baths beside them change roles with them (the master's own bath, or a common bath next to the
    bedroom that becomes the master), so a master bedroom can take the south-west even when its bath is elsewhere."""
    out = []
    ga = {a} | {r.id for r in rmap.values() if r.attached_to == a}
    gb = {b} | {r.id for r in rmap.values() if r.attached_to == b}
    if len(ga) == 1 and len(gb) == 1:
        out.append(relabel(tree, {a: b, b: a}))
    else:
        na, nb = group_node(tree, ga), group_node(tree, gb)
        if na is not None and nb is not None and not set(leaves(na)) & set(leaves(nb)):
            out.append(swap_nodes(tree, na, nb))
    if rmap[a].type == "bedroom" and rmap[b].type == "bedroom":
        bath_a = next(iter(ga - {a}), None)
        bath_b = next(iter(gb - {b}), None)
        commons = [r.id for r in rmap.values() if r.type == "bathroom" and not r.attached_to]
        if bath_a and bath_b:
            out.append(relabel(tree, {a: b, b: a, bath_a: bath_b, bath_b: bath_a}))
        elif bath_a or bath_b:
            own = bath_a or bath_b
            for c in commons:
                out.append(relabel(tree, {a: b, b: a, own: c, c: own}))
    return out


def ground_roots(rooms: list[RoomInstance], entrance: RoomInstance | None) -> set[str]:
    """The ground-floor room entered from outside: the hall (or the stair lobby) the one main door opens into."""
    return {entrance.id} if entrance is not None else set()


class LayoutGenerator:
    @property
    def deadline(self) -> float:
        """When this search stops. Never later than the job's own end (``Settings.job_deadline_at``), however often a
        step of the search gives itself a fresh budget (the sized tries, retries, the whole plot's own search)."""
        return self._deadline

    @deadline.setter
    def deadline(self, value: float) -> None:
        # never past the job's own end (a wall-clock time): the time left to it, on this search's clock (which also reads
        # infinity once that end has passed)
        hard = self.s.job_deadline_at
        clock = getattr(self, "clock", None)
        if hard and clock is not None:
            value = min(value, clock.now() + (hard - time.monotonic()))
        self._deadline = value

    def __init__(self, req: NormalizedRequirements, settings: Settings,
                 cancel: Callable[[], bool] | None = None,
                 progress: Callable[[str, dict], None] | None = None,
                 context: FootprintSpec | None = None, fallbacks: bool = True, free_place: bool = False,
                 anchor_clock: list[float] | None = None) -> None:
        # the plans answer the request as it was asked, whatever the planner adapts below
        self.fingerprint = req.fingerprint()
        if context is None:
            req = gated_stilt(req) or req  # a narrow plot's stilt floor: open behind the plot gate, no lobby
        self.req = req
        self.s = settings
        self._own_context = context is None  # not one half of a twin pair or one flat of a building
        # the retries (house sized to its rooms, compact stair, compact rooms ...) run once, from the first generator:
        # a retry's own search never starts the chain again (that repeated work and multiplied the time)
        self._fallbacks = fallbacks
        # seconds spent solving anchor-first ground floors (planning/anchor_family.py), shared by every generator of one
        # job (its retries, halves and flats), so they get anchor trees until the shared budget is spent
        self._anchor_clock = anchor_clock if anchor_clock is not None else [0.0]
        # anchor-first ground floors under a staircase the floor above fixed (F-017) keep their own budget: on the shared
        # one they used up the time of the anchor ground floors stacked after them and lost those plans
        self._pinned_clock = [0.0]
        # opt-in "free placement" mode: the ground floor comes only from the coarse CP-SAT proposer (planning/free_place.py),
        # upper floors from the usual search round the pinned stair, and none of the fallback chains runs. Off by default:
        # every default code path below is unchanged.
        self.free_place = free_place
        self.free_reports: list = []
        self._free_cache: dict[tuple, list[LayoutVariant]] = {}
        self.cancel = cancel or (lambda: False)
        self.progress = progress or (lambda stage, info: None)
        self.wall = req.wall_spec
        self.unit = req.unit
        self.frame = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm)
        # what surrounds the footprint: today four open sides and one door on the road; later party walls
        # (twin houses), retaining walls (basements) and extra entrances
        # one main door on the road. Where the staircase stands outside the home (an independent house of
        # several floors, builder floors, a stilt floor) it opens into the stair lobby, and every floor's home,
        # the ground floor's too, is entered from its lobby through its own door; otherwise into the home's hall.
        ground = next((f.rooms for f in req.floors if f.level == 0), [])
        core = stair_lobby(ground)
        way_in = entrance_room(ground)
        main_unit = COMMON if way_in is not None and (
            (core is not None and way_in is core)
            or (way_in.type == "staircase" and unit_of(way_in.unit) == COMMON)) else HOME
        self.context = context or FootprintSpec(entrances=[Entrance(direction=req.road_side, unit=main_unit)] + [
            Entrance(direction=d, role="secondary") for d in req.side_entrances])  # a side door only when asked for
        self.local_sides = {s: self.context.kind(self.frame.world_direction(s)) for s in ("front", "rear", "left", "right")}
        self.below_sides = {s: "retaining" for s in self.local_sides}  # a basement: earth on every side
        self.open_sides = frozenset(s for s, k in self.local_sides.items() if k == "open")
        # the side of the main door: the road for a house; the corridor for a flat planned on its own
        main = self.context.entrances[0].direction
        self.entry_side = next(s for s in ("front", "rear", "left", "right") if self.frame.world_direction(s) == main)
        self.floor_use = {f.level: f.use for f in req.floors}  # "parking": a stilt floor
        self.has_lift = any(r.type == "lift" for f in req.floors for r in f.rooms)
        self.lowest = min((f.level for f in req.floors), default=0)  # -1 with a basement
        # a solved layout's left/right mirror image is only valid when both sides are alike
        self.mirror_free = self.local_sides["left"] == self.local_sides["right"]
        sb = req.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
        self.u0, self.v0 = sb["left"], sb["front"]
        wfp = req.frontage_mm - sb["left"] - sb["right"]
        dfp = req.depth_mm - sb["front"] - sb["rear"]
        # Large footprints get a coarser solver grid (2 in / 10 cm ...) so solve time stays bounded;
        # whole-foot / whole-decimetre dimensions remain exact, any trim is reported as an assumption.
        base = solver_grid_mm(req.unit)
        factor = max(1, math.ceil(max(wfp, dfp) / base / MAX_GRID_UNITS))
        self.grid = base * factor
        self.snap = max(1, round(snap_step_units(req.unit) / factor))
        self.W = floor_units(wfp, self.grid)
        self.D = floor_units(dfp, self.grid)
        self.wfp, self.dfp = self.W * self.grid, self.D * self.grid
        self.trimmed = (wfp - self.wfp, dfp - self.dfp)
        # an irregular plot: the parts of the outer rectangle off the plot, pinned on every floor (planning/shape.py)
        self.cuts = cut_cells(req.footprint_cuts_mm, self.u0, self.v0, self.grid, self.W, self.D)
        self.cut_rooms = outside_rooms(self.cuts, self.grid)
        self.cut_pins = {r.id: c for r, c in zip(self.cut_rooms, self.cuts)}
        if self.cuts:
            self.mirror_free = False  # the shape is not the same both ways round
        # ... and, where it decomposes so, the main rectangle with wings beside it (planning/shape.py)
        self.wings = None
        if self.cuts and req.rect_setbacks_mm:
            rs = req.rect_setbacks_mm
            g = self.grid

            # the largest rectangle is found on a coarse step: its edges go to the outline's or a cut's edge when that
            # close, so the main rectangle and the wings meet exactly
            tol = max(1, round(MAIN_SNAP_MM / g))

            def to_cell(lo: float, hi: float, n: int, edges: set[int]) -> tuple[int, int]:
                def snap(v: int) -> int:
                    near = min(edges, key=lambda e: abs(e - v))
                    return near if abs(near - v) <= tol else v
                return snap(max(0, round(lo / g))), snap(min(n, round(hi / g)))
            xs = {0, self.W} | {c[0] for c in self.cuts} | {c[0] + c[2] for c in self.cuts}
            ys = {0, self.D} | {c[1] for c in self.cuts} | {c[1] + c[3] for c in self.cuts}
            ax0, ax1 = to_cell(rs["left"] - self.u0, req.frontage_mm - rs["right"] - self.u0, self.W, xs)
            ay0, ay1 = to_cell(rs["front"] - self.v0, req.depth_mm - rs["rear"] - self.v0, self.D, ys)
            self.main_cell = (ax0, ay0, ax1 - ax0, ay1 - ay0)
            self.wings = wing_plan(self.main_cell, self.cuts, self.W, self.D)
        wx, wy = self.frame.world_size
        self.plot = PlotGeometry(
            width_x_mm=wx, depth_y_mm=wy, frontage_mm=req.frontage_mm, depth_mm=req.depth_mm,
            road_side=req.road_side, facing=req.facing, road_sides=req.road_sides,
            footprint=self.frame.to_world_rect(Rect(x=self.u0, y=self.v0, w=self.wfp, h=self.dfp)).rounded(),
            footprint_cuts=[self.frame.to_world_rect(Rect(x=self.u0 + x * self.grid, y=self.v0 + y * self.grid,
                                                          w=w * self.grid, h=h * self.grid)).rounded()
                            for x, y, w, h in self.cuts],
            setbacks_mm=req.setbacks_mm, footprint_provisional=req.footprint_provisional, original_unit=req.unit,
            context=None if self.context.is_default_for(req.road_side) else self.context,
            outline_mm=[self.frame.to_world_point(x, y) for x, y in req.plot_outline_mm] if req.plot_outline_mm else None,
        )
        # the search's clock (planning/workclock.py, F-025): the searches this one starts share it
        self.clock = CURRENT.get() or WorkClock(settings.generation_workers, settings.job_deadline_at,
                                                cpu=settings.generation_clock == "cpu", pace=settings.generation_speed)
        self.deadline = self.clock.now() + settings.generation_timeout_seconds
        self.wide_search_used = False  # F-004: the plans came from the last, wider search
        self.stats: dict[int, FloorStats] = {}
        # circulation caps apply on the first try; if a floor cannot be planned within them, the search is
        # repeated without caps and the plan carries a CIRCULATION_OVERSIZED warning instead of failing
        self._door_cands: list[Candidate] = []  # the houses built on a door arrangement (see _is_door)
        self._loosened_cands: list[Candidate] = []  # (F-017) houses with an upper floor found only at the looser cap
        self._linear_ids: set[str] = set()  # (F-021) houses (by id, kept by the trims) with a floor in the linear rows
        # (F-017) while set, an upper floor that finds nothing at the room-growth cap is not retried at the looser one
        # (the retry waits for the end of the stacking, _attempt), and _loose_deferred records that one was skipped
        self._defer_loose = False
        self._loose_deferred = False
        self._turned_cands: list[Candidate] = []  # houses with a floor whose stair core is turned (topology._turned_first)
        self.strict_caps = True
        self._rank_cache: dict[tuple, float] = {}  # pre-ranking of trees, kept across stair positions
        self.explored: dict[int, list[Explored]] = {}  # every valid floor layout found (compact: for the trace)
        self._ground_ok = False  # the ground floor had layouts (so a relaxed retry of the upper floors can help)
        self._ground_cache: dict[tuple, list[FloorCandidate]] = {}
        self._core_margin = False  # the retry sizing a shared floor's stair core for the walls upstairs (_run_house)
        self._door_unranked = False  # (F-030) the retry ordering the search without the main door's estimate
        self._usual_after_linear: dict[int, int] = {}  # (F-027) the usual search's failures in a row after the linear rows
        self._usual_found: set[int] = set()  # upper floors whose usual search planned round some stair position
        self._usual_failed: dict[int, int] = {}  # upper floors whose usual search found nothing, per level (F-021)
        self._turn_cores = False  # the last retry, with the stair core also turned on a shallow floor (_turned_search)

    # ------------------------------------------------------------------ helpers
    def _check(self) -> None:
        if self.cancel():
            raise GenerationCancelled()

    def _cells_world(self, cells_g: dict[str, tuple[int, int, int, int]], mirrored: bool) -> dict[str, Rect]:
        out = {}
        g = self.grid
        for rid, (x, y, w, h) in cells_g.items():
            if mirrored:
                x = self.W - x - w
            local = Rect(x=self.u0 + x * g, y=self.v0 + y * g, w=w * g, h=h * g)
            out[rid] = self.frame.to_world_rect(local)
        return out

    @property
    def _steer(self) -> frozenset[str]:
        """The vastu-detailed rules the openings and stairs are steered to meet (none for other profiles / Vastu off)."""
        prefs = self.req.preferences
        return steered_rules(prefs.vastu_profile) if prefs.vastu_enabled else frozenset()

    def _plan(self, floors: list[FloorPlan], info: GeneratorInfo, assumptions: list[str]) -> BuildingPlan:
        return BuildingPlan(
            id=uuid.uuid4().hex, title=self.req.project_name, house_type=self.req.house_type, plot=self.plot,
            wall_spec=self.wall,
            floors=floors, display_unit=self.unit, generator=info, requirements_fingerprint=self.fingerprint,
            assumptions=assumptions,
            rule_versions={"validator": "1.0.0", "generator": GENERATOR_VERSION,
                           **({"vastu": f"{self.req.preferences.vastu_profile}"} if self.req.preferences.vastu_enabled else {})},
        )

    def _floor_score(self, fc: FloorCandidate, n_floors: int) -> float:
        tmp = self._plan([fc.floor], GeneratorInfo(), [])
        rep = ValidationReport(valid=True, validator_version="tmp", findings=[])
        prefs = self.req.preferences
        # Vastu counts on every floor (upper-floor bedrooms and baths have preferred zones too)
        # (a profile that extends another orders the search by the extended profile's rules, so the search runs as it
        # does for that profile; the extra rules steer it through the estimate and grade the finished plans)
        vastu = evaluate_vastu(tmp, prefs.vastu_enabled, parent_profile_id(prefs.vastu_profile) or prefs.vastu_profile,
                               prefs.vastu_strength)
        fc.vastu_score = vastu.score if vastu.enabled else None
        if vastu.anchors:
            fc.anchor_states = tuple(sorted((r.anchor, r.status) for r in vastu.anchors.rooms))
        if vastu.anchors and vastu.anchors.ranking_active:
            anchors = vastu.anchors
            fc.anchor_key = (anchors.violations, anchors.deviation_cost)
            exact = [r.anchor for r in anchors.rooms if r.exact_target_met]
            if anchors.entrance and anchors.entrance.exact_target_met:
                exact.append("main_entrance")
            fc.exact_anchors = tuple(sorted(exact))
        # (F-026) floors are ranked with the linear room-size measure: weighing a swollen room's surplus more here
        # dropped good-Vastu layouts before the plans were assembled (43 x 31 ft, two storeys, south road: 46.6 ->
        # 23.8), where the final ranking still weighs it and the trims after selection cut swollen halls back
        sc = score_candidate(tmp, rep, vastu, prefs, analyses=False, far_surplus=False)
        fc.functional = sc.functional if sc.functional is not None else sc.total
        breaks = violations(vastu.outcomes) if vastu.enabled and vastu.strict else []
        fc.stair_breaks = sum(1 for o in breaks if o.rule_id == STAIR_RULE)
        fc.room_breaks = len(breaks) - fc.stair_breaks
        # strict Vastu: a floor that breaks it is tried after the floors that follow it (never removed)
        return sc.total - STRICT_FLOOR_PENALTY * len(vastu.violations)

    def _swap_jobs(self, out: list[FloorCandidate], make_job, level: int, n_floors: int) -> list:
        """Solve jobs for the best floor layouts with two rooms swapped, when the estimate says the swap brings the rooms
        nearer their Vastu zones: the SWAP_BASES best distinct arrangements, the SWAPS_PER_BASE most promising swaps each."""
        prefs = self.req.preferences
        if not prefs.vastu_enabled or level < 0 or self.floor_use.get(level) == "parking":
            return []
        est = VastuEstimator(prefs.vastu_profile, self.frame, self.u0, self.v0, self.wfp, self.dfp, self.plot.footprint,
                             n_floors if level == 0 else 1, ground=level == 0)
        n_bases, per_base, most = (SWAP_LIMITS_HIGH if prefs.vastu_strength == "high" and n_floors == 1
                                   else (SWAP_BASES, SWAPS_PER_BASE, SWAP_MAX))
        bases: list[FloorCandidate] = []
        seen: set[str] = set()
        for fc in sorted(out, key=lambda c: -c.score):
            sig = signature(fc.variant.tree)
            if sig not in seen and not fc.variant.alternative:
                seen.add(sig)
                bases.append(fc)
            if len(bases) >= n_bases:
                break
        jobs, tried = [], set(seen)
        for fc in bases:
            tree, rmap = fc.variant.tree, {r.id: r for r in fc.rooms}
            movable = [rid for rid in leaves(tree) if rid in rmap and rmap[rid].type in SWAPPABLE]
            base = est.estimate(tree, rmap, fc.mirrored)
            ranked = []
            for i, a in enumerate(movable):
                for b in movable[i + 1:]:
                    if rmap[a].type == rmap[b].type and rmap[a].is_master == rmap[b].is_master:
                        continue  # two of a kind: the same plan
                    for t in _swapped(tree, rmap, a, b):
                        sig = signature(t)
                        if sig in tried:
                            continue
                        gain = est.estimate(t, rmap, fc.mirrored) - base
                        if gain > SWAP_MIN_GAIN:
                            ranked.append((gain, sig, t))
            for _gain, sig, t in sorted(ranked, key=lambda x: (-x[0], x[1]))[:per_base]:
                tried.add(sig)
                job = make_job(LayoutVariant(t, fc.variant.family, fc.variant.extra_rooms, alternative=True), count=False)
                if job is not None:
                    jobs.append(job)
        return jobs[:most]

    def _zoner(self, level: int, n_floors: int, explicit: bool):
        """With Vastu on: a function giving, for one arrangement, each room's Vastu target for the solver: the preferred
        zone (a third of the footprint each way) nearest where the arrangement puts the room, in the orientation the
        arrangement suits best (unpinned floors are mirrored after solving), and how hard the room is pulled there (its
        rule's weight x the Vastu setting). None when Vastu is off, below ground or on a stilt floor."""
        prefs = self.req.preferences
        pull = VASTU_PULL.get(prefs.vastu_strength, 0.0)
        if not prefs.vastu_enabled or level < 0 or self.floor_use.get(level) == "parking" or pull <= 0:
            return None
        est = VastuEstimator(prefs.vastu_profile, self.frame, self.u0, self.v0, self.wfp, self.dfp, self.plot.footprint,
                             n_floors if level == 0 else 1, ground=level == 0)
        front, left = self.frame.world_direction("front"), self.frame.world_direction("left")
        W, D, g = self.W, self.D, self.grid
        sides = ("left", "mid", "right")

        def zones(tree, rooms_map: dict[str, RoomInstance]) -> dict[str, tuple[int, int, int, int, int]]:
            seeds = ZoneSeeds(front, left, prefs.vastu_profile, rooms_map)
            mirrored = False if explicit else max((False, True), key=lambda m: est.estimate(tree, rooms_map, m))
            out: dict[str, tuple[int, int, int, int, int]] = {}
            for rid, cell in approx_cells(tree, rooms_map, self.wfp, self.dfp).items():
                room = rooms_map.get(rid)
                rule = next((x for x in seeds.rules if seeds.targets(x, room.type, room.is_master)), None) if room else None
                if rule is None:
                    continue
                cx, cy = (cell.x + cell.w / 2) / g, (cell.y + cell.h / 2) / g
                best = None
                for i in range(3):
                    for j in range(3):
                        if seeds.zone(sides[2 - i if mirrored else i], CELL_POS[j]) not in rule["preferred"]:
                            continue
                        box = (i * W // 3, j * D // 3, (i + 1) * W // 3, (j + 1) * D // 3)
                        d = abs((box[0] + box[2]) / 2 - cx) + abs((box[1] + box[3]) / 2 - cy)
                        if best is None or d < best[0]:
                            best = (d, box)
                if best is not None:
                    out[rid] = (*best[1], int(round(pull * rule["weight"])))
            return out

        return zones

    def _house_breaks(self, chain: list[FloorCandidate]) -> int:
        """Strict Vastu breaks of the house these floors make, as the final ranking counts them."""
        prefs = self.req.preferences
        plan = self._plan([c.floor for c in chain], GeneratorInfo(), [])
        return len(evaluate_vastu(plan, True, prefs.vastu_profile, prefs.vastu_strength).violations)

    def _growth_cap(self, loose: bool = False) -> dict[str, tuple[float, float]]:
        """The cap on how far a room grows past its standard size, for a house sized to its rooms on a big plot (its
        spare area is shared by every room): on any other plot the spare area goes where the plan (and Vastu) is
        best served, as before."""
        sized = any(a.id == SIZED_NOTE_ID for a in self.req.assumptions)
        return {ROOM_GROWTH_CAP: ROOM_GROWTH_LOOSE if loose else ROOM_GROWTH} if sized else {}

    def _held(self, cand: Candidate, chain: list[FloorCandidate] | None, n_floors: int, assumptions, required,
              dropped: list[str]) -> Candidate:
        """(F-022) An option shown whose store or utility room the sizing left far over its target: the same
        arrangement of each such floor sized again with it held to a usual size. Taken only where that floor is no worse
        in any respect and the whole building still passes every check and scores no lower, overall or for Vastu; the
        options shown and their order stay as they are."""
        if not chain or self.cancel() or self.clock.now() == float("inf"):
            return cand
        new_chain, changed = list(chain), False
        for i, fc in enumerate(chain):
            if fc.resize is None or fc.all_rooms is None:
                continue
            rooms_map = {r.id: r for r in fc.all_rooms}
            caps = self._store_caps(rooms_map, SizingResult("OPTIMAL", rects=fc.cells_g))
            if not caps:
                continue
            res = fc.resize(caps)
            if not res.rects:
                continue
            tried: list[FloorCandidate] = []
            # (both mirror images are built where the layout's may be mirrored; the one matching the option's is taken)
            self._accept_one(fc.variant, fc.all_rooms, res, fc.level, n_floors, None, FloorStats(fc.level), tried, [0],
                             count=False)
            h = next((t for t in tried if t.mirrored == fc.mirrored), None)
            if h is not None and self._held_no_worse(h, fc):
                h.resize, h.all_rooms = fc.resize, fc.all_rooms
                new_chain[i], changed = h, True
        if not changed:
            return cand
        built = self._built(new_chain, assumptions, required)
        if built is None:
            return cand
        prefs = self.req.preferences
        alt = assemble_candidate(*built, prefs, dropped)
        if alt.score.total < cand.score.total - 1e-9:
            return cand
        if prefs.vastu_enabled:
            rank = {"exact": 0, "compromise": 1}
            before = {r.anchor: r.status for r in (cand.vastu.anchors.rooms if cand.vastu.anchors else [])}
            after = {r.anchor: r.status for r in (alt.vastu.anchors.rooms if alt.vastu.anchors else [])}
            if (alt.vastu.score < cand.vastu.score - 1e-9 or not _vastu_no_worse(alt.vastu, cand.vastu)
                    or any(rank.get(after.get(k, ""), 2) > rank.get(v, 2) for k, v in before.items())):
                return cand
        for fc in new_chain:
            if fc.level in self.stats and fc not in chain:
                self.stats[fc.level].held += 1
        # (the notes the selection added to the option stay with it: its ranking reasons, and the lead and Vastu notes)
        added = [x for x in cand.compromises if x in cand.ranking]
        return alt.model_copy(update={
            "rank": cand.rank, "label": cand.label, "group": cand.group, "ranking": cand.ranking,
            "highlights": ([LEAD_NOTE] if LEAD_NOTE in cand.highlights else []) + alt.highlights,
            "compromises": list(dict.fromkeys([*added, *alt.compromises]))[:10]})

    def _held_no_worse(self, held: FloorCandidate, orig: FloorCandidate) -> bool:
        """(F-022) The held sizing of a layout may replace it: no lower floor score or Vastu score, no key placement
        worse, no more Vastu breaks, and no service room oversized that was not already."""
        rank = {"exact": 0, "compromise": 1}
        if held.score < orig.score - 1e-9 or held.room_breaks > orig.room_breaks:
            return False
        if orig.vastu_score is not None and (held.vastu_score is None or held.vastu_score < orig.vastu_score - 1e-9):
            return False
        if orig.anchor_key is not None and (held.anchor_key is None or held.anchor_key > orig.anchor_key):
            return False
        before, after = dict(orig.anchor_states), dict(held.anchor_states)
        if any(rank.get(after.get(k, ""), 2) > rank.get(st, 2) for k, st in before.items()):
            return False

        def oversized(fc: FloorCandidate) -> set[str]:
            return {r.id for r in fc.floor.rooms if r.type in HELD_WATCH and r.spec is not None
                    and r.rect.w * r.rect.h / 1e6 > STORE_HELD_OVER * max(r.spec.target_area_m2, r.spec.min_area_m2)}
        return oversized(held) < oversized(orig)

    def _store_caps(self, rooms_map: dict[str, RoomInstance], res) -> dict[str, tuple[float | None, float | None]]:
        """(F-022) Area caps for the stores and utility rooms a sizing left over STORE_HELD_OVER times their target:
        each type held to STORE_HELD_TO times its largest target. Empty when none is."""
        out: dict[str, tuple[float | None, float | None]] = {}
        g = self.grid
        for rid, (_x, _y, w, h) in (res.rects or {}).items():
            r = rooms_map.get(rid)
            if r is None or r.type not in ("store", "utility"):
                continue
            target = max(r.spec.target_area_m2, r.spec.min_area_m2)
            if w * h * g * g / 1e6 > STORE_HELD_OVER * target:
                cap = STORE_HELD_TO * target
                out[r.type] = (max(cap, (out.get(r.type) or (0.0, None))[0] or 0.0), None)
        return out

    def _caps(self, level: int, ground_room_caps: bool | str = True) -> dict[str, tuple[float | None, float | None]] | None:
        caps = self._caps_base(level, ground_room_caps)
        if self.wfp <= PORCH_MAX_WIDTH_MM:
            # a narrow plot: the staircase no wider than its two flights use (the rest of the width is a room's)
            caps = {**(caps or {}), STAIR_WASTE: (1.0, None)}
        return caps

    def _caps_base(self, level: int, ground_room_caps: bool | str = True) -> dict[str, tuple[float | None, float | None]] | None:
        # oversized circulation happens upstairs, around the pinned staircase, and on stilt floors (the parking
        # should take the space). The relaxed retry lifts these caps.
        if not self.strict_caps:
            # the relaxed retry lifts every cap; a house sized to its rooms keeps its rooms from growing without
            # bound (if that fails, the next size and at last the whole plot are tried, exactly as before)
            sized = any(a.id == SIZED_NOTE_ID for a in self.req.assumptions)
            return (self._growth_cap(loose=True) or None) if sized and level >= 0 and self.floor_use.get(level) != "parking" else None
        vertical = {"staircase": (STAIR_CAP_LIFT_M2 if self.has_lift else STAIR_CAP_M2, None), "lift": (LIFT_CAP_M2, None)}
        # the ground floor decides the staircase's cell (every floor above takes the same): no wider than its two flights
        # need, so the floors above do not inherit a stair stretched across a band (dropped with the last ground retry)
        # (a hard limit on a narrow plot, where every bit of width counts; elsewhere a strong preference, so no layout
        # is lost and no retry is needed)
        if level == 0 and self.wfp <= PORCH_MAX_WIDTH_MM:
            tight = vertical | {"staircase": (vertical["staircase"][0], STAIR_MAX_SHORT_MM)}
        elif level == 0:
            tight = vertical | {STAIR_SOFT_WIDTH: (None, STAIR_MAX_SHORT_MM)}
        else:
            tight = vertical
        if level == 0 and self.floor_use.get(0) != "parking":
            # an ordinary ground floor's halls may be as large as the plan makes them (a wide one is named as the
            # dining or family area it is, planning/halls.py); but spare space must not pile into a bathroom (a
            # 300 sq ft bath). Lifted for a ground floor that finds no layout with it (solve_floor), so a brief that
            # worked still works.
            if not ground_room_caps:
                return vertical
            if ground_room_caps == "loose":  # the first retry: rooms may grow further, nothing else is capped
                return tight | self._growth_cap(loose=True)
            return tight | {"bathroom": (BATH_CAP_M2, None), CORE_LOBBY_DEPTH_CAP: (None, CORE_LOBBY_DEPTH_MM)} |                 self._growth_cap()
        caps = {"lobby": (lobby_cap_m2(self.wfp * self.dfp / 1e6), None), "passage": (None, PASSAGE_MAX_WIDTH_MM),
                "bathroom": (BATH_CAP_M2, None), CORE_LOBBY_DEPTH_CAP: (None, CORE_LOBBY_DEPTH_MM)} |             (tight if ground_room_caps else vertical)  # (a stilt floor's retry drops the stair's width cap too)
        if level > 0 and self.floor_use.get(level) != "parking" and any(a.id == SIZED_NOTE_ID for a in self.req.assumptions):
            # upstairs a floor with few rooms leaves its spare space as an open terrace; only a house sized to its
            # rooms (whose floors are all of a size with the rooms) keeps them from growing without bound. (F-017) On
            # the retry of a floor that found no layout, as on a ground floor, its rooms may grow further: with the
            # usual cap again the retry was the first try over (a pinned first floor of a 1BHK over a 2BHK found none,
            # and the house was planned from the 4 layouts the free floor gave, none with a south-east kitchen)
            # (the retry stops there: never without a cap, which the next retry of a ground floor drops)
            caps |= self._growth_cap(loose=ground_room_caps is not True)
        if level < 0:  # basement: rooms keep a sensible size and the open storage takes the rest (the hall the
            # stairs open into - a lounge or home theatre - may stay large: it is the basement's main space)
            caps |= {t: (BASEMENT_ROOM_CAP * CATALOG[t].target_area_m2, None)
                     for t in ("bedroom", "study", "kitchen", "utility", "pooja")}
        return caps

    def _stair_credit(self, fc: FloorCandidate) -> float | None:
        """Vastu credit (-1..1) of the layout's staircase (None: no staircase or no staircase rule)."""
        prefs = self.req.preferences
        stair = next((r for r in fc.floor.rooms if r.type == "staircase"), None)
        prof = load_profile(prefs.vastu_profile)
        rule = next((r for r in prof["rules"] if r["applies_to"] == "staircase"), None)
        if stair is None or rule is None:
            return None
        credit, _ = room_credit(stair.rect, self.plot.footprint, rule["preferred"], rule["acceptable"], grading(prof),
                                rule.get("avoid", []))
        return credit

    def _stair_bonus(self, fc: FloorCandidate, n_floors: int) -> float:
        prefs = self.req.preferences
        if not prefs.vastu_enabled or n_floors < 2:
            return 0.0
        credit = self._stair_credit(fc)
        if credit is None:
            return 0.0
        return STAIR_VASTU_BONUS.get(prefs.vastu_strength, 8.0) * (n_floors - 1) * credit

    def _ranker(self, level: int, n_floors: int, rooms: list[RoomInstance], pinned: bool):
        """Pre-ranking of arrangements, best first: those whose passage can only ever lead to one room come last, and
        with Vastu on, the estimate of where the key rooms land decides first. It only orders the search (half of
        every batch still follows the original order), so it never removes an arrangement."""
        prefs = self.req.preferences
        est = None
        if prefs.vastu_enabled:
            est = VastuEstimator(prefs.vastu_profile, self.frame, self.u0, self.v0, self.wfp, self.dfp,
                                 self.plot.footprint, n_floors if level == 0 else 1, ground=level == 0)
            if self._door_unranked:
                est.entrance = None  # (F-030: the retry after nothing was found)
        anchors = None
        if level == 0 and self.entry_side == "front":
            anchors = AnchorEstimator(self.frame, self.u0, self.v0, self.wfp, self.dfp, self.plot.footprint,
                                      prefs.vastu_profile if prefs.vastu_enabled else None)
        base = {r.id: r for r in rooms}
        program_key = (level, pinned, n_floors, tuple(sorted(base)))

        def rank(v: LayoutVariant) -> float:
            # the same floor is ranked again for every stair position tried: a tree's rank never changes, so keep it
            key = (program_key, signature(v.tree), tuple(sorted(r.id for r in v.extra_rooms)))
            hit = self._rank_cache.get(key)
            if hit is None:
                hit = self._rank_cache[key] = self._rank(v, base, est, anchors, pinned, self.wfp, self.dfp)
            return hit

        return rank

    @staticmethod
    def _rank(v: LayoutVariant, base: dict[str, RoomInstance], est, anchors, pinned: bool,
              w_mm: float, d_mm: float) -> float:
        rmap = {**base, **{r.id: r for r in v.extra_rooms}}
        score = -WASTED_PASSAGE_RANK * wasted_passages(v.tree, rmap)
        if est is None and anchors is None:
            return score
        if est is not None and ADJ_RANK:  # with Vastu on only: a tie-breaker next to its estimate
            score += ADJ_RANK * adjacency_prior(v.tree, rmap)
        if pinned:
            score += (est.estimate(v.tree, rmap) if est else 0.0) + \
                (ANCHOR_RANK * anchors.estimate(v.tree, rmap) if anchors else 0.0)
        else:  # unpinned floors are mirrored after solving: a tree is as good as its better orientation
            score += max((est.estimate(v.tree, rmap, m) if est else 0.0) +
                         (ANCHOR_RANK * anchors.estimate(v.tree, rmap, m) if anchors else 0.0) for m in (False, True))
        return score

    # ------------------------------------------------------------------ floors
    def solve_floor(self, level: int, rooms: list[RoomInstance], n_floors: int,
                    fixed: dict[str, tuple[int, int, int, int]] | None = None,
                    enough: int | None = None, ground_room_caps: bool | str = True,
                    contain: dict[str, tuple[int, int, int, int]] | None = None,
                    ground_core: bool = False, only: list[LayoutVariant] | None = None,
                    beside_lobby: bool = False, linear: bool = False, after_linear: bool = False) -> list[FloorCandidate]:
        """Size every candidate topology of one floor. With ``enough``, stop solving new topologies once
        that many valid floor layouts exist (arrangements are interleaved across families, so the
        early ones are already diverse). ``only``: these arrangements instead of the enumerated ones
        (the Vastu ceiling check, planning/ceiling.py). ``beside_lobby``: a staircase may run front to back beside its
        lobby (the floors over a stilt floor's door arrangement). ``linear``: only the linear rows of a wide, shallow
        upper floor (topology._linear_family), tried by this method itself when no usual arrangement sizes (F-021).
        ``after_linear``: the usual search where the linear rows went first and found nothing (no linear rows again)."""
        if (not linear and not after_linear and self._linear_ok(level, only) and self._usual_failed.get(level, 0) >= LINEAR_FIRST_AFTER
                and level not in self._usual_found and self.clock.now() < self.deadline):
            # the usual arrangements of this wide, shallow floor already failed round LINEAR_FIRST_AFTER stair positions
            # and planned round none:
            # the linear rows first here, the usual search only where they find nothing (a floor whose usual search
            # works never gets here; F-021: the usual search failing round every stilt layout used the whole budget)
            got = self.solve_floor(level, rooms, n_floors, fixed, enough, ground_room_caps=ground_room_caps,
                                   contain=contain, ground_core=ground_core, beside_lobby=beside_lobby, linear=True)
            if got:
                return got
            # (F-027) the usual search here once more, unless it has failed USUAL_AFTER_LINEAR_MAX times in a row after the
            # linear rows on this floor: a failed search costs about 1.3 s, and over a stilt floor it never planned
            if self._usual_after_linear.get(level, 0) >= USUAL_AFTER_LINEAR_MAX:
                return []
            out = self.solve_floor(level, rooms, n_floors, fixed, enough, ground_room_caps=ground_room_caps,
                                   contain=contain, ground_core=ground_core, beside_lobby=beside_lobby, after_linear=True)
            self._usual_after_linear[level] = 0 if out else self._usual_after_linear.get(level, 0) + 1
            return out
        t0 = time.perf_counter()
        st = self.stats.setdefault(level, FloorStats(level))
        # without mirroring after solving, both orientations are searched as separate arrangements
        explicit = bool(fixed) or not self.mirror_free
        if only is None and self.free_place and (level == 0 or fixed):
            only = self._free_variants(rooms, level, n_floors, fixed)
        variants = list(only) if only is not None else enumerate_layouts(
            rooms, level, self.wfp, self.dfp, self.wall, self.s.max_layout_trees,
            include_mirrors=explicit, rank=self._ranker(level, n_floors, rooms, explicit),
            vastu=self.req.preferences.vastu_enabled, use=self.floor_use.get(level, "home"),
            seeds=(self.frame.world_direction("front"), self.frame.world_direction("left"),
                   self.req.preferences.vastu_profile), n_floors=n_floors,
            zone_diagnostics=st.zone_diagnostics, zone_family=self.req.preferences.vastu_strength == "high" and n_floors == 1,
            turn_cores=self._turn_cores, linear_only=linear,
            fits_pins=(lambda v: self._fits_pins(v, rooms, level, fixed)) if fixed else None,
            one_sided="party" in (self.local_sides["left"], self.local_sides["right"]),
            **({"car_lift": True} if self.req.basement_parking and level == 0 else {}))
        if fixed and any(v.turned_core for v in variants) and not self._stair_runs_along(rooms, fixed):
            # (a staircase pinned front to back, as below: the usual core holds it; the turned one never could)
            variants = [v for v in variants if not v.turned_core]
        if self.cuts:
            variants = self._wing_variants(level, rooms, explicit) + self._shaped(variants)
            fixed = {**(fixed or {}), **self.cut_pins}
        elif (fixed and (level > 0 or ground_core) and self.floor_use.get(level, "home") == "home"
              and not self.free_place and not linear):
            # an upper floor round the staircase the ground floor fixed: the floor cut round the stair's own cell
            # (planning/around_core.py), the most promising few tried on top of the usual arrangements
            stair_cell = next((c for rid, c in fixed.items() if any(r.id == rid and r.type == "staircase" for r in rooms)),
                              None)
            if stair_cell is not None and len(fixed) == 1:
                extra = around_core(rooms, level, stair_cell, self.W, self.D, self.grid, self.wall, ground=ground_core)
                stair_id = next(rid for rid in fixed)

                def workable(v: LayoutVariant) -> bool:  # (the quick checks make_job runs, before ranking)
                    all_r = rooms + v.extra_rooms
                    if structural_check(v.tree, all_r, level, self.open_sides, self.entry_side):
                        return False
                    root = ground_roots(all_r, entrance_room(all_r)) if level == 0 else stair_id
                    return access_requirements(all_r, v.tree, level, self.wall, root)[1] is None
                extra = [v for v in extra if workable(v)]
                if extra:
                    rank = self._ranker(level, n_floors, rooms, True)
                    extra.sort(key=lambda v: -rank(v))
                    variants = variants + extra[:AROUND_CORE_MAX]
        st.trees += len(variants)

        def make_job(v: LayoutVariant, count: bool = True):
            """(variant, its rooms, door requirements), or None when the arrangement can never work."""
            all_rooms = rooms + v.extra_rooms
            reason = (structural_check(v.tree, all_rooms, level, self.open_sides if level >= 0 else frozenset(),
                                       self.entry_side, porch_ok=v.family in ("porch", STILT_PORCH))
                      or self._pinned_mismatch(v.tree, fixed))
            if not reason:
                if level == 0:
                    er = (entrance_room(all_rooms) if self.entry_side == "front"
                          else side_entry(all_rooms, touching(v.tree), self.entry_side))
                    root = ground_roots(all_rooms, er)
                else:
                    root = next((r.id for r in all_rooms if r.type == "staircase"), None)
                access, reason = access_requirements(all_rooms, v.tree, level, self.wall, root)
            if reason:
                if count:
                    st.pruned[reason] += 1
                return None
            return v, all_rooms, access

        jobs = [j for j in (make_job(v) for v in variants) if j is not None]
        caps = self._caps(level, ground_room_caps)
        if only is None and not self.cuts and (not fixed or (level == 0 and self._stair_only(rooms, fixed))):
            # (F-017: also a ground floor whose staircase the floor above fixed; make_job drops the trees that cannot
            # put it there)
            jobs = self._anchor_jobs(level, rooms, n_floors, explicit, make_job, st, caps, pinned=bool(fixed)) + jobs

        found = [0]

        zoner = self._zoner(level, n_floors, explicit)

        anchor_clock = self._pinned_clock if fixed else self._anchor_clock

        def run(job):
            v = job[0]
            if v.alternative and v.family == ANCHOR_FAMILY:
                t = self.clock.thread_cpu()
                try:
                    return run_one(job)
                finally:
                    anchor_clock[0] += self.clock.thread_cpu() - t
            return run_one(job)

        # a floor of shared rooms only (a storage floor) under floors where a home's rooms meet the shared stair core:
        # on the retry (``_core_margin``, ``_run_house``) its staircase, lift and lobby are sized for the party walls
        # they get up there, where they are pinned to this cell
        core_party = self._core_margin and not fixed and n_floors > 1 and self._core_party(rooms)

        def run_one(job):
            v, all_rooms, access = job
            if self.cancel() or self.clock.now() > self.deadline:
                return job, None
            rooms_map = {r.id: r for r in all_rooms}
            kwargs = dict(fixed=fixed, contain=contain, caps=caps, deterministic_time=self.s.solver_deterministic_time_per_tree,
                          max_time=self.s.solver_time_limit_seconds,
                          sides=self.local_sides if level >= 0 else self.below_sides)

            def solve(zones):
                snap = None if fixed else self.snap
                kw = kwargs if not zones else {**kwargs, "deterministic_time": kwargs["deterministic_time"] * PULL_TIME_SHARE,
                                               "max_time": kwargs["max_time"] * PULL_TIME_SHARE}
                kw = {**kw, "core_party": core_party,
                      "stairs_any_way": v.family in (STILT_PORCH, REAR_CORE) or beside_lobby
                      or (v.family == CORE_DOOR_FAMILY and self.floor_use.get(level) == "parking")
                      or (v.family == BASEMENT_DOOR_FAMILY and level < 0 and self.req.basement_parking)}
                r = solve_tree(v.tree, rooms_map, access, self.W, self.D, self.grid, self.wall, snap_units=snap,
                               zones=zones, **kw)
                if snap and not r.rects and r.status == "INFEASIBLE":
                    # modular snapping is a nicety; fall back to the exact grid before giving up
                    r = solve_tree(v.tree, rooms_map, access, self.W, self.D, self.grid, self.wall, snap_units=None,
                                   zones=zones, **kw)
                return r

            res = solve(None)
            # Strict Vastu: the same arrangement also sized with each room pulled towards its zone. Both go on and the
            # pulled one wins only where it ranks better (a pull can cost the plan elsewhere, so it never replaces)
            zones = zoner(v.tree, rooms_map) if zoner is not None and res.rects else None
            pulled = solve(zones) if zones else None
            if pulled is not None and (not pulled.rects or pulled.rects == res.rects):
                pulled = None
            # (F-022) the same arrangement sized again with extra caps, for the options finally shown (_held)
            def resize(extra_caps):
                return solve_tree(v.tree, rooms_map, access, self.W, self.D, self.grid, self.wall,
                                  snap_units=None if fixed else self.snap,
                                  **{**kwargs, "caps": {**(caps or {}), **extra_caps}, "core_party": core_party,
                                     "stairs_any_way": v.family in (STILT_PORCH, REAR_CORE) or beside_lobby
                                     or (v.family == CORE_DOOR_FAMILY and self.floor_use.get(level) == "parking")
                                     or (v.family == BASEMENT_DOOR_FAMILY and level < 0 and self.req.basement_parking)})
            return job, res, pulled, resize

        out: list[FloorCandidate] = []
        # Early stop is checked between fixed-size batches, never mid-batch, so which arrangements are solved
        # does not depend on thread timing or the number of workers: same request, same plans, on any server.
        batches = [jobs[i:i + SOLVE_BATCH] for i in range(0, len(jobs), SOLVE_BATCH)]
        # the ground floor of several storeys leaves the floors above their turn: once it has layouts of its own (not only
        # the door or anchor-first ones, which never stand alone, F-013), it stops at half the time left. Only a tight
        # budget (one home of a twin pair, a search late in its job) ever reaches this: with the usual time it has its
        # GROUND_ENOUGH_MULTI layouts long before, so the same request still gives the same plans
        ground_stop = (self.clock.now() + GROUND_TIME_SHARE * max(0.0, self.deadline - self.clock.now())
                       if level == 0 and n_floors > 1 and not fixed and enough is not None else None)
        with ThreadPoolExecutor(max_workers=max(1, self.s.generation_workers)) as pool:
            for bi, batch in enumerate(batches):
                # On a single-floor priority brief, spend up to two more batches looking for a
                # missing feasible anchor. Leave time for the final validation and swapped layouts.
                keep_searching = (n_floors == 1 and out and out[0].anchor_key is not None
                                  and not any(c.anchor_key == (0, 0.0) for c in out)
                                  and enough is not None and found[0] < enough + 2 * SOLVE_BATCH
                                  and self.clock.now() < self.deadline)
                if enough is not None and found[0] >= enough and not keep_searching:
                    st.solver["SKIPPED_ENOUGH"] += sum(len(b) for b in batches[bi:])
                    break
                if (ground_stop is not None and self.clock.now() > ground_stop
                        and any(c.variant.family not in DOOR_FAMILIES and c.variant.family != ANCHOR_FAMILY for c in out)):
                    st.solver["SKIPPED_TIME_SHARE"] += sum(len(b) for b in batches[bi:])
                    break
                results = list(pool.map(self.clock.pooled(run), batch))
                self._accept(results, level, n_floors, fixed, st, out, found)
            # Vastu: the best layouts again with two rooms swapped where that puts a room nearer its zone (a kitchen in the
            # north-west while a bath holds the south-east); originals stay, a swap wins only where it ranks better
            swaps = self._swap_jobs(out, make_job, level, n_floors) if out and self.clock.now() < self.deadline else []
            if swaps:
                st.swaps += len(swaps)
                self._accept(list(pool.map(self.clock.pooled(run), swaps)), level, n_floors, fixed, st, out, found)
        st.seconds += time.perf_counter() - t0
        if not out and jobs:
            st.top_jobs = [(j, fixed, caps, contain, self.local_sides if level >= 0 else self.below_sides)
                           for j in jobs[:EXPLAIN_TREES]]
        if (not any(c.variant.family not in DOOR_FAMILIES and c.variant.family != ANCHOR_FAMILY for c in out)
                # (the door and anchor-first arrangements come on top: they never stop the retry, F-013)
                and ground_room_caps and caps != self._caps(level, False) and not self.cancel()
                and self.clock.now() < self.deadline):
            # no ground floor keeps its bathrooms and passages within bounds: the rooms allowed to grow further, then
            # planned as before, without those caps
            nxt: bool | str = "loose" if ground_room_caps is True and self._growth_cap() else False
            if level > 0 and self._defer_loose:
                self._loose_deferred = True
                return out
            got = self.solve_floor(level, rooms, n_floors, fixed, enough, ground_room_caps=nxt, contain=contain,
                                   ground_core=ground_core, beside_lobby=beside_lobby)
            if level > 0:
                for fc in got:
                    fc.loosened = True
            return got
        if out and not linear and level > 0:
            self._usual_found.add(level)
        if not out and not linear and not after_linear and self._linear_ok(level, only) and self.clock.now() < self.deadline:
            # no usual arrangement of a wide, shallow upper floor sizes: its home in two rows beside the stair core
            # (topology._linear_family), so a floor that plans today never sees them (F-021)
            self._usual_failed[level] = self._usual_failed.get(level, 0) + 1
            return self.solve_floor(level, rooms, n_floors, fixed, enough, ground_room_caps=ground_room_caps,
                                    contain=contain, ground_core=ground_core, beside_lobby=beside_lobby, linear=True)
        if any(c.variant.turned_core for c in out) and not all(c.variant.turned_core for c in out):
            out = [c for c in out if not c.variant.turned_core]  # (the turned stair cores only where nothing else fits)
        # (a staircase that is oversized is dropped where a normal one exists; the door arrangements come on top, so
        # they neither decide that for the usual ones nor are kept when oversized)
        usual = [c for c in out if c.variant.family not in DOOR_FAMILIES]
        door = [c for c in out if c.variant.family in DOOR_FAMILIES and not _stair_oversized(c.floor)]
        trim = [c for c in usual if not _stair_oversized(c.floor)]
        if trim and len(trim) < len(usual):
            usual = trim
        if len(usual) + len(door) < len(out):
            st.invalid["STAIR_OVERSIZED"] += len(out) - len(usual) - len(door)
            out = usual + door
        out.sort(key=lambda c: (-c.score, c.objective, signature(c.variant.tree), c.mirrored))
        return out

    def _stair_runs_along(self, rooms: list[RoomInstance], fixed: dict[str, tuple[int, int, int, int]]) -> bool:
        """The staircase pinned on this floor is too shallow, front to rear, for its flights to run back from the road
        (so they run along it)."""
        stair = next((r for r in rooms if r.type == "staircase" and r.id in fixed), None)
        return stair is not None and fixed[stair.id][3] * self.grid < stair.spec.min_long_mm

    def _core_party(self, rooms: list[RoomInstance]) -> bool:
        """``rooms`` (one floor) are all shared, round a shared staircase with its own lobby, and another floor puts a
        home's rooms round that staircase (solver.side_insets_mm, ``core_party``)."""
        if stair_lobby(rooms) is None or any(unit_of(r.unit) != COMMON for r in rooms):
            return False
        return any(stair_lobby(list(f.rooms)) is not None and any(unit_of(r.unit) != COMMON for r in f.rooms)
                   for f in self.req.floors)

    @staticmethod
    def _stair_only(rooms: list[RoomInstance], fixed: dict) -> bool:
        """Only the staircase is pinned (not a lift, a void, a wing's cut)."""
        types = {r.id: r.type for r in rooms}
        return bool(fixed) and all(types.get(k) == "staircase" for k in fixed)

    def _anchor_jobs(self, level: int, rooms: list[RoomInstance], n_floors: int, explicit: bool, make_job,
                     st: FloorStats, caps=None, pinned: bool = False) -> list:
        t = self.clock.elapsed()
        try:
            return self._anchor_jobs_timed(level, rooms, n_floors, explicit, make_job, st, caps, pinned)
        finally:  # building and checking the trees counts towards the job's anchor budget as solving them does
            (self._pinned_clock if pinned else self._anchor_clock)[0] += self.clock.elapsed() - t

    def _anchor_jobs_timed(self, level: int, rooms: list[RoomInstance], n_floors: int, explicit: bool, make_job,
                           st: FloorStats, caps=None, pinned: bool = False) -> list:
        """Anchor-first arrangements of a ground floor (planning/anchor_family.py): built around the NE entrance, SE
        kitchen and SW master bedroom, filtered by the same structural and access checks, the most promising solved
        first. They come on top of the usual search (``alternative``: never counted towards its early stop), so they
        can only add plans. Only with Vastu on and a profile that ranks by the anchors, for one home on the floor.

        On several storeys ``_attempt`` stacks them only after the usual ground floors, a few and within a time reserve:
        when they led the walk, their upper floors failed to stack on wide, shallow plots and the fallbacks that followed
        cost 2-3x the time and fewer exact anchors (BUG_REGISTER.md, F-013)."""
        prefs = self.req.preferences
        clock = self._pinned_clock if pinned else self._anchor_clock
        if n_floors > 1 and clock[0] >= ANCHOR_TIME_SHARE * self.s.generation_timeout_seconds:
            return []  # several storeys: this job's anchor budget is spent (each retry solves its own trees)
        if (level != 0 or not prefs.vastu_enabled or self.floor_use.get(level, "home") != "home"
                or self.entry_side != "front" or self.free_place):
            return []
        if not ranks_by_anchors(load_profile(prefs.vastu_profile)):
            return []
        if len({unit_of(r.unit) for r in rooms} - {COMMON}) > 1:
            return []
        if "corridor" in self.context.sides.values():
            # one flat of an apartment building (planning/apartment.py): the flat is solved once and mirrored for the
            # other end of the corridor, so corners chosen for its anchors are the wrong ones in the mirror; the
            # building is graded flat by flat after placing them, and the anchor-first flats crowded out better ones
            return []
        seeds = (self.frame.world_direction("front"), self.frame.world_direction("left"), prefs.vastu_profile)
        variants = anchor_variants(rooms, level, self.wfp, self.wall, seeds, balanced=pinned)
        # (``pinned``: a ground floor under a staircase the floor above fixed, F-017. Most arrangements crowd the
        # rooms into one band and cannot fit round the stairs, so the even splits are tried first; a free ground floor
        # keeps its order)
        if not variants:
            return []
        if explicit:  # without mirroring after solving, both hands are separate arrangements
            variants = variants + [LayoutVariant(mirror(v.tree), v.family, v.extra_rooms) for v in variants]
        workable = []
        for v in variants:
            j = make_job(v, count=False)
            # (and only trees the rooms' minimum sizes can fit: the ranking below prefers the ones that put the most
            # rooms on the road side, which on a multi-storey ground floor beside the stair core were all impossible)
            if j is not None and fits(v.tree, {x.id: x for x in j[1]}, self.W, self.D, self.grid, self.wall,
                                      self.local_sides, caps=caps):
                workable.append(v)
        if not workable:
            return []
        counter = AnchorCounter(prefs.vastu_profile, self.frame, self.u0, self.v0, self.wfp, self.dfp,
                                self.plot.footprint, list(dict.fromkeys([self.plot.road_side, *self.plot.road_sides])))
        rank = self._ranker(level, n_floors, rooms, explicit)
        picked = rank_anchor_variants(workable, rooms, counter, rank, not explicit,
                                      reserve=ANCHOR_RESERVE if self._door_unranked else 0)
        st.anchor_trees = len(picked)
        out = []
        for v in picked:
            j = make_job(LayoutVariant(v.tree, v.family, v.extra_rooms, alternative=True), count=False)
            if j is not None:
                out.append(j)
        return out

    def _free_variants(self, rooms: list[RoomInstance], level: int, n_floors: int = 1,
                       fixed: dict[str, tuple[int, int, int, int]] | None = None) -> list[LayoutVariant]:
        """Free-placement mode: the proposer's slicing trees for a floor (kept per room set and staircase cells: the
        relaxed-cap and retry passes ask again and must not repeat the solve). The ground floor takes its share of the
        time limit (the floors above need the rest, each staircase position a floor is placed round included); a floor
        above it is placed with the staircase where the ground floor put it."""
        key = (tuple(sorted(r.id for r in rooms)), self.W, self.D, tuple(sorted((fixed or {}).items())))
        if key not in self._free_cache:
            from app.planning import free_place as FP

            now = self.clock.now()
            left = max(0.0, self.deadline - now)
            if level == 0:
                # floors with the same rooms copy the layout below (``_repeat``): they cost no search of their own, so
                # the ground floor of such a house gets all the time a single floor would
                above = [f for f in self.req.floors if f.level >= 0]
                alike = len(above) > 1 and all(program(f.rooms) == program(rooms) for f in above)
                k = 1 if alike else n_floors
                variants, report = FP.free_place_variants(self, rooms, level, now + FP.GROUND_SHARE.get(k, FP.FREE_PLACE_SHARE) * left,
                                                          FP.GROUND_SOLVES.get(k, FP.SOLVES))
            else:
                variants, report = FP.free_place_variants(self, rooms, level, now + FP.UPPER_SHARE * left, FP.UPPER_SOLVES,
                                                          fixed, FP.UPPER_DET_TIME, FP.UPPER_WALL_TIME)
            self.free_reports.append(report)
            self._free_cache[key] = variants
        return list(self._free_cache[key])

    def _accept(self, results, level: int, n_floors: int, fixed, st: FloorStats, out: list, found: list) -> None:
        """Turn solved cells into validated, scored floor candidates (both mirror images when unpinned)."""
        for (v, all_rooms, _access), *solved in results:
            self._check()
            res, pulled = solved[0], (solved[1] if len(solved) > 1 else None)
            resize = solved[2] if len(solved) > 2 else None
            if res is None:
                st.solver["SKIPPED_TIMEOUT"] += 1
                continue
            st.solver[res.status] += 1
            n0 = len(out)
            self._accept_one(v, all_rooms, res, level, n_floors, fixed, st, out, found, count=not v.alternative)
            for fc in out[n0:]:
                fc.resize, fc.all_rooms = resize, all_rooms
            if pulled is not None:
                st.pulled += 1
                self._accept_one(v, all_rooms, pulled, level, n_floors, fixed, st, out, found, count=False)

    def _accept_one(self, v: LayoutVariant, all_rooms: list[RoomInstance], res, level: int, n_floors: int, fixed,
                    st: FloorStats, out: list, found: list, count: bool) -> None:
        """One solved arrangement as floor candidates (both mirror images when unpinned). ``count``: towards the early
        stop (circulation alternatives, pulled and swapped variants come on top of it)."""
        if not res.rects:
            return
        rects = {k: c for k, c in res.rects.items() if not is_outside(k)}  # the parts off the plot are never built
        all_rooms = [r for r in all_rooms if not is_outside(r.id)]
        if True:
            for mirrored in ((False,) if fixed or not self.mirror_free else (False, True)):
                cells = self._cells_world(rects, mirrored)
                # a passage left far wider than a walkway is named as the hall it is; kept as a passage if that fails
                named = name_wide_halls(all_rooms, cells, level, self.wall.interior_mm)
                for rooms_try in ([named, all_rooms] if named is not all_rooms else [all_rooms]):
                    floor = build_floor(level, floor_name(level), rooms_try, cells, self.plot, self.wall,
                                        floors=n_floors, vastu=self.req.preferences.vastu_enabled,
                                        ventilation=self.req.preferences.ventilation_priority, lowest=self.lowest,
                                        steer=self._steer, vastu_profile=self.req.preferences.vastu_profile)
                    tmp = self._plan([floor], GeneratorInfo(), [])
                    fails = [x for x in validate_floor(tmp, floor, n_floors + (self.lowest < 0)) if x.severity == "fail"]
                    if not fails:
                        break
                if fails:
                    for x in fails:
                        st.invalid[x.code] += 1
                    continue
                fc = FloorCandidate(level, v, mirrored, rooms_try, rects, floor, res.objective or 0.0, res.status)
                fc.score = self._floor_score(fc, n_floors)
                self.explored.setdefault(level, []).append(Explored(signature(v.tree), fc.score, passage_m2(floor)))
                out.append(fc)
                st.valid += 1
                if count:
                    found[0] += 1

    def _wing_fillers(self, level: int, rooms: list[RoomInstance], wing: tuple[int, int, int, int], k: int):
        """What may stand in a wing: (node, rooms it takes from the program, rooms it adds). A room or group of the
        program whose width suits the wing, the parking on a front wing of a ground floor, or else open space: a
        terrace upstairs, storage below ground or on a parking floor, a sit-out on the ground."""
        g = self.grid
        short = min(wing[2], wing[3]) * g
        out: list[tuple[object, set[str], list[RoomInstance]]] = []
        use = self.floor_use.get(level, "home")
        front = wing[1] == 0
        unit = floor_unit(rooms)

        def extra(kind: str, name: str) -> RoomInstance:
            spec = auto_room(level, kind, name, unit).spec.model_copy(update={
                "min_short_mm": 900.0, "min_long_mm": 900.0, "min_area_m2": 0.5, "max_aspect": 20.0,
                "target_area_m2": round(wing[2] * wing[3] * g * g / 1e6, 1)})
            return RoomInstance(id=f"f{level}_wing{k}", type=kind, name=name, level=level, provenance="inferred",
                                spec=spec, unit=unit)
        if use == "parking" or level < 0:
            if use == "parking" and front:
                r = extra("parking", "Parking (side)")
                out.append((Leaf(r.id), set(), [r]))
            r = extra("store", "Open Storage (side)")
            out.append((Leaf(r.id), set(), [r]))
            return out
        groups = [gr for gr in _groups(rooms, set(), self.wall) if gr.kind not in ("core", "lobbycore")
                  and rooms_type(rooms, gr.ids[0]) != "staircase"]
        for gr in sorted(groups, key=lambda gr: -gr.area):
            if gr.min_w <= short + 600 and gr.area * 1e6 <= wing[2] * wing[3] * g * g * 1.6:
                out.append((_group_node(gr, False), set(gr.ids), []))
        for r in rooms:
            if r.type in ("living", "dining", "family_lounge") and r.spec.min_short_mm <= short + 300:
                out.append((Leaf(r.id), {r.id}, []))
        park = next((r for r in rooms if r.type == "parking"), None)
        if park is not None and level == 0 and front:
            out.insert(0, (Leaf(park.id), {park.id}, []))
        r = extra("terrace", "Open Terrace (side)" if level > 0 else "Open Sit-out")
        out.append((Leaf(r.id), set(), [r]))
        return out[:WING_FILLERS]

    def _wing_variants(self, level: int, rooms: list[RoomInstance], explicit: bool) -> list[LayoutVariant]:
        """An irregular house as its main rectangle, planned by the usual families with what the wings leave of the
        program, and the wings beside it, each holding a room, the parking or open space (planning/shape.py)."""
        if not self.wings:
            return []
        axis, strips = self.wings
        wings = [(si, pi, part[1]) for si, s in enumerate(strips) for pi, part in enumerate(s) if part[0] == "wing"]
        if not wings:
            return []
        options = [self._wing_fillers(level, rooms, cell, k) for k, (_, _, cell) in enumerate(wings, start=1)]
        assignments: list[list] = [[]]
        for opts in options:
            assignments = [a + [o] for a in assignments for o in opts
                           if not (o[1] & set().union(*[x[1] for x in a]) if a else False)]
        assignments = assignments[:WING_ASSIGNMENTS]
        mx, my, mw, mh = self.main_cell
        out: list[LayoutVariant] = []
        seen: set[str] = set()
        for a in assignments:
            taken = set().union(*[x[1] for x in a]) if a else set()
            main_rooms = [r for r in rooms if r.id not in taken]
            if not main_rooms:
                continue
            trees = enumerate_layouts(main_rooms, level, mw * self.grid, mh * self.grid, self.wall, WING_TREES,
                                      include_mirrors=explicit, vastu=self.req.preferences.vastu_enabled,
                                      use=self.floor_use.get(level, "home"),
                                      seeds=(self.frame.world_direction("front"), self.frame.world_direction("left"),
                                             self.req.preferences.vastu_profile))
            fills = iter(a)
            strip_nodes: list[list] = []
            adds: list[RoomInstance] = []
            for s in strips:
                nodes = []
                for kind, ref in s:
                    if kind == "cut":
                        nodes.append(Leaf(self.cut_rooms[ref].id))
                    else:
                        node, _, extra = next(fills)
                        nodes.append(node)
                        adds += extra
                strip_nodes.append(nodes)
            for v in trees:
                tree = compose(axis, v.tree, strip_nodes)
                sig = signature(tree)
                if sig in seen:
                    continue
                seen.add(sig)
                out.append(LayoutVariant(tree, f"shape-{v.family}", v.extra_rooms + adds + self.cut_rooms))
        return out

    def _shaped(self, variants: list[LayoutVariant]) -> list[LayoutVariant]:
        """Each arrangement with the parts of the outer rectangle off the plot as leaves of their own (a few places
        for them per arrangement); arrangements that cannot hold them are left out."""
        out: list[LayoutVariant] = []
        seen: set[str] = set()
        for v, trees in zip(variants, with_cuts([v.tree for v in variants], self.cuts, self.W, self.D)):
            for t in trees:
                sig = signature(t)
                if sig in seen:
                    continue
                seen.add(sig)
                out.append(LayoutVariant(t, v.family, v.extra_rooms + self.cut_rooms, alternative=v.alternative))
        return out

    def _fits_pins(self, v: LayoutVariant, rooms: list[RoomInstance], level: int,
                   fixed: dict[str, tuple[int, int, int, int]]) -> bool:
        """Whether an arrangement can stand on a pinned floor: the pin fits, and the quick checks every job gets before
        it is solved pass (every room there, each one reachable from the stairs). Used to fill a capped list with ones
        the solver will actually see (F-032: a mid-front staircase's four slots went to arrangements dropped unsolved)."""
        if self._pinned_mismatch(v.tree, fixed):
            return False
        all_r = rooms + v.extra_rooms
        if structural_check(v.tree, all_r, level, self.open_sides if level >= 0 else frozenset(), self.entry_side):
            return False
        if level == 0:
            return True
        root = next((r.id for r in all_r if r.type == "staircase"), None)
        return access_requirements(all_r, v.tree, level, self.wall, root)[1] is None

    def _pinned_mismatch(self, tree, fixed: dict[str, tuple[int, int, int, int]] | None) -> str | None:
        """A pinned room (the staircase) can only land where its slot touches exactly the same footprint
        edges as the pinned rectangle. In a slicing tree that contact pattern is structural, so this test
        is exact and saves a solver call per impossible arrangement."""
        if not fixed:
            return None
        touch = touching(tree)
        for rid, (x, y, w, h) in fixed.items():
            want = {side for side, on in (("left", x == 0), ("right", x + w == self.W),
                                          ("front", y == 0), ("rear", y + h == self.D)) if on}
            if touch.get(rid) != want:
                return "staircase cannot sit in its fixed position"
        return None

    @staticmethod
    def _core_ids(rooms: list[RoomInstance]) -> list[tuple[str, int, str]]:
        """Rooms that stack at the same position on every floor (the staircase; later a lift):
        (type, n-th room of that type, room id)."""
        out: list[tuple[str, int, str]] = []
        for t in VERTICAL_TYPES:
            out += [(t, k, r.id) for k, r in enumerate(x for x in rooms if x.type == t)]
        return out

    def _core(self, fc: FloorCandidate) -> tuple | None:
        """Cells of those rooms in the final (mirrored) local grid frame: ((type, n, (x, y, w, h)), ...)."""
        out = []
        for t, k, rid in self._core_ids(fc.rooms):
            x, y, w, h = fc.cells_g[rid]
            out.append((t, k, (self.W - x - w, y, w, h) if fc.mirrored else (x, y, w, h)))
        return tuple(out) or None

    def _pins(self, rooms: list[RoomInstance], core: tuple | None) -> dict[str, tuple[int, int, int, int]] | None:
        """Pin another floor's matching rooms to a core: the n-th room of each type takes the same cell."""
        if core is None:
            return None
        ids = {(t, k): rid for t, k, rid in self._core_ids(rooms)}
        if any((t, k) not in ids for t, k, _ in core):
            return None
        return {ids[(t, k)]: cell for t, k, cell in core}

    def _void_pins(self, rooms: list[RoomInstance], below: FloorCandidate) -> dict[str, tuple[int, int, int, int]] | None:
        """A void takes the exact cell of the double-height room under it (None when that room is missing)."""
        out = {}
        for v in (r for r in rooms if r.type == "void"):
            if v.above not in below.cells_g:
                return None
            x, y, w, h = below.cells_g[v.above]
            out[v.id] = (self.W - x - w, y, w, h) if below.mirrored else (x, y, w, h)
        return out

    def _repeat(self, below: FloorCandidate, level: int, rooms: list[RoomInstance], n_floors: int,
                loose: bool = False) -> FloorCandidate | None:
        """A floor with the same rooms as the floor below gets that very layout when it is valid there:
        walls, bathrooms, staircase and lift line up, and a tall house needs no new search per floor. ``loose``: the
        rooms may differ in their names and which bedroom is called the master (each floor a home of its own whose one
        bedroom is its main bedroom), as long as their types, sizes and attachments match."""
        base, extras = below.rooms[:len(rooms)], below.rooms[len(rooms):]
        if len(base) != len(rooms):
            return None
        if loose:
            def shape(rs: list[RoomInstance]) -> list[tuple]:
                return [(t, u, a, s) for t, _, _, u, a, s in program(rs)]
            if shape(base) != shape(rooms):
                return None
        elif program(base) != program(rooms):
            return None
        new_rooms = list(rooms) + [auto_room(level, r.type, r.name, floor_unit(rooms)) for r in extras]
        ids = {old.id: new.id for old, new in zip(below.rooms, new_rooms)}
        cells_g = {ids[k]: v for k, v in below.cells_g.items()}
        floor = build_floor(level, floor_name(level), new_rooms, self._cells_world(cells_g, below.mirrored), self.plot,
                            self.wall, floors=n_floors, vastu=self.req.preferences.vastu_enabled,
                            ventilation=self.req.preferences.ventilation_priority, lowest=self.lowest,
                                        steer=self._steer, vastu_profile=self.req.preferences.vastu_profile)
        tmp = self._plan([floor], GeneratorInfo(), [])
        if any(x.severity == "fail" for x in validate_floor(tmp, floor, n_floors + (self.lowest < 0))):
            return None
        variant = LayoutVariant(relabel(below.variant.tree, ids), below.variant.family, new_rooms[len(rooms):])
        fc = FloorCandidate(level, variant, below.mirrored, new_rooms, cells_g, floor, below.objective, "REPEATED")
        fc.score = self._floor_score(fc, n_floors)
        return fc

    # ------------------------------------------------------------------ main
    def run(self) -> GenerationOutcome:
        token = CURRENT.set(self.clock)
        try:
            return self._run_outer()
        finally:
            CURRENT.reset(token)

    def _run_outer(self) -> GenerationOutcome:
        outer = _RUN_DEPTH.get() == 0
        token = _RUN_DEPTH.set(_RUN_DEPTH.get() + 1)
        try:
            out = self._run_once()
        finally:
            _RUN_DEPTH.reset(token)
        if outer:
            # (F-022) a bath or kitchen stretched along a roomy floor cut back, the rest a store; kept only where no
            # worse. Once, on the options returned (never inside the searches a run makes, nor on their time)
            grids = tuple(dict.fromkeys((self.grid, solver_grid_mm(self.req.unit))))
            # (F-037) then a kitchen or master bedroom out of its zone swapped with a room standing there, where better
            trimmed = [swap_candidate(trim_candidate(c, grids), grids) for c in out.candidates]
            if any(t is not c for t, c in zip(trimmed, out.candidates)):
                # (F-023) a hall cut back can raise an option's score: the same options, ordered again
                trimmed = reorder(trimmed)
            out.candidates = trimmed
        return out

    def _run_once(self) -> GenerationOutcome:
        out = self._run()
        side = self._side_path_entry()
        if side is not None:
            out = self._with_side_path(out, *side)
        for road in self._other_roads():
            out = self._with_other_road(out, road)
        if (not out.candidates and self._fallbacks and not self.free_place and out.infeasibility is not None
                and not out.infeasibility.get("explained")):
            # nothing plans, even after the retries: what clashes in the brief as asked, said first (only now, so a brief
            # that plans after a retry never pays for it)
            try:
                explained = self._explain({f.level: list(f.rooms) for f in self.req.floors})
            except Exception:  # noqa: BLE001 - the report stands without it
                explained = []
            if explained:
                out.infeasibility["explained"] = explained
                merged = list(dict.fromkeys(explained + list(out.infeasibility.get("suggestions") or [])))
                if STILT_HOMES_SUGGESTION in merged:  # the stilt answer to the clash comes first
                    merged.remove(STILT_HOMES_SUGGESTION)
                    merged.insert(0, STILT_HOMES_SUGGESTION)
                out.infeasibility["suggestions"] = merged
        return out

    def _side_path_entry(self) -> tuple[NormalizedRequirements, str] | None:
        """A south or west road leaves the north-east without a road, so the north-east entrance target was
        unreachable. A walkway along the east side (south road) or the north side (west road), from the road gate to a
        door at that side's north-east end, reaches it. Tried when that side's setback is wide enough for the walkway,
        or (``side_path_entrance``) with the setback widened to SIDE_PATH_RESERVE_MM. Not for a ground floor with
        parking (a car cannot use the walkway) or an open stilt floor. (requirements, the side) or None."""
        prefs = self.req.preferences
        if (not self._own_context or not self._fallbacks or self.free_place or self.cuts or not prefs.vastu_enabled
                or self.req.house_type == "twin" or self.req.apartment is not None or self.req.plot_outline_mm
                or self.floor_use.get(0, "home") == "parking"
                or any(r.type == "parking" for f in self.req.floors if f.level == 0 for r in f.rooms)
                or not ranks_by_anchors(load_profile(prefs.vastu_profile))):
            return None
        roads = {self.req.road_side, *self.req.road_sides}
        if roads & {"north", "east"} or self.req.road_side not in SIDE_PATH_FOR:
            return None
        side = SIDE_PATH_FOR[self.req.road_side]
        local = next(s for s in ("left", "right") if self.frame.world_direction(s) == side)
        sb = dict(self.req.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0})
        if sb[local] < SIDE_PATH_MIN_MM:
            if not prefs.side_path_entrance:
                return None
            if self.req.frontage_mm - sb["left"] - sb["right"] - (SIDE_PATH_RESERVE_MM - sb[local]) < MIN_TWIN_HOME_WIDTH_MM:
                return None  # (the walkway would leave too narrow a house)
            sb[local] = SIDE_PATH_RESERVE_MM
        return self.req.model_copy(update={"setbacks_mm": sb}), side

    def _with_side_path(self, out: GenerationOutcome, req: NormalizedRequirements, side: str) -> GenerationOutcome:
        """The house planned with its main door on ``side``, reached by the side walkway: planned as if the walkway
        were the road (so every arrangement family, the anchor-first ones included, places the door), then put back on
        the real road, re-validated and re-graded. Both sets of plans are ranked together; the anchor-first ranking
        puts an exact north-east entrance first, and a plan that does not keep its promises is dropped."""
        left = self.deadline - self.clock.now()
        if left < MIN_SIDE_PATH_S or self.cancel():
            return out
        true_frame = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm)
        turned = LocalFrame(side, req.depth_mm if req.road_side in ("south", "north") else req.frontage_mm,  # type: ignore[arg-type]
                            req.frontage_mm if req.road_side in ("south", "north") else req.depth_mm)
        # (frontage runs along the walkway side: the plot's extent that way; the setbacks follow their world sides)
        by_world = {true_frame.world_direction(k): v for k, v in (req.setbacks_mm or {}).items()}  # type: ignore[arg-type]
        sb = {k: by_world.get(turned.world_direction(k), 0.0) for k in ("front", "rear", "left", "right")} \
            if req.setbacks_mm else None
        rreq = req.model_copy(update={"road_side": side, "facing": side, "road_sides": [side], "side_entrances": [],
                                      "frontage_mm": turned.F, "depth_mm": turned.D, "setbacks_mm": sb})
        s = self.s.model_copy(update={"generation_timeout_seconds": left})
        self.progress("generating_candidates", {"retry": f"main door on the {side} side, by a side walkway"})
        try:
            alt = LayoutGenerator(rreq, s, self.cancel, self.progress, anchor_clock=self._anchor_clock).run()
            kept = [c for c in (self._on_real_road(c, side, req) for c in alt.candidates) if c is not None]
        except Exception:  # noqa: BLE001 - the road-side plans stand without it
            log.exception("side-path entrance alternative failed")
            return out
        if not kept:
            return out
        stats = {**out.stats, "side_path": {"side": side, "plans": len(kept)}}
        if not out.candidates:
            return GenerationOutcome(select_final(kept, self.s.max_candidates), None, stats, alt.dropped_rooms)
        return GenerationOutcome(select_final(out.candidates + kept, self.s.max_candidates), None, stats,
                                 out.dropped_rooms)

    def _other_roads(self) -> list[str]:
        """A corner plot's other road sides, for plans with the main door on each (facing-aware entrance rule): every
        accessible side has its own approved padas, so the door is compared on each road, never on a side without one.
        Not for twins, apartments, irregular or free-placed plots, nor inside a retry or an alternative run."""
        from app.rules.vastu import entrance_rule

        prefs = self.req.preferences
        if (not self._own_context or not self._fallbacks or self.free_place or self.cuts or not prefs.vastu_enabled
                or self.req.house_type == "twin" or self.req.apartment is not None or self.req.plot_outline_mm
                or _RUN_DEPTH.get() > 1 or entrance_rule(load_profile(prefs.vastu_profile)) is None):
            return []
        return [r for r in dict.fromkeys(self.req.road_sides) if r != self.req.road_side]

    def _with_other_road(self, out: GenerationOutcome, road: str) -> GenerationOutcome:
        """The house planned with its main door on a corner plot's other road ``road`` (the same plot, turned so that road
        is its frontage), ranked together with the plans on the main road: a south-west corner plot compares its south-
        and west-side entrances. Only in the time the main road's plans left."""
        req = self.req
        left = self.deadline - self.clock.now()
        if left < MIN_OTHER_ROAD_S or self.cancel():
            return out
        true_frame = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm)
        across = (req.road_side in ("north", "south")) != (road in ("north", "south"))
        F, D = (req.depth_mm, req.frontage_mm) if across else (req.frontage_mm, req.depth_mm)
        turned = LocalFrame(road, F, D)  # type: ignore[arg-type]
        by_world = {true_frame.world_direction(k): v for k, v in (req.setbacks_mm or {}).items()}  # type: ignore[arg-type]
        sb = {k: by_world.get(turned.world_direction(k), 0.0) for k in ("front", "rear", "left", "right")} \
            if req.setbacks_mm else None
        rreq = req.model_copy(update={"road_side": road, "facing": road, "side_entrances": [],
                                      "frontage_mm": F, "depth_mm": D, "setbacks_mm": sb})
        s = self.s.model_copy(update={"generation_timeout_seconds": left})
        self.progress("generating_candidates", {"retry": f"main door on the {road} road (corner plot)"})
        try:
            alt = LayoutGenerator(rreq, s, self.cancel, self.progress, anchor_clock=self._anchor_clock).run()
        except Exception:  # the main road's plans stand without it
            log.exception("corner-plot other-road alternative failed")
            return out
        kept = []
        for c in alt.candidates:
            plan = c.plan.model_copy(update={"requirements_fingerprint": self.fingerprint})
            note = f"Main door on the {road} road of this corner plot (its {req.road_side} road is the other frontage)."
            kept.append(c.model_copy(update={"plan": plan, "highlights": [*c.highlights, note]}))
        if not kept:
            return out
        stats = {**out.stats, "other_road": {**out.stats.get("other_road", {}), road: len(kept)}}
        if not out.candidates:
            return GenerationOutcome(select_final(kept, self.s.max_candidates), None, stats, alt.dropped_rooms)
        return GenerationOutcome(select_final(out.candidates + kept, self.s.max_candidates), None, stats,
                                 out.dropped_rooms)

    def _on_real_road(self, c: Candidate, side: str, req: NormalizedRequirements) -> Candidate | None:
        """A plan made as if the road were on ``side``, put back on the plot as it is: the real road, its setbacks
        and frontage, and the main door recorded as reached by the side walkway. Validated and graded afresh; None
        when it no longer passes."""
        prefs = req.preferences
        ctx = FootprintSpec(entrances=[Entrance(direction=side, unit=e.unit, via="side_path")  # type: ignore[arg-type]
                                       for e in (c.plan.plot.context or FootprintSpec.default(side)).entrances[:1]])
        plot = c.plan.plot.model_copy(update={
            "road_side": req.road_side, "facing": req.facing, "road_sides": list(req.road_sides),
            "frontage_mm": req.frontage_mm, "depth_mm": req.depth_mm, "context": ctx,
            "setbacks_mm": req.setbacks_mm})
        plan = c.plan.model_copy(update={"plot": plot, "requirements_fingerprint": self.fingerprint})
        report = validate_plan(plan, plan.required_rooms)
        if not report.valid:
            return None
        vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
        note = (f"Main door on the {side} side, reached by a walkway along the {side} setback from the "
                f"{req.road_side} road.")
        return assemble_candidate(plan, report, vastu, prefs, [], [note])

    def _run(self) -> GenerationOutcome:
        if self.free_place:
            why = free_place_unsupported(self)
            if why:
                return GenerationOutcome([], {"code": "NO_FEASIBLE_LAYOUT", "message": why, "suggestions": [], "explained": []},
                                         {}, [])
        # a plot far larger than the rooms need: the house sized to them first, the rest of the plot left open
        tried: set[tuple] = set()
        held: list[Candidate] = []  # door-arrangement houses of a sized try, kept beside the searches that follow
        limit = self.s.generation_timeout_seconds
        sizing_until = self.clock.now() + SIZING_BUDGET_SHARE * limit
        for factor in ((SIZED_HOUSE_FACTORS[:1] if self.free_place else SIZED_HOUSE_FACTORS) if self._fallbacks else ()):
            sized = sized_footprint(self.req, self._own_context, factor)
            if sized is None or tuple(sorted(sized.setbacks_mm.items())) in tried:
                continue
            left = sizing_until - self.clock.now()
            if left < MIN_SIZING_TRY_S:
                break
            tried.add(tuple(sorted(sized.setbacks_mm.items())))
            self.progress("generating_candidates", {"retry": "house sized to its rooms"})
            # (a nicety: the tries share part of the time, and the whole plot keeps its full search below)
            alt = self._retry(sized, min(FREE_SIZED_SHARE if self.free_place else SIZED_TIME_SHARE, left / limit))
            if alt.candidates:
                if self._is_door(alt.candidates[0]):
                    # its best house a door arrangement (the usual houses, if any, ranked below it): they come on top of
                    # the usual ones, never in their place, so the other sizes and the whole plot are still searched and
                    # these stand beside what they find (_door_guard; a sized try that also planned a weaker usual house
                    # used to stop there, and the whole plot, 85.0 Vastu against 62.2, was never searched)
                    held += alt.candidates
                    continue
                if any(c is d for c in alt.candidates[:1] for d in self._loosened_cands):
                    # (F-017) its best house stacked only once an upper floor's rooms could grow past the sized
                    # house's cap: the point of sizing the house is lost, so like the door houses it stands beside
                    # the whole plot's houses, never in their place (60 x 40 ft, four storeys and a basement: the
                    # sized house, 62.2 Vastu, came back at once where the whole plot plans at 83.2)
                    held += alt.candidates
                    continue
                return self._with_held(alt, held)
        if tried and not self.free_place:  # (a free-placement run keeps its one time limit, the sized try included)
            self.deadline = self.clock.now() + limit  # the whole plot's own search: its full time, after the tries
        if self.req.house_type == "twin":
            return self._with_held(self._run_twin_units() if self.req.units else self._run_twin(), held)
        if self.req.apartment is not None:
            from app.planning.apartment import ApartmentPlanner

            return self._with_held(ApartmentPlanner(self).run(), held)
        house_start = self.clock.now()
        out = self._run_house()
        for c in out.candidates:
            c.trace = explain(c, self.explored)
        out = self._with_held(out, held)
        anchored: list[Candidate] = []
        if self._anchor_only(out.candidates) and self._fallbacks and not self.free_place:
            # only anchor-first houses, and they miss an anchor: like the door arrangements they come on top of the
            # usual ones, never in their place, so the retries below still run (on narrow plots the compact room sizes
            # often find every anchor exact, with larger bedrooms) and the best of both is kept
            anchored, out = out.candidates, self._without_candidates(out)
        elif self._linear_only(out.candidates) and self._fallbacks and not self.free_place:
            # only houses whose upper floor stacked with the linear rows of a wide, shallow floor: held the same way, the
            # retries running with one time limit (F-021, F-026)
            anchored, out = out.candidates, self._without_candidates(out)
            limit = self.s.generation_timeout_seconds
            self.deadline = max(min(self.clock.now() + LINEAR_FALLBACK_SHARE * limit, house_start + LINEAR_TOTAL_SHARE * limit),
                                self.clock.now() + MIN_LINEAR_RETRY_S)
        if out.candidates or not self._fallbacks or self.free_place:
            return out
        return self._with_anchored(self._fallback_chain(out), anchored)

    def _linear_only(self, cands: list[Candidate]) -> bool:
        """Every house has a floor laid out in the linear rows of a wide, shallow floor (topology._linear_family). Such
        houses never end the search on their own, even when they meet every anchor they can: the retries found better
        ones before the linear rows existed (42 x 21 ft, two storeys, west road: 37.5 Vastu on the linear rows, 60.3
        with the retries; 76 x 26 ft triplex 24.2 -> 44.4)."""
        return bool(cands) and bool(self._linear_ids) and all(c.id in self._linear_ids for c in cands)

    def _anchor_only(self, cands: list[Candidate]) -> bool:
        """Every house is built on an anchor-first ground floor (planning/anchor_family.py) and each misses a critical
        anchor it could meet (a compromise or not met): the usual arrangements found nothing at these sizes."""
        return bool(cands) and all(c.plan.generator.family == ANCHOR_FAMILY for c in cands) and all(
            c.vastu.anchors is not None and c.vastu.anchors.violations > 0 for c in cands)  # (an unreachable one is no miss)

    def _without_candidates(self, out: GenerationOutcome) -> GenerationOutcome:
        """``out`` as the usual arrangements left it: no house, with the report of why (for the retries' wording)."""
        floors_req = {f.level: list(f.rooms) for f in self.req.floors}
        return dataclasses.replace(out, candidates=[], infeasibility=self._infeasibility(floors_req))

    def _with_anchored(self, out: GenerationOutcome, anchored: list[Candidate]) -> GenerationOutcome:
        """The held anchor-first houses beside what the retries planned; ranked together (select_final), alone when
        nothing else planned."""
        if not anchored:
            return out
        if not out.candidates:
            return dataclasses.replace(out, candidates=anchored, infeasibility=None)
        return dataclasses.replace(out, candidates=select_final(out.candidates + anchored, self.s.max_candidates))

    def _fallback_chain(self, out: GenerationOutcome) -> GenerationOutcome:
        """The retries after the whole plot's own search planned nothing (``out``): a rectangular house, a compact or
        inside staircase, compact room sizes, a closed kitchen, the wide and the turned-core searches."""
        # an irregular plot whose shape no arrangement could follow: the house in the largest rectangle, as before
        rect = rect_footprint(self.req)
        if rect is not None:
            self.progress("generating_candidates", {"retry": "rectangular house"})
            alt = LayoutGenerator(rect, self.s, self.cancel, self.progress,  # (with its own retries)
                                  anchor_clock=self._anchor_clock, context=self._passed_context()).run()
            if alt.candidates:
                for c in alt.candidates:
                    c.plan.requirements_fingerprint = self.fingerprint
                return alt
        # a plot too tight for a proper staircase: a compact one, and for a stair core of its own, the staircase inside
        # the home, as a builder would (with the compact staircase when there is one)
        compact = compact_stair(self.req)
        inside = None if separate_homes(self.req) else stair_inside(compact or self.req)
        if out.infeasibility is not None and self._car_lift_with_lift():
            out.infeasibility["message"] = CAR_LIFT_WITH_LIFT.format(width=format_length(self.wfp, self.unit))
        elif out.infeasibility is not None and separate_homes(self.req) and stair_inside(self.req) is not None:
            out.infeasibility["message"] = SHARED_STAIR_FAILED + self._narrow_stair_hint()
        # the last resort on a tight plot: the rooms at compact (building-code minimum) sizes
        small = compact_rooms(compact or self.req) if self._own_context else None  # with the compact stair too
        small_inside = None if small is None or separate_homes(self.req) else stair_inside(small)
        # ... and on a narrow plot of separate homes, every home off the staircase landing (no stair lobby upstairs)
        tight = compact_rooms(compact or self.req, code_minimum=True) if self._own_context else None
        narrow = landing_stair(tight) if tight is not None and self.wfp <= PORCH_MAX_WIDTH_MM else None
        furthest, furthest_why = out, None
        linear: list[Candidate] = []  # (F-021) retries' houses stacked only with the linear rows, missing an anchor
        for alt_req, why, share in ((compact, "compact staircase", 1.0), (inside, "staircase inside the home", 1.0),
                                    (small, "compact room sizes", 1.0), (small_inside, "compact room sizes", 1.0),
                                    (narrow, "homes off the stair landing", 1.0)):
            if alt_req is None:
                continue
            if linear:
                # once a retry planned linear houses, the next ones only get the time left of the fallbacks' share
                share = (self.deadline - self.clock.now()) / self.s.generation_timeout_seconds
                if share * self.s.generation_timeout_seconds < MIN_LINEAR_RETRY_S:
                    break
            self.progress("generating_candidates", {"retry": why})
            alt = self._retry(alt_req, share)
            if alt.candidates:
                for c in alt.candidates:
                    c.plan.requirements_fingerprint = self.fingerprint
                if self._linear_only(alt.candidates) and not self.free_place:
                    # like the whole plot's own linear houses (_run): kept, and the next retry still runs (the staircase
                    # inside the home planned 73 x 30 ft at 57.9 Vastu, the compact staircase's linear rows 16.0)
                    linear += alt.candidates
                    continue
                if linear:
                    return dataclasses.replace(alt, candidates=select_final(alt.candidates + linear,
                                                                            self.s.max_candidates))
                return alt
            if _floors_solved(alt.infeasibility) > _floors_solved(furthest.infeasibility):
                furthest, furthest_why = alt, why
        if linear:
            return dataclasses.replace(out, candidates=select_final(linear, self.s.max_candidates), infeasibility=None)
        # an open kitchen that fits nowhere on this plot: the kitchen as a room of its own (the whole chain again), so
        # choosing an open kitchen never loses a brief that plans with an ordinary kitchen
        closed = closed_kitchen(self.req) if self._fallbacks else None
        if closed is not None and not self.cancel():
            self.progress("generating_candidates", {"retry": "kitchen as a room of its own"})
            alt = LayoutGenerator(closed, self.s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=self._passed_context()).run()
            if alt.candidates:
                for c in alt.candidates:
                    c.plan.requirements_fingerprint = self.fingerprint
                return alt
        wide = self._wide_search()
        if wide is not None:
            return wide
        turned = self._turned_search()
        if turned is not None:
            return turned
        if furthest is not out and out.infeasibility is not None and furthest.infeasibility is not None:
            # the search details of the attempt that got furthest (the first attempt may have failed on a floor a
            # retry then planned, e.g. a stilt floor that fits with a compact staircase), and where it stopped
            rep = furthest.infeasibility
            stuck = next((f for f in rep.get("per_floor", []) if not _solved(f)), None)
            if stuck is not None:
                done = [f["name"] for f in rep["per_floor"] if _solved(f)]
                out.infeasibility["message"] += (
                    f" Retried with a {furthest_why}: the {_join(done)} could then be planned, but not the "
                    f"{stuck['name'].lower()}: its rooms with the staircase and its landing need at least "
                    f"{format_area(stuck['min_room_area_m2'], self.unit)} before walls, in a "
                    f"{format_area(stuck['footprint_m2'], self.unit)} floor.")
            out.infeasibility["per_floor"] = rep.get("per_floor", out.infeasibility.get("per_floor"))
            out.infeasibility["suggestions"] = rep.get("suggestions", out.infeasibility.get("suggestions"))
        return out

    def _with_held(self, out: GenerationOutcome, held: list[Candidate]) -> GenerationOutcome:
        """``out`` with the held houses of a sized try beside its own (its door arrangements, and any usual house ranked
        below them): the door houses stay only where they cost
        neither Vastu nor overall score against the best usual house (_door_guard); alone when nothing else planned."""
        if not held:
            return out
        if not out.candidates:
            return GenerationOutcome(held, None, out.stats, out.dropped_rooms)
        return dataclasses.replace(out, candidates=select_final(self._door_guard(out.candidates + held),
                                                                 self.s.max_candidates))

    def _narrow_stair_hint(self) -> str:
        """For separate homes on a narrow footprint, what the width cannot hold, in numbers (empty when the plot is wide
        enough for the staircase beside the hall, or not narrow): the shared staircase at its narrowest and the living
        hall at its compact width side by side need more than the room between the outer walls."""
        if self.wfp > PORCH_MAX_WIDTH_MM:
            return ""
        halls = [r for f in self.req.floors if f.use != "parking" for r in f.rooms if r.type in OPEN_HALLS or r.open_kitchen]
        if not halls:
            return ""
        hall_mm = max(min(r.spec.min_short_mm, COMPACT.get(r.type, (r.spec.min_short_mm,))[0]) for r in halls)
        stair_mm = NARROW_STAIR_MM[0]
        clear = self.wfp - 2 * self.wall.exterior_mm
        need = stair_mm + hall_mm + self.wall.interior_mm
        if clear >= need:
            return ""
        u = self.unit
        return (f" On this {format_length_with_unit(self.wfp, u)} wide footprint there is {format_length_with_unit(clear, u)} "
                f"between the outer walls: the staircase ({format_length_with_unit(stair_mm, u)} wide at its narrowest) and the "
                f"living room ({format_length_with_unit(hall_mm, u)} wide at least) need {format_length_with_unit(need, u)} side "
                "by side, and no arrangement of the lobby, rooms and staircase one behind the other was found. A wider "
                "plot, or an open stilt ground floor (parking below, a home on each upper floor), plans where this does not.")

    def _passed_context(self) -> FootprintSpec | None:
        """The surroundings a retry must keep: a twin half's party wall or a flat's corridor side (F-003: the retries
        used to drop them, so a half planned by a retry put its windows on the future party wall)."""
        return None if self._own_context else self.context

    def _linear_ok(self, level: int, only: list[LayoutVariant] | None) -> bool:
        """Whether this floor may get the linear rows of a wide, shallow upper floor (topology._linear_family, F-021)."""
        return (only is None and level > 0 and not self.cuts and not self.free_place
                and self.floor_use.get(level, "home") == "home" and self.dfp > 0 and self.wfp >= LINEAR_RATIO * self.dfp
                and not self.cancel())

    def _wide_search(self) -> GenerationOutcome | None:
        """F-004: the last try on a wide, shallow footprint of several storeys, the whole chain again with up to
        WIDE_SEARCH_FACTOR times the layout trees, in the time left. A search already that wide never widens again."""
        trees = min(self.s.max_layout_trees * WIDE_SEARCH_FACTOR, WIDE_SEARCH_TREES_MAX)
        if not self._fallbacks or trees <= self.s.max_layout_trees or not self._wide_shallow_storeys() or self.cancel():
            return None
        hard = self.s.job_deadline_at
        left = (hard - time.monotonic()) if hard else self.s.generation_timeout_seconds
        if left < MIN_WIDE_SEARCH_S:
            return None
        self.progress("generating_candidates", {"retry": "wider search for a shallow footprint"})
        s = self.s.model_copy(update={"max_layout_trees": trees, "generation_timeout_seconds": left})
        alt = LayoutGenerator(self.req, s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=self._passed_context()).run()
        if not alt.candidates:
            return None
        self.wide_search_used = True
        for c in alt.candidates:
            c.plan.requirements_fingerprint = self.fingerprint
        alt.stats = {**alt.stats, "wide_search": True}
        return alt

    def _turned_search(self) -> GenerationOutcome | None:
        """F-015: the last try when nothing else found a plan, on a footprint too shallow for the shared stair core run
        front to back (topology._core_too_deep): the search again with each arrangement also tried with the core turned
        across the road (topology._turned_first), in the time left. Last, so it only ever adds plans where there were
        none and never stands in for a plan the usual search (or one of its retries) finds."""
        if not self._fallbacks or self.free_place or self.cancel() or self._turn_cores:
            return None
        if not any(_core_too_deep(list(f.rooms), self.dfp, self.wall) for f in self.req.floors if f.level >= 0):
            return None
        hard = self.s.job_deadline_at
        left = (hard - time.monotonic()) if hard else self.s.generation_timeout_seconds
        if left < MIN_WIDE_SEARCH_S:
            return None
        self.progress("generating_candidates", {"retry": "stair core turned across a shallow floor"})
        s = self.s.model_copy(update={"generation_timeout_seconds": left})
        sub = LayoutGenerator(self.req, s, self.cancel, self.progress, anchor_clock=self._anchor_clock,
                              context=self._passed_context(), fallbacks=False)
        sub._turn_cores = True
        alt = sub.run()
        if not alt.candidates:
            return None
        for c in alt.candidates:
            c.plan.requirements_fingerprint = self.fingerprint
        alt.stats = {**alt.stats, "turned_core": True}
        return alt

    def _wide_shallow_storeys(self) -> bool:
        """A house of several storeys on a wide, shallow footprint (F-004)."""
        storeys = sum(1 for f in self.req.floors if f.level >= 0)
        return storeys > 1 and self.dfp > 0 and self.wfp / self.dfp >= WIDE_SHALLOW_RATIO and not self.cuts

    def _retry(self, req: NormalizedRequirements, share: float = 1.0) -> GenerationOutcome:
        """One retry of the chain: its own search only (never the chain again), with ``share`` of the time limit."""
        s = self.s if share >= 1.0 else self.s.model_copy(
            update={"generation_timeout_seconds": self.s.generation_timeout_seconds * share})
        sub = LayoutGenerator(req, s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=self._passed_context(), fallbacks=False,
                              free_place=self.free_place)
        alt = sub.run()
        self.free_reports += sub.free_reports
        self._door_cands += sub._door_cands  # (so _is_door still knows them here)
        self._loosened_cands += sub._loosened_cands
        self._linear_ids |= sub._linear_ids
        self._turned_cands += sub._turned_cands
        for c in alt.candidates:
            c.plan.requirements_fingerprint = self.fingerprint
        return alt

    def _run_house(self) -> GenerationOutcome:
        dropped: list[str] = []
        floors_req = {f.level: list(f.rooms) for f in self.req.floors}
        attempt = 0
        held: list[Candidate] = []
        while True:
            self._check()
            candidates = self._attempt(floors_req, dropped)
            if held:  # the door arrangements of the first pass, back beside what the relaxed pass found
                if candidates and all(c.id in self._linear_ids for c in held):
                    # (F-026) a floor the usual search planned only in the linear rows at usual sizes: the relaxed pass's
                    # houses, with a larger lobby or a wider passage, never end the search on their own either; the
                    # retries found better ones (42 x 21 ft, west road: 44.9 relaxed, 60.3 with the staircase inside)
                    self._linear_ids |= {c.id for c in candidates}
                candidates = select_final(self._door_guard(candidates + held), self.s.max_candidates) if candidates else held
                held = []
            if (self.strict_caps and self._ground_ok
                    and all(self._is_door(c) or any(c is t for t in self._turned_cands) or c.id in self._linear_ids
                            for c in candidates)):
                # (the door arrangements come on top of the usual ones: they never stand in for them; nor do the houses
                # with a stair core turned on a shallow floor, or with a floor in the linear rows, which the relaxed pass
                # may still plan the usual way: F-026, 54 x 27 ft east, stilt + lift, 71.2 on the linear rows, 82.1 with a
                # wider passage)
                held = candidates
                self.strict_caps = False  # same program again, allowing a larger lobby / wider passage
                self.progress("generating_candidates", {"retry": "relaxed circulation"})
                continue
            if candidates or attempt >= 3:
                break
            if not self._core_margin and any(self._core_party(rs) for lvl, rs in floors_req.items() if lvl >= 0):
                # nothing stacked on the shared floor's stair core: the core sized there among thin inner walls can
                # come out a grid step short upstairs, where a home's rooms give it party walls. Once more with the
                # core sized for those walls, before any optional room is dropped (F-015)
                self._core_margin = True
                self._ground_cache.clear()
                self.progress("generating_candidates", {"retry": "stair core sized for the floors above"})
                continue
            if not self._door_unranked and self.req.preferences.vastu_enabled:
                # (F-030) nothing found, after the retries above too: once more with the search ordered without the
                # main door's estimate, before any optional room is dropped. The facing-aware door grade reorders which
                # arrangements a capped search reaches; on a shallow plot the ones it now reaches first could all be
                # impossible (42 x 23 ft east, a flat on each floor: no plan, where the same search without that
                # estimate finds one). Last of the retries: run before the stair-core one, it stood in for that one's
                # better plan (43 x 31 ft south, two storeys: 36.3 against 39.3)
                self._door_unranked = True
                self._rank_cache.clear()
                self._ground_cache.clear()
                self.progress("generating_candidates", {"retry": "search order without the door estimate"})
                continue
            optional = sorted(
                [r for rs in floors_req.values() for r in rs if not r.spec.required],
                key=lambda r: ({"low": 0, "medium": 1, "high": 2}[r.spec.priority], -r.spec.target_area_m2))
            if not optional:
                break
            victim = optional[0]
            floors_req[victim.level] = [r for r in floors_req[victim.level]
                                        if r.id != victim.id and r.attached_to != victim.id]
            dropped.append(f"{victim.name} ({floor_name(victim.level)}) was optional and did not fit")
            self.progress("generating_candidates", {"retry_without": victim.name})
            attempt += 1
        stats = {
            "floors": {lvl: {"trees": s.trees, "pruned": dict(s.pruned), "solver": dict(s.solver),
                             "invalid": dict(s.invalid), "zone_assignment": s.zone_diagnostics, "valid_floor_layouts": s.valid, "seconds": round(s.seconds, 2),
                             "pulled": s.pulled, "swaps": s.swaps}
                       for lvl, s in self.stats.items()},
            "grid_mm": self.grid,
            "footprint_trim_mm": [round(self.trimmed[0], 1), round(self.trimmed[1], 1)],
        }
        infeasible = None if candidates else self._infeasibility(floors_req)
        return GenerationOutcome(candidates, infeasible, stats, dropped)

    def _strict_vastu(self) -> bool:
        prefs = self.req.preferences
        return prefs.vastu_enabled and prefs.vastu_strength in STRICT_STRENGTHS

    def _attempt(self, floors_req: dict[int, list[RoomInstance]], dropped: list[str]) -> list[Candidate]:
        below = floors_req.get(-1)
        floors_req = {lvl: rs for lvl, rs in floors_req.items() if lvl >= 0}
        n_floors = len(floors_req)
        prefs = self.req.preferences
        self.progress("generating_candidates", {"floor": 0})
        # multi-storey houses want many distinct staircase positions; single floors only need variety
        # caps never apply to the ground floor, so its layouts are reused when only the caps change
        gkey = tuple(r.id for r in floors_req[0])
        if gkey not in self._ground_cache:
            self._ground_cache[gkey] = self.solve_floor(
                0, floors_req[0], n_floors, enough=GROUND_ENOUGH_MULTI if n_floors > 1 else GROUND_ENOUGH_SINGLE)
        ground = self._ground_cache[gkey]
        if not ground:
            return []
        # the stair row with its entry lobby beside it (topology "core-door") comes on top of the usual arrangements: it is
        # stacked after them (below), and never takes the places of the usual ones in the walk or the fallbacks
        door_ground = [g for g in ground if g.variant.family in DOOR_FAMILIES] if n_floors > 1 else []
        if door_ground:
            ground = [g for g in ground if g.variant.family not in DOOR_FAMILIES]
            if not ground:  # none of the usual ones: the search goes on as it always did (caps relaxed, rooms dropped)
                return []
        # the anchor-first arrangements likewise come on top of the usual ones on several storeys (stacked after them,
        # below). They never stand in for them: with none of the usual ones the search goes on as it always did, since
        # houses stacked on anchor floors alone were measured to keep fewer anchors than the compact retries (F-013)
        anchor_ground = [g for g in ground if g.variant.family == ANCHOR_FAMILY] if n_floors > 1 else []
        if anchor_ground:
            ground = [g for g in ground if g.variant.family != ANCHOR_FAMILY]
            if not ground:
                return []
        self._ground_ok = True
        assumptions = [a.message for a in self.req.assumptions] + dropped
        if any(t > 1 for t in self.trimmed):
            assumptions.append(f"Footprint trimmed by {self.trimmed[0]:.0f} × {self.trimmed[1]:.0f} mm to the "
                               f"{self.grid:g} mm layout grid.")

        upper_cache: dict[tuple, list[FloorCandidate]] = {}

        def stack(g: FloorCandidate) -> list[FloorCandidate] | None:
            """Ground layout + every upper floor solved around the same staircase cell (cached per cell)."""
            chain = [g]
            for lvl in range(1, n_floors):
                if program(floors_req[lvl]) == program(floors_req[lvl - 1]):
                    same = self._repeat(chain[-1], lvl, floors_req[lvl], n_floors)
                    if same is not None:
                        chain.append(same)
                        continue
                core = self._core(chain[-1])
                fixed = self._pins(floors_req[lvl], core)
                voids = self._void_pins(floors_req[lvl], chain[-1])
                if fixed is None or voids is None:
                    return None
                fixed = {**fixed, **voids}
                # (over a stilt floor's door arrangement the staircase may run front to back beside its lobby)
                beside = g.variant.family == CORE_DOOR_FAMILY and self.floor_use.get(0) == "parking"
                key = (lvl, core, tuple(sorted(voids.items())), beside)
                if key not in upper_cache:
                    self.progress("generating_candidates", {"floor": lvl, "stair_positions": len(upper_cache) + 1})
                    upper_cache[key] = self.solve_floor(lvl, floors_req[lvl], n_floors, fixed=fixed,
                                                        enough=UPPER_ENOUGH, beside_lobby=beside)
                ups = upper_cache[key]
                if not ups:
                    return None
                below = chain[-1].floor
                # upper floors are solved directly in the final (already mirrored) frame, mirrored=False
                chain.append(max(ups, key=lambda u: (u.score + 20 * wall_alignment_ratio(below, u.floor), -u.objective)))
            return chain

        combos: list[list[FloorCandidate]] = []
        if n_floors == 1:
            retained = diverse(ground, self.s.max_candidates * 2)
            if ground[0].anchor_key is not None:
                # Keep the baseline functional choices as well as each family's best measured
                # anchor placement. The independent whole-building validator still gates every option.
                representatives = {}
                for g in sorted(ground, key=lambda g: (g.anchor_key, -g.functional, -g.score)):
                    representatives.setdefault((g.variant.family, g.exact_anchors), g)
                already = {id(g) for g in retained}
                retained += [g for g in representatives.values() if id(g) not in already]
            combos = [[g] for g in retained]
        else:
            # Stacked floors: the ground floor fixes the staircase for every floor above. Walk the ground
            # layouts best-first and try each distinct staircase position until enough full stacks are found.
            want = self.s.max_candidates * 2
            positions_tried: set[tuple] = set()
            strict = self._strict_vastu()
            # how many floors repeat the ground floor's rooms (its layout is copied up, and so are its rooms' breaks)
            reps = 1
            while reps < n_floors and program(floors_req[reps]) == program(floors_req[reps - 1]):
                reps += 1

            def house_breaks(g: FloorCandidate) -> int:
                """The strict Vastu breaks the house built on ``g`` will have, counted as the final ranking counts them:
                a room's once per floor that repeats it, the staircase's once."""
                return g.room_breaks * reps + g.stair_breaks

            if strict:
                # fewest breaks in the finished house first (a well-placed staircase never outranks a misplaced room
                # that every floor repeats), then the best layout
                walk = sorted(ground, key=lambda g: (house_breaks(g), -(g.score + self._stair_bonus(g, n_floors))))
            else:
                walk = sorted(ground, key=lambda g: -(g.score + self._stair_bonus(g, n_floors))) \
                    if prefs.vastu_enabled else ground
            door_walk = sorted(door_ground, key=lambda g: (house_breaks(g), -(g.score + self._stair_bonus(g, n_floors)))
                               if strict else -(g.score + self._stair_bonus(g, n_floors)))
            best: int | None = None  # fewest strict breaks among the houses built so far
            extra = 0
            # an open stilt behind the plot gate: the parking floor fits round any staircase at the back, so the home
            # floors choose where it stands (as an architect plans the typical floor first), not the parking
            home_led = any(a.id == GATED_STILT_NOTE_ID for a in self.req.assumptions) and not self.free_place
            # (F-017) the looser room-growth cap upstairs comes last (below): run first, its retries took the time the
            # fallbacks had before (a 60 x 40 ft stilt house: 14.5 s left for the upper floor leading, not 24.9, and
            # it found none of the stair-row houses, Vastu 71.5, that it found before)
            self._defer_loose, self._loose_deferred = True, False
            if home_led:
                combos = self._upper_led(floors_req, n_floors, want, behind_car=True)
            for g in walk:
                if home_led and combos:
                    break
                if self.clock.now() > self.deadline:
                    break
                if len(combos) >= want:
                    # strict Vastu: a few more houses while one of them could still break fewer placements
                    # (only in the first part of the time budget: a fallback run must keep its time)
                    if (not strict or best is None or house_breaks(g) >= best or extra >= STRICT_EXTRA_STACKS
                            or self.deadline - self.clock.now() < STRICT_EXTRA_RESERVE * self.s.generation_timeout_seconds):
                        break
                    extra += 1
                cell = self._core(g)
                if cell not in positions_tried and len(positions_tried) >= MAX_STAIR_POSITIONS:
                    continue
                positions_tried.add(cell)
                chain = stack(g)
                if chain:
                    combos.append(chain)
                    if strict:
                        b = self._house_breaks(chain)
                        best = b if best is None else min(best, b)
            def usual() -> bool:
                # houses whose floors all keep the usual stair core: a house stacked only by turning the core across
                # the road on a shallow floor (topology._turned_first) still lets the fallbacks look for one, which
                # were measured to keep more of the Vastu placements. So does a house whose upper floor stacked only
                # with the linear rows of a wide, shallow floor (F-021): before them those fallbacks planned the house
                # (73 x 30 ft, west road, two storeys: 57.9 Vastu, against 11.4 on the linear rows alone)
                return any(not any(f.variant.turned_core or f.variant.family == LINEAR for f in c) for c in combos)

            if not usual() and not home_led and not self.free_place and self.clock.now() < self.deadline:
                combos += self._upper_led(floors_req, n_floors, want)
            if not usual() and not self.free_place and self.clock.now() < self.deadline:
                combos += self._joint(floors_req, n_floors, want, ground)
            if (not self.free_place and self._stair_first_ok(floors_req, below, home_led) and self._stair_unplaced(combos)
                    and self.clock.now() < self.deadline):
                combos += self._stair_first(floors_req, n_floors, stack)
            for g in door_walk[:DOOR_STACKS]:
                if self.clock.now() > self.deadline:
                    break
                chain = stack(g)
                if chain:
                    combos.append(chain)
            anchor_cells: set[tuple] = set()
            for g in sorted(anchor_ground, key=lambda g: (g.anchor_key or (3, 0.0), -g.score)):
                if (len(anchor_cells) >= ANCHOR_STACKS
                        or self._anchor_clock[0] >= ANCHOR_TIME_SHARE * self.s.generation_timeout_seconds
                        or self.deadline - self.clock.now() < ANCHOR_STACK_RESERVE * self.s.generation_timeout_seconds):
                    break
                cell = self._core(g)
                if cell in anchor_cells:
                    continue
                anchor_cells.add(cell)
                t = self.clock.elapsed()
                chain = stack(g)
                self._anchor_clock[0] += self.clock.elapsed() - t
                if chain:
                    combos.append(chain)
            self._defer_loose = False
            if self._loose_deferred and not self.free_place and self.clock.now() < self.deadline:
                # (F-017) upper floors that found nothing at the room-growth cap, planned again at the looser one: the
                # ground layouts already walked whose stack failed are stacked again, beside what was found so far
                for key in [k for k, v in upper_cache.items() if not v]:
                    del upper_cache[key]
                stacked = {id(c[0]) for c in combos}
                added = 0
                for g in walk:
                    if self.clock.now() > self.deadline or added >= want:
                        break
                    if id(g) in stacked or self._core(g) not in positions_tried:
                        continue
                    chain = stack(g)
                    if chain:
                        combos.append(chain)
                        added += 1
        if self._strict_vastu() and combos:
            # the best layouts on how they work alone (stairs near the door, little passage), whatever Vastu says
            built = {id(c[0]) for c in combos}
            added = 0
            for g in sorted(ground, key=lambda g: -g.functional):
                if added >= LAYOUT_FIRST_STACKS or self.clock.now() > self.deadline:
                    break
                if id(g) in built:
                    continue
                chain = [g] if n_floors == 1 else stack(g)
                if chain:
                    combos.append(chain)
                    built.add(id(g))
                    added += 1

        if below is not None:
            combos = self._with_basement(combos, below, n_floors)
            floors_req = {-1: below, **floors_req}
        self.progress("validating_candidates", {"combinations": len(combos)})
        out: list[Candidate] = []
        chains: dict[int, list[FloorCandidate]] = {}
        required = {lvl: [r.id for r in rs if r.spec.required] for lvl, rs in floors_req.items()}
        for chain in combos:
            self._check()
            built = self._built(chain, assumptions, required)
            if built is None:
                continue
            # a passage laid as a strip along the living room, merged into it (planning/halls.py): taken only when the
            # whole building still passes every check and scores no lower for Vastu, so no plan is lost or made worse
            merged = self._strip_merged(chain, n_floors)
            used = chain
            if merged is not None:
                alt = self._built(merged, assumptions, required)
                if alt is not None and (not prefs.vastu_enabled or _vastu_no_worse(alt[2], built[2])):
                    built, used = alt, merged
            cand = assemble_candidate(*built, prefs, dropped)
            chains[id(cand)] = used
            if any(fc.variant.family in DOOR_FAMILIES for fc in chain):
                self._door_cands.append(cand)
            if any(fc.variant.turned_core for fc in chain):
                self._turned_cands.append(cand)
            out.append(cand)
        self.progress("scoring", {"valid": len(out)})
        final = select_final(self._door_guard(out), self.s.max_candidates)
        held = [self._held(c, chains.get(id(c)), n_floors, assumptions, required, dropped) for c in final]
        for c, h in zip(final, held):
            if any(fc.loosened for fc in chains.get(id(c)) or []):
                self._loosened_cands.append(h)
            if any(fc.variant.family == LINEAR for fc in chains.get(id(c)) or []):
                self._linear_ids.add(h.id)
        return held

    def _is_door(self, c: Candidate) -> bool:
        """Whether the house is built on a stair-row-with-entry-lobby ground floor (topology "core-door")."""
        return any(c is d for d in self._door_cands)

    def _door_guard(self, out: list[Candidate]) -> list[Candidate]:
        """The stair-row-with-entry-lobby houses (topology "core-door") are there to put the main door in a preferred zone;
        they stay only where they cost neither Vastu nor overall score against the best of the usual arrangements."""
        door = [c for c in out if self._is_door(c)]
        rest = [c for c in out if not self._is_door(c)]
        if not door or not rest:
            return out
        # (F-026) overall scores on the linear room-size measure: this runs before the trims cut swollen rooms back, and the
        # heavier measure for them (F-023) dropped a door house 1.4 points behind with 13 more Vastu (30 x 50 ft, north
        # road, basement store: 89.2 -> 77.8)
        totals = {id(c): self._linear_total(c) for c in out}
        vastu, total = max(c.vastu.score for c in rest), max(totals[id(c)] for c in rest)
        return rest + [c for c in door if c.vastu.score >= vastu and totals[id(c)] >= total - DOOR_TOTAL_SLACK]

    def _linear_total(self, c: Candidate) -> float:
        """``c``'s overall score with the linear room-size measure (scoring.area_fit, far_surplus=False)."""
        return score_candidate(c.plan, c.validation, c.vastu, self.req.preferences, metrics=c.metrics,
                               analyses=False, far_surplus=False).total

    def _built(self, chain: list[FloorCandidate], assumptions, required):
        """(plan, validation report, Vastu report) for one stack of floor layouts, or None when the building fails."""
        prefs = self.req.preferences
        info = GeneratorInfo(
            version=GENERATOR_VERSION, family=chain[0].variant.family, mirrored=chain[0].mirrored,
            tree_signatures={c.level: signature(c.variant.tree) for c in chain},
            solver={c.level: {"status": c.status, "objective": c.objective,
                              "deterministic_time": self.s.solver_deterministic_time_per_tree}
                    for c in chain},
        )
        plan = self._plan([c.floor for c in chain], info, assumptions)
        plan.preferences = prefs.model_dump()
        plan.required_rooms = required
        report = validate_plan(plan, required)
        if not report.valid:
            return None
        return plan, report, evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)

    def _strip_merged(self, chain: list[FloorCandidate], n_floors: int) -> list[FloorCandidate] | None:
        """The stack with each floor's strip passages merged into the hall beside them (floors without one, or whose
        merged layout fails its own checks, as they are), or None when no floor changes."""
        out, changed = [], False
        for fc in chain:
            strip = merge_strip_passages(fc.variant.tree, fc.rooms, fc.cells_g) if fc.level >= 0 else None
            if strip is None:
                out.append(fc)
                continue
            tree, rooms, cells_g = strip
            floor = build_floor(fc.level, floor_name(fc.level), rooms, self._cells_world(cells_g, fc.mirrored), self.plot,
                                self.wall, floors=n_floors, vastu=self.req.preferences.vastu_enabled,
                                ventilation=self.req.preferences.ventilation_priority, lowest=self.lowest,
                                        steer=self._steer, vastu_profile=self.req.preferences.vastu_profile)
            tmp = self._plan([floor], GeneratorInfo(), [])
            if any(x.severity == "fail" for x in validate_floor(tmp, floor, n_floors + (self.lowest < 0))):
                out.append(fc)
                continue
            kept = {r.id for r in rooms}
            variant = dataclasses.replace(fc.variant, tree=tree,
                                          extra_rooms=[r for r in fc.variant.extra_rooms if r.id in kept])
            # (the rebuilt floor keeps what was set on the stacked one: a basement car lift's platform, F-002)
            floor = floor.model_copy(update={"car_lift": fc.floor.car_lift})
            out.append(dataclasses.replace(fc, variant=variant, rooms=rooms, cells_g=cells_g, floor=floor))
            changed = True
        return out if changed else None

    def _run_twin(self) -> GenerationOutcome:
        """Twin / semi-detached houses. One home is planned on its half of the footprint, against a party wall;
        the second home is its mirror image (party wall in the middle) or the same layout repeated beside it.
        Walls, doors and windows are then rebuilt for the whole building: one party wall between the homes, no
        door through it, each home with its own entrance from the road, Vastu graded per home."""
        sb = self.req.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
        half_mm = (self.W // 2) * self.grid
        half_req = self.req.model_copy(update={
            "house_type": "independent", "side_entrances": [],
            "setbacks_mm": {**sb, "right": self.req.frontage_mm - sb["left"] - half_mm}})
        ctx = FootprintSpec(sides={self.frame.world_direction("right"): "party"},
                            entrances=[Entrance(direction=self.req.road_side)])
        half = LayoutGenerator(half_req, self.s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=ctx).run()
        if not half.candidates:
            if half.infeasibility is not None:  # each home only has half the plot: say so, it is the first thing to change
                tip = (f"Each home of a twin house gets half the plot ({format_length(half_mm, self.unit)} wide, with no "
                       "windows on the shared wall). Planned as one independent house, or with fewer rooms per floor, this "
                       "program has more room.")
                sug = half.infeasibility.get("suggestions", [])
                half.infeasibility["suggestions"] = sug[:1] + [tip] + sug[1:] if sug and "lift" in sug[0] else [tip] + sug
            return half

        # the frontage runs along world x (south / north roads) or y (east / west roads)
        along_x = self.req.road_side in ("south", "north")

        def at(u: float) -> float:
            x, y = self.frame.to_world_point(u, self.v0)
            return x if along_x else y

        party, shift = at(self.u0 + half_mm), at(self.u0 + half_mm) - at(self.u0)

        def placed(r: Rect, mode: str) -> Rect:
            lo, hi = (r.x, r.x1) if along_x else (r.y, r.y1)
            lo, hi = (2 * party - hi, 2 * party - lo) if mode == "mirrored" else (lo + shift, hi + shift)
            return Rect.from_bounds(lo, r.y, hi, r.y1) if along_x else Rect.from_bounds(r.x, lo, r.x1, hi)

        plot = self.plot.model_copy(update={
            "footprint": self.frame.to_world_rect(Rect(x=self.u0, y=self.v0, w=2 * half_mm, h=self.dfp)).rounded(),
            "context": FootprintSpec(entrances=[Entrance(direction=self.req.road_side, unit="a"),
                                                Entrance(direction=self.req.road_side, unit="b")])})
        prefs = self.req.preferences
        out: list[Candidate] = []
        for cand in half.candidates:
            hp = cand.plan
            above = sum(1 for f in hp.floors if f.level >= 0)
            lowest = min(f.level for f in hp.floors)
            for mode in ("mirrored", "repeated"):
                self._check()
                floors = []
                for fl in hp.floors:
                    rooms, cells = [], {}
                    for tag in ("a", "b"):
                        for r in fl.rooms:
                            rid = f"{tag}_{r.id}"
                            rooms.append(RoomInstance(
                                id=rid, type=r.type, name=r.name, level=r.level, spec=r.spec, unit=tag,
                                above=f"{tag}_{r.above}" if r.above else None,
                                attached_to=f"{tag}_{r.attached_to}" if r.attached_to else None,
                                is_master=r.is_master, open_kitchen=r.open_kitchen, provenance=r.provenance))
                            cells[rid] = r.rect if tag == "a" else placed(r.rect, mode)
                    floors.append(build_floor(fl.level, fl.name, rooms, cells, plot, self.wall, floors=above,
                                              vastu=prefs.vastu_enabled, ventilation=prefs.ventilation_priority,
                                              lowest=lowest, steer=self._steer, vastu_profile=prefs.vastu_profile))
                plan = BuildingPlan(
                    id=uuid.uuid4().hex, title=self.req.project_name, house_type="twin", plot=plot, wall_spec=self.wall,
                    floors=floors, display_unit=self.unit, generator=hp.generator.model_copy(update={"family": f"twin-{mode}"}),
                    requirements_fingerprint=self.fingerprint, assumptions=hp.assumptions,
                    rule_versions=hp.rule_versions)
                plan.preferences = prefs.model_dump()
                plan.required_rooms = {lvl: [f"{t}_{rid}" for t in ("a", "b") for rid in ids]
                                       for lvl, ids in hp.required_rooms.items()}
                report = validate_plan(plan, plan.required_rooms)
                if not report.valid:
                    continue
                vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
                out.append(assemble_candidate(plan, report, vastu, prefs, half.dropped_rooms, [TWIN_NOTES[mode]]))
        own = self._twin_own_frame(half, half_mm, sb, plot) if prefs.vastu_enabled else []
        out += own
        stats = {**half.stats, "twin": {"half_options": len(half.candidates), "valid": len(out), "own_frame": len(own)}}
        infeasible = None
        if not out:
            # (F-003) one home planned on its half, but no pair of homes passed the whole building's checks: say so,
            # rather than ending with no plan and no explanation
            infeasible = half.infeasibility or {
                "code": "NO_FEASIBLE_LAYOUT",
                "message": (f"Each home fits on its half of the plot ({len(half.candidates)} layout(s) found), but no "
                            "pair of homes passed the whole building's checks once the party wall was placed between "
                            "them (typically a room left without a window to the outside)."),
                "suggestions": ["Try different homes (each planned on its own share of the frontage).",
                                "Try without the lift, or with fewer rooms upstairs.",
                                "A wider plot gives each home more outside wall for windows."],
                "explained": [], "per_floor": []}
        return GenerationOutcome(select_final(out, self.s.max_candidates), infeasible, stats, half.dropped_rooms)

    def _twin_own_frame(self, half: GenerationOutcome, half_mm: float, sb: dict, plot: PlotGeometry) -> list[Candidate]:
        """Identical twins with an anchor-first Vastu profile: Home B also planned on its own half, against the party
        wall on its other side and ranked in its own Vastu frame, then paired with Home A's best plans (F-012). A mirror
        image puts B's south-east kitchen in its south-west corner, and a repeated copy puts the rooms that need windows
        against the party wall, so on south and west roads neither gave B its anchors. The pairs join the mirrored and
        repeated ones; the final ranking chooses."""
        prefs = self.req.preferences
        if not half.candidates or not ranks_by_anchors(load_profile(prefs.vastu_profile)) or self.cancel():
            return []
        left_mm = sb["left"] + half_mm
        req = self.req.model_copy(update={
            "house_type": "independent", "side_entrances": [],
            "setbacks_mm": {**sb, "left": left_mm, "right": self.req.frontage_mm - left_mm - half_mm}})
        ctx = FootprintSpec(sides={self.frame.world_direction("left"): "party"},
                            entrances=[Entrance(direction=self.req.road_side)])
        budget = self.deadline - self.clock.now()
        if budget < MIN_TWIN_RUN_S:
            return []
        s = self.s.model_copy(update={"generation_timeout_seconds": budget})
        self.progress("generating_candidates", {"home": "B"})
        hb = LayoutGenerator(req, s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=ctx).run()
        note = "Each home planned in its own Vastu frame; one party wall between them"
        out = []
        for ca, cb in itertools.product(half.candidates[:TWIN_PAIR_K], hb.candidates[:TWIN_PAIR_K]):
            cand = self._twin_pair(ca, cb, plot, note, half.dropped_rooms, hb.dropped_rooms)
            if cand is not None:
                out.append(cand)
        return out

    def _twin_widths(self) -> list[int]:
        """Home A's frontage options (grid units): the share asked for; otherwise one in proportion to what each home's
        largest floor asks for (tried first) and an even split, each home kept at least the narrowest workable width."""
        W = self.W
        lo = math.ceil(MIN_TWIN_HOME_WIDTH_MM / self.grid)
        a, b = sorted(self.req.units, key=lambda u: u.id)
        if a.share_pct is not None or b.share_pct is not None:
            share = a.share_pct if a.share_pct is not None else 100 - (b.share_pct or 50)
            return [min(max(round(W * share / 100), lo), W - lo)]

        def need(u) -> float:  # the floor that asks the most decides how wide a home must be
            per = Counter()
            for f in u.floors:
                for r in f.rooms:
                    per[f.level] += r.spec.target_area_m2
            return max(per.values(), default=1.0)

        even = W // 2
        prop = min(max(round(W * need(a) / (need(a) + need(b))), lo), W - lo)
        return [prop, even] if abs(prop - even) >= 2 else [even]

    def _run_twin_units(self) -> GenerationOutcome:
        """Twin houses whose two homes differ (a 2BHK beside a 1BHK). The footprint is split along the road into two
        widths (_twin_widths), each home on either side; each home is planned for its own rooms on its own part,
        against the party wall, with its own entrance from the road; then every pairing of the two homes' best plans is
        put together as one building (one party wall, no door through it), validated, and graded per home: a home that
        misses its Vastu anchors counts as a miss however well the other does (anchors are counted per home)."""
        sb = self.req.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0}
        units = {u.id: u for u in self.req.units}
        W, g = self.W, self.grid
        configs = [(k, a_left) for k in self._twin_widths() for a_left in (True, False)]
        keys = list(dict.fromkeys(key for k, a_left in configs
                                  for key in (("a", k, "left" if a_left else "right"),
                                              ("b", W - k, "right" if a_left else "left"))))
        runs: dict[tuple, GenerationOutcome] = {}

        def plan_home(uid: str, k: int, side: str) -> GenerationOutcome:
            key = (uid, k, side)
            if key not in runs:
                start = 0 if side == "left" else W - k
                left_mm = sb["left"] + start * g
                req = self.req.model_copy(update={
                    "house_type": "independent", "side_entrances": [], "units": [], "floors": units[uid].floors,
                    "setbacks_mm": {**sb, "left": left_mm, "right": self.req.frontage_mm - left_mm - k * g}})
                party = self.frame.world_direction("right" if side == "left" else "left")
                ctx = FootprintSpec(sides={party: "party"}, entrances=[Entrance(direction=self.req.road_side)])
                pending = sum(1 for x in keys if x not in runs)
                budget = max(MIN_TWIN_RUN_S, (self.deadline - self.clock.now()) / max(1, pending))
                s = self.s.model_copy(update={"generation_timeout_seconds": budget})
                self.progress("generating_candidates", {"home": uid.upper()})
                runs[key] = LayoutGenerator(req, s, self.cancel, self.progress, anchor_clock=self._anchor_clock, context=ctx).run()
            return runs[key]

        plot = self.plot.model_copy(update={
            "footprint": self.frame.to_world_rect(Rect(x=self.u0, y=self.v0, w=W * g, h=self.dfp)).rounded(),
            "context": FootprintSpec(entrances=[Entrance(direction=self.req.road_side, unit="a"),
                                                Entrance(direction=self.req.road_side, unit="b")])})
        out: list[Candidate] = []
        failed: tuple[str, int, GenerationOutcome] | None = None
        tried = []
        for k, a_left in configs:
            self._check()
            if out and self.clock.now() > self.deadline:
                break
            sides = ("left", "right") if a_left else ("right", "left")
            ra = plan_home("a", k, sides[0])
            rb = plan_home("b", W - k, sides[1]) if ra.candidates else None
            tried.append({"home_a_width_mm": k * g, "home_a_side": sides[0],
                          "home_a_options": len(ra.candidates), "home_b_options": len(rb.candidates) if rb else 0})
            if not ra.candidates or rb is None or not rb.candidates:
                if failed is None or not ra.candidates:
                    failed = ("a", k, ra) if not ra.candidates else ("b", W - k, rb)  # type: ignore[assignment]
                continue
            note = (f"Home A {format_length(k * g, self.unit)} wide on the {self.frame.world_direction(sides[0])} side, "
                    f"Home B {format_length((W - k) * g, self.unit)} wide; one party wall between them")
            for ca, cb in itertools.product(ra.candidates[:TWIN_PAIR_K], rb.candidates[:TWIN_PAIR_K]):
                cand = self._twin_pair(ca, cb, plot, note, ra.dropped_rooms, rb.dropped_rooms)
                if cand is not None:
                    out.append(cand)
        stats = {"twin": {"programs": "different", "configs": tried, "valid": len(out)}}
        if out:
            return GenerationOutcome(select_final(out, self.s.max_candidates), None, stats, [])
        infeasible = {"code": "NO_FEASIBLE_LAYOUT", "message": "The two homes could not be put together.",
                      "suggestions": [], "explained": []}
        if failed is not None and failed[2].infeasibility is not None:
            uid, k, res = failed
            infeasible = dict(res.infeasibility)
            infeasible["message"] = (f"Home {uid.upper()} ({format_length(k * g, self.unit)} of the frontage): "
                                     + str(infeasible.get("message", "")))
            other = "B" if uid == "a" else "A"
            infeasible["suggestions"] = [
                f"Give Home {uid.upper()} a larger share of the frontage, or fewer rooms per floor; Home {other} keeps "
                "its own rooms."] + list(infeasible.get("suggestions") or [])
        return GenerationOutcome([], infeasible, stats, [])

    def _twin_pair(self, ca: Candidate, cb: Candidate, plot: PlotGeometry, note: str, dropped_a: list[str],
                   dropped_b: list[str]) -> Candidate | None:
        """Two homes planned on their own parts of the footprint, put together as one twin building: rooms tagged
        with their home (stable ids ``a_*`` / ``b_*``), walls and doors rebuilt for the whole building, validated."""
        pa, pb = ca.plan, cb.plan
        levels = sorted({f.level for f in pa.floors} | {f.level for f in pb.floors})
        above, lowest = sum(1 for lv in levels if lv >= 0), min(levels)
        prefs = self.req.preferences
        floors = []
        for lvl in levels:
            rooms, cells = [], {}
            for tag, hp in (("a", pa), ("b", pb)):
                fl = hp.floor(lvl)
                for r in (fl.rooms if fl else []):
                    rid = f"{tag}_{r.id}"
                    rooms.append(RoomInstance(
                        id=rid, type=r.type, name=f"{r.name} ({tag.upper()})", level=r.level, spec=r.spec, unit=tag,
                        above=f"{tag}_{r.above}" if r.above else None,
                        attached_to=f"{tag}_{r.attached_to}" if r.attached_to else None,
                        is_master=r.is_master, open_kitchen=r.open_kitchen, provenance=r.provenance))
                    cells[rid] = r.rect
            floors.append(build_floor(lvl, floor_name(lvl), rooms, cells, plot, self.wall, floors=above,
                                      vastu=prefs.vastu_enabled, ventilation=prefs.ventilation_priority,
                                      lowest=lowest, steer=self._steer, vastu_profile=prefs.vastu_profile))
        plan = BuildingPlan(
            id=uuid.uuid4().hex, title=self.req.project_name, house_type="twin", plot=plot, wall_spec=self.wall,
            floors=floors, display_unit=self.unit,
            generator=pa.generator.model_copy(update={"family": f"twin-units:{pa.generator.family}+{pb.generator.family}"}),
            requirements_fingerprint=self.fingerprint, assumptions=pa.assumptions, rule_versions=pa.rule_versions)
        plan.preferences = prefs.model_dump()
        plan.required_rooms = {lvl: [f"a_{i}" for i in pa.required_rooms.get(lvl, [])]
                               + [f"b_{i}" for i in pb.required_rooms.get(lvl, [])] for lvl in levels}
        report = validate_plan(plan, plan.required_rooms)
        if not report.valid:
            return None
        vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
        dropped = [f"Home A: {d}" for d in dropped_a] + [f"Home B: {d}" for d in dropped_b]
        return assemble_candidate(plan, report, vastu, prefs, dropped, [note])

    def _with_basement(self, combos: list[list[FloorCandidate]], rooms: list[RoomInstance],
                       n_floors: int) -> list[list[FloorCandidate]]:
        """Each stack gets a basement solved under its ground-floor staircase (and lift); stacks whose staircase
        position leaves no workable basement are dropped (the basement was asked for)."""
        cache: dict[tuple, list[FloorCandidate]] = {}
        out = []
        for chain in combos:
            core = self._core(chain[0])
            fixed = self._pins(rooms, core)
            if fixed is None:
                continue
            lift = None
            if self.req.basement_parking:
                # the car lift stands in the ground-floor parking's road-side corner; the basement parking reaches
                # under it, so a car comes down onto the parking floor
                lift = self._car_lift(chain[0])
                if lift is None:
                    continue
            contain = {BASEMENT_PARKING_ID: lift} if lift else None
            key = (core, lift)
            if key not in cache:
                self.progress("generating_candidates", {"floor": -1})
                cache[key] = self.solve_floor(-1, rooms, n_floors, fixed=fixed, enough=PINNED_ENOUGH, contain=contain)
                if not cache[key] and self.strict_caps:
                    # relax the size caps for the basement alone rather than re-planning the whole house
                    self.strict_caps = False
                    try:
                        cache[key] = self.solve_floor(-1, rooms, n_floors, fixed=fixed, enough=PINNED_ENOUGH,
                                                      contain=contain)
                    finally:
                        self.strict_caps = True
            if cache[key]:
                base = cache[key][0]
                if lift is not None:
                    at = self._cells_world({"lift": lift}, False)["lift"].rounded()
                    chain = [chain[0].with_car_lift(at)] + chain[1:]
                    base = base.with_car_lift(at)
                out.append([base] + chain)
        return out

    def _car_lift(self, ground: FloorCandidate) -> tuple[int, int, int, int] | None:
        """The car lift's platform in the ground-floor parking (grid units, in the final, mirrored local frame): at the
        road, in the parking's corner against the house's side wall. None when no parking is big enough for it."""
        lw, ld = (math.ceil(v / self.grid - 1e-9) for v in CAR_LIFT_MM)
        for r in ground.rooms:
            if r.type != "parking" or r.id not in ground.cells_g:
                continue
            x, y, w, h = ground.cells_g[r.id]
            if ground.mirrored:
                x = self.W - x - w
            if y != 0 or w < lw or h < ld:
                continue
            return (x + w - lw, 0, lw, ld) if x + w == self.W and x != 0 else (x, 0, lw, ld)
        return None

    def _upper_led(self, floors_req: dict[int, list[RoomInstance]], n_floors: int, want: int,
                   behind_car: bool = False) -> list[list[FloorCandidate]]:
        """Fallback when no ground layout's staircase position works upstairs (typical on compact plots):
        let the most crowded upper floor choose the staircase position, solved freely, then fit every
        other floor — the ground floor included — around that same staircase. ``behind_car``: an open stilt floor
        behind the plot gate, whose staircase stands in a rear corner with the car's length in front of it: only such
        staircases are taken, and a floor with the lead floor's rooms repeats its layout."""
        car_units = 0
        if behind_car:
            car = next((r for r in floors_req[0] if r.type == "parking"), None)
            car_units = math.ceil((car.spec.min_long_mm if car else 5000.0) / self.grid - 1e-9)
        lead = max(range(1, n_floors), key=lambda lvl: (sum(r.spec.min_area_m2 for r in floors_req[lvl]), -lvl))
        self.progress("generating_candidates", {"floor": lead, "lead_floor": True})
        leads = self.solve_floor(lead, floors_req[lead], n_floors, enough=LEAD_ENOUGH)
        self._lead = (lead, leads)
        cache: dict[tuple, list[FloorCandidate]] = {}
        combos: list[list[FloorCandidate]] = []
        tried: set[tuple] = set()
        for u in leads:
            if len(combos) >= want or self.clock.now() > self.deadline or len(tried) >= LEAD_STAIR_POSITIONS:
                break
            cell = self._core(u)
            if cell is None or cell in tried:
                continue
            if behind_car:
                sx, sy, sw, sh = next(c for t, _, c in cell if t == "staircase")
                if sy + sh != self.D or sy < car_units or (sx != 0 and sx + sw != self.W):
                    continue  # (not in a rear corner behind the car: the stilt floor could not hold it)
            tried.add(cell)
            chain: dict[int, FloorCandidate] = {lead: u}
            for lvl in range(n_floors):
                if lvl == lead:
                    continue
                if behind_car and lvl > 0:
                    same = self._repeat(u, lvl, floors_req[lvl], n_floors, loose=True)
                    if same is not None:
                        chain[lvl] = same
                        continue
                fixed = self._pins(floors_req[lvl], cell)
                if fixed is None:
                    break
                key = (lvl, cell)
                if key not in cache:
                    self.progress("generating_candidates", {"floor": lvl, "stair_positions": len(tried)})
                    cache[key] = self.solve_floor(lvl, floors_req[lvl], n_floors, fixed=fixed, enough=PINNED_ENOUGH)
                if not cache[key]:
                    break
                below = chain.get(lvl - 1)
                chain[lvl] = max(cache[key], key=lambda c: (
                    c.score + (20 * wall_alignment_ratio(below.floor, c.floor) if below else 0.0), -c.objective))
            else:
                combos.append([chain[lvl] for lvl in range(n_floors)])
        return combos

    def _stair_first_ok(self, floors_req: dict[int, list[RoomInstance]], below, home_led: bool) -> bool:
        """The stair-first search runs for a multi-storey house of one home, strict Vastu, a plain footprint (no lift,
        stair lobby, basement or stilt), planned on its own (not one half of a twin or a flat of a building)."""
        return (STAIR_FIRST_ENABLED and self._strict_vastu() and self._own_context and not home_led and below is None
                and not self.has_lift and not self.cuts and self.lowest == 0
                and all(use != "parking" for use in self.floor_use.values())
                and stair_lobby(floors_req[0]) is None)

    def _stair_unplaced(self, combos: list[list[FloorCandidate]]) -> bool:
        """The houses built so far that break the fewest placements (the ones shown first) none has its staircase fully
        where Vastu wants it: another staircase cell may help. (Where a leading house has it, the stage is skipped.)"""
        if not combos:
            return True
        met = grading(load_profile(self.req.preferences.vastu_profile))["met"]
        breaks = [self._house_breaks(c) for c in combos]
        return all((self._stair_credit(c[0]) or 0.0) < met - 1e-9 for c, b in zip(combos, breaks) if b == min(breaks))

    def _stair_cells(self, stair: RoomInstance, limit: int = STAIR_FIRST_CELLS) -> list[tuple[int, int, int, int]]:
        """Staircase cells (x, y, w, h in grid units, local frame) worth planning the whole house around, best Vastu
        first: the well at its least size or a little more, either way round, against each footprint side at its
        corners, middle and between. A cell whose main zone Vastu avoids for staircases is dropped."""
        prof = load_profile(self.req.preferences.vastu_profile)
        rule = next((r for r in prof["rules"] if r["applies_to"] == "staircase"), None)
        if rule is None:
            return []
        g, wall = self.grid, self.wall
        gr = grading(prof)
        avoid = rule.get("avoid", [])
        long_mm = max(stair.spec.min_long_mm, stair_min_long_mm(wall.floor_to_floor_mm))
        found: dict[tuple[int, int, int, int], tuple] = {}
        for size_idx, (sm, lm) in enumerate(itertools.product((stair.spec.min_short_mm, stair.spec.min_short_mm + 300.0),
                                                              (long_mm, long_mm + 300.0))):
            for along_x in (True, False):  # the long side along the road, or from the road to the rear
                cw_mm, ch_mm = (lm, sm) if along_x else (sm, lm)
                for side in ("front", "rear", "left", "right"):
                    for f in STAIR_FIRST_SPOTS:
                        # wall material round the clear well: an outside wall on a footprint side, half a (thicker) inner
                        # wall elsewhere; which sides the cell meets follows from where it stands along ``side``
                        on = {side} | ({"left" if f == 0 else "right"} if side in ("front", "rear") and f in (0.0, 1.0) else set())                             | ({"front" if f == 0 else "rear"} if side in ("left", "right") and f in (0.0, 1.0) else set())
                        ins = {k: (wall.exterior_mm if k in on else wall.exterior_mm / 2) for k in ("left", "right", "front", "rear")}
                        w = math.ceil(cw_mm / g - 1e-9) + math.ceil(ins["left"] / g) + math.ceil(ins["right"] / g)
                        h = math.ceil(ch_mm / g - 1e-9) + math.ceil(ins["front"] / g) + math.ceil(ins["rear"] / g)
                        if w > self.W or h > self.D:
                            continue
                        if side in ("front", "rear"):
                            x = round((self.W - w) * f)
                            y = 0 if side == "front" else self.D - h
                        else:
                            y = round((self.D - h) * f)
                            x = 0 if side == "left" else self.W - w
                        cell = (x, y, w, h)
                        if cell in found:
                            continue
                        rect = self.frame.to_world_rect(Rect(x=self.u0 + x * g, y=self.v0 + y * g, w=w * g, h=h * g))
                        shares = zone_area_shares_in(rect, self.plot.footprint)
                        if not shares or max(shares, key=shares.get) in avoid:
                            continue
                        credit, _ = room_credit(rect, self.plot.footprint, rule["preferred"], rule["acceptable"], gr, avoid)
                        found[cell] = (-round(credit, 3), size_idx, 0 if y == 0 else 1, w * h, cell)
        return [c[-1] for c in sorted(found.values())[:limit]]

    def _stair_first(self, floors_req: dict[int, list[RoomInstance]], n_floors: int, stack) -> list[list[FloorCandidate]]:
        """Houses planned stair first: the staircase cells best for Vastu (``_stair_cells``) each fixed on the ground
        floor, which is cut round the stair (planning/around_core.py, ground), and on every floor above. Added on top of
        the ground-first stacks, never instead of them. ``stack``: the caller's chain builder (ground layout + the
        floors above, cached per staircase cell)."""
        stair = next((r for r in floors_req[0] if r.type == "staircase"), None)
        if stair is None:
            return []
        reps = 1
        while reps < n_floors and program(floors_req[reps]) == program(floors_req[reps - 1]):
            reps += 1
        now = self.clock.now()
        real_deadline = self.deadline
        self.deadline = min(real_deadline, now + STAIR_FIRST_SHARE * (real_deadline - now))
        combos: list[list[FloorCandidate]] = []
        houses = 0  # cells that gave a house
        try:
            for cell in self._stair_cells(stair, STAIR_FIRST_TRIES):
                if self.clock.now() > self.deadline or houses >= STAIR_FIRST_CELLS:
                    break
                self.progress("generating_candidates", {"floor": 0, "stair_first": True})
                ground = self.solve_floor(0, floors_req[0], n_floors, fixed={stair.id: cell}, enough=PINNED_ENOUGH,
                                          ground_core=True)
                walk = sorted(ground, key=lambda g: (g.room_breaks * reps + g.stair_breaks,
                                                     -(g.score + self._stair_bonus(g, n_floors))))
                taken = 0
                for g in walk:
                    if taken >= STAIR_FIRST_PER_CELL or self.clock.now() > self.deadline:
                        break
                    chain = stack(g)
                    if chain:
                        combos.append(chain)
                        taken += 1
                houses += taken > 0
        finally:
            self.deadline = real_deadline
        return combos

    def _final_tree(self, fc: FloorCandidate):
        """The candidate's tree in the final (already mirrored) frame."""
        return mirror(fc.variant.tree) if fc.mirrored else fc.variant.tree

    def _joint(self, floors_req: dict[int, list[RoomInstance]], n_floors: int, want: int,
               ground: list[FloorCandidate]) -> list[list[FloorCandidate]]:
        """Last resort for compact plots: solve the ground floor and the most crowded upper floor in ONE model
        whose staircases must coincide, pairing arrangements that each work on their own. Remaining floors
        are then fitted around the shared staircase."""
        lead, leads = getattr(self, "_lead", (None, []))
        if self.cuts:  # (the joint model knows nothing of the parts of the outer rectangle off the plot)
            return []
        if lead is None or not leads:
            return []
        g_core, u_core = self._core_ids(floors_req[0]), self._core_ids(floors_req[lead])
        if not g_core or [c[:2] for c in g_core] != [c[:2] for c in u_core]:
            return []
        g_ids, u_ids = tuple(c[2] for c in g_core), tuple(c[2] for c in u_core)
        u_stair = next((c[2] for c in u_core if c[0] == "staircase"), u_ids[0])

        def distinct(cands):
            seen, out = set(), []
            for c in cands:
                t = self._final_tree(c)
                key = signature(t)
                if key not in seen:
                    seen.add(key)
                    out.append((c, t))
            return out

        pairs = []
        for gc, gt in distinct(ground):
            g_touch = [touching(gt).get(i) for i in g_ids]
            for uc, ut in distinct(leads):
                if [touching(ut).get(i) for i in u_ids] == g_touch:  # a shared cell must meet the same outer walls
                    pairs.append((-(gc.score + uc.score), signature(gt), signature(ut), gc, gt, uc, ut))
        pairs.sort(key=lambda p: p[:3])
        self.progress("generating_candidates", {"joint_pairs": min(len(pairs), MAX_JOINT_PAIRS)})
        combos: list[list[FloorCandidate]] = []
        cache: dict[tuple, list[FloorCandidate]] = {}
        seen_cells: set[tuple] = set()
        for _, _, _, gc, gt, uc, ut in pairs[:MAX_JOINT_PAIRS]:
            if len(combos) >= want or self.clock.now() > self.deadline:
                break
            g_rooms = gc.rooms
            u_rooms = uc.rooms
            g_acc, why_g = access_requirements(g_rooms, gt, 0, self.wall, ground_roots(g_rooms, entrance_room(g_rooms)))
            u_acc, why_u = access_requirements(u_rooms, ut, lead, self.wall, u_stair)
            if why_g or why_u:
                continue
            res = solve_joint([JointPart(gt, {r.id: r for r in g_rooms}, g_acc, g_ids),
                               JointPart(ut, {r.id: r for r in u_rooms}, u_acc, u_ids, self._caps(lead))],
                              self.W, self.D, self.grid, self.wall, deterministic_time=JOINT_DETERMINISTIC_TIME,
                              max_time=self.s.solver_time_limit_seconds, sides=self.local_sides)
            if not res or not res[0].rects:
                continue
            cell = tuple((t, k, res[0].rects[rid]) for t, k, rid in g_core)
            if cell in seen_cells:
                continue
            chain: dict[int, FloorCandidate] = {}
            for lvl, fc, tree, r in ((0, gc, gt, res[0]), (lead, uc, ut, res[1])):
                built: list[FloorCandidate] = []
                variant = LayoutVariant(tree, fc.variant.family, fc.variant.extra_rooms)
                self._accept([((variant, fc.rooms, None), r)], lvl, n_floors, {"joint": cell},
                             self.stats.setdefault(lvl, FloorStats(lvl)), built, [0])
                if not built:
                    break
                chain[lvl] = built[0]
            if len(chain) < 2:
                continue
            for lvl in range(n_floors):
                if lvl in chain:
                    continue
                fixed = self._pins(floors_req[lvl], cell)
                key = (lvl, cell)
                if fixed is None:
                    break
                if key not in cache:
                    cache[key] = self.solve_floor(lvl, floors_req[lvl], n_floors, fixed=fixed, enough=PINNED_ENOUGH)
                if not cache[key]:
                    break
                chain[lvl] = cache[key][0]
            else:
                seen_cells.add(cell)
                combos.append([chain[lvl] for lvl in range(n_floors)])
        return combos

    def _car_lift_with_lift(self) -> bool:
        """Basement parking below ground (its car lift needs a bay on the road) and a passenger lift in one house."""
        below = next((f for f in self.req.floors if f.level < 0), None)
        ground = next((f for f in self.req.floors if f.level == 0), None)
        return (self.has_lift and below is not None and ground is not None and ground.use != "parking"
                and any(r.type == "parking" for r in below.rooms) and any(r.type == "parking" for r in ground.rooms))

    def _infeasibility(self, floors_req: dict[int, list[RoomInstance]]) -> dict:
        fp_m2 = self.wfp * self.dfp / 1e6
        per_floor = []
        suggestions: list[str] = []
        stilt = stilt_homes_fit(self.req)  # the stilt option is the answer: no hint to cut a room or its area
        if stilt:
            suggestions.append(STILT_HOMES_SUGGESTION)
        for lvl, rooms in sorted(floors_req.items()):
            need = sum(r.spec.min_area_m2 for r in rooms)
            st = self.stats.get(lvl, FloorStats(lvl))
            per_floor.append({
                "level": lvl, "name": floor_name(lvl), "rooms": len(rooms),
                "min_room_area_m2": round(need, 1), "footprint_m2": round(fp_m2, 1),
                "topologies_tried": st.trees, "pruned": dict(st.pruned.most_common(4)),
                "solver": dict(st.solver), "rejected_by_validation": dict(st.invalid.most_common(4)),
            })
            if need > 0.78 * fp_m2 and not stilt:
                suggestions.append(f"{floor_name(lvl)}: minimum room areas ({format_area(need, self.unit)}) leave too "
                                   f"little room for walls in a {format_area(fp_m2, self.unit)} footprint. Remove a room "
                                   "or move rooms to another floor.")
            if self.floor_use.get(lvl) == "parking":
                # a stilt floor is the parking: removing it is no answer; when it had no layout the plot is too narrow
                if not _solved({"solver": dict(st.solver)}):
                    suggestions.append(f"{floor_name(lvl)}: the stilt floor needs the car space (about 2.7 × 5.0 m) "
                                       "beside or in front of the entrance lobby and staircase; a wider or deeper plot, "
                                       "or an independent house without stilt parking, can help.")
            elif any(r.type == "parking" for r in rooms):
                suggestions.append("Remove parking or mark it 'if feasible' (it needs about 2.7 × 5.0 m).")
            biggest = removal_hint(rooms)
            for r in biggest if not stilt else ():
                suggestions.append(f"Try without '{r.name}' on {floor_name(lvl)} or lower its target size.")
        kitchens = sorted(lvl for lvl, rooms in floors_req.items() if any(r.type == "kitchen" for r in rooms))
        if len(kitchens) > 1 and self.req.house_type not in ("flats_per_floor", "apartment") and not separate_homes(self.req):
            # one family's home rarely needs a kitchen on every floor, and each one takes a room's worth of space
            suggestions.insert(1 if suggestions and "lift" in suggestions[0] else 0,
                               f"There is a kitchen on {len(kitchens)} floors. One kitchen (on the ground floor) leaves "
                               "room upstairs for the other rooms.")
        if self.wfp < LIFT_NARROW_MM and any(r.type == "lift" for rs in floors_req.values() for r in rs):
            # the usual cause on a narrow home: the lift and its landing at the foot of the stairs, a block ~3 m x 5 m
            suggestions.insert(0, f"The lift stands at the foot of the staircase with a landing in front of its doors, a "
                                  f"block about 3 m wide and 5 m deep; on a {format_length(self.wfp, self.unit)} wide home "
                                  "that leaves too little room for the other rooms. Try without the lift, or with fewer "
                                  "rooms on the ground floor.")
        if self._car_lift_with_lift():
            suggestions.insert(0, CAR_LIFT_WITH_LIFT.format(width=format_length(self.wfp, self.unit)))
        if self.wfp < 7000:
            suggestions.append("The buildable frontage is narrow; fewer rooms side by side (or smaller minimum widths) help.")
        if self.req.setbacks_mm and any(v > 0 for v in self.req.setbacks_mm.values()):
            suggestions.append("If local rules allow, reduce setbacks to enlarge the footprint.")
        if len(floors_req) == 1:
            suggestions.append("Consider adding a floor and moving bedrooms upstairs.")
        if len(floors_req) > 1:
            suggestions.append("Upper floors must be arranged around the ground-floor staircase; reducing upper-floor "
                               "rooms or allowing an open terrace can help.")
        return {
            "code": "NO_FEASIBLE_LAYOUT",
            "message": "No layout satisfied every hard constraint for this plot and room program.",
            "footprint": {"width_mm": round(self.wfp), "depth_mm": round(self.dfp), "area_m2": round(fp_m2, 1)},
            "per_floor": per_floor,
            "explained": [],  # (what clashed, once every retry has failed too: ``run``)
            "suggestions": list(dict.fromkeys(suggestions)),
        }

    def _explain(self, floors_req: dict[int, list[RoomInstance]]) -> list[str]:
        """What clashes on each floor that had no layout, in words: the best-ranked arrangements of the floor are sized
        again with every constraint family of every room behind an assumption, and what the solver names as the cause of
        the infeasibility in most of them is the reason (a plain sentence per floor). Only runs for a brief that failed."""
        out: list[str] = []
        end = self.clock.now() + EXPLAIN_BUDGET_S
        for lvl, rooms in sorted(floors_req.items()):
            st = self.stats.get(lvl)
            if st is None or st.valid or not st.top_jobs:
                continue
            known = {x.id: x for x in rooms}
            for job, *_ in st.top_jobs:
                known.update({x.id: x for x in job[1]})
            counts: Counter = Counter()
            seen: dict[tuple[str, str], list[str]] = {}
            infeasible = 0
            for job, fixed, caps, contain, sides in st.top_jobs[:EXPLAIN_TREES]:
                left = end - self.clock.now()
                if left <= 0.05 or self.cancel():
                    break
                v, all_rooms, access = job
                try:
                    r = solve_tree(v.tree, {x.id: x for x in all_rooms}, access, self.W, self.D, self.grid, self.wall,
                                   fixed=fixed, contain=contain, caps=caps, deterministic_time=EXPLAIN_TREE_S,
                                   max_time=min(EXPLAIN_TREE_S, left), sides=sides,
                                   stairs_any_way=v.family in (STILT_PORCH, REAR_CORE), explain=True)
                except Exception:  # noqa: BLE001 - the explanation is a bonus; the report stands without it
                    continue
                if r.status == "INFEASIBLE" and r.core:
                    infeasible += 1
                    # (the bedrooms and baths of a floor are interchangeable: one tree's core names Bedroom 2 where
                    # another's names Bedroom 3, so a clash is counted per kind of room)
                    keys = {(fam, known[rid].type) for fam, rid in r.core if rid in known}
                    counts.update(keys)
                    for fam, rid in r.core:
                        if rid in known:
                            seen.setdefault((fam, known[rid].type), []).append(rid)
            if not infeasible or not counts:
                continue
            need = min(3, infeasible)
            blocking = [k for k, n in counts.items() if n >= need]
            if not blocking:  # (the trees disagree: what most of them name)
                top = max(counts.values())
                blocking = [k for k, n in counts.items() if n == top] if top >= 2 or infeasible == 1 else []
            picked: list[tuple[str, str]] = []  # (family, the room of that kind whose limit is the strictest)
            for fam, typ in blocking:
                cands = [known[rid] for rid in set(seen[(fam, typ)])]
                strict = max(cands, key=lambda x: (x.spec.min_short_mm, x.spec.min_area_m2, x.id))
                picked.append((fam, strict.id))
            sentence = self._core_sentence(lvl, known, picked, infeasible)
            if sentence:
                out.append(sentence)
        return out

    def _core_sentence(self, lvl: int, rooms: dict[str, RoomInstance], blocking: list[tuple[str, str]],
                       trees: int) -> str | None:
        """The clash the solver named, as a sentence about this floor's rooms, their sizes and the footprint."""
        unit = self.unit
        order = {"min_short": 0, "min_area": 1, "min_long": 2, "aspect": 3, "caps": 4, "pinned": 5, "access": 6}
        limits: dict[str, list[str]] = {}  # room -> its limits that clash
        doors: list[str] = []
        stair_fixed = False
        for fam, rid in sorted(blocking, key=lambda k: (order.get(k[0], 9), k[1])):
            r = rooms.get(rid)
            if r is None:
                continue
            name = f"the {r.name}"
            if fam == "min_short":
                limits.setdefault(name, []).append(f"{format_length_with_unit(r.spec.min_short_mm, unit)} clear width at least")
            elif fam == "min_area":
                limits.setdefault(name, []).append(f"{format_area(r.spec.min_area_m2, unit)} at least")
            elif fam == "min_long":
                limits.setdefault(name, []).append(f"{format_length_with_unit(r.spec.min_long_mm, unit)} long at least")
            elif fam == "aspect":
                limits.setdefault(name, []).append(f"not longer than {r.spec.max_aspect:g} times its width")
            elif fam == "caps":
                limits.setdefault(name, []).append("its size limit")
            elif fam == "pinned":
                if r.type == "staircase":
                    stair_fixed = True
                else:
                    limits.setdefault(name, []).append("fixed where it is")
            elif fam == "access":
                doors.append(name)
        size = [f"{name} ({', '.join(what)})" for name, what in limits.items()]
        if stair_fixed:
            size.append("the staircase where the floor below puts it")
        floor = floor_name(lvl)
        fp = f"{format_length_with_unit(self.wfp, unit)} × {format_length_with_unit(self.dfp, unit)}"
        parts: list[str] = []
        if size:
            shown = size[:5] + ([f"{len(size) - 5} more"] if len(size) > 5 else [])
            tried = f"any of the {trees} best arrangements tried" if trees > 1 else "the best arrangement tried"
            what = (" cannot be met alongside the other rooms in " if len(shown) == 1 else " cannot all be met together in ")
            parts.append(f"{floor}: on this {fp} footprint, " + _join_plain(shown) + what + tried + ".")
        if doors:
            parts.append(f"{floor}: " + _join_plain(doors) + " cannot get a door from a hall in any arrangement tried.")
        return " ".join(parts) or None

