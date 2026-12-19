"""Full-coverage floor-plan generation campaign (docs/full-test-campaign/).

Run from backend/ with the repository's virtualenv; everything runs locally (rules provider, in-memory auth, no
database, no network), never against a deployed API.

    python -m scripts.full_coverage_matrix --dry-run                # registry summary, nothing executed
    python -m scripts.full_coverage_matrix --list-cases --only A1-DIM-P-30x40
    python -m scripts.full_coverage_matrix --estimate               # pilot 24 cases, project the duration
    python -m scripts.full_coverage_matrix --case-id <ID>           # one case, printed in full
    python -m scripts.full_coverage_matrix --resume --workers 3     # run every case not yet in raw/results.jsonl
    python -m scripts.full_coverage_matrix --resume --house-type twin --width-range 40-60 --floor-config G+1

Filters (--only, --width-range, --depth-range, --house-type, --floor-config, --tier) narrow what runs; the registry
itself (raw/test_cases.jsonl) always holds every case. Results are appended to raw/*.jsonl as each case finishes, a
checkpoint is written every --batch-size cases, and --resume skips every case already recorded.
"""
from __future__ import annotations

import argparse
import collections
import json
import os
import platform
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUT = ROOT / "docs" / "full-test-campaign"


def _range(s: str | None):
    if not s:
        return None
    a, b = s.split("-")
    return int(a), int(b)


def select(reg: list[dict], a) -> list[dict]:
    xs = reg
    if a.only:
        xs = [c for c in xs if a.only.lower() in c["case_id"].lower()]
    if a.tier:
        xs = [c for c in xs if c["tier"] in a.tier.split(",")]
    if a.house_type:
        xs = [c for c in xs if c.get("house_type") in a.house_type.split(",")]
    if a.floor_config:
        xs = [c for c in xs if c.get("storey_label") in a.floor_config.split(",")]
    wr, dr = _range(a.width_range), _range(a.depth_range)
    if wr:
        xs = [c for c in xs if c.get("width") is not None and wr[0] <= c["width"] <= wr[1]]
    if dr:
        xs = [c for c in xs if c.get("depth") is not None and dr[0] <= c["depth"] <= dr[1]]
    return xs


def host() -> dict:
    import psutil

    vm = psutil.virtual_memory()
    return {"python": platform.python_version(), "os": platform.platform(), "cpus": os.cpu_count(),
            "cpu": platform.processor() or platform.machine(), "ram_total_gb": round(vm.total / 2**30, 1),
            "ram_available_gb": round(vm.available / 2**30, 1)}


