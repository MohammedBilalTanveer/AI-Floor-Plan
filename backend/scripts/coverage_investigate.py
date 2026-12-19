"""Evidence for the campaign's failures and Vastu misses (Phase 15 and Phase 19 root causes).

For an unexpected failure (FAIL / ERROR / TIMEOUT):
  isolation  the same case re-run alone (is it reproducible, or load-dependent?)
  wide       4x the layout trees and higher early-stop limits (was a plan reachable with more search?)
  free       the opt-in free-placement proposer (does any arrangement outside the slicing families plan it?)
For a Vastu anchor miss on a plan (feasible anchor not exact):
  pool       the same search keeping 30 options instead of 4 (did ranking leave a better-anchored plan out?)
  wide       as above, keeping 30 options (did early stopping / the tree budget stop before such a plan?)
  arrange    every two-band / two-column arrangement of the ground floor (planning/ceiling.py's search), each sized
             and graded for the three anchors: the most anchors any of them meets is a lower bound of what the
             footprint allows for this room list (not a proof of the upper bound)

    python -m scripts.coverage_investigate failures [--limit 80]
    python -m scripts.coverage_investigate vastu [--sample 60]
Outputs go to docs/full-test-campaign/evidence/ (investigation.jsonl, vastu_probes.jsonl, reproduction_cases/).
"""
from __future__ import annotations

import argparse
import collections
import json
import logging
import random
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CAMP = ROOT / "docs" / "full-test-campaign"


def _settings(timeout: float, **kw):
    from app.core.config import Settings

    s = Settings(_env_file=None, llm_provider="rules", generation_workers=1, auth_store="memory",
                 database_url="sqlite:///:memory:", mongodb_url="mongodb://127.0.0.1:1", **kw)
    return s.model_copy(update={"job_deadline_at": time.monotonic() + timeout})


def _norm(case):
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements

    v = validate_requirements(RequirementsInput.model_validate(case["input"]))
    return v.normalized


def _anchor_counts(cands) -> list[dict]:
    out = []
    for c in cands:
        a = c.vastu.anchors
        st = {}
        if a is not None:
            if a.entrance is not None:
                st["main_entrance"] = a.entrance.status
            for r in a.rooms:
                st.setdefault(r.anchor, r.status)
        out.append({"id": c.id, "rank": c.rank, "exact": sum(1 for v in st.values() if v == "exact"), "status": st,
                    "violations": a.violations if a else None, "score": c.vastu.score, "total": c.score.total,
                    "valid": c.validation.valid})
    return out


def _wide(norm, timeout: float, keep: int):
    import app.planning.generator as G

    saved = (G.GROUND_ENOUGH_SINGLE, G.GROUND_ENOUGH_MULTI, G.UPPER_ENOUGH)
    G.GROUND_ENOUGH_SINGLE, G.GROUND_ENOUGH_MULTI, G.UPPER_ENOUGH = 200, 400, 80
    try:
        s = _settings(timeout, max_layout_trees=960, max_candidates=keep)
        return G.LayoutGenerator(norm, s).run()
    finally:
        G.GROUND_ENOUGH_SINGLE, G.GROUND_ENOUGH_MULTI, G.UPPER_ENOUGH = saved


def investigate_failure(row: dict, case: dict, timeout: float = 300.0) -> dict:
    logging.disable(logging.CRITICAL)
    from app.planning.generator import LayoutGenerator
    from scripts.coverage_runner import run_case

    ev = {"case_id": row["case_id"], "original_status": row.get("status"), "original_reason": row.get("failure_reason"),
          "original_category": row.get("failure_category"), "expected": case["expected"],
          "expected_reason": case["expected_reason"], "capacity_ratio": case.get("capacity_ratio")}
    t0 = time.time()
    iso = run_case(case, timeout)["result"]
    ev["isolation"] = {k: iso.get(k) for k in ("status", "failure_category", "failure_reason", "candidates", "solver",
                                               "infeasibility", "hard_failures", "req_findings", "runtime_s")}
    ev["reproducible"] = iso.get("status") == row.get("status")
    norm = _norm(case) if case.get("input") else None
    if norm is not None and iso.get("status") in ("FAIL", "TIMEOUT") and not iso.get("candidates"):
        try:
            w = _wide(norm, timeout, 4)
            ev["wide"] = {"candidates": len(w.candidates), "valid": sum(c.validation.valid for c in w.candidates)}
        except Exception as e:  # noqa: BLE001
            ev["wide"] = {"error": repr(e)[:200]}
        try:
            fp = LayoutGenerator(norm, _settings(min(timeout, 120)), free_place=True).run()
            ev["free"] = {"candidates": len(fp.candidates), "valid": sum(c.validation.valid for c in fp.candidates)}
        except Exception as e:  # noqa: BLE001
            ev["free"] = {"error": repr(e)[:200]}
    ev["root_cause"], ev["evidence_summary"], ev["proposed_correction"] = classify_failure(ev, case)
    ev["seconds"] = round(time.time() - t0, 1)
    return ev


