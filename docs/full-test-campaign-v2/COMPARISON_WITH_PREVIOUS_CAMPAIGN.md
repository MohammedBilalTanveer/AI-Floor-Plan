# How much the product improved: full campaign rerun

**Before:** campaign `FTC-2026-12-18`, engine `de8359a`, in `docs/full-test-campaign/`.
**After:** campaign `FTC-2026-12-21`, engine `30d3682` (branch `product-fixes-2`, which is `main` plus the last fix), in
this folder.

Both campaigns used the same 14,319 registered cases. They cover all 2,501 plot sizes from 20×20 to 80×60 ft in four
road directions, every house type, G to G+5, lift and parking on and off, basements, setbacks, Vastu profiles,
input errors and repeat-run checks. Both ran locally (rules provider, in-memory auth, no database, no network), never
against the hosted service. Every case ran in both campaigns, so all figures below compare the same case before and
after.

## In short

- **195 more cases now get a valid plan, and no case lost one.** By house type: 91 independent houses, 49 apartment
  buildings, 20 flats per floor, 14 stilt houses, 12 triplexes, 6 duplexes and 3 twins.
- **Unexpected outcomes fell from 56 to 9.**
  - 47 old failures are resolved: 44 now get a valid plan (34 of them in the second dimension sweep, mostly wide,
    shallow multi-storey plots), and 3 are now correctly rejected as invalid input.
  - 7 of the 47 were test-harness mistakes, corrected in this campaign (see *Harness corrections* in
    `CAMPAIGN_SUMMARY.md`).
  - The 9 that remain all failed before too. Each returns an explained "no plan", never a crash or an invalid plan.
- **Fully passing cases rose from 3,138 to 4,825** (+1,687), mostly single-storey plots whose main door now lands in
  the north-east.
- **North-east main door, exact where reachable: 61.4% → 82.5%.** On independent houses: 64.7% → 91.1%.
- **Mean official Vastu score: 72.0 → 74.1.** On the same case: 4,168 better, 718 worse (67 by 5 points or more) and
  7,827 unchanged.
- **Twin houses: +9.1 Vastu points per case.** Kitchen exact 66% → 78%, master bedroom exact 71% → 81%.
- **Speed.** The typical plan is slower: P50 4.4 s → 6.0 s. The slow tail is faster: P95 34.3 s → 28.6 s. Total CPU
  time for the whole campaign fell from 40.1 h to 36.6 h.
- **Unchanged.**
  - Kitchen and master bedroom anchors overall (+0.7 points each).
  - Per-case Vastu on apartments, duplexes, triplexes, stilt houses and flats per floor (±0.2).
  - South- and west-facing plots, where the walkway is off by default.

## South and west roads with the side walkway on

The campaign keeps the walkway off (its default), so south and west plots can't reach a north-east door. A separate
sample took 132 south- and west-facing plots from the dimension sweep and ran them again with the walkway on
(`evidence/side_path_probe.jsonl`, `backend/scripts/coverage_sidepath_probe.py`):

| Measure (120 plans in both runs) | Walkway off | Walkway on |
|---|---:|---:|
| North-east door exact | 0 | 102 |
| Mean official Vastu score | 61.2 | 87.5 |
| Plans better / worse | – | 102 / 0 |
| PASS | 0 | 99 |
| Median time per plan | 5.7 s | 12.5 s |

The 18 plans that keep the road door are all on 20 ft frontages or 20 ft depths, too narrow to give up a walkway.

## Still open

- **9 cases with no plan.**
  - 7 are wide, shallow plots (23–28 ft deep) with a stilt and a lift, or a triplex.
  - 1 is a two-storey twin of different homes on a west road.
  - 1 is a basement-parking single-storey house.

  Details are in `CAMPAIGN_SUMMARY.md`.
- **Kitchen in the south-east on G+1 and G+2:** about 57–61% exact, unchanged (F-017).
- **67 cases scored 5 or more points lower than before.** The largest drops are listed below; their cause has not
  been investigated yet.

---

Registered cases: 14319. Run in the old campaign: 14319; in the new: 14319; compared case by case (present in both): **14319**.

## Overall (paired cases)

