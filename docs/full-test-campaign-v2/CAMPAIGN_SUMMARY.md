# Full test campaign – summary

Campaign `FTC-2026-12-21`, engine commit `30d3682cdfa59b363293bc2cdbd8b159714a7cb8`, report generated 2026-12-21 07:50:13 UTC.

**State: COMPLETE.** 14,319 of 14,319 registered cases accounted for (100.0%); 0 NOT_RUN.

## Outcomes

| Status | Cases | % of registered |
|---|---|---|
| PASS | 4,825 | 33.7 |
| PARTIAL | 8,187 | 57.18 |
| FAIL | 8 | 0.06 |
| EXPECTED_INFEASIBLE | 872 | 6.09 |
| EXPECTED_INVALID | 396 | 2.77 |
| NEEDS_CLARIFICATION | 19 | 0.13 |
| TIMEOUT | 1 | 0.01 |
| ERROR | 0 | 0.0 |
| NOT_APPLICABLE | 11 | 0.08 |
| NOT_RUN | 0 | 0.0 |

| Tier | Registered | Run |
|---|---|---|
| A1 | 10,004 | 10,004 |
| A2 | 2,501 | 2,501 |
| B | 1,696 | 1,696 |
| C | 63 | 63 |
| D | 44 | 44 |
| NA | 11 | 11 |

- Dimension registry: 2,501 unique plots (20–80 ft x 20–60 ft); 2,501 have at least one A1 result.
- A1 sweep (independent G, 2BHK, 4 facings, planwright-priority Vastu): 10,004 of 10,004 run; plan found 9,664, expected infeasible 340, unexpected 0.
- Hard validation pass rate over every returned option: 100.0% (46,330 / 46,330).
- Exports (SVG per floor, PDF, DXF, JSON): 100.0% of 13,012 checked cases.
- Generation time (generated cases): mean 9.05 s, median 5.896 s, P95 28.335 s; peak worker memory 255 MB.
- Vastu: mean official score 74.09; anchor satisfaction 85.8%.

## House types

| House type | Registered | Completed | Valid plans | Exp. infeasible | FAIL | TIMEOUT | Valid-plan % | Mean Vastu | Anchor exact % | Avg runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| independent | 11061 | 11050 | 10628 | 390 | 1 | 0 | 96.2 | 76.87 | 93.6 | 6.29 |
| duplex | 488 | 488 | 447 | 39 | 0 | 0 | 91.6 | 60.27 | 66.8 | 24.5 |
| triplex | 484 | 484 | 411 | 70 | 1 | 0 | 84.9 | 62.32 | 60.1 | 32.6 |
| stilt | 570 | 570 | 484 | 78 | 5 | 1 | 84.9 | 62.96 | 67.8 | 33.08 |
| flats_per_floor | 559 | 559 | 502 | 56 | 0 | 0 | 89.8 | 60.14 | 57.7 | 15.29 |
| twin | 527 | 527 | 322 | 95 | 1 | 0 | 61.1 | 70.52 | 65.6 | 9.77 |
| apartment | 630 | 630 | 218 | 144 | 0 | 0 | 34.6 | 48.28 | 56.7 | 2.97 |

## Smallest A1 plot with a plan, per facing

| Facing | Smallest plot with a plan |
|---|---|
| north | 21 x 28 ft (588 sq ft) |
| east | 21 x 28 ft (588 sq ft) |
| south | 29 x 20 ft (580 sq ft) |
| west | 20 x 30 ft (600 sq ft) |

## A1 plan rate by plot area

| Area band (sq ft) | Run | Plan found | % |
|---|---|---|---|
| 400-799 | 692 | 477 | 68.9 |
| 800-1199 | 1536 | 1536 | 100.0 |
| 1200-1599 | 1828 | 1722 | 94.2 |
| 1600-1999 | 1580 | 1561 | 98.8 |
| 2000-2399 | 1272 | 1272 | 100.0 |
| 2400-2799 | 1000 | 1000 | 100.0 |
| 2800-3199 | 800 | 800 | 100.0 |
| 3200-3599 | 564 | 564 | 100.0 |
| 3600-3999 | 396 | 396 | 100.0 |
| 4000-4399 | 240 | 240 | 100.0 |
| 4400-4799 | 92 | 92 | 100.0 |
| 4800-5199 | 4 | 4 | 100.0 |

## API, persistence and frontend


## Files

- `AI_Floor_Plan_Complete_Test_Report.xlsx` (90.9 MB)
- `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`
- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases

## Sheet row counts

