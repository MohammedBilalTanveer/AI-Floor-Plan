# AI Floor Plan – Vastu Analysis and Improvement Report

Campaign `FTC-2026-12-30` · engine commit `a52ab05` · generated 2026-12-31 08:07:21 UTC · **campaign state: COMPLETE** (100.0% of 14,319 registered cases accounted for; 0 NOT_RUN).

All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis text (sections marked *Analysis*) was written from those figures and the probe evidence in `evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).

## Computed overview

- Selected plans with Vastu enabled: **12,920**; mean official score **84.05** (median 86.2).
- Anchor satisfaction (exact / feasible anchors on the selected plans): **87.3%**.
- Score distribution (selected plans): 0–9: 16, 10–19: 47, 20–29: 79, 30–39: 210, 40–49: 257, 50–59: 448, 60–69: 510, 70–79: 2458, 80–89: 3902, 90–99: 4993.
- Diagnostic band (campaign's, not the engine's): A: 7578, B: 3775, C: 667, D: 900.

| Anchor | Selected plans graded | Exact | Infeasible (target not reachable) | Exact % of feasible |
|---|---|---|---|---|
| main_entrance | 12919 | 11074 | 230 | 87.3 |
| kitchen | 12919 | 11438 | 0 | 88.5 |
| master_bedroom | 12919 | 11910 | 0 | 92.2 |

Anchor statuses on the selected plans:

| Anchor | exact | compromise | not_met | infeasible | not_evaluated |
|---|---|---|---|---|---|
| main_entrance | 11074 | 1025 | 590 | 230 | 0 |
| kitchen | 11438 | 893 | 588 | 0 | 0 |
| master_bedroom | 11910 | 527 | 482 | 0 | 0 |

### By road facing

| Facing | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Entrance infeasible % |
|---|---|---|---|---|---|---|
| north | 3377 | 88.83 | 85.4 | 94.6 | 95.0 | 0.0 |
| east | 3441 | 91.03 | 81.3 | 84.9 | 94.2 | 0.0 |
| south | 3069 | 78.35 | 89.5 | 80.0 | 88.4 | 4.4 |
| west | 3029 | 76.57 | 94.3 | 94.6 | 90.6 | 3.1 |

### By house type

| House type | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| independent | 10581 | 87.67 | 94.6 | 93.7 | 95.3 | 0.34 |
| duplex | 432 | 73.03 | 81.2 | 76.9 | 75.2 | 1.56 |
| triplex | 400 | 74.52 | 82.3 | 75.8 | 79.8 | 1.8 |
| stilt | 489 | 65.62 | 23.0 | 63.4 | 84.7 | 1.86 |
| flats_per_floor | 489 | 63.14 | 24.0 | 50.9 | 81.8 | 2.99 |
| twin | 312 | 72.83 | 51.5 | 73.4 | 79.2 | 1.58 |
| apartment | 217 | 52.0 | 80.7 | 47.5 | 57.1 | 4.66 |

### By profile and strength

| Profile | Strength | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|---|
| vastu-common | low | 32 | 87.56 | 18.8 | 71.9 | 53.1 |
| vastu-common | balanced | 898 | 77.49 | 16.7 | 43.0 | 75.3 |
| vastu-common | high | 145 | 78.02 | 13.5 | 57.2 | 61.4 |
| vastu-detailed | balanced | 87 | 80.47 | 5.9 | 56.3 | 65.5 |
| vastu-planwright-priority | balanced | 11758 | 84.64 | 92.9 | 92.7 | 94.2 |

### By plot width and depth (dimension sweep A1 + A2)

| Width band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 1613 | 80.75 | 96.5 | 78.5 | 84.8 |
| 30-39 | 1920 | 87.36 | 95.4 | 95.7 | 96.1 |
| 40-49 | 1988 | 86.3 | 92.8 | 94.2 | 96.6 |
| 50-59 | 2012 | 84.73 | 92.0 | 94.6 | 95.4 |
| 60-69 | 1979 | 83.8 | 91.6 | 95.1 | 94.9 |
| 70-79 | 1921 | 84.84 | 91.2 | 95.7 | 95.9 |
| 80-80 | 198 | 84.77 | 90.9 | 97.5 | 94.9 |

| Depth band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 2436 | 81.37 | 94.3 | 92.6 | 90.3 |
| 30-39 | 2910 | 86.12 | 92.9 | 93.5 | 96.3 |
| 40-49 | 2985 | 85.56 | 92.7 | 92.2 | 94.7 |
| 50-59 | 2999 | 85.29 | 92.7 | 93.1 | 94.9 |
| 60-60 | 301 | 85.05 | 93.4 | 91.7 | 96.0 |

### Lift, parking, basement, stilt, multi-floor

| Feature | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| lift on | 639 | 67.75 | 19.7 | 61.8 | 80.8 | 1.93 |
| lift off | 1572 | 66.68 | 58.1 | 67.2 | 75.4 | 2.17 |
| lift auto (null) | 211 | 72.46 | 26.2 | 38.4 | 70.1 | 1.86 |
| parking required | 500 | 65.93 | 24.3 | 63.6 | 80.0 | 2.08 |
| parking optional | 991 | 67.98 | 55.5 | 65.9 | 68.6 | 1.76 |
| no parking | 11431 | 86.23 | 92.7 | 91.6 | 94.8 | 0.53 |
| basement | 99 | 79.48 | 6.1 | 45.5 | 84.8 | 0.56 |
| stilt | 489 | 65.62 | 23.0 | 63.4 | 84.7 | 1.86 |
| multi-floor (≥2 storeys) | 2563 | 65.92 | 48.5 | 62.2 | 75.2 | 2.32 |
| single storey | 10357 | 88.54 | 96.6 | 95.1 | 96.4 | 0.28 |

### Most often missed rules (selected plans; not_met or partly_met)

| Rule | Evaluated | Missed | Missed % |
|---|---|---|---|
| V-BATH | 32432 | 15360 | 47.4 |
| V-DINING | 13143 | 8273 | 62.9 |
| V-LIVING | 14193 | 6528 | 46.0 |
| V-BEDROOM | 19082 | 6175 | 32.4 |
| V-CENTRE | 18890 | 5998 | 31.8 |
| V-ENTRANCE | 15366 | 3064 | 19.9 |
| V-KITCHEN | 14193 | 2120 | 14.9 |
| V-PARKING | 2411 | 1904 | 79.0 |
| V-STAIR | 2604 | 1611 | 61.9 |
| V-MASTER | 14193 | 965 | 6.8 |
| V-OPENINGS | 71 | 42 | 59.2 |
| V-POOJA | 126 | 21 | 16.7 |
| V-MASS | 107 | 18 | 16.8 |
| V-STUDY | 125 | 13 | 10.4 |
| V-BRAHMA-OPEN | 152 | 13 | 8.6 |

### Where missed anchors actually landed

| Anchor | Status | Actual zone | Plans |
|---|---|---|---|
| kitchen | compromise | NW | 890 |
| master_bedroom | compromise | W | 349 |
| kitchen | not_met | NE | 255 |
| main_entrance | compromise | E | 253 |
| main_entrance | compromise | SE | 221 |
| main_entrance | not_met | SE | 218 |
| main_entrance | compromise | NE | 214 |
| main_entrance | compromise | N | 206 |
| master_bedroom | not_met | NE | 205 |
| main_entrance | not_met | NW | 187 |
| master_bedroom | compromise | S | 178 |
| main_entrance | compromise | NW | 131 |
| main_entrance | not_met | SW | 123 |
| kitchen | not_met | E | 114 |
| master_bedroom | not_met | NW | 104 |
| master_bedroom | not_met | SE | 76 |
| kitchen | not_met | N | 68 |
| kitchen | not_met | SW | 58 |
| main_entrance | not_met | S | 52 |
| master_bedroom | not_met | N | 45 |

### Probe evidence (root-cause classification of sampled anchor misses)

0 single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every two-band / two-column ground-floor arrangement): none yet.

---

_(analysis notes not written yet)_
