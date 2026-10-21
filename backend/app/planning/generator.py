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

import math
import time
import uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Callable

from app.core.config import Settings
from app.core.logging import get_logger
from app.domain.findings import Candidate, ValidationReport, VastuReport
from app.domain.geometry import Rect
from app.domain.orientation import LocalFrame
from app.domain.plan import BuildingPlan, FloorPlan, GeneratorInfo, PlotGeometry
from app.domain.units import floor_units, format_area, snap_step_units, solver_grid_mm
from app.planning.assemble import build_floor
from app.planning.scoring import score_candidate
from app.planning.solver import solve_tree
from app.planning.topology import LayoutVariant, access_requirements, entrance_room, enumerate_layouts, structural_check
from app.planning.tree import signature, touching
from app.rules.vastu import evaluate_vastu
from app.schemas.requirements import NormalizedRequirements, RoomInstance
from app.services.requirements import floor_name
from app.validation.validator import validate_floor, validate_plan, wall_alignment_ratio

log = get_logger("generator")
GENERATOR_VERSION = "1.1.0"
# distinct ground-floor staircase positions to try for multi-storey houses (each costs one upper-floor search)
MAX_STAIR_POSITIONS = 40
# above this many solver-grid units along the longer footprint side, the grid is coarsened
MAX_GRID_UNITS = 600
# stop searching ground-floor arrangements once this many valid layouts exist
GROUND_ENOUGH_SINGLE = 48
GROUND_ENOUGH_MULTI = 120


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
    score: float = 0.0


@dataclass
class FloorStats:
    level: int
    trees: int = 0
    pruned: Counter = field(default_factory=Counter)
    solver: Counter = field(default_factory=Counter)
    invalid: Counter = field(default_factory=Counter)
    valid: int = 0
    seconds: float = 0.0


@dataclass
class GenerationOutcome:
    candidates: list[Candidate]
    infeasibility: dict | None
    stats: dict
    dropped_rooms: list[str]


