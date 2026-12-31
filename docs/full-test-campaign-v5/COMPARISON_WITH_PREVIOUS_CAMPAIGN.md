# Campaign comparison: v4 (5d14728) → v5 (a52ab05)

Registered cases: 14319. Run in the old campaign: 14319; in the new: 14319; compared case by case (present in both): **14319**.

## Overall (paired cases)

| Measure | Before | After | Change |
|---|---:|---:|---:|
| Valid plans (PASS + PARTIAL) | 13035 | 13029 | -6 |
| Valid-plan % | 91.0 | 91.0 | 0.0 pts |
| PASS (all targets met) | 4853 | 7473 | +2620 |
| Unexpected (FAIL + ERROR + TIMEOUT) | 2 | 1 | -1 |
| Outcome as expected % | 100.0 | 100.0 | 0.0 pts |
| Mean official Vastu score (selected plan) | 75.5 | 84.0 | +8.5 |
| Runtime P50, valid plans (s) | 7.62 | 9.47 | +1.9 s |
| Runtime P95, valid plans (s) | 48.18 | 54.56 | +6.4 s |
| Total CPU time (h) | 52.23 | 61.71 | +9.5 h |
| Main entrance exact (% of feasible) | 83.4 | 87.3 | +3.9 pts |
| Kitchen exact (% of feasible) | 86.8 | 85.6 | -1.2 pts |
| Master bedroom exact (% of feasible) | 90.1 | 90.7 | +0.6 pts |

## Status counts

| Status | Before | After |
|---|---:|---:|
| EXPECTED_INFEASIBLE | 856 | 863 |
| EXPECTED_INVALID | 396 | 396 |
| NEEDS_CLARIFICATION | 19 | 19 |
| NOT_APPLICABLE | 11 | 11 |
| PARTIAL | 8182 | 5556 |
| PASS | 4853 | 7473 |
| TIMEOUT | 2 | 1 |

Cases that **gained** a valid plan: **0**. Cases that **lost** one: **6**.

## Status transitions (before -> after)

| Transition | Cases |
|---|---:|
| PARTIAL -> PARTIAL | 5479 |
| PASS -> PASS | 4776 |
| PARTIAL -> PASS | 2697 |
| EXPECTED_INFEASIBLE -> EXPECTED_INFEASIBLE | 856 |
| EXPECTED_INVALID -> EXPECTED_INVALID | 396 |
| PASS -> PARTIAL | 77 |
| NEEDS_CLARIFICATION -> NEEDS_CLARIFICATION | 19 |
| NOT_APPLICABLE -> NOT_APPLICABLE | 11 |
| PARTIAL -> EXPECTED_INFEASIBLE | 5 |
| TIMEOUT -> EXPECTED_INFEASIBLE | 2 |
| PARTIAL -> TIMEOUT | 1 |

## Vastu score, same case before and after

12920 cases had a Vastu-scored plan in both runs. Mean 75.55 → 84.05. Better: 7598 (by 5+ points: 7193); worse: 893 (by 5+ points: 464); unchanged: 4429.

## Runtime, same case before and after (both valid)

13029 cases. Total 49.03 h → 58.32 h; P50 7.62 s → 9.47 s; P95 48.16 s → 54.56 s. More than 2× and 10 s slower: 184; more than 2× and 10 s faster: 142.

## By tier

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 10004 | 96.6 | 96.6 | 0 | 0 | 78.3 | 88.9 | 98.9 | 99.8 | 97.7 | 96.6 | 96.8 | 97.9 |
| A2 | 2501 | 78.9 | 78.7 | 1 | 1 | 60.4 | 64.3 | 73.8 | 60.0 | 74.6 | 74.5 | 77.0 | 78.9 |
| B | 1696 | 79.2 | 79.2 | 1 | 0 | 77.7 | 77.5 | 17.9 | 21.9 | 47.8 | 44.3 | 74.2 | 70.3 |
| C | 63 | 28.6 | 28.6 | 0 | 0 | 88.4 | 87.9 | 11.1 | 16.7 | 47.6 | 52.4 | 81.0 | 81.0 |
| D | 44 | 81.8 | 81.8 | 0 | 0 | 77.6 | 82.6 | 68.2 | 69.7 | 67.4 | 67.4 | 83.7 | 81.4 |
| NA | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By house type

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| apartment | 630 | 34.6 | 34.6 | 0 | 0 | 49.0 | 52.0 | 42.1 | 80.7 | 52.6 | 53.6 | 65.1 | 63.1 |
| duplex | 488 | 91.6 | 91.4 | 0 | 0 | 65.3 | 73.0 | 62.1 | 81.2 | 79.7 | 76.9 | 72.5 | 75.2 |
| flats_per_floor | 559 | 89.8 | 89.6 | 0 | 0 | 64.8 | 63.1 | 54.2 | 24.0 | 51.4 | 46.5 | 82.6 | 78.3 |
| independent | 11061 | 96.1 | 96.1 | 0 | 0 | 77.9 | 87.7 | 91.5 | 94.6 | 94.5 | 93.7 | 94.3 | 95.3 |
| stilt | 570 | 88.2 | 88.2 | 2 | 0 | 64.5 | 65.6 | 44.8 | 23.0 | 64.2 | 63.4 | 80.6 | 84.7 |
| triplex | 484 | 85.3 | 84.9 | 0 | 1 | 70.0 | 74.5 | 57.6 | 82.3 | 79.4 | 75.8 | 80.6 | 79.8 |
| twin | 527 | 61.3 | 61.3 | 0 | 0 | 71.0 | 72.8 | 45.7 | 51.5 | 77.9 | 76.8 | 80.0 | 80.9 |