| Sheet | Rows |
|---|---|
| Executive Overview | 99 |
| Test Case Register | 14,319 |
| Generation Results | 46,330 |
| Vastu Overview | 45,949 |
| Vastu Rule Details | 490,009 |
| Critical Anchor Analysis | 144,719 |
| Building Features | 108,326 |
| Failure Investigation | 9 |
| Performance | 14,307 |
| Performance by group | 35 |
| House Type Summary | 7 |
| Plot Dimension Heatmap | 305 |
| Skipped and Inapplicable | 12 |
| API and Persistence | 0 |
| Frontend E2E | 0 |
| Vastu Probe Evidence | 0 |

## Compared with the previous campaign

The previous campaign, `FTC-2026-12-18`, ran on engine `de8359a`. Its results are in `docs/full-test-campaign/`. This
campaign used the same registry of 14,319 cases, the same harness and the same local setup (rules provider, in-memory
auth, no database, no network). It ran on engine `30d3682` (branch `product-fixes-2`). Every case ran in both
campaigns. The full case-by-case comparison is in `COMPARISON_WITH_PREVIOUS_CAMPAIGN.md`.

| Measure (all 14,319 cases) | Before | After |
|---|---:|---:|
| Valid plans (PASS + PARTIAL) | 12,817 | 13,012 (+195; none lost) |
| PASS (every target met) | 3,138 | 4,825 |
| Unexpected outcomes (FAIL + ERROR + TIMEOUT) | 56 | 9 |
| Mean official Vastu score | 72.0 | 74.1 |
| North-east main door, exact where reachable | 61.4% | 82.5% |
| P50 / P95 time per valid plan | 4.4 s / 34.3 s | 6.0 s / 28.6 s |
| Total CPU time | 40.1 h | 36.6 h |

## Harness corrections made during this campaign

Seven cases failed because of mistakes in the test harness, not in the engine. Each was proved wrong against the
engine's own documented rule, corrected, and its case re-run:

| Cases | Harness mistake | Correction |
|---|---|---|
| 3 × `B-LP-P-50x40-N-TWN-G+1-L1-…` | `lift_alignment` grouped lifts by the floor-prefixed id. A twin's two homes, each with its own lift (`a_f0_lift1`, `b_f0_lift1`), were compared with each other | Lifts are grouped per home across floors (`coverage_metrics.py`). All three now PARTIAL |
| 2 × `B-TWINU-…-share60` | The expected outcome assumed an even split. Home B has 40% of the frontage, so 14 or 16 ft, below `MIN_TWIN_HOME_WIDTH_MM` (16.4 ft) | The expectation uses each home's own share. Now EXPECTED_INVALID with the engine's message |
| `B-SETBK-…-leaves-narrow` | The expected outcome read the named setback preset (5 ft sides), not the patched brief (9 ft sides). That brief leaves a 12 ft footprint, below `MIN_FOOTPRINT_SIDE_MM` (13.1 ft) | The expectation reads the brief's setbacks. Now EXPECTED_INVALID |
| `B-INTER-…-master+att` | The brief asked for two storeys but listed rooms only for the ground floor, so the engine rightly asked "Which rooms do you want on the First Floor?" | The brief now lists the first floor. Now PARTIAL |

The harness also accepts a main door on a recorded side walkway (`Entrance.via == "side_path"`, F-016). No registry
case asks for the walkway, so no campaign result changed. Only the side-walkway sample uses it.

## Open engine gaps (9 cases, all failing in the previous campaign too)

| Cases | What happens | Category |
|---|---|---|
| `B-PARK-P-80x25-N-STL-G+1-L1-PK10/PK11-…` (2) | Stilt G+1 with a lift on an 80 × 25 ft plot: no first-floor arrangement fits the kitchen with the lift core | Wide, shallow plot with a lift (F-004 family) |
| `A2-DIMX-…-STL-G+2-L1-PK11-…` at 62×23, 69×23, 76×23 (3) and 73×28 (TIMEOUT) | Stilt G+2 with a lift on a plot 23–28 ft deep: the first floor finds no arrangement, or the search reaches the 300 s deadline | Same family |
| `A2-DIMX-P-80x24-N-TRI-G+2-…` | Triplex on an 80 × 24 ft plot: no ground-floor arrangement holds the master bedroom with the staircase | Same family |
| `B-TWINU-P-60x50-W-TWN-G+1-…-g1-diff` | Twin with different two-storey homes on a west road: home A's 30 ft share finds no ground floor | Twin of different homes, multi-storey |
| `B-BSMT-P-30x50-N-IND-G-L0-PK10-BBP-…` | Parking basement under a single-storey house: the fixed basement parking does not fit with the ramp and stair | Basement parking |

Every one returns an explained "no plan" (the reason is in the table). None crashes, and none returns an invalid plan.

