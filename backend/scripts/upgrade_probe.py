"""Quick before/after probe for the Vastu generation upgrade: re-run campaign cases by id (their exact input from the
campaign registry) and print the selected plan's critical anchors, the shown options' anchors and the runtime.

    python -m scripts.upgrade_probe CASE_ID [CASE_ID ...] [--procs 3] [--json out.jsonl] [--file ids.txt]

Local only (rules provider, in-memory stores); never touches a deployed service.
"""
from __future__ import annotations

import argparse
import gzip
import json
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

CAMPAIGN = Path(__file__).resolve().parents[2] / "docs" / "full-test-campaign"
EXTRA = Path(__file__).resolve().parents[2] / "docs" / "vastu-generation-upgrade" / "evidence" / "extra_cases.jsonl"


def registry(ids: set[str]) -> dict[str, dict]:
    out: dict[str, dict] = {}
    plain = CAMPAIGN / "raw" / "test_cases.jsonl"
    src = plain.open() if plain.exists() else gzip.open(CAMPAIGN / "raw" / "test_cases.jsonl.gz", "rt")
    with src as f:
        for line in f:
            if not any(i in line for i in ids):
                continue
            c = json.loads(line)
            if c["case_id"] in ids:
                out[c["case_id"]] = c
    if EXTRA.exists():
        for line in EXTRA.read_text().splitlines():
            c = json.loads(line)
            if c["case_id"] in ids:
                out[c["case_id"]] = c
    return out


def anchor_tuple(rep) -> dict:
    if rep is None:
        return {}
    d = {}
    if rep.entrance is not None:
        d["main_entrance"] = rep.entrance.status
        d["entrance_zone"] = rep.entrance.actual_zone
        d["entrance_pada"] = rep.entrance.pada
        d["good_pada"] = rep.entrance.good_pada
    for a in rep.rooms:
        key = a.anchor if not a.unit else f"{a.anchor}@{a.unit}"
        if a.level:
            key += f"/L{a.level}"
        d[key] = a.status
    d["exact"] = rep.met
    d["violations"] = rep.violations
    return d


def run_one(case: dict) -> dict:
    import logging

    logging.disable(logging.CRITICAL)
    from app.core.config import Settings
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements

    t0 = time.perf_counter()
    v = validate_requirements(RequirementsInput.model_validate(case["input"]))
    if v.normalized is None:
        return {"case_id": case["case_id"], "status": v.status, "seconds": round(time.perf_counter() - t0, 2)}
    s = Settings(_env_file=None, llm_provider="rules", generation_workers=1, auth_store="memory",
                 database_url="sqlite:///:memory:", mongodb_url="mongodb://127.0.0.1:1")
    s = s.model_copy(update={"job_deadline_at": time.monotonic() + 300})
    res = LayoutGenerator(v.normalized, s).run()
    main = [c for c in res.candidates if c.group == "main"] or res.candidates
    out = {"case_id": case["case_id"], "profile": v.normalized.preferences.vastu_profile,
           "candidates": len(res.candidates), "seconds": round(time.perf_counter() - t0, 2),
           "infeasible": (res.infeasibility or {}).get("code") if isinstance(res.infeasibility, dict) else None}
    if main:
        sel = main[0]
        out["selected"] = anchor_tuple(sel.vastu.anchors) if sel.vastu.enabled else {}
        out["score"] = sel.vastu.score
        out["valid"] = sel.validation.valid
        out["units"] = sorted({r.unit for f in sel.plan.floors for r in f.rooms if r.unit})
        out["shown"] = [anchor_tuple(c.vastu.anchors).get("exact") for c in main]
        out["families"] = [c.plan.generator.families.get(0) if hasattr(c.plan.generator, "families") else None
                           for c in main]
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("ids", nargs="*")
    ap.add_argument("--file")
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--json")
    a = ap.parse_args()
    ids = list(a.ids)
    if a.file:
        ids += [x.strip() for x in Path(a.file).read_text().splitlines() if x.strip() and not x.startswith("#")]
    reg = registry(set(ids))
    missing = [i for i in ids if i not in reg]
    if missing:
        print("not in registry:", missing)
    cases = [reg[i] for i in ids if i in reg]
    sink = open(a.json, "a") if a.json else None
    with ProcessPoolExecutor(a.procs) as ex:
        for r in ex.map(run_one, cases):
            print(json.dumps(r, default=str))
            if sink:
                sink.write(json.dumps(r, default=str) + "\n")
                sink.flush()


if __name__ == "__main__":
    main()
