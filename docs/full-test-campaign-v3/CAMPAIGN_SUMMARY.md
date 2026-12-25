# Full test campaign – summary

Campaign `FTC-2026-12-24`, engine commit `a85bea7b4330b366f700fbe6ba986e42fcb5b5d5`, report generated 2026-12-25 05:19:11 UTC.

**State: COMPLETE.** 14,319 of 14,319 registered cases accounted for (100.0%); 0 NOT_RUN.

## Outcomes

| Status | Cases | % of registered |
|---|---|---|
| PASS | 4,837 | 33.78 |
| PARTIAL | 8,175 | 57.09 |
| FAIL | 6 | 0.04 |
| EXPECTED_INFEASIBLE | 871 | 6.08 |
| EXPECTED_INVALID | 396 | 2.77 |
| NEEDS_CLARIFICATION | 19 | 0.13 |
| TIMEOUT | 4 | 0.03 |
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
- Hard validation pass rate over every returned option: 100.0% (46,357 / 46,357).
- Exports (SVG per floor, PDF, DXF, JSON): 100.0% of 13,012 checked cases.
- Generation time (generated cases): mean 13.21 s, median 9.909 s, P95 35.079 s; peak worker memory 280 MB.
- Vastu: mean official score 74.95; anchor satisfaction 86.0%.

## House types

| House type | Registered | Completed | Valid plans | Exp. infeasible | FAIL | TIMEOUT | Valid-plan % | Mean Vastu | Anchor exact % | Avg runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| independent | 11061 | 11050 | 10629 | 390 | 0 | 0 | 96.2 | 77.77 | 93.7 | 10.17 |
| duplex | 488 | 488 | 447 | 39 | 0 | 0 | 91.6 | 61.45 | 66.9 | 29.99 |
| triplex | 484 | 484 | 410 | 70 | 1 | 1 | 84.7 | 63.6 | 61.0 | 42.05 |
| stilt | 570 | 570 | 483 | 77 | 5 | 3 | 84.7 | 63.58 | 67.9 | 41.65 |
| flats_per_floor | 559 | 559 | 502 | 56 | 0 | 0 | 89.8 | 60.6 | 58.8 | 19.95 |
| twin | 527 | 527 | 323 | 95 | 0 | 0 | 61.3 | 70.8 | 65.9 | 11.46 |
| apartment | 630 | 630 | 218 | 144 | 0 | 0 | 34.6 | 48.59 | 56.8 | 3.62 |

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

- `AI_Floor_Plan_Complete_Test_Report.xlsx` (91.1 MB)
- `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`
- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases

## Sheet row counts

| Sheet | Rows |
|---|---|
| Executive Overview | 99 |
| Test Case Register | 14,319 |
| Generation Results | 46,357 |
| Vastu Overview | 45,989 |
| Vastu Rule Details | 490,463 |
| Critical Anchor Analysis | 144,829 |
| Building Features | 108,329 |
| Failure Investigation | 10 |
| Performance | 14,319 |
| Performance by group | 35 |
| House Type Summary | 7 |
| Plot Dimension Heatmap | 305 |
| Skipped and Inapplicable | 15 |
| API and Persistence | 0 |
| Frontend E2E | 0 |
| Vastu Probe Evidence | 0 |


