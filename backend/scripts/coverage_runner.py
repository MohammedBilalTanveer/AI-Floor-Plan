"""Execution of one campaign case, and the batch scheduler (worker processes, hard timeouts, incremental JSONL output).

One case = the real pipeline of a generation job (services/jobs.py) without persistence:
    RequirementsInput (schema)  ->  validate_requirements  ->  LayoutGenerator(...).run() within the job deadline
    ->  (no plan) the narrow-plot fallback, as the job runner does  ->  independent checks on every candidate
    ->  Vastu rows  ->  exports of the selected (first) candidate.
The "find better Vastu alternatives" and "Vastu ceiling" extras the job runner adds after a success are not run here
(they never change the plans shown); the ceiling is used separately in the investigation (coverage_investigate.py).
"""
from __future__ import annotations

import json
import uuid
import logging
import multiprocessing as mp
import os
import queue
import random
import time
import traceback
from pathlib import Path

STAGES = ("schema", "requirements", "generation", "checks", "vastu", "exports", "done")
CHECK_CATEGORY = {
    "validator": "Final validation", "required_rooms": "Candidate selection", "master_present": "Input normalization error",
    "attached_baths": "Door/opening connectivity", "stair_alignment": "Staircase placement",
    "lift_requested": "Lift placement", "lift_absent": "Lift placement", "lift_alignment": "Lift placement",
    "parking_required": "Parking conflict", "parking_bay": "Parking conflict", "no_unwanted_parking": "Parking conflict",
    "main_door": "Door/opening connectivity", "main_door_road_side": "Door/opening connectivity",
    "openings_refs": "Door/opening connectivity", "access_graph": "Door/opening connectivity",
    "geometry_overlap": "Geometry overlap", "geometry_in_footprint": "Geometry overlap",
    "basement_level": "Basement conflict", "car_lift_alignment": "Basement conflict", "floor_count": "Floor stacking",
    "floor_levels": "Floor stacking", "floor_names": "Floor stacking", "room_ids_unique": "Geometry overlap",
    "twin_units": "Unsupported feature handling", "party_wall": "Unsupported feature handling",
    "unit_identity": "Unsupported feature handling", "json_roundtrip": "Rendering/export",
}


def _solver_summary(stats: dict | None) -> dict:
    s = {"trees": 0, "solver_seconds": 0.0, "skipped_timeout": 0, "optimal": 0, "feasible": 0, "infeasible": 0,
         "valid_floor_layouts": 0, "pruned": 0, "zone_assignment": 0}
    for f in ((stats or {}).get("floors") or {}).values():
        s["trees"] += f.get("trees", 0)
        s["solver_seconds"] += f.get("seconds", 0.0)
        sv = f.get("solver", {})
        s["skipped_timeout"] += sv.get("SKIPPED_TIMEOUT", 0)
        s["optimal"] += sv.get("OPTIMAL", 0)
        s["feasible"] += sv.get("FEASIBLE", 0)
        s["infeasible"] += sv.get("INFEASIBLE", 0)
        s["valid_floor_layouts"] += f.get("valid_floor_layouts", 0)
        s["pruned"] += sum((f.get("pruned") or {}).values())
        s["zone_assignment"] += len(f.get("zone_assignment") or [])
    s["solver_seconds"] = round(s["solver_seconds"], 2)
    s["solver_status"] = ("timeout" if s["skipped_timeout"] else "optimal" if s["optimal"] else
                          "feasible" if s["feasible"] else "infeasible" if s["infeasible"] else
                          "pruned_only" if s["trees"] else "not_run")
    return s


