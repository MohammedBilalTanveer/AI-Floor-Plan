"""Summarize lead-plan measurements and generation coverage with fixed denominators."""
import json
import math
import statistics
import sys
from collections import Counter
from pathlib import Path


def summarize(path):
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    options = [o for row in rows for o in row.get("options", [])]
    leads = [row["options"][0] for row in rows if row.get("options")]
    anchors = [o["anchors"] for o in leads if o["anchors"]]
    reachable = [a for a in anchors if a["entrance"]["target_accessible"]]
    times = sorted(r["seconds"] for r in rows)
    return {
        "cases": len(rows), "states": dict(Counter(r["state"] for r in rows)),
        "options": len(options), "valid_options": sum(o["valid"] for o in options),
        "valid_leads": sum(o["valid"] for o in leads),
        "no_candidate_with_budget_elapsed": sum(r["state"] == "no_candidate" and r["budget_elapsed"] for r in rows),
        "reachable_entrance_leads": len(reachable),
        "all_exact_with_reachable_entrance": sum(a["met"] == a["total"] for a in reachable),
        "every_feasible_anchor_exact": sum(a["all_met"] for a in anchors),
        "entrance": dict(Counter(a["entrance"]["status"] for a in anchors)),
        "kitchen": dict(Counter(r["status"] for a in anchors for r in a["rooms"] if r["anchor"] == "kitchen")),
        "master": dict(Counter(r["status"] for a in anchors for r in a["rooms"] if r["anchor"] == "master_bedroom")),
        "mean_lead_vastu": round(statistics.mean(o["score"] for o in leads), 2) if leads else None,
        "total_lead_violations": sum(len(o["violations"]) for o in leads),
        "mean_unjustified_circulation_m2": round(statistics.mean(o["circulation"]["unjustified_m2"] for o in leads), 3) if leads else None,
        "median_seconds": statistics.median(times), "p95_seconds": times[math.ceil(.95 * len(times)) - 1],
    }


if __name__ == "__main__":
    for arg in sys.argv[1:]:
        print(Path(arg).name, json.dumps(summarize(Path(arg)), indent=2))
