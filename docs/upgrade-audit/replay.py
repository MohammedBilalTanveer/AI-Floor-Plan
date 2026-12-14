"""Replay the synthetic corpus. Run with the backend virtualenv, from any directory."""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.core.config import Settings
from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.validation.validator import validate_plan


def run(case, budget):
    started = time.monotonic()
    settings = Settings(_env_file=None, database_url="sqlite:///:memory:", llm_provider="rules",
                        generation_workers=1, ceiling_check=False, generation_timeout_seconds=budget,
                        job_deadline_at=started + budget)
    validated = validate_requirements(RequirementsInput.model_validate(case["input"]))
    if validated.status != "ok":
        return {"state": validated.status, "findings": [f.code for f in validated.findings]}
    outcome = LayoutGenerator(validated.normalized, settings).run()
    options = []
    for c in outcome.candidates:
        check = validate_plan(c.plan, c.plan.required_rooms)
        options.append({"id": c.id, "family": c.plan.generator.family, "trees": c.plan.generator.tree_signatures,
                        "valid": check.valid, "findings": dict(Counter(f.code for f in check.findings)),
                        "profile": c.vastu.profile_id, "version": c.vastu.profile_version, "score": c.vastu.score,
                        "violations": c.vastu.violations, "anchors": c.vastu.anchors.model_dump() if c.vastu.anchors else None,
                        "outcomes": [[o.rule_id, o.room_ids, o.outcome] for o in c.vastu.outcomes],
                        "functional": c.score.functional, "major": c.score.deficiencies,
                        "circulation": c.metrics.circulation.model_dump(exclude={"segments"}) if c.metrics else None,
                        "rooms": [[f.level, r.unit, r.type, r.is_master, r.rect.model_dump(), r.spec.min_area_m2,
                                   r.spec.min_short_mm, r.spec.min_long_mm] for f in c.plan.floors for r in f.rooms]})
    return {"state": "planned" if options else "no_candidate", "options": options,
            "infeasibility": outcome.infeasibility, "budget_elapsed": time.monotonic() >= settings.job_deadline_at}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    manifest = json.loads((HERE / "cases.json").read_text())
    sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    with args.output.open("x", encoding="utf-8") as fh:
        for case in manifest["cases"]:
            started = time.monotonic()
            try:
                row = run(case, manifest["timeout_seconds"])
            except Exception as exc:
                row = {"state": "error", "message": str(exc)}
            row.update(id=case["id"], revision=sha, seconds=round(time.monotonic() - started, 2))
            fh.write(json.dumps(row, separators=(",", ":")) + "\n")
            fh.flush()
            print(row["id"], row["state"], row["seconds"], flush=True)
