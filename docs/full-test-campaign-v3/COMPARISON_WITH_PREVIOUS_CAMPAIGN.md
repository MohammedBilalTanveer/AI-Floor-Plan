# Campaign comparison: v2 (30d3682) → v3 (a85bea7)

Registered cases: 14319. Run in the old campaign: 14319; in the new: 14319; compared case by case (present in both): **14319**.

> **Read the runtimes with care.** For most of this run the same 4 vCPUs also ran fix work, so v3's runtimes are
> inflated. Run alone, a random sample of the cases that looked 2-3x slower took about 1.15x their v2 time, and the 3 new
> timeouts gave their v2 outcome (`evidence/isolated_rerun.md`). The engine measured is `a85bea7` (store and utility
> trim, F-022); the room-size fix (F-023, `573825a`) came after this campaign started and is not measured here.

## Overall (paired cases)

| Measure | Before | After | Change |
|---|---:|---:|---:|
| Valid plans (PASS + PARTIAL) | 13012 | 13012 | 0 |
| Valid-plan % | 90.9 | 90.9 | 0.0 pts |
| PASS (all targets met) | 4825 | 4837 | +12 |
| Unexpected (FAIL + ERROR + TIMEOUT) | 9 | 10 | +1 |
| Outcome as expected % | 99.9 | 99.9 | 0.0 pts |
| Mean official Vastu score (selected plan) | 74.1 | 75.0 | +0.9 |
| Runtime P50, valid plans (s) | 6.04 | 10.17 | +4.1 s |
| Runtime P95, valid plans (s) | 28.62 | 35.47 | +6.8 s |
| Total CPU time (h) | 36.59 | 52.98 | +16.4 h |
| Main entrance exact (% of feasible) | 82.5 | 82.4 | -0.1 pts |
| Kitchen exact (% of feasible) | 85.8 | 85.9 | +0.1 pts |
| Master bedroom exact (% of feasible) | 88.5 | 88.8 | +0.3 pts |

## Status counts

| Status | Before | After |
|---|---:|---:|
| EXPECTED_INFEASIBLE | 872 | 871 |
| EXPECTED_INVALID | 396 | 396 |
| FAIL | 8 | 6 |
| NEEDS_CLARIFICATION | 19 | 19 |
| NOT_APPLICABLE | 11 | 11 |
| PARTIAL | 8187 | 8175 |
| PASS | 4825 | 4837 |
| TIMEOUT | 1 | 4 |

Cases that **gained** a valid plan: **2**. Cases that **lost** one: **2**.

## Status transitions (before -> after)

| Transition | Cases |
|---|---:|
| PARTIAL -> PARTIAL | 8173 |
| PASS -> PASS | 4825 |
| EXPECTED_INFEASIBLE -> EXPECTED_INFEASIBLE | 871 |
| EXPECTED_INVALID -> EXPECTED_INVALID | 396 |
| NEEDS_CLARIFICATION -> NEEDS_CLARIFICATION | 19 |
| PARTIAL -> PASS | 12 |
| NOT_APPLICABLE -> NOT_APPLICABLE | 11 |
| FAIL -> FAIL | 6 |
| PARTIAL -> TIMEOUT | 2 |
| FAIL -> PARTIAL | 2 |
| TIMEOUT -> TIMEOUT | 1 |
| EXPECTED_INFEASIBLE -> TIMEOUT | 1 |

## Vastu score, same case before and after

12901 cases had a Vastu-scored plan in both runs. Mean 74.09 → 74.95. Better: 2586 (by 5+ points: 1466); worse: 37 (by 5+ points: 21); unchanged: 10278.

## Runtime, same case before and after (both valid)

13010 cases. Total 33.2 h → 48.71 h; P50 6.04 s → 10.17 s; P95 28.62 s → 35.47 s. More than 2× and 10 s slower: 334; more than 2× and 10 s faster: 4.

## By tier

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 10004 | 96.6 | 96.6 | 0 | 0 | 77.4 | 78.3 | 98.9 | 98.9 | 97.7 | 97.7 | 96.7 | 96.8 |
| A2 | 2501 | 78.2 | 78.1 | 5 | 7 | 56.9 | 57.6 | 66.5 | 66.6 | 72.4 | 72.4 | 72.5 | 73.0 |
| B | 1696 | 79.0 | 79.1 | 4 | 3 | 75.4 | 76.2 | 18.6 | 18.0 | 42.3 | 43.3 | 68.3 | 69.4 |
| C | 63 | 28.6 | 28.6 | 0 | 0 | 87.7 | 88.3 | 16.7 | 16.7 | 71.4 | 71.4 | 61.9 | 61.9 |
| D | 44 | 81.8 | 81.8 | 0 | 0 | 75.8 | 76.8 | 63.6 | 63.6 | 67.4 | 67.4 | 81.4 | 81.4 |
| NA | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By house type

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| apartment | 630 | 34.6 | 34.6 | 0 | 0 | 48.3 | 48.6 | 41.2 | 42.1 | 52.6 | 52.8 | 64.3 | 64.1 |
| duplex | 488 | 91.6 | 91.6 | 0 | 0 | 60.3 | 61.5 | 57.7 | 58.1 | 76.2 | 76.0 | 62.6 | 62.8 |
| flats_per_floor | 559 | 89.8 | 89.8 | 0 | 0 | 60.1 | 60.6 | 48.1 | 44.5 | 43.1 | 44.8 | 74.9 | 76.6 |
| independent | 11061 | 96.1 | 96.1 | 1 | 0 | 76.9 | 77.8 | 91.1 | 91.1 | 94.6 | 94.6 | 94.0 | 94.1 |
| stilt | 570 | 84.9 | 84.7 | 6 | 8 | 63.0 | 63.6 | 49.8 | 51.1 | 61.1 | 60.6 | 86.2 | 86.1 |
| triplex | 484 | 84.9 | 84.7 | 1 | 2 | 62.3 | 63.6 | 46.2 | 46.6 | 71.5 | 70.4 | 56.5 | 59.6 |
| twin | 527 | 61.1 | 61.3 | 1 | 0 | 70.5 | 70.8 | 44.0 | 44.0 | 77.0 | 77.6 | 79.9 | 79.8 |