def classify_failure(ev: dict, case: dict) -> tuple[str, str, str]:
    iso = ev["isolation"]
    reason = (iso.get("failure_reason") or ev.get("original_reason") or "")
    low = reason.lower()
    inf = iso.get("infeasibility") or {}
    pruned = collections.Counter()
    for pf in inf.get("per_floor") or []:
        pruned.update(pf.get("pruned") or {})
    top = pruned.most_common(1)[0][0] if pruned else ""
    wide_ok = (ev.get("wide") or {}).get("valid", 0) > 0
    free_ok = (ev.get("free") or {}).get("valid", 0) > 0
    orig = ev.get("original_reason") or ""
    fixed_checks = ("stair_alignment", "required_rooms", "parking_road_access", "floor_count")
    if not ev["reproducible"] and any(f"/{k}:" in orig for k in fixed_checks):
        return ("Test harness (corrected check)",
                f"the original verdict came from a harness check corrected during the campaign ({orig[:120]}); re-run "
                f"alone with the corrected checks it is {iso.get('status')}",
                "None in the engine: the check was corrected (see CAMPAIGN_SUMMARY, harness faults).")
    if "engine answered invalid" in low and "at least" in low:
        return ("Test expectation (engine correct)", reason[:300],
                "None in the engine: it rejects a home below the documented minimum width; the campaign's "
                "expectation model was optimistic.")
    if "engine answered invalid" in low and "too small (minimum" in low:
        return ("Test expectation (engine correct)", reason[:300],
                "None in the engine: the setbacks leave a footprint below the documented minimum side; the campaign "
                "expected a borderline plan.")
    if "engine answered needs_clarification" in low and "which rooms do you want on" in low:
        return ("Test expectation (engine correct)", reason[:300],
                "None in the engine: the campaign brief asked for more floors than it gave room programs for, and the "
                "engine correctly asks which rooms go on the missing floor.")
    if ("no plan and no explanation" in orig.lower() and case.get("house_type") == "twin"
            and iso.get("status") == "EXPECTED_INFEASIBLE"):
        return ("Final validation",
                "F-003: half plans are found, every joined twin fails validation (windows on the party-wall side); "
                "originally with no infeasibility report. Re-run on the fixed code it now returns an explained "
                "NO_FEASIBLE_LAYOUT",
                "(b) done: an explained NO_FEASIBLE_LAYOUT. (a) open: plan the half with its party-wall side closed.")
    if not ev["reproducible"]:
        return ("Search budget exhaustion" if ev.get("original_status") == "TIMEOUT" else "API/job handling",
                f"not reproduced alone ({ev['original_status']} -> {iso.get('status')}): load / time dependent",
                "Make the outcome independent of wall-clock load (deterministic budgets only).")
    st = iso.get("status")
    if st == "TIMEOUT":
        return ("Solver timeout", f"no plan within the job deadline; solver {iso.get('solver')}",
                "Bound the per-floor search by deterministic work, not wall time; fail fast with the explanation.")
    if st == "ERROR":
        return ("API/job handling" if "stage requirements" in low else "Topology enumeration",
                reason[:300], "Fix the exception; add the case as a regression test.")
    if iso.get("hard_failures"):
        h = iso["hard_failures"][0]
        check = h.split("/", 1)[-1].split(":")[0]
        from scripts.coverage_runner import CHECK_CATEGORY

        return (CHECK_CATEGORY.get(check, "Final validation"), f"hard check failed on a returned plan: {h[:250]}",
                "The validator / generator must reject this plan or the check's rule must be added to the validator.")
    if "engine answered" in low:
        return ("Input normalization error" if "invalid" in low or "needs_clarification" in low else "Unsupported feature handling",
                reason[:300], "Align requirement validation with the generator's actual capability (or the documented rule).")
    if "a plan was generated for a brief expected" in low:
        return ("Input normalization error", reason[:300], "Reject the brief during requirement validation.")
    if not iso.get("candidates") and "no plan and no explanation" in low and case.get("house_type") == "twin":
        return ("Final validation",
                "F-003: half plans are found, every joined twin fails validation (windows on the party-wall side), and "
                "the failure carries no infeasibility report",
                "Plan the half with its party-wall side closed; return an explained NO_FEASIBLE_LAYOUT.")
    if not iso.get("candidates"):
        if wide_ok or free_ok:
            what = " and ".join(x for x, ok in (("a 4x wider search", wide_ok), ("free placement", free_ok)) if ok)
            cat = "Candidate pruning" if wide_ok else "Topology enumeration"
            return (cat, f"false infeasibility: {what} found a valid plan; top prune reason: '{top}'",
                    "Widen the arrangement families / budget for this shape before declaring NO_FEASIBLE_LAYOUT.")
        if "staircase" in top or "stair" in low:
            cat = "Staircase placement"
        elif "lift" in low:
            cat = "Lift placement"
        elif "parking" in low:
            cat = "Parking conflict"
        elif "exterior wall" in top:
            cat = "Topology enumeration"
        elif "width" in low or "clear" in low or "long" in low:
            cat = "Room dimension conflict"
        else:
            cat = "Plot dimensions too small" if (ev.get("capacity_ratio") or 0) > 0.6 else "Topology enumeration"
        return (cat, f"no plan even with a 4x search and free placement; engine: {reason[:200]}; top prune '{top}'",
                "Likely a genuine geometric conflict for this program; the expectation model was optimistic"
                if cat in ("Room dimension conflict", "Plot dimensions too small") else
                "Add an arrangement family that handles this shape, or explain the specific clash earlier.")
    return ("Final validation", reason[:300], "Inspect manually.")