| Measure | Before | After | Change |
|---|---:|---:|---:|
| Valid plans (PASS + PARTIAL) | 12817 | 13012 | +195 |
| Valid-plan % | 89.5 | 90.9 | +1.4 pts |
| PASS (all targets met) | 3138 | 4825 | +1687 |
| Unexpected (FAIL + ERROR + TIMEOUT) | 56 | 9 | -47 |
| Outcome as expected % | 99.6 | 99.9 | +0.3 pts |
| Mean official Vastu score (selected plan) | 72.0 | 74.1 | +2.1 |
| Runtime P50, valid plans (s) | 4.38 | 6.04 | +1.7 s |
| Runtime P95, valid plans (s) | 34.32 | 28.62 | -5.7 s |
| Total CPU time (h) | 40.14 | 36.59 | -3.5 h |
| Main entrance exact (% of feasible) | 61.4 | 82.5 | +21.1 pts |
| Kitchen exact (% of feasible) | 85.1 | 85.8 | +0.7 pts |
| Master bedroom exact (% of feasible) | 87.8 | 88.5 | +0.7 pts |

## Status counts

| Status | Before | After |
|---|---:|---:|
| EXPECTED_INFEASIBLE | 1023 | 872 |
| EXPECTED_INVALID | 393 | 396 |
| FAIL | 55 | 8 |
| NEEDS_CLARIFICATION | 19 | 19 |
| NOT_APPLICABLE | 11 | 11 |
| PARTIAL | 9679 | 8187 |
| PASS | 3138 | 4825 |
| TIMEOUT | 1 | 1 |

Cases that **gained** a valid plan: **195**. Cases that **lost** one: **0**.

## Status transitions (before -> after)

| Transition | Cases |
|---|---:|
| PARTIAL -> PARTIAL | 7993 |
| PASS -> PASS | 3135 |
| PARTIAL -> PASS | 1686 |
| EXPECTED_INFEASIBLE -> EXPECTED_INFEASIBLE | 872 |
| EXPECTED_INVALID -> EXPECTED_INVALID | 393 |
| EXPECTED_INFEASIBLE -> PARTIAL | 151 |
| FAIL -> PARTIAL | 39 |
| NEEDS_CLARIFICATION -> NEEDS_CLARIFICATION | 19 |
| NOT_APPLICABLE -> NOT_APPLICABLE | 11 |
| FAIL -> FAIL | 8 |
| FAIL -> PASS | 4 |
| PASS -> PARTIAL | 3 |
| FAIL -> EXPECTED_INVALID | 3 |
| FAIL -> TIMEOUT | 1 |
| TIMEOUT -> PARTIAL | 1 |

## Vastu score, same case before and after

12713 cases had a Vastu-scored plan in both runs. Mean 72.01 → 74.47. Better: 4168 (by 5+ points: 2160); worse: 718 (by 5+ points: 67); unchanged: 7827.

## Runtime, same case before and after (both valid)

12817 cases. Total 33.11 h → 31.71 h; P50 4.38 s → 6.04 s; P95 34.32 s → 28.08 s. More than 2× and 10 s slower: 51; more than 2× and 10 s faster: 230.

## By tier

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| A1 | 10004 | 95.8 | 96.6 | 0 | 0 | 74.6 | 77.4 | 69.6 | 98.9 | 97.0 | 97.7 | 95.8 | 96.7 |
| A2 | 2501 | 74.1 | 78.2 | 39 | 5 | 56.3 | 56.9 | 65.9 | 66.5 | 70.7 | 72.4 | 71.1 | 72.5 |
| B | 1696 | 78.4 | 79.0 | 17 | 4 | 75.2 | 75.4 | 17.4 | 18.6 | 42.5 | 42.3 | 68.5 | 68.3 |
| C | 63 | 28.6 | 28.6 | 0 | 0 | 87.7 | 87.7 | 16.7 | 16.7 | 71.4 | 71.4 | 61.9 | 61.9 |
| D | 44 | 81.8 | 81.8 | 0 | 0 | 74.0 | 75.8 | 40.9 | 63.6 | 67.4 | 67.4 | 81.4 | 81.4 |
| NA | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By house type

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| apartment | 630 | 26.8 | 34.6 | 14 | 0 | 53.1 | 48.3 | 52.7 | 41.2 | 54.0 | 52.6 | 70.6 | 64.3 |
| duplex | 488 | 90.4 | 91.6 | 2 | 0 | 60.4 | 60.3 | 54.9 | 57.7 | 76.4 | 76.2 | 61.2 | 62.6 |
| flats_per_floor | 559 | 86.2 | 89.8 | 6 | 0 | 61.0 | 60.1 | 44.5 | 48.1 | 43.3 | 43.1 | 76.1 | 74.9 |
| independent | 11061 | 95.3 | 96.1 | 5 | 1 | 74.3 | 76.9 | 64.7 | 91.1 | 93.9 | 94.6 | 93.1 | 94.0 |
| stilt | 570 | 82.5 | 84.9 | 17 | 6 | 63.4 | 63.0 | 48.5 | 49.8 | 60.8 | 61.1 | 86.7 | 86.2 |
| triplex | 484 | 82.4 | 84.9 | 6 | 1 | 62.6 | 62.3 | 45.5 | 46.2 | 71.0 | 71.5 | 54.2 | 56.5 |
| twin | 527 | 60.5 | 61.1 | 6 | 1 | 61.8 | 70.5 | 43.1 | 44.0 | 65.7 | 77.0 | 71.4 | 79.9 |