## By storeys

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |
| G | 10959 | 94.9 | 94.9 | 1 | 0 | 77.6 | 78.5 | 93.4 | 93.4 | 96.0 | 96.1 | 94.9 | 95.0 |
| G+1 | 1576 | 86.4 | 86.5 | 3 | 2 | 57.7 | 58.6 | 50.9 | 50.9 | 57.5 | 57.6 | 68.2 | 68.2 |
| G+2 | 1077 | 82.9 | 82.7 | 5 | 8 | 61.6 | 62.4 | 48.2 | 48.6 | 60.8 | 60.3 | 67.7 | 69.1 |
| G+3 | 543 | 46.8 | 46.8 | 0 | 0 | 57.3 | 58.0 | 26.2 | 25.0 | 50.9 | 52.1 | 72.7 | 73.5 |
| G+4 | 141 | 68.8 | 68.8 | 0 | 0 | 73.3 | 74.3 | 24.4 | 18.6 | 22.6 | 27.4 | 73.5 | 78.2 |
| G+5 | 9 | 77.8 | 77.8 | 0 | 0 | 74.5 | 80.6 | 0.0 | 0.0 | 11.1 | 11.1 | 72.2 | 83.3 |
| G+6 | 3 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By facing

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 16 | 25.0 | 25.0 | 0 | 0 | 82.1 | 83.7 | 0.0 | 0.0 | 50.0 | 50.0 | 100.0 | 100.0 |
| east | 3820 | 90.4 | 90.4 | 2 | 3 | 89.8 | 90.3 | 80.9 | 80.9 | 78.7 | 78.7 | 91.6 | 91.7 |
| north | 3767 | 90.3 | 90.3 | 5 | 4 | 85.1 | 85.3 | 84.4 | 84.2 | 90.7 | 91.1 | 91.7 | 92.2 |
| south | 3401 | 91.1 | 91.1 | 0 | 2 | 59.7 | 62.2 | 0.0 | 0.0 | 81.6 | 81.6 | 82.1 | 82.6 |
| west | 3315 | 92.0 | 92.1 | 2 | 1 | 58.5 | 58.8 | – | – | 92.9 | 93.0 | 87.6 | 87.7 |

## By lift

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| lift | 913 | 73.9 | 73.8 | 6 | 7 | 64.7 | 65.6 | 39.4 | 39.1 | 52.7 | 52.9 | 77.2 | 77.6 |
| no lift | 13406 | 92.0 | 92.0 | 3 | 3 | 74.6 | 75.5 | 85.6 | 85.5 | 87.9 | 88.0 | 89.2 | 89.5 |

## By parking

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no parking | 12575 | 91.3 | 91.3 | 2 | 2 | 75.7 | 76.6 | 88.0 | 87.9 | 89.5 | 89.7 | 91.2 | 91.5 |
| parking | 1744 | 87.8 | 87.8 | 7 | 8 | 61.3 | 62.2 | 47.2 | 47.4 | 57.8 | 57.8 | 68.5 | 68.8 |

## By basement

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| basement | 102 | 96.1 | 97.1 | 1 | 0 | 76.6 | 78.8 | 5.1 | 6.1 | 51.0 | 48.5 | 84.0 | 84.2 |
| no basement | 14217 | 90.8 | 90.8 | 8 | 10 | 74.1 | 74.9 | 83.7 | 83.6 | 86.0 | 86.2 | 88.5 | 88.8 |

## Unexpected outcomes in the new run

| Case | Before | After | Category | Reason |
|---|---|---|---|---|
| `A2-DIMX-P-62x23-E-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 62'-0" × 23'-0" footprint, the Dining (7'-10½" clear width at least), the Living Room (9'-10" clear width at least) and the Passage (3'-3½" clear width at least) cannot all be met together in the best arrangement tried. |
| `A2-DIMX-P-69x23-N-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 69'-0" × 23'-0" footprint, the Common Bath (not longer than 3 times its width) and the staircase where the floor below puts it cannot all be met together in any of the 5 best arrangements tried. |
| `A2-DIMX-P-73x28-E-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | TIMEOUT | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
| `A2-DIMX-P-75x27-S-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | PARTIAL | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
| `A2-DIMX-P-76x23-W-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 76'-0" × 23'-0" footprint, the Staircase (12'-5½" long at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `A2-DIMX-P-76x26-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | PARTIAL | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
| `A2-DIMX-P-80x24-N-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: Try without 'Master Bedroom' on Ground Floor or lower its target size. |
| `B-PARK-P-80x25-N-STL-G+1-L1-PK10-B0-SB-UNK-VB-STILT-STORE_2BHK` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 80'-0" × 25'-0" footprint, the Kitchen (5'-11" clear width at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `B-PARK-P-80x25-N-STL-G+1-L1-PK11-B0-SB-UNK-VB-STILT-STORE_2BHK` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 80'-0" × 25'-0" footprint, the Kitchen (5'-11" clear width at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `B-PW-P-80x30-E-STL-G+2-L0-PK10-B0-SB-TYP-VB-STILT-EMPTY_3BHK_U-LOUNGE2-r28` | EXPECTED_INFEASIBLE | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |

## Cases that lost their valid plan

- `A2-DIMX-P-75x27-S-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2`
- `A2-DIMX-P-76x26-S-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED`