def run_case(case: dict, timeout: float = 300.0, exports: bool = True) -> dict:
    logging.disable(logging.CRITICAL)
    from pydantic import ValidationError

    from app.core.config import Settings
    from app.core.memory import MemorySampler, rss_mb
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services import narrow_free
    from app.services.requirements import validate_requirements
    from scripts.coverage_exports import export_checks
    from scripts.coverage_metrics import HARD, check_candidate
    from scripts.coverage_vastu import vastu_rows

    cid = case["case_id"]
    t0 = time.perf_counter()
    row = {"case_id": cid, "tier": case["tier"], "suite": case["suite"], "expected": case["expected"],
           "accept": case["accept"], "status": "NOT_RUN", "stage": "schema", "candidates": 0, "selected_candidate": None,
           "validation_status": None, "req_findings": [], "questions": [], "solver": None, "infeasibility": None,
           "dropped_rooms": [], "narrow_free": False, "failure_category": None, "failure_reason": None,
           "partial_reasons": [], "hard_failures": [], "soft_failures": [], "exports": None, "lift_generated": None,
           "parking_generated": None, "basement_generated": None, "floors_generated": None, "rooms_generated": None,
           "units_generated": None, "assumptions": [], "worker_pid": os.getpid(), "harness": HARNESS}
    out = {"result": row, "candidates": [], "vastu": [], "rules": [], "anchors": [], "features": [], "checks": []}
    perf = {"case_id": cid, "requirements_s": None, "generation_s": None, "narrow_s": None, "checks_s": None,
            "vastu_s": None, "export_s": None, "total_s": None, "rss_start_mb": round(rss_mb()), "rss_peak_mb": None,
            "mem_growth_mb": None}
    out["perf"] = perf
    accept = set(case["accept"])

    def finish(status: str, category: str | None = None, reason: str | None = None) -> dict:
        row["status"] = status
        if category:
            row["failure_category"] = category
        if reason:
            row["failure_reason"] = reason[:600]
        row["as_expected"] = status in accept
        perf["total_s"] = round(time.perf_counter() - t0, 3)
        row["runtime_s"] = perf["total_s"]
        return out

    if case.get("not_applicable"):
        row["stage"] = "done"
        return finish("NOT_APPLICABLE", reason=case["expected_reason"])
    try:
        try:
            inp = RequirementsInput.model_validate(case["input"])
        except ValidationError as e:
            msg = "; ".join(f"{'.'.join(map(str, x['loc']))}: {x['msg']}" for x in e.errors())[:400]
            row["req_findings"] = ["SCHEMA:" + msg]
            if "EXPECTED_INVALID" in accept:
                return finish("EXPECTED_INVALID", reason="schema rejected: " + msg)
            return finish("FAIL", "Input normalization error", "schema rejected a brief expected to be valid: " + msg)
        row["stage"] = "requirements"
        t1 = time.perf_counter()
        v = validate_requirements(inp)
        perf["requirements_s"] = round(time.perf_counter() - t1, 3)
        row["validation_status"] = v.status
        row["req_findings"] = [f"{f.severity}:{f.code}" for f in v.findings]
        row["questions"] = [q.question[:160] for q in v.questions]
        row["assumptions"] = [a.id for a in v.assumptions]
        if v.status != "ok" or v.normalized is None:
            got = "NEEDS_CLARIFICATION" if v.status == "needs_clarification" else "EXPECTED_INVALID"
            why = "; ".join([f.message for f in v.findings if f.severity == "fail"][:2] + row["questions"][:2])
            explained = bool(why.strip())
            if got in accept:
                return finish(got, reason=why or "(no message)") if explained else \
                    finish("FAIL", "API/job handling", f"{got} without an explanation")
            return finish("FAIL", "Input normalization error", f"engine answered {v.status}, expected {case['expected']}: {why}")
        norm = v.normalized
        row["stage"] = "generation"
        s = Settings(_env_file=None, llm_provider="rules", generation_workers=1, auth_store="memory",
                     database_url="sqlite:///:memory:", mongodb_url="mongodb://127.0.0.1:1")
        deadline = time.monotonic() + timeout
        s = s.model_copy(update={"job_deadline_at": deadline})
        t2 = time.perf_counter()
        with MemorySampler() as mem:
            res = LayoutGenerator(norm, s).run()
            perf["generation_s"] = round(time.perf_counter() - t2, 3)
            cands, stats, infeas, dropped = res.candidates, res.stats, res.infeasibility, res.dropped_rooms
            if not cands and s.narrow_free_seconds > 0 and narrow_free.eligible(norm):
                t3 = time.perf_counter()
                remaining = deadline - time.monotonic()
                if remaining > 1:
                    nr = narrow_free.run(norm, s.model_copy(), lambda: False, None, min(s.narrow_free_seconds, remaining))
                    if nr is not None and nr.candidates:
                        cands, stats, dropped = nr.candidates, nr.stats or stats, []
                        row["narrow_free"] = True
                perf["narrow_s"] = round(time.perf_counter() - t3, 3)
        perf["rss_peak_mb"], perf["mem_growth_mb"] = round(mem.peak_mb), round(mem.growth_mb, 1)
        row["solver"] = _solver_summary(stats)
        row["dropped_rooms"] = list(dropped or [])
        row["candidates"] = len(cands)
        over_time = time.monotonic() > deadline
        if not cands:
            row["infeasibility"] = {"code": (infeas or {}).get("code"),
                                    "explained": [x[:240] for x in (infeas or {}).get("explained", [])][:3],
                                    "suggestions": [x[:240] for x in (infeas or {}).get("suggestions", [])][:3],
                                    "per_floor": [{k: pf.get(k) for k in ("level", "rooms", "min_room_area_m2", "footprint_m2",
                                                                          "topologies_tried", "solver", "pruned")}
                                                  for pf in (infeas or {}).get("per_floor", [])][:8]}
            explained = bool((infeas or {}).get("suggestions") or (infeas or {}).get("explained"))
            if over_time or row["solver"]["skipped_timeout"] and "EXPECTED_INFEASIBLE" not in accept:
                return finish("TIMEOUT", "Search budget exhaustion" if not over_time else "Solver timeout",
                              f"no plan within the {timeout:.0f} s job deadline")
            if "EXPECTED_INFEASIBLE" in accept:
                if not explained:
                    return finish("FAIL", "API/job handling", "no plan and no explanation")
                return finish("EXPECTED_INFEASIBLE", reason=((infeas or {}).get("suggestions") or ["?"])[0])
            return finish("FAIL", "Topology enumeration", "no plan for a brief expected to fit: "
                          + (((infeas or {}).get("explained") or (infeas or {}).get("suggestions") or ["?"])[0]))
        # ---- candidates
        row["stage"] = "checks"
        t4 = time.perf_counter()
        hard, soft = [], []
        for c in cands:
            checks = check_candidate(c, norm, case)
            fails = [(n, d) for n, ok, d in checks if not ok]
            out["checks"].append({"case_id": cid, "candidate_id": c.id, "rank": c.rank,
                                  "checks": {n: ok for n, ok, _ in checks},
                                  "failed": [f"{n}: {d}" for n, d in fails]})
            for n, d in fails:
                (hard if n in HARD else soft).append(f"{c.label}/{n}: {d}")
            comps = {x.key: x.score for x in c.score.components}
            out["candidates"].append({
                "case_id": cid, "candidate_id": c.id, "rank": c.rank, "label": c.label, "group": c.group,
                "family": c.plan.generator.family, "mirrored": c.plan.generator.mirrored, "total": c.score.total,
                "functional": c.score.functional, "preference": c.score.preference, "penalty": c.score.penalty,
                "area_fit": comps.get("area_fit"), "circulation": comps.get("circulation"),
                "privacy": comps.get("privacy"), "daylight": comps.get("daylight"), "vastu_component": comps.get("vastu"),
                "validation_valid": c.validation.valid, "findings": c.validation.counts(),
                "fail_codes": sorted({f.code for f in c.validation.failures}),
                "rooms": sum(len(f.rooms) for f in c.plan.floors), "floors": len(c.plan.floors),
                "room_ids": ";".join(f"{f.level}:{r.id}" for f in c.plan.floors for r in f.rooms)[:900],
                "required_ok": not any(n == "required_rooms" for n, _ in fails),
                "geometry_ok": not any(n.startswith("geometry") for n, _ in fails),
                "hard_ok": not any(n in HARD for n, _ in fails), "selected": c.rank == 1,
                "vastu_score": c.vastu.score, "strict_violations": len(c.vastu.violations),
                "anchor_violations": c.vastu.anchors.violations if c.vastu.anchors else None,
                "deficiencies": c.score.deficiencies[:5]})
        perf["checks_s"] = round(time.perf_counter() - t4, 3)
        row["hard_failures"], row["soft_failures"] = hard[:12], soft[:12]
        best = cands[0]
        row["selected_candidate"] = best.id
        plan = best.plan
        row["floors_generated"] = [f.level for f in plan.floors]
        row["rooms_generated"] = sum(len(f.rooms) for f in plan.floors)
        row["lift_generated"] = sum(1 for f in plan.floors for r in f.rooms if r.type == "lift")
        g = plan.floor(0)
        row["parking_generated"] = sum(1 for r in (g.rooms if g else []) if r.type == "parking")
        row["basement_generated"] = plan.floor(-1) is not None
        row["units_generated"] = sorted({str(r.unit) for f in plan.floors for r in f.rooms if r.unit})
        row["family"] = plan.generator.family
        # ---- Vastu
        row["stage"] = "vastu"
        vs = 0.0
        for c in cands:
            ov, rules, anchors, secs = vastu_rows(cid, c)
            vs += secs
            out["vastu"].append(ov)
            out["rules"].extend(rules)
            out["anchors"].extend(anchors)
        perf["vastu_s"] = round(vs, 3)
        # ---- exports of the selected candidate
        row["stage"] = "exports"
        ex = export_checks(best) if exports else {}
        perf["export_s"] = round(sum((ex.get("seconds") or {}).values()), 3) if ex else None
        row["exports"] = {k: v for k, v in ex.items() if k != "seconds"}
        export_ok = all(v[0] for k, v in ex.items() if k != "seconds")
        # ---- building features of the selected candidate
        out["features"] = _features(case, best, norm, out["checks"][0]["checks"] if out["checks"] else {})
        row["stage"] = "done"
        if hard:
            first = hard[0].split("/", 1)[1].split(":")[0]
            return finish("FAIL", CHECK_CATEGORY.get(first, "Final validation"), "; ".join(hard[:3]))
        if not export_ok:
            return finish("FAIL", "Rendering/export", "; ".join(f"{k}: {v[1]}" for k, v in ex.items()
                                                               if k != "seconds" and not v[0]))
        if not any(x in accept for x in ("PASS", "PARTIAL")):
            return finish("FAIL", "Input normalization error",
                          f"a plan was generated for a brief expected {case['expected']} ({case['expected_reason']})")
        partial = []
        if row["dropped_rooms"]:
            partial.append("optional rooms dropped: " + ", ".join(d.split(" (")[0] for d in row["dropped_rooms"])[:200])
        if case.get("parking") and not case.get("parking_required") and not row["parking_generated"] \
                and case["house_type"] not in ("stilt", "apartment"):
            partial.append("optional parking not planned")
        bv = best.vastu
        if bv.enabled and bv.anchors is not None and bv.anchors.violations:
            partial.append(f"{bv.anchors.violations} feasible Vastu anchor(s) not exact")
        if bv.enabled and bv.violations:
            partial.append(f"{len(bv.violations)} strict Vastu placement(s) broken")
        if row["narrow_free"]:
            partial.append("planned by the narrow-plot fallback (relaxations stated)")
        row["partial_reasons"] = partial
        return finish("PARTIAL" if partial else "PASS")
    except Exception as e:  # noqa: BLE001 - a crash is a finding
        row["traceback"] = traceback.format_exc()[-1500:]
        return finish("ERROR", "API/job handling" if row["stage"] in ("schema", "requirements") else
                      {"generation": "Solver timeout" if isinstance(e, TimeoutError) else "Topology enumeration",
                       "checks": "Final validation", "vastu": "Vastu zone assignment",
                       "exports": "Rendering/export"}.get(row["stage"], "API/job handling"),
                      f"{type(e).__name__}: {e} (stage {row['stage']})")


