# Campaign comparison: campaign v3 (a85bea7) → campaign v4 (5d14728)

Registered cases: 14319. Run in the old campaign: 14319; in the new: 14319; compared case by case (present in both): **14319**.

## Overall (paired cases)

| Measure | Before | After | Change |
|---|---:|---:|---:|
| Valid plans (PASS + PARTIAL) | 13012 | 13035 | +23 |
| Valid-plan % | 90.9 | 91.0 | +0.1 pts |
| PASS (all targets met) | 4837 | 4853 | +16 |
| Unexpected (FAIL + ERROR + TIMEOUT) | 10 | 2 | -8 |
| Outcome as expected % | 99.9 | 100.0 | +0.1 pts |
| Mean official Vastu score (selected plan) | 75.0 | 75.5 | +0.5 |
| Runtime P50, valid plans (s) | 10.17 | 7.62 | -2.5 s |
| Runtime P95, valid plans (s) | 35.47 | 48.18 | +12.7 s |
| Total CPU time (h) | 52.98 | 52.23 | -0.8 h |
| Main entrance exact (% of feasible) | 82.4 | 83.4 | +1.0 pts |
| Kitchen exact (% of feasible) | 85.9 | 86.8 | +0.9 pts |
| Master bedroom exact (% of feasible) | 88.8 | 90.1 | +1.3 pts |

## Status counts

| Status | Before | After |
|---|---:|---:|
| EXPECTED_INFEASIBLE | 871 | 856 |
| EXPECTED_INVALID | 396 | 396 |
| FAIL | 6 | 0 |
| NEEDS_CLARIFICATION | 19 | 19 |
| NOT_APPLICABLE | 11 | 11 |
| PARTIAL | 8175 | 8182 |
| PASS | 4837 | 4853 |
| TIMEOUT | 4 | 2 |

Cases that **gained** a valid plan: **23**. Cases that **lost** one: **0**.

## Status transitions (before -> after)

| Transition | Cases |
|---|---:|
| PARTIAL -> PARTIAL | 8158 |
| PASS -> PASS | 4836 |
| EXPECTED_INFEASIBLE -> EXPECTED_INFEASIBLE | 856 |
| EXPECTED_INVALID -> EXPECTED_INVALID | 396 |
| NEEDS_CLARIFICATION -> NEEDS_CLARIFICATION | 19 |
| PARTIAL -> PASS | 17 |
| EXPECTED_INFEASIBLE -> PARTIAL | 13 |
| NOT_APPLICABLE -> NOT_APPLICABLE | 11 |
| FAIL -> PARTIAL | 6 |
| TIMEOUT -> PARTIAL | 4 |
| EXPECTED_INFEASIBLE -> TIMEOUT | 2 |
| PASS -> PARTIAL | 1 |

## Vastu score, same case before and after

12903 cases had a Vastu-scored plan in both runs. Mean 74.95 → 75.6. Better: 1541 (by 5+ points: 561); worse: 763 (by 5+ points: 150); unchanged: 10599.

## Runtime, same case before and after (both valid)

13012 cases. Total 48.73 h → 48.96 h; P50 10.17 s → 7.62 s; P95 35.47 s → 48.04 s. More than 2× and 10 s slower: 366; more than 2× and 10 s faster: 86.

## By tier

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 10004 | 96.6 | 96.6 | 0 | 0 | 78.3 | 78.3 | 98.9 | 98.9 | 97.7 | 97.7 | 96.8 | 96.8 |
| A2 | 2501 | 78.1 | 78.9 | 7 | 1 | 57.6 | 60.4 | 66.6 | 73.8 | 72.4 | 74.6 | 73.0 | 77.0 |
| B | 1696 | 79.1 | 79.2 | 3 | 1 | 76.2 | 77.7 | 18.0 | 17.9 | 43.3 | 47.8 | 69.4 | 74.2 |
| C | 63 | 28.6 | 28.6 | 0 | 0 | 88.3 | 88.4 | 16.7 | 11.1 | 71.4 | 47.6 | 61.9 | 81.0 |
| D | 44 | 81.8 | 81.8 | 0 | 0 | 76.8 | 77.6 | 63.6 | 68.2 | 67.4 | 67.4 | 81.4 | 83.7 |
| NA | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By house type

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| apartment | 630 | 34.6 | 34.6 | 0 | 0 | 48.6 | 49.0 | 42.1 | 42.1 | 52.8 | 52.6 | 64.1 | 65.1 |
| duplex | 488 | 91.6 | 91.6 | 0 | 0 | 61.5 | 65.3 | 58.1 | 62.1 | 76.0 | 79.7 | 62.8 | 72.5 |
| flats_per_floor | 559 | 89.8 | 89.8 | 0 | 0 | 60.6 | 64.8 | 44.5 | 54.2 | 44.8 | 51.4 | 76.6 | 82.6 |
| independent | 11061 | 96.1 | 96.1 | 0 | 0 | 77.8 | 77.9 | 91.1 | 91.5 | 94.6 | 94.5 | 94.1 | 94.3 |
| stilt | 570 | 84.7 | 88.2 | 8 | 2 | 63.6 | 64.5 | 51.1 | 44.8 | 60.6 | 64.2 | 86.1 | 80.6 |
| triplex | 484 | 84.7 | 85.3 | 2 | 0 | 63.6 | 70.0 | 46.6 | 57.6 | 70.4 | 79.4 | 59.6 | 80.6 |
| twin | 527 | 61.3 | 61.3 | 0 | 0 | 70.8 | 71.0 | 44.0 | 45.7 | 77.6 | 77.9 | 79.8 | 80.0 |