## By storeys

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |
| G | 10959 | 94.9 | 94.9 | 0 | 0 | 78.6 | 88.5 | 93.5 | 96.6 | 95.8 | 94.7 | 95.2 | 96.2 |
| G+1 | 1576 | 86.6 | 86.4 | 0 | 0 | 61.1 | 64.2 | 57.4 | 47.7 | 59.4 | 60.1 | 71.5 | 72.9 |
| G+2 | 1077 | 84.7 | 84.5 | 1 | 1 | 66.2 | 68.7 | 52.6 | 49.6 | 66.8 | 64.5 | 76.9 | 77.0 |
| G+3 | 543 | 46.8 | 46.8 | 1 | 0 | 59.3 | 61.3 | 22.6 | 60.0 | 57.4 | 54.3 | 77.4 | 72.1 |
| G+4 | 141 | 68.8 | 68.8 | 0 | 0 | 77.4 | 75.6 | 15.1 | 20.9 | 43.2 | 29.1 | 88.5 | 76.9 |
| G+5 | 9 | 77.8 | 77.8 | 0 | 0 | 80.4 | 79.1 | 0.0 | 0.0 | 11.1 | 11.1 | 83.3 | 83.3 |
| G+6 | 3 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By facing

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 16 | 25.0 | 25.0 | 0 | 0 | 83.7 | 83.7 | 0.0 | 0.0 | 50.0 | 50.0 | 100.0 | 100.0 |
| east | 3820 | 90.6 | 90.5 | 0 | 0 | 90.8 | 91.0 | 82.0 | 81.3 | 79.0 | 79.9 | 93.0 | 93.0 |
| north | 3767 | 90.5 | 90.5 | 1 | 0 | 86.2 | 88.8 | 85.1 | 85.4 | 94.0 | 92.5 | 94.0 | 92.7 |
| south | 3401 | 91.3 | 91.2 | 1 | 1 | 62.5 | 78.3 | 0.0 | 89.5 | 82.0 | 77.3 | 82.5 | 86.4 |
| west | 3315 | 92.2 | 92.2 | 0 | 0 | 59.5 | 76.6 | – | 94.3 | 93.0 | 93.0 | 90.0 | 90.1 |

## By lift

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| lift | 913 | 75.9 | 75.9 | 1 | 0 | 66.3 | 67.3 | 36.5 | 20.5 | 54.9 | 54.8 | 77.5 | 78.9 |
| no lift | 13406 | 92.1 | 92.0 | 1 | 1 | 76.0 | 85.0 | 86.8 | 90.7 | 88.9 | 87.6 | 91.0 | 91.5 |

## By parking

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no parking | 12575 | 91.3 | 91.3 | 1 | 1 | 77.0 | 86.2 | 88.8 | 92.7 | 90.2 | 88.9 | 92.7 | 93.3 |
| parking | 1744 | 88.9 | 88.8 | 1 | 0 | 64.0 | 67.3 | 48.9 | 44.9 | 61.9 | 61.4 | 71.6 | 72.0 |

## By basement

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| basement | 102 | 97.1 | 97.1 | 0 | 0 | 78.7 | 79.5 | 7.1 | 6.1 | 46.5 | 45.5 | 84.2 | 84.2 |
| no basement | 14217 | 91.0 | 90.9 | 2 | 1 | 75.5 | 84.1 | 84.5 | 87.9 | 87.1 | 85.9 | 90.2 | 90.8 |

## Unexpected outcomes in the new run

| Case | Before | After | Category | Reason |
|---|---|---|---|---|
| `A2-DIMX-P-66x24-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | PARTIAL | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |

## Cases that lost their valid plan

- `A1-DIM-P-65x21-N-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK`
- `A2-DIMX-P-42x23-E-FPF-G+1-L0-PK00-B0-SB-UNK-VPP-2BHK_1BHK`
- `A2-DIMX-P-52x20-N-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2`
- `A2-DIMX-P-66x24-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED`
- `A2-DIMX-P-67x20-W-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED`
- `A2-DIMX-P-75x22-E-IND-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2`