# ---------------------------------------------------------------- Vastu probes
def arrangement_anchors(norm, time_limit: float = 45.0) -> dict | None:
    """planning/ceiling.py's two-band / two-column search, every solved floor graded for the three anchors."""
    import app.planning.ceiling as C
    import app.planning.generator as G
    import app.planning.topology as T
    from app.planning.prerank import VastuEstimator
    from app.rules.vastu import evaluate_vastu
    from app.schemas.requirements import RoomInstance

    if not C.supported(norm):
        return None
    s = _settings(time_limit + 30)
    gen = G.LayoutGenerator(norm, s)
    if gen.cuts or gen.wings:
        return None
    t0 = time.monotonic()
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
    budget = C.Budget(4000)
    arr = C.two_band(hubs, groups, entry, passage, budget) + C.two_column(hubs, groups, foyer, budget)
    est = VastuEstimator(norm.preferences.vastu_profile, gen.frame, gen.u0, gen.v0, gen.wfp, gen.dfp, gen.plot.footprint, 1,
                         ground=True)
    ranked = []
    for tree, extra in arr:
        allr = rooms + extra
        rm = {r.id: r for r in allr}
        if T.structural_check(tree, allr, 0, gen.open_sides, gen.entry_side):
            continue
        _, why = T.access_requirements(allr, tree, 0, gen.wall, G.ground_roots(allr, T.entrance_room(allr)))
        if why:
            continue
        ranked.append((max(est.estimate(tree, rm, m) for m in (False, True)), tree, extra))
    ranked.sort(key=lambda x: -x[0])
    variants = [T.LayoutVariant(t, "ceiling", e) for _, t, e in ranked[:200]]
    if not variants:
        return {"arrangements": len(arr), "structurally_ok": 0, "solved": 0}
    gen.deadline = t0 + time_limit
    fcs = gen.solve_floor(0, rooms, 1, enough=None, only=variants)
    best, dist = None, collections.Counter()
    per_anchor = collections.Counter()
    for fc in fcs:
        v = evaluate_vastu(gen._plan([fc.floor], G.GeneratorInfo(), []), True, norm.preferences.vastu_profile,
                           norm.preferences.vastu_strength)
        a = v.anchors
        st = {}
        if a and a.entrance:
            st["main_entrance"] = a.entrance.status
        for r in (a.rooms if a else []):
            st.setdefault(r.anchor, r.status)
        n = sum(1 for x in st.values() if x == "exact")
        dist[n] += 1
        for k, x in st.items():
            if x == "exact":
                per_anchor[k] += 1
        if best is None or n > best[0]:
            best = (n, st, v.score)
    return {"arrangements": len(arr), "structurally_ok": len(ranked), "solved": len(fcs),
            "max_exact": best[0] if best else None, "best_status": best[1] if best else None,
            "exact_distribution": dict(dist), "per_anchor_exact": dict(per_anchor), "complete": not budget.hit,
            "seconds": round(time.monotonic() - t0, 1)}