def _features(case: dict, cand, norm, checks: dict) -> list[dict]:
    plan = cand.plan
    cid = case["case_id"]
    g = plan.floor(0)
    rows = []

    def add(feature, requested, actual, expected, result, geometry=None, functional=None, vastu=None, why=""):
        rows.append({"case_id": cid, "feature": feature, "requested": requested, "actual": actual, "expected": expected,
                     "result": result, "geometry_check": geometry, "functional_check": functional, "vastu_impact": vastu,
                     "explanation": why})

    def vz(rule):
        o = next((o for o in cand.vastu.outcomes if o.rule_id.startswith(rule)), None)
        return f"{o.outcome} ({o.actual_zone})" if o else None

    lifts = [r for f in plan.floors for r in f.rooms if r.type == "lift"]
    add("Lift", case.get("lift"), len(lifts), "per core rule" if norm.apartment else
        ("on every floor" if case.get("lift") and len(plan.floors) > 1 else "none"),
        "PASS" if all(checks.get(k, True) for k in ("lift_requested", "lift_absent", "lift_alignment")) else "FAIL",
        checks.get("lift_alignment"), checks.get("lift_door"), None,
        "forced by height rule" if norm.apartment and not case.get("lift") and norm.apartment.lifts else "")
    stairs = sum(1 for f in plan.floors for r in f.rooms if r.type == "staircase")
    add("Staircase", len(plan.floors) > 1, stairs, "same well on every floor" if len(plan.floors) > 1 else "none needed",
        "PASS" if checks.get("stair_alignment", True) else "FAIL", checks.get("stair_alignment"), None, vz("V-STAIR"))
    parks = [r for r in (g.rooms if g else []) if r.type == "parking"]
    add("Parking", f"{case.get('parking')}/{'required' if case.get('parking_required') else 'optional'}", len(parks),
        "bay on the ground floor" if case.get("parking") else "none",
        "PASS" if all(checks.get(k, True) for k in ("parking_required", "parking_bay", "no_unwanted_parking")) else "FAIL",
        checks.get("parking_bay"), checks.get("parking_road_access"), vz("V-PARKING"))
    add("Basement", case.get("basement"), plan.floor(-1) is not None, "level -1" if case.get("basement") else "none",
        "PASS" if checks.get("basement_level", True) else "FAIL", checks.get("basement_level"))
    if norm.basement_parking:
        add("Car lift", True, bool(g and g.car_lift), "aligned ground / basement",
            "PASS" if checks.get("car_lift_alignment", True) else "FAIL", checks.get("car_lift_alignment"))
    lobby = [r for f in plan.floors for r in f.rooms if r.type == "lobby"]
    add("Lobby", None, len(lobby), "core lobby when the floors are separate homes", "INFO")
    if g is not None and g.gate is not None:
        add("Gate", None, g.gate.side, "on the road side", "PASS" if checks.get("gate_road_side", True) else "FAIL")
    doors = sum(1 for f in plan.floors for o in f.openings if o.kind in ("door", "main_door", "side_door"))
    add("Doors", None, doors, "all rooms reachable", "PASS" if checks.get("access_graph", True) and
        checks.get("openings_refs", True) else "FAIL", checks.get("openings_refs"), checks.get("access_graph"), vz("V-ENTRANCE"))
    wins = sum(1 for f in plan.floors for o in f.openings if o.kind == "window")
    add("Windows", None, wins, "habitable rooms on outside walls glazed",
        "PASS" if checks.get("windows_habitable", True) else "WARN", None, checks.get("windows_habitable"))
    add("Floor slabs", case.get("storeys"), [f.level for f in plan.floors], "contiguous levels",
        "PASS" if checks.get("floor_levels", True) and checks.get("floor_count", True) else "FAIL")
    if len(plan.floors) > 1:
        add("Multi-floor alignment", None, "stairs aligned" if checks.get("stair_alignment", True) else "misaligned",
            "aligned", "PASS" if checks.get("stair_alignment", True) and checks.get("lift_alignment", True) else "FAIL")
    if norm.apartment:
        corr = [r for f in plan.floors for r in f.rooms if r.type in ("lobby", "passage") and (r.unit or "") == "common"]
        add("Shared corridor", True, len(corr), "common corridor / lobby",
            "PASS" if checks.get("apartment_flats", True) else "FAIL")
    if plan.house_type == "twin":
        add("Party wall", True, checks.get("party_wall"), "party wall, no openings",
            "PASS" if checks.get("party_wall", True) and checks.get("party_wall_openings", True) else "FAIL")
    if plan.house_type in ("twin", "flats_per_floor") or norm.apartment:
        add("Separate entrances", True, checks.get("main_door"), "one per home", "PASS" if checks.get("main_door", True) and
            checks.get("unit_identity", True) and checks.get("twin_units", True) else "FAIL")
    return rows