def summary(reg: list[dict]) -> str:
    lines = [f"registered cases: {len(reg)}"]
    by = collections.Counter((c["tier"], c["suite"]) for c in reg)
    for k in sorted(by):
        lines.append(f"  {k[0]:<3} {k[1]:<7} {by[k]:>6}")
    lines.append("expected outcomes: " + ", ".join(f"{k} {v}" for k, v in collections.Counter(c["expected"] for c in reg).most_common()))
    plots = {(c["width"], c["depth"]) for c in reg if c["tier"] == "A1"}
    lines.append(f"dimension sweep: {len(plots)} unique plots in A1 (20..80 x 20..60 ft)")
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--list-cases", action="store_true")
    ap.add_argument("--estimate", action="store_true")
    ap.add_argument("--case-id", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--tier", default="")
    ap.add_argument("--width-range", default="")
    ap.add_argument("--depth-range", default="")
    ap.add_argument("--house-type", default="")
    ap.add_argument("--floor-config", default="")
    ap.add_argument("--resume", action="store_true", help="skip cases already in raw/results.jsonl")
    ap.add_argument("--rerun-ids", default="",
                    help="re-run and record these cases (comma-separated, or @FILE with one id per line)")
    ap.add_argument("--rerun-stale", action="store_true",
                    help="run only the cases whose last result came from an older harness (coverage_runner.HARNESS)")
    ap.add_argument("--batch-size", type=int, default=50)
    ap.add_argument("--workers", type=int, default=3)
    ap.add_argument("--timeout", type=float, default=300.0, help="per-case job deadline, seconds (the app's default)")
    ap.add_argument("--output-dir", default=str(DEFAULT_OUT))
    ap.add_argument("--stop-on-error", action="store_true")
    ap.add_argument("--jsonl", action="store_true", help="--case-id / --list-cases: print JSON lines")
    ap.add_argument("--no-exports", action="store_true")
    ap.add_argument("--limit", type=int, default=0)
    a = ap.parse_args()

    from scripts.coverage_registry import build_registry
    from scripts.coverage_runner import completed_ids, order, run_batch, run_case, stale_ids

    reg = build_registry()
    out = Path(a.output_dir)
    (out / "raw").mkdir(parents=True, exist_ok=True)
    tc = out / "raw" / "test_cases.jsonl"
    if not a.case_id:  # the registry is deterministic: always written in full
        with open(tc, "w", encoding="utf-8") as f:
            for c in reg:
                f.write(json.dumps(c, default=str, ensure_ascii=False) + "\n")
    if a.dry_run:
        print(summary(reg))
        print(json.dumps(host(), indent=1))
        return
    if a.case_id:
        c = next((c for c in reg if c["case_id"] == a.case_id), None)
        if c is None:
            sys.exit(f"no case {a.case_id}")
        res = run_case(c, a.timeout, not a.no_exports)
        print(json.dumps(res if a.jsonl else res["result"], indent=None if a.jsonl else 1, default=str))
        return
    xs = select(reg, a)
    if a.list_cases:
        for c in xs:
            print(json.dumps(c, default=str) if a.jsonl else f"{c['case_id']}\t{c['expected']}\t{c['expected_reason']}")
        return
    if a.estimate:
        import random

        pool = [c for c in xs if c.get("input")]
        by_tier = collections.defaultdict(list)
        for c in pool:
            by_tier[c["tier"]].append(c)
        pick = []
        for t, cs in by_tier.items():
            random.Random(3).shuffle(cs)
            pick += cs[:6]
        t0 = time.time()
        stats = run_batch(pick, out / "pilot", workers=a.workers, timeout=a.timeout, exports=not a.no_exports,
                          log=lambda s: print(s, flush=True))
        took = time.time() - t0
        per = collections.defaultdict(list)
        for line in (out / "pilot" / "raw" / "results.jsonl").read_text().splitlines():
            r = json.loads(line)
            per[r["tier"]].append(r.get("runtime_s") or 0)
        print(f"pilot {len(pick)} cases in {took:.0f} s with {a.workers} workers: {stats}")
        total = 0.0
        for t, ts in per.items():
            n = len(by_tier[t])
            m = sum(ts) / len(ts)
            total += m * n
            print(f"  {t}: mean {m:.1f} s/case x {n} cases = {m * n / 3600:.1f} CPU-hours")
        print(f"projected: {total / 3600:.1f} CPU-hours, {total / 3600 / a.workers:.1f} h wall with {a.workers} workers")
        return
    if a.rerun_ids:
        ids = (Path(a.rerun_ids[1:]).read_text().split() if a.rerun_ids.startswith("@") else a.rerun_ids.split(","))
        want = {i.strip() for i in ids if i.strip()}
        xs = [c for c in xs if c["case_id"] in want]
    elif a.rerun_stale:
        stale = stale_ids(out)
        xs = [c for c in xs if c["case_id"] in stale]
    elif a.resume:
        done = completed_ids(out)
        xs = [c for c in xs if c["case_id"] not in done]
    xs = order(xs)
    if a.limit:
        xs = xs[:a.limit]
    print(summary(reg))
    print(f"to run now: {len(xs)} cases, {a.workers} workers, {a.timeout:.0f} s job deadline; host {host()}", flush=True)
    meta = out / "checkpoints" / "runs.jsonl"
    meta.parent.mkdir(parents=True, exist_ok=True)
    with open(meta, "a") as f:
        f.write(json.dumps({"started": time.strftime("%Y-%m-%d %H:%M:%S"), "cases": len(xs), "workers": a.workers,
                            "timeout": a.timeout, "args": vars(a), "host": host()}) + "\n")
    stats = run_batch(xs, out, workers=a.workers, timeout=a.timeout, batch_size=a.batch_size, exports=not a.no_exports,
                      stop_on_error=a.stop_on_error, log=lambda s: print(s, flush=True))
    with open(meta, "a") as f:
        f.write(json.dumps({"finished": time.strftime("%Y-%m-%d %H:%M:%S"), "statuses": stats}) + "\n")
    print("statuses this run:", stats)


if __name__ == "__main__":
    main()