def vastu_probe(row: dict, case: dict, timeout: float = 300.0) -> dict:
    logging.disable(logging.CRITICAL)
    from app.planning.generator import LayoutGenerator

    norm = _norm(case)
    ev = {"case_id": case["case_id"], "width": case["width"], "depth": case["depth"], "facing": case["facing"],
          "house_type": case["house_type"], "profile": case.get("vastu_profile")}
    t0 = time.time()
    base = LayoutGenerator(norm, _settings(timeout)).run()
    ev["selected"] = _anchor_counts(base.candidates[:1])[0] if base.candidates else None
    ev["shown"] = _anchor_counts(base.candidates)
    pool = LayoutGenerator(norm, _settings(timeout, max_candidates=30)).run()
    ev["pool"] = {"n": len(pool.candidates), "max_exact": max((x["exact"] for x in _anchor_counts(pool.candidates)), default=None)}
    w = _wide(norm, timeout, 30)
    ev["wide"] = {"n": len(w.candidates), "max_exact": max((x["exact"] for x in _anchor_counts(w.candidates)), default=None)}
    try:
        ev["arrange"] = arrangement_anchors(norm)
    except Exception as e:  # noqa: BLE001
        ev["arrange"] = {"error": repr(e)[:200]}
    sel = (ev["selected"] or {}).get("exact")
    shown_max = max((x["exact"] for x in ev["shown"]), default=None)
    arr_max = (ev["arrange"] or {}).get("max_exact") if isinstance(ev["arrange"], dict) else None
    ev["classification"] = classify_vastu(sel, shown_max, ev["pool"]["max_exact"], ev["wide"]["max_exact"], arr_max,
                                          ev["selected"], case)
    ev["seconds"] = round(time.time() - t0, 1)
    return ev


def classify_vastu(sel, shown_max, pool_max, wide_max, arr_max, selected, case) -> str:
    """Root-cause letters of the report: A impossible / B possible not discovered / C discovered, rejected by the solver /
    D found, discarded in pre-ranking or early stop / E retained, not selected / F measurement / G false infeasibility /
    H genuine conflict between anchors."""
    if sel is None:
        return "G"
    st = (selected or {}).get("status") or {}
    if any(v == "infeasible" for v in st.values()) and sel + sum(1 for v in st.values() if v == "infeasible") >= 3:
        return "A"
    if shown_max is not None and shown_max > sel:
        return "E"
    if pool_max is not None and pool_max > sel:
        return "E"
    if wide_max is not None and wide_max > sel:
        return "D"
    if arr_max is not None and arr_max > sel:
        return "B"
    if arr_max is not None and arr_max == sel:
        return "H"
    return "A?"