# ---------------------------------------------------------------- scheduler
def _worker(wid: int, tasks, results, timeout: float, exports: bool) -> None:
    import signal

    signal.signal(signal.SIGINT, signal.SIG_IGN)
    done = 0
    while True:
        case = tasks.get()
        if case is None:
            return
        try:
            payload = run_case(case, timeout, exports)
        except BaseException as e:  # noqa: BLE001
            payload = {"result": {"case_id": case["case_id"], "status": "ERROR", "failure_reason": repr(e)[:300]}}
        results.put((wid, payload))
        done += 1
        if done >= 150:  # recycle the process (memory held by OR-Tools / caches)
            results.put((wid, "RECYCLE"))
            return


# The harness's checks change only between campaign runs: a result row written by an older harness is re-run with
# --rerun-stale (2: a second staircase per floor, the stair-inside fallback's lobbies, parking's open sides).
HARNESS = 2


class Sink:
    FILES = ("results", "candidates", "vastu_overview", "vastu_rules", "anchors", "features", "checks", "performance",
             "failures")

    def __init__(self, out_dir: Path):
        self.dir = out_dir
        (out_dir / "raw").mkdir(parents=True, exist_ok=True)
        self.fh = {k: open(out_dir / "raw" / f"{k}.jsonl", "a", encoding="utf-8") for k in self.FILES}

    def write(self, payload: dict) -> None:
        r = payload["result"]
        # one id for every row of this run of the case: a re-run case's report rows are those of its last run
        attempt = uuid.uuid4().hex[:12]
        r["attempt"] = attempt
        for key in ("candidates", "vastu", "rules", "anchors", "features", "checks"):
            for x in payload.get(key) or []:
                x["attempt"] = attempt
        if payload.get("perf"):
            payload["perf"]["attempt"] = attempt
        j = lambda x: json.dumps(x, default=str, ensure_ascii=False) + "\n"  # noqa: E731
        self.fh["results"].write(j(r))
        for k, key in (("candidates", "candidates"), ("vastu_overview", "vastu"), ("vastu_rules", "rules"),
                       ("anchors", "anchors"), ("features", "features"), ("checks", "checks")):
            for x in payload.get(key) or []:
                self.fh[k].write(j(x))
        if payload.get("perf"):
            self.fh["performance"].write(j(payload["perf"]))
        if r.get("status") in ("FAIL", "ERROR", "TIMEOUT") or not r.get("as_expected", True):
            self.fh["failures"].write(j(r))

    def flush(self) -> None:
        for f in self.fh.values():
            f.flush()
            os.fsync(f.fileno())

    def close(self) -> None:
        self.flush()
        for f in self.fh.values():
            f.close()