## By storeys

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 11 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |
| G | 10959 | 94.1 | 94.9 | 4 | 1 | 74.8 | 77.6 | 66.3 | 93.4 | 94.7 | 96.0 | 93.6 | 94.9 |
| G+1 | 1576 | 84.1 | 86.4 | 17 | 3 | 57.9 | 57.7 | 48.0 | 50.9 | 57.3 | 57.5 | 67.6 | 68.2 |
| G+2 | 1077 | 80.5 | 82.9 | 21 | 5 | 61.8 | 61.6 | 47.5 | 48.2 | 60.4 | 60.8 | 67.0 | 67.7 |
| G+3 | 543 | 37.8 | 46.8 | 14 | 0 | 63.6 | 57.3 | 28.3 | 26.2 | 52.8 | 50.9 | 81.6 | 72.7 |
| G+4 | 141 | 68.8 | 68.8 | 0 | 0 | 72.6 | 73.3 | 19.8 | 24.4 | 24.4 | 22.6 | 74.8 | 73.5 |
| G+5 | 9 | 77.8 | 77.8 | 0 | 0 | 73.5 | 74.5 | 0.0 | 0.0 | 11.1 | 11.1 | 72.2 | 72.2 |
| G+6 | 3 | 0.0 | 0.0 | 0 | 0 | – | – | – | – | – | – | – | – |

## By facing

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| - | 16 | 25.0 | 25.0 | 0 | 0 | 82.1 | 82.1 | 0.0 | 0.0 | 50.0 | 50.0 | 100.0 | 100.0 |
| east | 3820 | 89.0 | 90.4 | 13 | 2 | 84.2 | 89.8 | 45.3 | 80.9 | 78.2 | 78.7 | 91.6 | 91.6 |
| north | 3767 | 89.0 | 90.3 | 20 | 5 | 83.4 | 85.1 | 77.9 | 84.4 | 90.9 | 90.7 | 91.6 | 91.7 |
| south | 3401 | 89.7 | 91.1 | 12 | 0 | 59.6 | 59.7 | 0.0 | 0.0 | 81.0 | 81.6 | 81.8 | 82.1 |
| west | 3315 | 90.8 | 92.0 | 11 | 2 | 58.0 | 58.5 | – | – | 90.9 | 92.9 | 85.0 | 87.6 |

## By lift

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| lift | 913 | 71.6 | 73.9 | 24 | 6 | 64.9 | 64.7 | 38.4 | 39.4 | 52.0 | 52.7 | 77.4 | 77.2 |
| no lift | 13406 | 90.7 | 92.0 | 32 | 3 | 72.4 | 74.6 | 63.0 | 85.6 | 87.2 | 87.9 | 88.5 | 89.2 |

## By parking

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| no parking | 12575 | 90.0 | 91.3 | 31 | 2 | 73.4 | 75.7 | 63.9 | 88.0 | 88.9 | 89.5 | 90.6 | 91.2 |
| parking | 1744 | 86.1 | 87.8 | 25 | 7 | 61.1 | 61.3 | 44.8 | 47.2 | 57.0 | 57.8 | 67.1 | 68.5 |

## By basement

| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| basement | 102 | 94.1 | 96.1 | 3 | 1 | 77.2 | 76.6 | 5.2 | 5.1 | 48.5 | 51.0 | 82.8 | 84.0 |
| no basement | 14217 | 89.5 | 90.8 | 53 | 8 | 72.0 | 74.1 | 62.2 | 83.7 | 85.4 | 86.0 | 87.8 | 88.5 |

## Unexpected outcomes in the new run

