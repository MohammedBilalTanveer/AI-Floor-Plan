# Full test campaign – summary

Campaign `FTC-2026-12-30`, engine commit `a52ab05`, report generated 2026-12-31 08:07:21 UTC.

**State: COMPLETE.** 14,319 of 14,319 registered cases accounted for (100.0%); 0 NOT_RUN.

## Outcomes

| Status | Cases | % of registered |
|---|---|---|
| PASS | 7,473 | 52.19 |
| PARTIAL | 5,556 | 38.8 |
| FAIL | 0 | 0.0 |
| EXPECTED_INFEASIBLE | 863 | 6.03 |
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
- A1 sweep (independent G, 2BHK, 4 facings, planwright-priority Vastu): 10,004 of 10,004 run; plan found 9,663, expected infeasible 341, unexpected 0.
- Hard validation pass rate over every returned option: 100.0% (47,949 / 47,949).
- Exports (SVG per floor, PDF, DXF, JSON): 100.0% of 13,029 checked cases.
- Generation time (generated cases): mean 15.84 s, median 9.196 s, P95 54.251 s; peak worker memory 277 MB.
- Vastu: mean official score 84.05; anchor satisfaction 87.3%.

## House types

| House type | Registered | Completed | Valid plans | Exp. infeasible | FAIL | TIMEOUT | Valid-plan % | Mean Vastu | Anchor exact % | Avg runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| independent | 11061 | 11050 | 10627 | 392 | 0 | 0 | 96.2 | 87.67 | 94.5 | 10.36 |
| duplex | 488 | 488 | 446 | 40 | 0 | 0 | 91.4 | 73.03 | 77.7 | 50.24 |
| triplex | 484 | 484 | 411 | 70 | 0 | 1 | 84.9 | 74.52 | 79.2 | 61.46 |
| stilt | 570 | 570 | 503 | 65 | 0 | 0 | 88.2 | 65.62 | 57.3 | 50.87 |
| flats_per_floor | 559 | 559 | 501 | 57 | 0 | 0 | 89.6 | 63.14 | 56.0 | 27.46 |
| twin | 527 | 527 | 323 | 95 | 0 | 0 | 61.3 | 72.83 | 61.8 | 12.24 |
| apartment | 630 | 630 | 218 | 144 | 0 | 0 | 34.6 | 52.0 | 61.8 | 3.86 |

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
| 1200-1599 | 1828 | 1721 | 94.1 |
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

- `AI_Floor_Plan_Complete_Test_Report.xlsx` (94.5 MB)
- `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`
- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases

## Sheet row counts

| Sheet | Rows |
|---|---|
| Executive Overview | 98 |
| Test Case Register | 14,319 |
| Generation Results | 47,949 |
| Vastu Overview | 47,575 |
| Vastu Rule Details | 512,251 |
| Critical Anchor Analysis | 149,828 |
| Building Features | 108,458 |
| Failure Investigation | 1 |
| Performance | 14,277 |
| Performance by group | 35 |
| House Type Summary | 7 |
| Plot Dimension Heatmap | 305 |
| Skipped and Inapplicable | 12 |
| API and Persistence | 0 |
| Frontend E2E | 0 |
| Vastu Probe Evidence | 0 |


