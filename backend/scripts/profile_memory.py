"""Memory profile of plan generation: resident memory (RSS, what the host's limit counts, native libraries included)
at each pipeline stage, the peak while a plan is generated, what is still held after the job has finished and
been collected, drift over repeated runs (a leak shows as growth), and the peak with jobs running side by side.

    python -m scripts.profile_memory [--only SUBSTRING ...] [--repeat 3] [--concurrent 2] [--trace] [--json OUT.json]
    (run from backend/)

Each scenario is generated in this one process, in order, so "after" figures include whatever earlier runs left
behind: that is the point. Use --trace for Python's own allocation peak (tracemalloc; slower, and it does not
see native memory, so RSS stays the number to budget).
"""
from __future__ import annotations

import argparse
import io
import json
import logging
import sys
import threading
import time
import tracemalloc
from pathlib import Path

# the heaviest and the most varied briefs of the scenario matrix, by name
DEFAULT = [
    "G | 30x40 ft north | 2BHK",
    "G | 40x60 ft north | 3BHK",
    "G+2 | 30x50 ft east | 6/4/4",
    "G+2 | 40x60 ft west | 6/6/2",
    "STILT | S+3 30x40 ft north, lift",
    "TWIN | 40x60 ft east G+1",
    "APARTMENT | G+4 60x80 ft east",
]


def pick(names: list[str]) -> list[dict]:
    from scripts.scenarios import all_scenarios

    items = all_scenarios()
    out = []
    for n in names:
        sc = next((s for s in items if n.lower() in s["name"].lower()), None)
        if sc is None:
            print(f"(no scenario matches {n!r})", file=sys.stderr)
        else:
            out.append(sc)
    return out


def generate(sc: dict, stages: list[tuple[str, float]] | None = None):
    from app.core.config import Settings
    from app.core.memory import rss_mb
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements

    v = validate_requirements(RequirementsInput.model_validate(sc["data"]))
    if v.status != "ok" or v.normalized is None:
        return None
    # the production sizing: one solver thread per job (Render Starter)
    settings = Settings(_env_file=None, llm_provider="rules", generation_workers=1, auth_store="memory")
    seen: set[str] = set()

    def progress(stage: str, _info: dict) -> None:
        if stages is not None and stage not in seen:
            seen.add(stage)
            stages.append((stage, rss_mb()))

    return LayoutGenerator(v.normalized, settings, progress=progress).run()


def profile_one(sc: dict, repeat: int, trace: bool) -> dict:
    from app.core.memory import MemorySampler, collect, rss_mb

    runs = []
    for i in range(repeat):
        collect()
        stages: list[tuple[str, float]] = [("start", rss_mb())]
        if trace:
            tracemalloc.start()
        t0 = time.perf_counter()
        with MemorySampler() as mem:
            out = generate(sc, stages)
        secs = time.perf_counter() - t0
        py_peak = None
        if trace:
            py_peak = tracemalloc.get_traced_memory()[1] / 1048576
            tracemalloc.stop()
        n = len(out.candidates) if out else 0
        held = rss_mb()  # the result is still referenced here
        del out
        collect()
        runs.append({"seconds": round(secs, 1), "options": n, "start_mb": round(mem.start_mb), "peak_mb": round(mem.peak_mb),
                     "growth_mb": round(mem.growth_mb), "with_result_mb": round(held), "after_mb": round(rss_mb()),
                     "python_peak_mb": round(py_peak) if py_peak is not None else None,
                     "stages": {s: round(m) for s, m in stages}})
    after = [r["after_mb"] for r in runs]
    return {"name": sc["name"], "runs": runs, "drift_mb": after[-1] - after[0] if len(after) > 1 else 0}


def profile_concurrent(scs: list[dict]) -> dict:
    """The scenarios generated at the same time, one thread each, as the job pool does."""
    from app.core.memory import MemorySampler, collect, rss_mb

    collect()
    errors: list[str] = []

    def work(sc: dict) -> None:
        try:
            generate(sc)
        except Exception as e:  # noqa: BLE001 - reported below
            errors.append(f"{type(e).__name__}: {e}")

    t0 = time.perf_counter()
    with MemorySampler() as mem:
        threads = [threading.Thread(target=work, args=(sc,)) for sc in scs]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
    secs = time.perf_counter() - t0
    collect()
    return {"names": [s["name"] for s in scs], "seconds": round(secs, 1), "start_mb": round(mem.start_mb),
            "peak_mb": round(mem.peak_mb), "growth_mb": round(mem.growth_mb), "after_mb": round(rss_mb()), "errors": errors}


def main() -> None:
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    logging.disable(logging.CRITICAL)
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", nargs="*", default=DEFAULT, help="scenario name substrings (default: a representative set)")
    ap.add_argument("--repeat", type=int, default=3, help="runs per scenario, to see drift")
    ap.add_argument("--concurrent", type=int, default=2, help="scenarios generated at once in the last test (0 = skip)")
    ap.add_argument("--trace", action="store_true", help="also record Python's allocation peak (tracemalloc)")
    ap.add_argument("--json", default="", help="write the figures to this file")
    a = ap.parse_args()

    from app.core.memory import collect, rss_mb

    collect()
    base = rss_mb()
    scs = pick(a.only)
    print(f"baseline after imports: {base:.0f} MB resident\n")
    print(f"{'scenario':<52}{'start':>6}{'peak':>6}{'+':>5}{'result':>7}{'after':>6}{'drift':>6}{'time':>7}")
    results = []
    for sc in scs:
        r = profile_one(sc, a.repeat, a.trace)
        results.append(r)
        last = r["runs"][-1]
        print(f"{sc['name'][:51]:<52}{last['start_mb']:>6}{last['peak_mb']:>6}{last['growth_mb']:>5}{last['with_result_mb']:>7}"
              f"{last['after_mb']:>6}{r['drift_mb']:>+6}{last['seconds']:>6.1f}s"
              + (f"  py-peak {last['python_peak_mb']} MB" if last["python_peak_mb"] is not None else ""), flush=True)
        print("    stages (MB resident when each began): " + ", ".join(f"{k} {v}" for k, v in last["stages"].items()))
    conc = None
    if a.concurrent > 1 and len(scs) >= a.concurrent:
        heavy = sorted(results, key=lambda r: -r["runs"][-1]["growth_mb"])[: a.concurrent]
        conc = profile_concurrent([next(s for s in scs if s["name"] == h["name"]) for h in heavy])
        print(f"\n{a.concurrent} at once ({', '.join(n[:28] for n in conc['names'])}): peak {conc['peak_mb']} MB "
              f"(+{conc['growth_mb']}), {conc['seconds']} s, {conc['after_mb']} MB after"
              + (f", errors {conc['errors']}" if conc["errors"] else ""))
    peak = max((r["runs"][-1]["peak_mb"] for r in results), default=0)
    drift = max((r["drift_mb"] for r in results), default=0)
    print(f"\nhighest peak {max(peak, conc['peak_mb'] if conc else 0)} MB; largest drift over {a.repeat} runs {drift:+d} MB")
    if a.json:
        Path(a.json).write_text(json.dumps({"baseline_mb": round(base), "scenarios": results, "concurrent": conc}, indent=1),
                                encoding="utf-8")


if __name__ == "__main__":
    main()