def _load(name: str) -> list[dict]:
    p = CAMP / "raw" / f"{name}.jsonl"
    return [json.loads(x) for x in p.read_text(encoding="utf-8").splitlines() if x.strip()] if p.exists() else []


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("what", choices=["failures", "vastu", "reclassify"])
    ap.add_argument("--limit", type=int, default=80)
    ap.add_argument("--sample", type=int, default=60)
    ap.add_argument("--procs", type=int, default=1)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--tier", default="")
    a = ap.parse_args()
    reg = {c["case_id"]: c for c in _load("test_cases")}
    ev_dir = CAMP / "evidence"
    (ev_dir / "reproduction_cases").mkdir(parents=True, exist_ok=True)
    if a.what == "reclassify":  # the root causes again from the stored evidence (no re-run)
        p = ev_dir / "investigation.jsonl"
        rows = [json.loads(x) for x in p.read_text().splitlines() if x.strip()]
        last = {r["case_id"]: r for r in rows}
        for ev in last.values():
            ev["root_cause"], ev["evidence_summary"], ev["proposed_correction"] = classify_failure(ev, reg.get(ev["case_id"], {}))
        p.write_text("".join(json.dumps(r, default=str) + "\n" for r in last.values()))
        for ev in last.values():
            print(f"{ev['root_cause']:<34} {ev['case_id']}")
        return
    if a.what == "failures":
        done = {x["case_id"] for x in [json.loads(l) for l in (ev_dir / "investigation.jsonl").read_text().splitlines()]} \
            if (ev_dir / "investigation.jsonl").exists() else set()
        last = {r["case_id"]: r for r in _load("results")}  # a case's last run decides
        rows = {k: r for k, r in last.items() if r.get("status") in ("FAIL", "ERROR", "TIMEOUT")}
        todo = [r for cid, r in rows.items() if cid not in done and cid in reg]
        # one per (house type, category, first words of the reason) first, then the rest
        seen, first, rest = set(), [], []
        for r in todo:
            c = reg[r["case_id"]]
            key = (c.get("house_type"), r.get("failure_category"), (r.get("failure_reason") or "")[:40])
            (rest if key in seen else first).append(r)
            seen.add(key)
        todo = (first + rest)[:a.limit]
        print(f"investigating {len(todo)} of {len(rows)} failures", flush=True)
        with ProcessPoolExecutor(a.procs) as ex, open(ev_dir / "investigation.jsonl", "a") as f:
            futs = [ex.submit(investigate_failure, r, reg[r["case_id"]], a.timeout) for r in todo]
            for r, fu in zip(todo, futs):
                ev = fu.result()
                f.write(json.dumps(ev, default=str) + "\n")
                f.flush()
                (ev_dir / "reproduction_cases" / f"{r['case_id']}.json").write_text(json.dumps(
                    {"case_id": r["case_id"], "command": f"python -m scripts.full_coverage_matrix --case-id {r['case_id']}",
                     "input": reg[r["case_id"]]["input"], "expected": reg[r["case_id"]]["expected"],
                     "observed": ev["isolation"], "root_cause": ev["root_cause"]}, indent=1, default=str))
                print(f"{ev['root_cause']:<28} {ev['case_id']} | {ev['evidence_summary'][:140]}", flush=True)
    else:
        rows = [r for r in _load("results") if r.get("status") == "PARTIAL" and (not a.tier or r["tier"] == a.tier)]
        anchors = collections.defaultdict(list)
        for x in _load("anchors"):
            anchors[x["case_id"]].append(x)
        sel = {r["case_id"]: r.get("selected_candidate") for r in rows}
        missed = [r for r in rows if any(x["candidate_id"] == sel[r["case_id"]] and x["status"] in ("not_met", "compromise")
                                         for x in anchors.get(r["case_id"], []))]
        missed = [r for r in missed if reg.get(r["case_id"], {}).get("house_type") == "independent"
                  and reg[r["case_id"]].get("storeys") == 1]
        done = {json.loads(l)["case_id"] for l in (ev_dir / "vastu_probes.jsonl").read_text().splitlines()} \
            if (ev_dir / "vastu_probes.jsonl").exists() else set()
        # stratified: plot-size bins x facing
        strata = collections.defaultdict(list)
        for r in missed:
            c = reg[r["case_id"]]
            strata[(min(c["width"] // 15, 3), min(c["depth"] // 15, 3), c["facing"])].append(r)
        rng = random.Random(11)
        pick = []
        while len(pick) < a.sample and any(strata.values()):
            for k in sorted(strata):
                if strata[k] and len(pick) < a.sample:
                    pick.append(strata[k].pop(rng.randrange(len(strata[k]))))
        pick = [r for r in pick if r["case_id"] not in done]
        print(f"probing {len(pick)} of {len(missed)} single-storey anchor misses", flush=True)
        with ProcessPoolExecutor(a.procs) as ex, open(ev_dir / "vastu_probes.jsonl", "a") as f:
            futs = [ex.submit(vastu_probe, r, reg[r["case_id"]], a.timeout) for r in pick]
            for r, fu in zip(pick, futs):
                try:
                    ev = fu.result()
                except Exception as e:  # noqa: BLE001
                    ev = {"case_id": r["case_id"], "error": repr(e)[:300]}
                f.write(json.dumps(ev, default=str) + "\n")
                f.flush()
                print(f"{ev.get('classification')} {r['case_id']} sel={((ev.get('selected') or {}).get('exact'))} "
                      f"pool={(ev.get('pool') or {}).get('max_exact')} wide={(ev.get('wide') or {}).get('max_exact')} "
                      f"arr={(ev.get('arrange') or {}).get('max_exact') if isinstance(ev.get('arrange'), dict) else None}",
                      flush=True)


if __name__ == "__main__":
    main()