## By storeys

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |
| G | 10959 | 94.9 | 94.9 | 0 | 0 | 78.5 | 78.6 | 93.4 | 93.5 | 96.1 | 95.8 | 95.0 | 95.2 |
| G+1 | 1576 | 86.5 | 86.6 | 2 | 0 | 58.6 | 61.1 | 50.9 | 57.4 | 57.6 | 59.4 | 68.2 | 71.5 |
| G+2 | 1077 | 82.7 | 84.7 | 8 | 1 | 62.4 | 66.2 | 48.6 | 52.6 | 60.3 | 66.8 | 69.1 | 76.9 |
| G+3 | 543 | 46.8 | 46.8 | 0 | 1 | 58.0 | 59.3 | 25.0 | 22.6 | 52.1 | 57.4 | 73.5 | 77.4 |
| G+4 | 141 | 68.8 | 68.8 | 0 | 0 | 74.3 | 77.4 | 18.6 | 15.1 | 27.4 | 43.2 | 78.2 | 88.5 |
| G+5 | 9 | 77.8 | 77.8 | 0 | 0 | 80.6 | 80.4 | 0.0 | 0.0 | 11.1 | 11.1 | 83.3 | 83.3 |
| G+6 | 3 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By facing

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 16 | 25.0 | 25.0 | 0 | 0 | 83.7 | 83.7 | 0.0 | 0.0 | 50.0 | 50.0 | 100.0 | 100.0 |
| east | 3820 | 90.4 | 90.6 | 3 | 0 | 90.3 | 90.8 | 80.9 | 82.0 | 78.7 | 79.0 | 91.7 | 93.0 |
| north | 3767 | 90.3 | 90.5 | 4 | 1 | 85.3 | 86.2 | 84.2 | 85.1 | 91.1 | 94.0 | 92.2 | 94.0 |
| south | 3401 | 91.1 | 91.3 | 2 | 1 | 62.2 | 62.5 | 0.0 | 0.0 | 81.6 | 82.0 | 82.6 | 82.5 |
| west | 3315 | 92.1 | 92.2 | 1 | 0 | 58.8 | 59.5 | – | – | 93.0 | 93.0 | 87.7 | 90.0 |

## By lift

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| lift | 913 | 73.8 | 75.9 | 7 | 1 | 65.6 | 66.3 | 39.1 | 36.5 | 52.9 | 54.9 | 77.6 | 77.5 |
| no lift | 13406 | 92.0 | 92.1 | 3 | 1 | 75.5 | 76.0 | 85.5 | 86.8 | 88.0 | 88.9 | 89.5 | 91.0 |

## By parking

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no parking | 12575 | 91.3 | 91.3 | 2 | 1 | 76.6 | 77.0 | 87.9 | 88.8 | 89.7 | 90.2 | 91.5 | 92.7 |
| parking | 1744 | 87.8 | 88.9 | 8 | 1 | 62.2 | 64.0 | 47.4 | 48.9 | 57.8 | 61.9 | 68.8 | 71.6 |

## By basement

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| basement | 102 | 97.1 | 97.1 | 0 | 0 | 78.8 | 78.7 | 6.1 | 7.1 | 48.5 | 46.5 | 84.2 | 84.2 |
| no basement | 14217 | 90.8 | 91.0 | 10 | 2 | 74.9 | 75.5 | 83.6 | 84.5 | 86.2 | 87.1 | 88.8 | 90.2 |

## Unexpected outcomes in the new run

| Case | Before | After | Category | Reason |
|---|---|---|---|---|
| `A2-DIMX-P-68x20-N-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | EXPECTED_INFEASIBLE | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
| `B-PW-P-80x30-S-STL-G+3-LA-PK00-B0-SB-FR-VH-STILT-EMPTY_3BHK_U-LOUNGE2_U-LOUNGE2-r29` | EXPECTED_INFEASIBLE | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
