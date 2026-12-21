# AI Floor Plan – Vastu Analysis and Improvement Report

Campaign `FTC-2026-12-21` · engine commit `30d3682cdfa5` · generated 2026-12-21 07:50:13 UTC · **campaign state: COMPLETE** (100.0% of 14,319 registered cases accounted for; 0 NOT_RUN).

All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis text (sections marked *Analysis*) was written from those figures and the probe evidence in `evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).

## Computed overview

- Selected plans with Vastu enabled: **12,903**; mean official score **74.09** (median 71.4).
- Anchor satisfaction (exact / feasible anchors on the selected plans): **85.8%**.
- Score distribution (selected plans): 0–9: 23, 10–19: 84, 20–29: 220, 30–39: 339, 40–49: 363, 50–59: 859, 60–69: 4323, 70–79: 1081, 80–89: 2296, 90–99: 3315.
- Diagnostic band (campaign's, not the engine's): A: 5225, B: 1467, C: 4906, D: 1305.

| Anchor | Selected plans graded | Exact | Infeasible (target not reachable) | Exact % of feasible |
|---|---|---|---|---|
| main_entrance | 12903 | 5625 | 6087 | 82.5 |
| kitchen | 12903 | 11487 | 0 | 89.0 |
| master_bedroom | 12903 | 11603 | 0 | 89.9 |

Anchor statuses on the selected plans:

| Anchor | exact | compromise | not_met | infeasible | not_evaluated |
|---|---|---|---|---|---|
| main_entrance | 5625 | 744 | 447 | 6087 | 0 |
| kitchen | 11487 | 748 | 668 | 0 | 0 |
| master_bedroom | 11603 | 613 | 687 | 0 | 0 |

### By road facing

| Facing | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Entrance infeasible % |
|---|---|---|---|---|---|---|
| north | 3371 | 85.09 | 84.4 | 93.8 | 94.2 | 0.0 |
| east | 3437 | 89.81 | 80.9 | 83.8 | 92.6 | 0.0 |
| south | 3066 | 59.72 | 0.0 | 84.2 | 84.1 | 99.8 |
| west | 3025 | 58.51 |  | 94.5 | 87.9 | 100.0 |

### By house type

| House type | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| independent | 10582 | 76.87 | 91.1 | 94.6 | 94.0 | 0.83 |
| duplex | 433 | 60.27 | 57.7 | 76.2 | 62.6 | 2.54 |
| triplex | 400 | 62.32 | 46.2 | 71.5 | 56.5 | 2.79 |
| stilt | 470 | 62.96 | 49.8 | 61.1 | 86.2 | 2.33 |
| flats_per_floor | 490 | 60.14 | 48.1 | 49.0 | 77.6 | 3.41 |
| twin | 311 | 70.52 | 44.0 | 73.6 | 79.1 | 2.12 |
| apartment | 217 | 48.28 | 41.2 | 47.9 | 59.4 | 5.0 |

### By profile and strength

| Profile | Strength | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|---|
| vastu-common | low | 32 | 86.96 | 12.5 | 75.0 | 53.1 |
| vastu-common | balanced | 893 | 75.51 | 15.6 | 43.8 | 72.8 |
| vastu-common | high | 145 | 76.49 | 9.5 | 57.9 | 62.1 |
| vastu-detailed | balanced | 87 | 78.97 | 5.9 | 59.8 | 66.7 |
| vastu-planwright-priority | balanced | 11746 | 73.88 | 93.2 | 93.1 | 91.8 |

### By plot width and depth (dimension sweep A1 + A2)

| Width band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 1613 | 72.2 | 93.7 | 85.0 | 78.9 |
| 30-39 | 1920 | 77.44 | 95.8 | 95.6 | 95.6 |
| 40-49 | 1988 | 75.61 | 93.1 | 94.6 | 95.4 |
| 50-59 | 2007 | 73.21 | 93.4 | 94.2 | 93.5 |
| 60-69 | 1978 | 71.93 | 92.1 | 93.9 | 92.5 |
| 70-79 | 1917 | 73.02 | 92.8 | 94.7 | 93.3 |
| 80-80 | 196 | 73.06 | 91.8 | 95.4 | 93.9 |

| Depth band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 2424 | 71.14 | 89.9 | 92.6 | 88.7 |
| 30-39 | 2910 | 75.76 | 94.7 | 94.5 | 93.3 |
| 40-49 | 2985 | 74.57 | 94.0 | 93.1 | 92.3 |
| 50-59 | 2999 | 73.81 | 94.4 | 92.8 | 92.8 |
| 60-60 | 301 | 73.37 | 94.7 | 92.7 | 92.0 |

### Lift, parking, basement, stilt, multi-floor

| Feature | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| lift on | 621 | 65.12 | 38.9 | 61.4 | 81.2 | 2.38 |
| lift off | 1573 | 58.5 | 53.6 | 63.3 | 64.4 | 2.92 |
| lift auto (null) | 211 | 68.81 | 21.7 | 35.5 | 67.8 | 2.2 |
| parking required | 483 | 63.07 | 47.3 | 63.4 | 82.0 | 2.58 |
| parking optional | 990 | 60.45 | 47.0 | 62.3 | 62.7 | 2.47 |
| no parking | 11432 | 75.73 | 88.0 | 92.4 | 92.6 | 1.03 |
| basement | 98 | 76.55 | 5.1 | 51.0 | 84.7 | 1.21 |
| stilt | 470 | 62.96 | 49.8 | 61.1 | 86.2 | 2.33 |
| multi-floor (≥2 storeys) | 2546 | 59.59 | 45.7 | 59.2 | 68.7 | 2.96 |
| single storey | 10357 | 77.65 | 93.4 | 96.4 | 95.2 | 0.77 |

### Most often missed rules (selected plans; not_met or partly_met)

| Rule | Evaluated | Missed | Missed % |
|---|---|---|---|
| V-BATH | 32365 | 18440 | 57.0 |
| V-CENTRE | 18838 | 9117 | 48.4 |
| V-ENTRANCE | 15332 | 8405 | 54.8 |
| V-DINING | 13126 | 8235 | 62.7 |
| V-LIVING | 14176 | 6430 | 45.4 |
| V-BEDROOM | 19031 | 6051 | 31.8 |
| V-KITCHEN | 14176 | 2089 | 14.7 |
| V-PARKING | 2358 | 1751 | 74.3 |
| V-STAIR | 2585 | 1545 | 59.8 |
| V-MASTER | 14176 | 1244 | 8.8 |
| V-OPENINGS | 71 | 42 | 59.2 |
| V-MASS | 107 | 21 | 19.6 |
| V-POOJA | 126 | 19 | 15.1 |
| V-STUDY | 125 | 12 | 9.6 |
| V-BRAHMA-OPEN | 152 | 12 | 7.9 |

### Where missed anchors actually landed

| Anchor | Status | Actual zone | Plans |
|---|---|---|---|
| kitchen | compromise | NW | 745 |
| master_bedroom | compromise | W | 434 |
| main_entrance | compromise | E | 420 |
| main_entrance | compromise | N | 324 |
| master_bedroom | not_met | NE | 318 |
| kitchen | not_met | NE | 256 |
| main_entrance | not_met | SE | 238 |
| main_entrance | not_met | NW | 204 |
| master_bedroom | compromise | S | 179 |
| master_bedroom | not_met | NW | 159 |
| kitchen | not_met | E | 155 |
| kitchen | not_met | SW | 101 |
| master_bedroom | not_met | SE | 88 |
| kitchen | not_met | N | 68 |
| master_bedroom | not_met | N | 54 |
| master_bedroom | not_met | E | 45 |
| kitchen | not_met | S | 43 |
| kitchen | not_met | W | 35 |
| master_bedroom | not_met | SW | 23 |
| kitchen | not_met | C | 8 |

### Probe evidence (root-cause classification of sampled anchor misses)

0 single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every two-band / two-column ground-floor arrangement): none yet.

---

## Analysis

> Written from the computed tables above, the case-by-case comparison with the previous campaign
> (`COMPARISON_WITH_PREVIOUS_CAMPAIGN.md`) and the side-walkway sample (`evidence/side_path_probe.jsonl`). Where a
> statement is an inference rather than a measurement, it says so.

### 1. What changed since the previous campaign

- **Main entrance.** The north-east door is now exact on **82.5%** of plans where it is reachable, up from 61.4%. The
  gain is almost entirely on east- and north-facing single-storey houses: independent houses went from 64.7% to
  **91.1%**. This comes from the anchor-aware search and the default Planwright priority profile.
- **Same case, before and after.** 12,713 cases had a Vastu-scored plan in both campaigns. The mean went from
  72.0 to **74.5**: 4,168 scored higher, 718 lower and 7,827 the same. Only 67 dropped by 5 points or more; the
  largest drops are listed in the comparison report, and their cause has not been investigated yet.
- **Twin houses** gained the most per case: +9.1 points on average. The kitchen in the south-east went from 66% to
  78% exact, and the master bedroom in the south-west from 71% to 81%, because each home is now planned and judged in
  its own Vastu frame (F-012).
- **Apartments, duplexes, triplexes, stilt houses and flats per floor** are essentially unchanged per case (within
  ±0.2 points). Their group averages moved only because 195 more cases now get a plan. For example, 49 more apartment
  buildings now plan, mostly on tight plates where scores are lower.

### 2. South- and west-facing plots

- In the campaign registry the walkway option stays at its default (off). With a south or west road, the north-east
  is not on the road, so the engine correctly marks the north-east door **infeasible** (99.8% and 100%). These plots
  average 58–60, against 85–90 for north- and east-facing plots.
- **The side walkway (F-016) closes most of this gap when the user turns it on.** The test sample took 132
  south- and west-facing single-storey plots from the dimension sweep and ran them again with the walkway on:
  - The north-east door went from infeasible on all 120 plans to **exact on 102**.
  - The mean official score went from **61.2 to 87.5**. 102 plans improved and none got worse.
  - 99 plans moved from PARTIAL to PASS, and 3 plots that had no plan now get one.
  - The cost is time: the median goes from 5.7 s to 12.5 s per plan, because the walkway layout is searched as well.
  - The 18 plans without an exact door are all on 20 ft frontages or 20 ft depths. There, the walkway would leave the
    house too narrow, so the engine keeps the road door.
- **Recommendation (not made):** offer the walkway in the results when a south or west plot misses the north-east
  door, instead of only in the preferences step. Switching it on by default is not recommended: it narrows the house
  by the walkway's width, which is the owner's choice.

### 3. Where Vastu is still weak

- **Kitchen in the south-east on multi-storey buildings.** The rate is unchanged: about 57–61% exact on G+1 and G+2,
  against 96% on single-storey houses. The cause is still the one measured for F-017: the layouts found for the upper
  and pinned floors have no south-east kitchen option at all. Planning the kitchen first on those floors remains the
  recommended fix.
- **Flats per floor and apartments.** The kitchen is exact on about 43–53% of plans. Each flat is judged in its own
  frame, and a flat's kitchen competes with the shared core for the same corner.
- **Lift and parking.** Plans with a lift or with parking average 61–65, against 75–76 without. Both take ground-floor
  space toward the road, which on east and north plots is where the north-east door and the south-east kitchen sit.
  Compared case by case, plans with a lift gained only +0.2 points and plans with parking +0.4 points between the
  two campaigns, against +2.6 without them, although the search improved for all of them. This points to a geometric
  conflict (category H) rather than a search miss (inferred, not proved per case).

