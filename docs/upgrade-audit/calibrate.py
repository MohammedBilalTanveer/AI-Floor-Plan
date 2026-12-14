"""Measure the ordering heuristic against solved geometry on the fixed single-floor corpus."""
from collections import defaultdict
import json
from pathlib import Path
import statistics
import sys

from replay import HERE, run
from app.domain.plan import GeneratorInfo
from app.planning.generator import LayoutGenerator
from app.rules.vastu import evaluate_vastu


def ranks(values):
    positions = defaultdict(list)
    for i, v in enumerate(sorted(values)):
        positions[v].append(i)
    return [statistics.mean(positions[v]) for v in values]


if __name__ == "__main__":
    original = LayoutGenerator._floor_score
    pairs = []

    def measured(self, fc, n_floors):
        score = original(self, fc, n_floors)
        prefs = self.req.preferences
        report = evaluate_vastu(self._plan([fc.floor], GeneratorInfo(), []), True, prefs.vastu_profile, prefs.vastu_strength)
        rank = self._ranker(0, 1, fc.rooms, False)
        pairs.append((rank(fc.variant), report.anchors.violations, report.anchors.deviation_cost))
        return score

    LayoutGenerator._floor_score = measured
    corpus = json.loads((HERE / "cases.json").read_text())
    results = []
    for case in corpus["cases"][:16]:
        pairs.clear()
        run(case, corpus["timeout_seconds"])
        if not pairs:
            results.append({"id": case["id"], "solved": 0})
            continue
        est = ranks([p[0] for p in pairs])
        final = ranks([(-p[1], -p[2]) for p in pairs])
        top_quartile = sorted(est)[3 * len(est) // 4]
        results.append({"id": case["id"], "solved": len(pairs),
                        "spearman": round(statistics.correlation(est, final), 3) if len(set(est)) > 1 and len(set(final)) > 1 else None,
                        "top_quartile_but_missed_anchor": sum(rank >= top_quartile and p[1] > 0 for rank, p in zip(est, pairs)),
                        "outside_quartile_all_feasible_exact": sum(rank < top_quartile and p[1] == 0 for rank, p in zip(est, pairs))})
    Path(sys.argv[1]).write_text(json.dumps(results, indent=2), encoding="utf-8")