def stale_ids(out_dir: Path) -> set[str]:
    """Cases whose last result was written by an older harness."""
    p = out_dir / "raw" / "results.jsonl"
    last: dict[str, int] = {}
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                r = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            last[r["case_id"]] = r.get("harness") or 1
    return {k for k, v in last.items() if v < HARNESS}


def completed_ids(out_dir: Path) -> set[str]:
    p = out_dir / "raw" / "results.jsonl"
    done = set()
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines():
            try:
                done.add(json.loads(line)["case_id"])
            except Exception:  # noqa: BLE001 - a line cut by an interruption
                continue
    return done


TIER_ORDER = {"C": 0, "NA": 0, "A1": 1, "B": 2, "A2": 3, "D": 4}  # the dimension sweep first: the core requirement


def order(cases: list[dict]) -> list[dict]:
    """Edge cases, then the feature matrices, determinism, then the dimension sweeps; inside a tier a fixed shuffle,
    so an interrupted sweep still covers the whole width x depth range evenly."""
    out = []
    for tier in sorted({c["tier"] for c in cases}, key=lambda t: TIER_ORDER.get(t, 9)):
        xs = [c for c in cases if c["tier"] == tier]
        random.Random(20261218).shuffle(xs)
        out += xs
    return out


def run_batch(cases: list[dict], out_dir: Path, workers: int = 3, timeout: float = 300.0, hard_extra: float = 150.0,
              batch_size: int = 50, exports: bool = True, stop_on_error: bool = False, log=print) -> dict:
    ctx = mp.get_context("spawn")
    results = ctx.Queue()
    sink = Sink(out_dir)
    pending = list(cases)
    slots: dict[int, dict] = {}

    def spawn(wid: int) -> None:
        tq = ctx.Queue()
        p = ctx.Process(target=_worker, args=(wid, tq, results, timeout, exports), daemon=True)
        p.start()
        slots[wid] = {"p": p, "q": tq, "case": None, "t": 0.0}

    for i in range(workers):
        spawn(i)
    n_done, t_start, stats = 0, time.time(), {}
    ckpt = out_dir / "checkpoints"
    ckpt.mkdir(parents=True, exist_ok=True)
    stop = False
    try:
        while (pending or any(s["case"] for s in slots.values())) and not stop:
            for wid, s in list(slots.items()):
                if s["case"] is None and pending and s["p"].is_alive():
                    s["case"] = pending.pop(0)
                    s["t"] = time.monotonic()
                    s["q"].put(s["case"])
            try:
                wid, payload = results.get(timeout=1.0)
            except queue.Empty:
                wid, payload = None, None
            if payload == "RECYCLE":
                # the case handed to this worker after its last result, before the RECYCLE was read, goes back to the
                # front of the queue: the old worker never takes it (it was lost, one case per recycle, 93 in a run)
                if slots[wid]["case"] is not None:
                    pending.insert(0, slots[wid]["case"])
                slots[wid]["p"].join(timeout=5)
                spawn(wid)
                continue
            if payload is not None:
                s = slots[wid]
                s["case"] = None
                sink.write(payload)
                st = payload["result"].get("status")
                stats[st] = stats.get(st, 0) + 1
                n_done += 1
                r = payload["result"]
                log(f"[{n_done}/{len(cases)}] {st:<20} {r.get('runtime_s', 0):6.1f}s {'ok' if r.get('as_expected') else '!!'} "
                    f"{r['case_id']}" + (f" | {r.get('failure_reason', '')[:120]}" if st in ("FAIL", "ERROR", "TIMEOUT") else ""))
                if stop_on_error and st in ("ERROR", "FAIL"):
                    stop = True
                if n_done % batch_size == 0:
                    sink.flush()
                    (ckpt / "progress.json").write_text(json.dumps({
                        "completed_this_run": n_done, "remaining_this_run": len(pending), "statuses_this_run": stats,
                        "elapsed_s": round(time.time() - t_start), "at": time.strftime("%Y-%m-%d %H:%M:%S")}, indent=1))
            # hard timeouts: kill a worker stuck past the cooperative deadline
            now = time.monotonic()
            for wid, s in list(slots.items()):
                dead = not s["p"].is_alive()
                if s["case"] is not None and (now - s["t"] > timeout + hard_extra or dead):
                    c = s["case"]
                    if not dead:
                        s["p"].kill()
                    s["p"].join(timeout=5)
                    row = {"case_id": c["case_id"], "tier": c["tier"], "suite": c["suite"], "expected": c["expected"],
                           "accept": c["accept"], "status": "TIMEOUT" if not dead else "ERROR", "stage": "generation",
                           "failure_category": "Solver timeout" if not dead else "API/job handling",
                           "failure_reason": (f"killed after {now - s['t']:.0f} s (hard limit)" if not dead else
                                              "worker process died (crash or out of memory)"),
                           "runtime_s": round(now - s["t"], 1), "as_expected": False}
                    sink.write({"result": row, "perf": {"case_id": c["case_id"], "total_s": row["runtime_s"]}})
                    stats[row["status"]] = stats.get(row["status"], 0) + 1
                    n_done += 1
                    log(f"[{n_done}/{len(cases)}] {row['status']} {row['case_id']} | {row['failure_reason']}")
                    spawn(wid)
                elif dead and s["case"] is None and pending:
                    spawn(wid)
    finally:
        for s in slots.values():
            try:
                s["q"].put(None)
            except Exception:  # noqa: BLE001
                pass
        for s in slots.values():
            s["p"].join(timeout=10)
            if s["p"].is_alive():
                s["p"].kill()
        sink.close()
        (ckpt / "progress.json").write_text(json.dumps({
            "completed_this_run": n_done, "remaining_this_run": len(pending), "statuses_this_run": stats,
            "elapsed_s": round(time.time() - t_start), "at": time.strftime("%Y-%m-%d %H:%M:%S"),
            "finished": not pending}, indent=1))
    return stats
