# AI Floor Plan – Vastu Analysis and Improvement Report

Campaign `FTC-2026-12-27` · engine commit `5d14728` · generated 2026-12-28 06:13:03 UTC · **campaign state: COMPLETE** (100.0% of 14,319 registered cases accounted for; 0 NOT_RUN).

All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis text (sections marked *Analysis*) was written from those figures and the probe evidence in `evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).

## Computed overview

- Selected plans with Vastu enabled: **12,926**; mean official score **75.55** (median 72.8).
- Anchor satisfaction (exact / feasible anchors on the selected plans): **87.1%**.
- Score distribution (selected plans): 0–9: 18, 10–19: 80, 20–29: 163, 30–39: 284, 40–49: 352, 50–59: 733, 60–69: 4268, 70–79: 1208, 80–89: 2414, 90–99: 3406.
- Diagnostic band (campaign's, not the engine's): A: 5373, B: 1655, C: 4767, D: 1131.

| Anchor | Selected plans graded | Exact | Infeasible (target not reachable) | Exact % of feasible |
|---|---|---|---|---|
| main_entrance | 12926 | 5698 | 6096 | 83.4 |
| kitchen | 12926 | 11577 | 0 | 89.6 |
| master_bedroom | 12926 | 11789 | 0 | 91.2 |

Anchor statuses on the selected plans:

| Anchor | exact | compromise | not_met | infeasible | not_evaluated |
|---|---|---|---|---|---|
| main_entrance | 5698 | 675 | 457 | 6096 | 0 |
| kitchen | 11577 | 810 | 539 | 0 | 0 |
| master_bedroom | 11789 | 604 | 533 | 0 | 0 |

### By road facing

| Facing | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Entrance infeasible % |
|---|---|---|---|---|---|---|
| north | 3379 | 86.17 | 85.1 | 95.1 | 94.9 | 0.0 |
| east | 3443 | 90.84 | 82.0 | 84.0 | 94.1 | 0.0 |
| south | 3070 | 62.53 | 0.0 | 84.9 | 84.5 | 99.8 |
| west | 3030 | 59.49 |  | 94.6 | 90.6 | 100.0 |

### By house type

| House type | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| independent | 10583 | 77.86 | 91.5 | 94.5 | 94.3 | 0.81 |
| duplex | 433 | 65.3 | 62.1 | 79.7 | 72.5 | 2.12 |
| triplex | 402 | 70.01 | 57.6 | 79.4 | 80.6 | 2.11 |
| stilt | 489 | 64.54 | 44.8 | 64.2 | 80.6 | 2.12 |
| flats_per_floor | 490 | 64.75 | 54.2 | 52.9 | 81.4 | 2.89 |
| twin | 312 | 71.02 | 45.7 | 74.4 | 79.2 | 2.11 |
| apartment | 217 | 48.97 | 42.1 | 48.4 | 61.3 | 4.95 |

### By profile and strength

| Profile | Strength | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|---|
| vastu-common | low | 32 | 85.83 | 18.8 | 68.8 | 53.1 |
| vastu-common | balanced | 898 | 78.13 | 14.3 | 45.5 | 76.9 |
| vastu-common | high | 145 | 77.92 | 12.2 | 57.9 | 62.8 |
| vastu-detailed | balanced | 87 | 80.38 | 7.8 | 56.3 | 66.7 |
| vastu-planwright-priority | balanced | 11764 | 75.26 | 94.4 | 93.6 | 92.9 |

### By plot width and depth (dimension sweep A1 + A2)

| Width band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 1613 | 72.77 | 94.1 | 85.2 | 79.2 |
| 30-39 | 1920 | 78.26 | 96.2 | 95.7 | 95.7 |
| 40-49 | 1989 | 76.78 | 93.6 | 95.0 | 95.8 |
| 50-59 | 2013 | 74.9 | 94.9 | 94.8 | 94.6 |
| 60-69 | 1982 | 73.89 | 94.1 | 94.7 | 94.3 |
| 70-79 | 1922 | 74.81 | 94.8 | 95.4 | 95.7 |
| 80-80 | 198 | 74.97 | 94.9 | 96.0 | 94.9 |

| Depth band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 2442 | 71.53 | 90.2 | 92.4 | 88.9 |
| 30-39 | 2910 | 76.88 | 95.5 | 95.2 | 94.1 |
| 40-49 | 2985 | 76.22 | 95.8 | 93.2 | 94.0 |
| 50-59 | 2999 | 75.86 | 96.2 | 93.9 | 94.1 |
| 60-60 | 301 | 75.69 | 96.0 | 94.0 | 94.4 |

### Lift, parking, basement, stilt, multi-floor

| Feature | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| lift on | 639 | 66.69 | 35.9 | 60.4 | 77.3 | 2.12 |
| lift off | 1577 | 63.23 | 62.5 | 68.0 | 74.3 | 2.48 |
| lift auto (null) | 211 | 73.27 | 18.3 | 45.5 | 72.0 | 1.75 |
| parking required | 500 | 64.87 | 45.6 | 64.0 | 76.2 | 2.29 |
| parking optional | 993 | 63.61 | 50.7 | 64.9 | 67.7 | 2.15 |
| no parking | 11435 | 77.05 | 88.8 | 92.8 | 93.9 | 0.98 |
| basement | 99 | 78.67 | 7.1 | 46.5 | 84.8 | 0.63 |
| stilt | 489 | 64.54 | 44.8 | 64.2 | 80.6 | 2.12 |
| multi-floor (≥2 storeys) | 2568 | 63.34 | 49.5 | 63.0 | 74.2 | 2.58 |
| single storey | 10358 | 78.57 | 93.5 | 96.2 | 95.4 | 0.76 |

### Most often missed rules (selected plans; not_met or partly_met)

| Rule | Evaluated | Missed | Missed % |
|---|---|---|---|
| V-BATH | 32455 | 17970 | 55.4 |
| V-ENTRANCE | 15399 | 8378 | 54.4 |
| V-DINING | 13149 | 8126 | 61.8 |
| V-CENTRE | 18905 | 7089 | 37.5 |
| V-LIVING | 14200 | 6232 | 43.9 |
| V-BEDROOM | 19100 | 6120 | 32.0 |
| V-KITCHEN | 14200 | 1975 | 13.9 |
| V-PARKING | 2402 | 1777 | 74.0 |
| V-STAIR | 2609 | 1593 | 61.1 |
| V-MASTER | 14200 | 1041 | 7.3 |
| V-OPENINGS | 71 | 41 | 57.7 |
| V-POOJA | 126 | 20 | 15.9 |
| V-MASS | 107 | 18 | 16.8 |
| V-BRAHMA-OPEN | 152 | 13 | 8.6 |
| V-STUDY | 125 | 12 | 9.6 |

### Where missed anchors actually landed

| Anchor | Status | Actual zone | Plans |
|---|---|---|---|
| kitchen | compromise | NW | 807 |
| master_bedroom | compromise | W | 410 |
| main_entrance | compromise | E | 391 |
| main_entrance | compromise | N | 284 |
| master_bedroom | not_met | NE | 243 |
| main_entrance | not_met | SE | 230 |
| main_entrance | not_met | NW | 222 |
| kitchen | not_met | NE | 212 |
| master_bedroom | compromise | S | 194 |
| kitchen | not_met | E | 113 |
| master_bedroom | not_met | NW | 100 |
| master_bedroom | not_met | SE | 75 |
| kitchen | not_met | N | 65 |
| kitchen | not_met | SW | 54 |
| master_bedroom | not_met | N | 50 |
| kitchen | not_met | S | 48 |
| master_bedroom | not_met | E | 42 |
| kitchen | not_met | W | 37 |
| master_bedroom | not_met | SW | 22 |
| kitchen | not_met | C | 7 |

### Probe evidence (root-cause classification of sampled anchor misses)

0 single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every two-band / two-column ground-floor arrangement): none yet.

---

_(analysis notes not written yet)_
