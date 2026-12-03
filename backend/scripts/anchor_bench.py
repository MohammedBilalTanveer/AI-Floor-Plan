"""Benchmark of the three critical Vastu anchors (main entrance NE, kitchen SE, master bedroom SW) on a stratified
subset of the 588-case workbook (docs/e2e-report-6-types/results.jsonl).

Two steps, so the code before and after a change is measured the same way:

    # 1. plan the subset with a checkout of the engine (this branch, or a worktree of an older commit)
    python scripts/anchor_bench.py generate --backend . --out .scratch/bench/after.jsonl --profile vastu-planwright-priority
    python scripts/anchor_bench.py generate --backend ../../pw-base/backend --out .scratch/bench/before.jsonl

    # 2. grade every first option with THIS checkout's evaluator, side by side
    python scripts/anchor_bench.py report .scratch/bench/before.jsonl .scratch/bench/after.jsonl

``generate`` imports the engine from ``--backend`` (only that checkout's code runs); it never reads a .env (in-memory
database, the offline rules provider). ``--profile`` overrides each case's Vastu profile (default: as the workbook
sent it, vastu-common). Metrics are kept apart: plans found, valid plans, NE / SE / SW / all three exact, the entrance
target reachable at all, the report's own anchors agreeing with a fresh grading, seconds and resident memory.
"""
from __future__ import annotations

import argparse
import json
import statistics
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CASES = ROOT / "docs" / "e2e-report-6-types" / "results.jsonl"
PRIORITY = "vastu-planwright-priority"


