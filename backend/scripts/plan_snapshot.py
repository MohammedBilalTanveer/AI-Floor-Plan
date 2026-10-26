"""Exact plan snapshot for refactors that must not change any plan.

    python -m scripts.plan_snapshot --out before.json            (run from backend/)
    python -m scripts.plan_snapshot --out after.json --compare before.json

For every scenario in scripts/scenarios that validates, generates the options and records, per option, the
score and a hash of each floor's geometry (rooms, walls, openings, stair, access). Ids, timestamps, timings
and version strings are left out, so two runs of the same engine give the same file; any difference is a
real change in a plan.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import logging
import sys
from concurrent.futures import ProcessPoolExecutor


def _digest(obj) -> str:
    return hashlib.sha256(json.dumps(obj, sort_keys=True, separators=(",", ":")).encode()).hexdigest()[:16]


def snapshot_one(sc: dict) -> tuple[str, list[dict] | str]:
    logging.disable(logging.CRITICAL)
    from app.core.config import Settings
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements

    v = validate_requirements(RequirementsInput.model_validate(sc["data"]))
    if v.status != "ok":
        return sc["name"], v.status
    s = Settings(_env_file=None, llm_provider="rules", generation_workers=2, auth_store="memory")
    try:
        out = LayoutGenerator(v.normalized, s).run()
    except Exception as e:  # noqa: BLE001 - recorded, compared like any other outcome
        return sc["name"], f"error {type(e).__name__}"
    rows = []
    for c in out.candidates:
        plan = c.plan.model_dump(mode="json")
        # fields added after the first snapshots: left out while they hold their "nothing special" value, so
        # older snapshots stay comparable (their other values are covered by tests)
        for key, plain in (("context", None), ("outline_mm", None)):
            if plan["plot"].get(key, 0) == plain:
                del plan["plot"][key]
        if plan.get("house_type") == "independent":
            del plan["house_type"]
        for f in plan["floors"]:
            if f.get("extra_stairs", 0) == []:
                del f["extra_stairs"]
            if f.get("repeats", 0) == 1:
                del f["repeats"]
            for r in f["rooms"]:
                if r.get("unit", 0) is None:
                    del r["unit"]
                if r.get("above", 0) is None:
                    del r["above"]
        rows.append({
            "label": c.label,
            "score": round(c.score.total, 6),
            "vastu": c.vastu.score,
            "plot": _digest(plan["plot"]),
            "floors": [_digest(f) for f in plan["floors"]],
            "trees": plan["generator"]["tree_signatures"],
            "mirrored": plan["generator"]["mirrored"],
        })
    return sc["name"], rows or "no options"


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--compare", default="")
    ap.add_argument("--only", default="")
    ap.add_argument("--procs", type=int, default=3)
    a = ap.parse_args()
    from scripts.scenarios import all_scenarios

    items = [x for x in all_scenarios() if a.only.lower() in x["name"].lower()]
    with ProcessPoolExecutor(a.procs) as ex:
        snap = dict(ex.map(snapshot_one, items))
    with open(a.out, "w", encoding="utf-8") as f:
        json.dump(snap, f, indent=1, sort_keys=True)
    print(f"{len(snap)} scenarios, {sum(len(v) for v in snap.values() if isinstance(v, list))} options -> {a.out}")
    if a.compare:
        base = json.load(open(a.compare, encoding="utf-8"))
        changed = [k for k in sorted(set(base) | set(snap)) if base.get(k) != snap.get(k)]
        for k in changed:
            print(f"CHANGED  {k}")
        print(f"{len(changed)} scenario(s) differ")
        sys.exit(1 if changed else 0)


if __name__ == "__main__":
    main()
