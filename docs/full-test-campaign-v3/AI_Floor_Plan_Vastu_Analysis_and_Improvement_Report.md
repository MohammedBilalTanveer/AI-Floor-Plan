# AI Floor Plan – Vastu Analysis and Improvement Report

Campaign `FTC-2026-12-24` · engine commit `a85bea7b4330` · generated 2026-12-25 05:19:11 UTC · **campaign state: COMPLETE** (100.0% of 14,319 registered cases accounted for; 0 NOT_RUN).

All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis text (sections marked *Analysis*) was written from those figures and the probe evidence in `evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).

## Computed overview

- Selected plans with Vastu enabled: **12,903**; mean official score **74.95** (median 71.7).
- Anchor satisfaction (exact / feasible anchors on the selected plans): **86.0%**.
- Score distribution (selected plans): 0–9: 21, 10–19: 77, 20–29: 201, 30–39: 316, 40–49: 372, 50–59: 813, 60–69: 4345, 70–79: 1100, 80–89: 2288, 90–99: 3370.
- Diagnostic band (campaign's, not the engine's): A: 5289, B: 1469, C: 4880, D: 1265.

| Anchor | Selected plans graded | Exact | Infeasible (target not reachable) | Exact % of feasible |
|---|---|---|---|---|
| main_entrance | 12903 | 5620 | 6086 | 82.4 |
| kitchen | 12903 | 11492 | 0 | 89.1 |
| master_bedroom | 12903 | 11639 | 0 | 90.2 |

Anchor statuses on the selected plans:

| Anchor | exact | compromise | not_met | infeasible | not_evaluated |
|---|---|---|---|---|---|
| main_entrance | 5620 | 746 | 451 | 6086 | 0 |
| kitchen | 11492 | 751 | 660 | 0 | 0 |
| master_bedroom | 11639 | 598 | 666 | 0 | 0 |

### By road facing

| Facing | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Entrance infeasible % |
|---|---|---|---|---|---|---|
| north | 3372 | 85.34 | 84.2 | 94.0 | 94.7 | 0.0 |
| east | 3437 | 90.28 | 80.9 | 83.8 | 92.6 | 0.0 |
| south | 3064 | 62.24 | 0.0 | 84.3 | 84.7 | 99.8 |
| west | 3026 | 58.83 |  | 94.5 | 88.0 | 100.0 |

### By house type

| House type | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| independent | 10583 | 77.77 | 91.1 | 94.6 | 94.1 | 0.81 |
| duplex | 433 | 61.45 | 58.1 | 76.0 | 62.8 | 2.45 |
| triplex | 399 | 63.6 | 46.6 | 70.4 | 59.6 | 2.68 |
| stilt | 469 | 63.58 | 51.1 | 60.6 | 86.1 | 2.25 |
| flats_per_floor | 490 | 60.6 | 44.5 | 51.0 | 79.6 | 3.39 |
| twin | 312 | 70.8 | 44.0 | 74.0 | 79.2 | 2.12 |
| apartment | 217 | 48.59 | 42.1 | 48.4 | 59.0 | 4.97 |

### By profile and strength

| Profile | Strength | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|---|
| vastu-common | low | 32 | 87.25 | 12.5 | 78.1 | 53.1 |
| vastu-common | balanced | 895 | 76.45 | 14.8 | 44.5 | 74.0 |
| vastu-common | high | 145 | 77.18 | 10.8 | 57.2 | 62.1 |
| vastu-detailed | balanced | 87 | 79.8 | 5.9 | 59.8 | 66.7 |
| vastu-planwright-priority | balanced | 11744 | 74.74 | 93.2 | 93.1 | 92.1 |

### By plot width and depth (dimension sweep A1 + A2)

| Width band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 1613 | 72.65 | 94.0 | 85.0 | 79.4 |
| 30-39 | 1920 | 77.94 | 95.9 | 95.6 | 95.6 |
| 40-49 | 1988 | 76.41 | 93.2 | 94.6 | 95.4 |
| 50-59 | 2007 | 74.32 | 93.1 | 94.3 | 93.8 |
| 60-69 | 1978 | 73.02 | 92.1 | 93.7 | 92.7 |
| 70-79 | 1915 | 74.15 | 92.8 | 94.7 | 93.7 |
| 80-80 | 196 | 74.05 | 91.8 | 95.4 | 93.9 |

| Depth band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 2422 | 71.65 | 89.8 | 92.7 | 89.1 |
| 30-39 | 2910 | 76.49 | 94.6 | 94.6 | 93.3 |
| 40-49 | 2985 | 75.62 | 94.2 | 92.9 | 92.7 |
| 50-59 | 2999 | 74.88 | 94.5 | 92.7 | 93.0 |
| 60-60 | 301 | 74.55 | 94.7 | 93.0 | 92.4 |

### Lift, parking, basement, stilt, multi-floor

| Feature | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| lift on | 620 | 65.99 | 38.7 | 61.3 | 81.1 | 2.25 |
| lift off | 1573 | 59.52 | 53.3 | 63.2 | 65.7 | 2.83 |
| lift auto (null) | 211 | 69.34 | 20.6 | 36.5 | 69.7 | 2.2 |
| parking required | 482 | 63.77 | 47.9 | 62.9 | 82.0 | 2.48 |
| parking optional | 991 | 61.46 | 46.9 | 62.3 | 62.9 | 2.36 |
| no parking | 11432 | 76.59 | 87.9 | 92.5 | 92.9 | 1.02 |
| basement | 99 | 78.8 | 6.1 | 48.5 | 84.8 | 0.77 |
| stilt | 469 | 63.58 | 51.1 | 60.6 | 86.1 | 2.25 |
| multi-floor (≥2 storeys) | 2545 | 60.49 | 45.3 | 59.3 | 69.5 | 2.87 |
| single storey | 10358 | 78.51 | 93.4 | 96.4 | 95.3 | 0.76 |

### Most often missed rules (selected plans; not_met or partly_met)

| Rule | Evaluated | Missed | Missed % |
|---|---|---|---|
| V-BATH | 32364 | 17977 | 55.5 |
| V-ENTRANCE | 15332 | 8448 | 55.1 |
| V-DINING | 13126 | 8256 | 62.9 |
| V-CENTRE | 18838 | 7249 | 38.5 |
| V-LIVING | 14177 | 6426 | 45.3 |
| V-BEDROOM | 19028 | 6053 | 31.8 |
| V-KITCHEN | 14177 | 2071 | 14.6 |
| V-PARKING | 2366 | 1745 | 73.8 |
| V-STAIR | 2586 | 1538 | 59.5 |
| V-MASTER | 14177 | 1217 | 8.6 |
| V-OPENINGS | 71 | 39 | 54.9 |
| V-MASS | 107 | 19 | 17.8 |
| V-POOJA | 126 | 19 | 15.1 |
| V-STUDY | 125 | 12 | 9.6 |
| V-BRAHMA-OPEN | 152 | 12 | 7.9 |

### Where missed anchors actually landed

| Anchor | Status | Actual zone | Plans |
|---|---|---|---|
| kitchen | compromise | NW | 748 |
| main_entrance | compromise | E | 422 |
| master_bedroom | compromise | W | 416 |
| main_entrance | compromise | N | 324 |
| master_bedroom | not_met | NE | 314 |
| kitchen | not_met | NE | 249 |
| main_entrance | not_met | SE | 237 |
| main_entrance | not_met | NW | 209 |
| master_bedroom | compromise | S | 182 |
| kitchen | not_met | E | 153 |
| master_bedroom | not_met | NW | 149 |
| kitchen | not_met | SW | 96 |
| master_bedroom | not_met | SE | 84 |
| kitchen | not_met | N | 69 |
| master_bedroom | not_met | N | 52 |
| master_bedroom | not_met | E | 46 |
| kitchen | not_met | S | 46 |
| kitchen | not_met | W | 37 |
| master_bedroom | not_met | SW | 21 |
| kitchen | not_met | C | 8 |

### Probe evidence (root-cause classification of sampled anchor misses)

0 single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every two-band / two-column ground-floor arrangement): none yet.

---

_(analysis notes not written yet)_