def subset(per_type: int = 6, per_facing: int = 3) -> list[dict]:
    """Deterministic, stratified: per house type, ``per_type`` planned cases spread over the list; plus up to
    ``per_facing`` planned cases for each of the east / south / west facings (the workbook is mostly north-facing)."""
    rows = [json.loads(line) for line in CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    planned = [r for r in rows if r.get("outcome") == "planned"]
    picked: dict[str, dict] = {}
    by_type: dict[str, list[dict]] = defaultdict(list)
    for r in planned:
        by_type[r["type"]].append(r)
    for t, rs in sorted(by_type.items()):
        step = max(1, len(rs) // per_type)
        for r in rs[::step][:per_type]:
            picked[r["id"]] = r
    for facing in ("east", "south", "west"):
        for r in [r for r in planned if r["facing"] == facing][:per_facing]:
            picked[r["id"]] = r
    return sorted(picked.values(), key=lambda r: r["id"])


def generate(backend: Path, out: Path, profile: str | None, limit: int | None, timeout: float) -> None:
    sys.path.insert(0, str(backend.resolve()))
    from app.core.config import Settings  # noqa: E402  (the checkout under test)
    from app.planning.generator import LayoutGenerator  # noqa: E402
    from app.schemas.requirements import RequirementsInput  # noqa: E402
    from app.services.requirements import validate_requirements  # noqa: E402
    try:
        from app.core.memory import rss_mb  # noqa: E402
    except ImportError:  # pragma: no cover
        def rss_mb() -> float:
            return 0.0

    s = Settings(_env_file=None, database_url="sqlite:///:memory:", llm_provider="rules", openai_api_key=None,
                 ceiling_check=False, generation_timeout_seconds=timeout)
    cases = subset()[:limit] if limit else subset()
    out.parent.mkdir(parents=True, exist_ok=True)
    done = set()
    if out.exists():  # resumable: a long run that stopped goes on where it stopped
        done = {json.loads(line)["id"] for line in out.read_text(encoding="utf-8").splitlines() if line.strip()}
    with out.open("a", encoding="utf-8") as fh:
        for i, case in enumerate(cases):
            if case["id"] in done:
                continue
            req = json.loads(json.dumps(case["requirements_sent"]))
            if profile:
                req["preferences"]["vastu_profile"] = profile
            rec = {"id": case["id"], "type": case["type"], "facing": case["facing"], "profile": req["preferences"]["vastu_profile"]}
            t0 = time.perf_counter()
            try:
                v = validate_requirements(RequirementsInput.model_validate(req))
                if v.status != "ok" or v.normalized is None:
                    rec.update(state="needs_clarification")
                else:
                    o = LayoutGenerator(v.normalized, s).run()
                    rec.update(state="completed" if o.candidates else "failed", options=len(o.candidates))
                    if o.candidates:
                        rec["first"] = json.loads(o.candidates[0].model_dump_json())
            except Exception as e:  # noqa: BLE001 - a crash is a result of the benchmark too
                rec.update(state="error", error=f"{type(e).__name__}: {e}"[:300])
            rec["seconds"] = round(time.perf_counter() - t0, 2)
            rec["rss_mb"] = round(rss_mb(), 1)
            fh.write(json.dumps(rec) + "\n")
            fh.flush()
            print(f"[{i + 1}/{len(cases)}] {case['id']}: {rec['state']} {rec['seconds']}s", flush=True)


def grade(rec: dict) -> dict | None:
    """The first option graded by this checkout's evaluator under the anchor-priority profile."""
    from app.domain.findings import Candidate
    from app.rules.vastu import evaluate_vastu

    if not rec.get("first"):
        return None
    cand = Candidate.model_validate(rec["first"])
    rep = evaluate_vastu(cand.plan, True, PRIORITY, "high")
    a = rep.anchors
    by = {r.anchor: r for r in a.rooms} if a else {}
    ent = a.entrance if a else None
    own = cand.vastu.anchors  # the plan's own report (after the change only)
    consistent = None
    if own is not None and a is not None:
        consistent = (own.met, own.violations, own.entrance.status if own.entrance else None) == \
                     (a.met, a.violations, ent.status if ent else None)
    return {
        "valid": cand.validation.valid,
        "ne": bool(ent and ent.exact_target_met),
        "ne_reachable": bool(ent and ent.target_accessible),
        "se": all(r.exact_target_met for r in a.rooms if r.anchor == "kitchen") if a and "kitchen" in by else False,
        "sw": all(r.exact_target_met for r in a.rooms if r.anchor == "master_bedroom") if a and "master_bedroom" in by else False,
        "all3": bool(a and a.met == a.total and a.total >= 3),
        "all_feasible": bool(a and a.all_met),
        "door_zone": ent.actual_zone if ent else None,
        "consistent": consistent,
    }


def report(paths: list[Path]) -> None:
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))  # (this checkout grades every run)

    def pct(n: int, d: int) -> str:
        return f"{100 * n / d:5.1f}% ({n}/{d})" if d else "   n/a"

    cols = []
    for p in paths:
        recs = [json.loads(line) for line in p.read_text(encoding="utf-8").splitlines() if line.strip()]
        graded = [(r, grade(r)) for r in recs]
        ok = [(r, g) for r, g in graded if g]
        secs = [r["seconds"] for r in recs]
        n = len(recs)
        reach = [g for _, g in ok if g["ne_reachable"]]
        cons = [g["consistent"] for _, g in ok if g["consistent"] is not None]
        cols.append({
            "run": p.stem, "cases": n,
            "plans found": pct(len(ok), n),
            "valid first option": pct(sum(g["valid"] for _, g in ok), len(ok)),
            "entrance NE exact": pct(sum(g["ne"] for _, g in ok), len(ok)),
            "  where NE reachable": pct(sum(g["ne"] for g in reach), len(reach)),
            "kitchen SE exact": pct(sum(g["se"] for _, g in ok), len(ok)),
            "master SW exact": pct(sum(g["sw"] for _, g in ok), len(ok)),
            "all three exact": pct(sum(g["all3"] for _, g in ok), len(ok)),
            "all reachable exact": pct(sum(g["all_feasible"] for _, g in ok), len(ok)),
            "report agrees with grading": pct(sum(cons), len(cons)) if cons else "   n/a (no own report)",
            "seconds mean / p50 / max": f"{statistics.mean(secs):.1f} / {statistics.median(secs):.1f} / {max(secs):.1f}" if secs else "n/a",
            "peak resident MB": f"{max((r.get('rss_mb') or 0) for r in recs):.0f}" if recs else "n/a",
            "errors": str(sum(1 for r in recs if r["state"] == "error")),
            "door zones": ", ".join(f"{z}:{c}" for z, c in Counter(g["door_zone"] for _, g in ok).most_common()),
        })
    keys = list(cols[0].keys())
    width = max(len(k) for k in keys)
    for k in keys:
        print(f"{k:<{width}}  " + "  |  ".join(f"{c[k]:<26}" for c in cols))
    by_type: dict[str, list] = defaultdict(list)
    for p in paths:
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                r = json.loads(line)
                g = grade(r)
                by_type[r["type"]].append((p.stem, g))
    print("\nall three exact, by house type:")
    for t, items in sorted(by_type.items()):
        row = []
        for p in paths:
            gs = [g for run, g in items if run == p.stem and g]
            row.append(pct(sum(g["all3"] for g in gs), len(gs)))
        print(f"  {t:<16} " + "  |  ".join(row))


def main() -> None:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("generate")
    g.add_argument("--backend", type=Path, default=Path("."))
    g.add_argument("--out", type=Path, required=True)
    g.add_argument("--profile", default=None)
    g.add_argument("--limit", type=int, default=None)
    g.add_argument("--timeout", type=float, default=120.0)
    r = sub.add_parser("report")
    r.add_argument("paths", type=Path, nargs="+")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "generate":
        generate(a.backend, a.out, a.profile, a.limit, a.timeout)
    elif a.cmd == "report":
        report(a.paths)
    else:
        for c in subset():
            print(c["id"], c["type"], c["facing"])


if __name__ == "__main__":
    main()