class LayoutGenerator:
    def __init__(self, req: NormalizedRequirements, settings: Settings,
                 cancel: Callable[[], bool] | None = None,
                 progress: Callable[[str, dict], None] | None = None) -> None:
        self.req = req
        self.s = settings
        self.cancel = cancel or (lambda: False)
        self.progress = progress or (lambda stage, info: None)
        self.wall = req.wall_spec
        self.unit = req.unit
        self.frame = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm)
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
        wx, wy = self.frame.world_size
        self.plot = PlotGeometry(
            width_x_mm=wx, depth_y_mm=wy, frontage_mm=req.frontage_mm, depth_mm=req.depth_mm,
            road_side=req.road_side, facing=req.facing, road_sides=req.road_sides,
            footprint=self.frame.to_world_rect(Rect(x=self.u0, y=self.v0, w=self.wfp, h=self.dfp)).rounded(),
            setbacks_mm=req.setbacks_mm, footprint_provisional=req.footprint_provisional, original_unit=req.unit,
        )
        self.deadline = time.monotonic() + settings.generation_timeout_seconds
        self.stats: dict[int, FloorStats] = {}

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

    def _plan(self, floors: list[FloorPlan], info: GeneratorInfo, assumptions: list[str]) -> BuildingPlan:
        return BuildingPlan(
            id=uuid.uuid4().hex, title=self.req.project_name, plot=self.plot, wall_spec=self.wall,
            floors=floors, display_unit=self.unit, generator=info, requirements_fingerprint=self.req.fingerprint(),
            assumptions=assumptions,
            rule_versions={"validator": "1.0.0", "generator": GENERATOR_VERSION,
                           **({"vastu": f"{self.req.preferences.vastu_profile}"} if self.req.preferences.vastu_enabled else {})},
        )

    def _floor_score(self, fc: FloorCandidate, n_floors: int) -> float:
        tmp = self._plan([fc.floor], GeneratorInfo(), [])
        rep = ValidationReport(valid=True, validator_version="tmp", findings=[])
        prefs = self.req.preferences
        vastu = evaluate_vastu(tmp, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength) \
            if fc.level == 0 else VastuReport(enabled=False)
        return score_candidate(tmp, rep, vastu, prefs).total

    # ------------------------------------------------------------------ floors
    def solve_floor(self, level: int, rooms: list[RoomInstance], n_floors: int,
                    fixed: dict[str, tuple[int, int, int, int]] | None = None,
                    enough: int | None = None) -> list[FloorCandidate]:
        """Size every candidate topology of one floor. With ``enough``, stop solving new topologies once
        that many valid floor layouts exist (arrangements are interleaved across families, so the
        early ones are already diverse)."""
        t0 = time.perf_counter()
        st = self.stats.setdefault(level, FloorStats(level))
        variants = enumerate_layouts(rooms, level, self.wfp, self.dfp, self.wall, self.s.max_layout_trees,
                                     include_mirrors=bool(fixed))
        st.trees += len(variants)
        jobs = []
        for v in variants:
            all_rooms = rooms + v.extra_rooms
            reason = structural_check(v.tree, all_rooms, level) or self._pinned_mismatch(v.tree, fixed)
            if reason:
                st.pruned[reason] += 1
                continue
            if level == 0:
                er = entrance_room(all_rooms)
                root = er.id if er else None
            else:
                root = next((r.id for r in all_rooms if r.type == "staircase"), None)
            access, reason = access_requirements(all_rooms, v.tree, level, self.wall, root)
            if reason:
                st.pruned[reason] += 1
                continue
            jobs.append((v, all_rooms, access))

        found = [0]

        def run(job):
            v, all_rooms, access = job
            if enough is not None and found[0] >= enough:
                return job, "enough"
            if self.cancel() or time.monotonic() > self.deadline:
                return job, None
            kwargs = dict(fixed=fixed, deterministic_time=self.s.solver_deterministic_time_per_tree,
                          max_time=self.s.solver_time_limit_seconds)
            rooms_map = {r.id: r for r in all_rooms}
            snap = None if fixed else self.snap
            res = solve_tree(v.tree, rooms_map, access, self.W, self.D, self.grid, self.wall, snap_units=snap, **kwargs)
            if snap and not res.rects and res.status == "INFEASIBLE":
                # modular snapping is a nicety; fall back to the exact grid before giving up
                res = solve_tree(v.tree, rooms_map, access, self.W, self.D, self.grid, self.wall, snap_units=None, **kwargs)
            return job, res

        out: list[FloorCandidate] = []
        with ThreadPoolExecutor(max_workers=max(1, self.s.generation_workers)) as pool:
            for (v, all_rooms, _access), res in pool.map(run, jobs):
                self._check()
                if res is None:
                    st.solver["SKIPPED_TIMEOUT"] += 1
                    continue
                if res == "enough":
                    st.solver["SKIPPED_ENOUGH"] += 1
                    continue
                st.solver[res.status] += 1
                if not res.rects:
                    continue
                for mirrored in ((False,) if fixed else (False, True)):
                    cells = self._cells_world(res.rects, mirrored)
                    floor = build_floor(level, floor_name(level), all_rooms, cells, self.plot, self.wall,
                                        floors=n_floors, vastu=self.req.preferences.vastu_enabled,
                                        ventilation=self.req.preferences.ventilation_priority)
                    tmp = self._plan([floor], GeneratorInfo(), [])
                    fails = [x for x in validate_floor(tmp, floor, n_floors) if x.severity == "fail"]
                    if fails:
                        for x in fails:
                            st.invalid[x.code] += 1
                        continue
                    fc = FloorCandidate(level, v, mirrored, all_rooms, res.rects, floor, res.objective or 0.0, res.status)
                    fc.score = self._floor_score(fc, n_floors)
                    out.append(fc)
                    st.valid += 1
                    found[0] += 1
        st.seconds += time.perf_counter() - t0
        out.sort(key=lambda c: (-c.score, c.objective, signature(c.variant.tree), c.mirrored))
        return out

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

    def _stair_cell(self, fc: FloorCandidate) -> tuple[int, int, int, int] | None:
        """Staircase cell of a floor candidate in the final (mirrored) local grid frame."""
        sid = next((r.id for r in fc.rooms if r.type == "staircase"), None)
        if sid is None:
            return None
        x, y, w, h = fc.cells_g[sid]
        return (self.W - x - w, y, w, h) if fc.mirrored else (x, y, w, h)

    @staticmethod
    def _diverse(cands: list[FloorCandidate], k: int) -> list[FloorCandidate]:
        picked: list[FloorCandidate] = []
        seen: set = set()
        for c in cands:
            key = tuple(sorted((r.type, r.zone) for r in c.floor.rooms))
            if key in seen:
                continue
            seen.add(key)
            picked.append(c)
            if len(picked) >= k:
                break
        return picked

    # ------------------------------------------------------------------ main
    def run(self) -> GenerationOutcome:
        dropped: list[str] = []
        floors_req = {f.level: list(f.rooms) for f in self.req.floors}
        attempt = 0
        while True:
            self._check()
            candidates = self._attempt(floors_req, dropped)
            if candidates or attempt >= 3:
                break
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
                             "invalid": dict(s.invalid), "valid_floor_layouts": s.valid, "seconds": round(s.seconds, 2)}
                       for lvl, s in self.stats.items()},
            "grid_mm": self.grid,
            "footprint_trim_mm": [round(self.trimmed[0], 1), round(self.trimmed[1], 1)],
        }
        infeasible = None if candidates else self._infeasibility(floors_req)
        return GenerationOutcome(candidates, infeasible, stats, dropped)

    def _attempt(self, floors_req: dict[int, list[RoomInstance]], dropped: list[str]) -> list[Candidate]:
        n_floors = len(floors_req)
        prefs = self.req.preferences
        self.progress("generating_candidates", {"floor": 0})
        # multi-storey houses want many distinct staircase positions; single floors only need variety
        ground = self.solve_floor(0, floors_req[0], n_floors, enough=GROUND_ENOUGH_MULTI if n_floors > 1 else GROUND_ENOUGH_SINGLE)
        if not ground:
            return []
        assumptions = [a.message for a in self.req.assumptions] + dropped
        if any(t > 1 for t in self.trimmed):
            assumptions.append(f"Footprint trimmed by {self.trimmed[0]:.0f} × {self.trimmed[1]:.0f} mm to the "
                               f"{self.grid:g} mm layout grid.")

        upper_cache: dict[tuple, list[FloorCandidate]] = {}

        def stack(g: FloorCandidate) -> list[FloorCandidate] | None:
            """Ground layout + every upper floor solved around the same staircase cell (cached per cell)."""
            chain = [g]
            for lvl in range(1, n_floors):
                cell = self._stair_cell(chain[-1])
                stair_upper = next((r.id for r in floors_req[lvl] if r.type == "staircase"), None)
                if cell is None or stair_upper is None:
                    return None
                key = (lvl, *cell)
                if key not in upper_cache:
                    self.progress("generating_candidates", {"floor": lvl, "stair_positions": len(upper_cache) + 1})
                    upper_cache[key] = self.solve_floor(lvl, floors_req[lvl], n_floors, fixed={stair_upper: cell})
                ups = upper_cache[key]
                if not ups:
                    return None
                below = chain[-1].floor
                # upper floors are solved directly in the final (already mirrored) frame, mirrored=False
                chain.append(max(ups, key=lambda u: (u.score + 20 * wall_alignment_ratio(below, u.floor), -u.objective)))
            return chain

        combos: list[list[FloorCandidate]] = []
        if n_floors == 1:
            combos = [[g] for g in self._diverse(ground, self.s.max_candidates * 2)]
        else:
            # Stacked floors: the ground floor fixes the staircase for every floor above. Walk the ground
            # layouts best-first and try each distinct staircase position until enough full stacks are found.
            want = self.s.max_candidates * 2
            positions_tried: set[tuple] = set()
            for g in ground:
                if len(combos) >= want or time.monotonic() > self.deadline:
                    break
                cell = self._stair_cell(g)
                if cell not in positions_tried and len(positions_tried) >= MAX_STAIR_POSITIONS:
                    continue
                positions_tried.add(cell)
                chain = stack(g)
                if chain:
                    combos.append(chain)

        self.progress("validating_candidates", {"combinations": len(combos)})
        out: list[Candidate] = []
        for chain in combos:
            self._check()
            info = GeneratorInfo(
                version=GENERATOR_VERSION, family=chain[0].variant.family, mirrored=chain[0].mirrored,
                tree_signatures={c.level: signature(c.variant.tree) for c in chain},
                solver={c.level: {"status": c.status, "objective": c.objective,
                                  "deterministic_time": self.s.solver_deterministic_time_per_tree}
                        for c in chain},
            )
            plan = self._plan([c.floor for c in chain], info, assumptions)
            required = {lvl: [r.id for r in rs if r.spec.required] for lvl, rs in floors_req.items()}
            plan.preferences = prefs.model_dump()
            plan.required_rooms = required
            report = validate_plan(plan, required)
            if not report.valid:
                continue
            vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
            score = score_candidate(plan, report, vastu, prefs)
            out.append(Candidate(id=plan.id, rank=0, label="", plan=plan, validation=report, vastu=vastu, score=score,
                                 highlights=_highlights(plan, vastu, score),
                                 compromises=_compromises(plan, report, vastu, dropped)))
        self.progress("scoring", {"valid": len(out)})
        out.sort(key=lambda c: (-c.score.total, c.plan.generator.tree_signatures.get(0, ""), c.plan.generator.mirrored))
        seen = set()
        final: list[Candidate] = []
        for c in out:
            key = tuple(tuple(sorted((r.type, r.zone) for r in f.rooms)) for f in c.plan.floors)
            if key in seen:
                continue
            seen.add(key)
            final.append(c)
            if len(final) >= self.s.max_candidates:
                break
        for i, c in enumerate(final):
            c.rank = i + 1
            c.label = f"Option {chr(65 + i)}"
        return final

    def _infeasibility(self, floors_req: dict[int, list[RoomInstance]]) -> dict:
        fp_m2 = self.wfp * self.dfp / 1e6
        per_floor = []
        suggestions: list[str] = []
        for lvl, rooms in sorted(floors_req.items()):
            need = sum(r.spec.min_area_m2 for r in rooms)
            st = self.stats.get(lvl, FloorStats(lvl))
            per_floor.append({
                "level": lvl, "name": floor_name(lvl), "rooms": len(rooms),
                "min_room_area_m2": round(need, 1), "footprint_m2": round(fp_m2, 1),
                "topologies_tried": st.trees, "pruned": dict(st.pruned.most_common(4)),
                "solver": dict(st.solver), "rejected_by_validation": dict(st.invalid.most_common(4)),
            })
            if need > 0.78 * fp_m2:
                suggestions.append(f"{floor_name(lvl)}: minimum room areas ({format_area(need, self.unit)}) leave too "
                                   f"little room for walls in a {format_area(fp_m2, self.unit)} footprint. Remove a room "
                                   "or move rooms to another floor.")
            if any(r.type == "parking" for r in rooms):
                suggestions.append("Remove parking or mark it 'if feasible' (it needs about 2.7 × 5.0 m).")
            biggest = sorted((r for r in rooms if r.type in ("bedroom", "study", "pooja", "store", "utility")),
                             key=lambda r: r.spec.priority)[:1]
            for r in biggest:
                suggestions.append(f"Try without '{r.name}' on {floor_name(lvl)} or lower its target size.")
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
            "suggestions": list(dict.fromkeys(suggestions)),
        }


def _highlights(plan: BuildingPlan, vastu: VastuReport, score) -> list[str]:
    out = []
    best = sorted(score.components, key=lambda c: -c.score)[:2]
    for c in best:
        out.append(f"{c.label}: {c.score:.0f}/100")
    if vastu.enabled:
        met = [o for o in vastu.outcomes if o.outcome == "met"]
        if met:
            out.append(f"{len(met)} of {len(vastu.outcomes)} Vastu preferences met")
    return out


def _compromises(plan: BuildingPlan, report: ValidationReport, vastu: VastuReport, dropped: list[str]) -> list[str]:
    out = list(dropped)
    for f in report.findings:
        if f.severity == "warning":
            out.append(f.message)
    if vastu.enabled:
        for o in vastu.outcomes:
            if o.outcome == "not_met":
                out.append(f"Vastu not met: {o.title}" + (f" (actual: {o.actual_zone})" if o.actual_zone else ""))
    return out[:10]