| Case | Before | After | Category | Reason |
|---|---|---|---|---|
| `A2-DIMX-P-62x23-E-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 62'-0" × 23'-0" footprint, the Dining (7'-10½" clear width at least), the Living Room (9'-10" clear width at least) and the Passage (3'-3½" clear width at least) cannot all be met together in the best arrangement tried. |
| `A2-DIMX-P-69x23-N-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 69'-0" × 23'-0" footprint, the Common Bath (not longer than 3 times its width) and the staircase where the floor below puts it cannot all be met together in any of the 5 best arrangements tried. |
| `A2-DIMX-P-73x28-E-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | TIMEOUT | Solver timeout | no plan within the 300 s job deadline |
| `A2-DIMX-P-76x23-W-STL-G+2-L1-PK11-B0-SB-UNK-VPP-STILT-EMPTY_2BHK_U-LOUNGE2` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 76'-0" × 23'-0" footprint, the Staircase (12'-5½" long at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `A2-DIMX-P-80x24-N-TRI-G+2-L0-PK00-B0-SB-UNK-VPP-3BHK_U-LOUNGE2_U-1BED` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: Try without 'Master Bedroom' on Ground Floor or lower its target size. |
| `B-BSMT-P-30x50-N-IND-G-L0-PK10-BBP-SB-UNK-VB-2BHK` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: Basement: on this 30'-0" × 50'-0" footprint, the Basement Parking (fixed where it is) cannot be met alongside the other rooms in the best arrangement tried. |
| `B-PARK-P-80x25-N-STL-G+1-L1-PK10-B0-SB-UNK-VB-STILT-STORE_2BHK` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 80'-0" × 25'-0" footprint, the Kitchen (5'-11" clear width at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `B-PARK-P-80x25-N-STL-G+1-L1-PK11-B0-SB-UNK-VB-STILT-STORE_2BHK` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: First Floor: on this 80'-0" × 25'-0" footprint, the Kitchen (5'-11" clear width at least) cannot be met alongside the other rooms in any of the 5 best arrangements tried. |
| `B-TWINU-P-60x50-W-TWN-G+1-L0-PK00-B0-SB-UNK-VB-2BHK_U-LOUNGE2-g1-diff` | FAIL | FAIL | Topology enumeration | no plan for a brief expected to fit: Ground Floor: on this 30'-0" × 50'-0" footprint, the Master Bedroom (8'-10½" clear width at least) cannot be met alongside the other rooms in any of the 3 best arrangements tried. |

## Largest Vastu drops (same case)

| Case | Change |
|---|---:|
| `B-VMULTI-P-40x60-W-FPF-G+2-LA-PK10-B0-SB-UNK-VPP-2BHK_1BHK_3BHK` | -35.2 |
| `A2-DIMX-P-72x24-N-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -27.2 |
| `B-VASTU-P-60x40-W-IND-G-L0-PK10-B0-SB-UNK-VPP-3BHK+PSS` | -27.0 |
| `A1-DIM-P-20x41-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -26.0 |
| `B-PW-P-80x60-W-STL-G+1-L1-PKA-B0-SB-UNK-VB-STILT-EMPTY_3BHK-r44` | -25.9 |
| `A1-DIM-P-52x20-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -24.6 |
| `A1-DIM-P-20x40-W-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -24.1 |
| `A1-DIM-P-20x40-N-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -22.5 |
| `A1-DIM-P-20x41-N-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -22.4 |
| `A2-DIMX-P-79x24-W-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -21.0 |
| `A1-DIM-P-30x23-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -21.0 |
| `A2-DIMX-P-51x38-E-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -20.2 |
| `A2-DIMX-P-38x54-N-APT-G+3-U2-LA-PKA-B0-SB-UNK-VPP-2BHK` | -19.0 |
| `A2-DIMX-P-54x33-W-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -18.8 |
| `B-BSMT-P-40x60-E-IND-G+1-L0-PKA-BGS[BSMT-STORE2]-SB-UNK-VB-3BHK_U-LOUNGE2` | -18.5 |
| `A2-DIMX-P-55x36-W-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -18.2 |
| `B-BSMT-P-40x60-E-DUP-G+1-L0-PKA-BGS[BSMT-STORE2]-SB-UNK-VB-3BHK_U-LOUNGE2` | -18.1 |
| `A1-DIM-P-29x25-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -17.5 |
| `B-BSMT-P-40x60-E-TRI-G+2-L0-PKA-BGS[BSMT-STORE2]-SB-UNK-VB-3BHK_U-LOUNGE2_U-1BED` | -17.2 |
| `A2-DIMX-P-46x32-S-TWN-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -14.6 |
| `A2-DIMX-P-45x20-E-DUP-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -14.5 |
| `A2-DIMX-P-57x38-W-IND-G+1-L0-PK10-B0-SB-UNK-VPP-2BHK_U-LOUNGE2` | -14.4 |
| `A1-DIM-P-21x30-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -13.8 |
| `A1-DIM-P-29x30-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -13.1 |
| `A1-DIM-P-20x41-S-IND-G-L0-PK00-B0-SB-UNK-VPP-2BHK` | -12.5 |
