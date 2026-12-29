# Full test campaign – summary

Campaign `FTC-2026-12-27`, engine commit `5d14728`, report generated 2026-12-28 06:13:03 UTC.

**State: COMPLETE.** 14,319 of 14,319 registered cases accounted for (100.0%); 0 NOT_RUN.

## Outcomes

| Status | Cases | % of registered |
|---|---|---|
| PASS | 4,853 | 33.89 |
| PARTIAL | 8,182 | 57.14 |
| FAIL | 0 | 0.0 |
| EXPECTED_INFEASIBLE | 856 | 5.98 |
| EXPECTED_INVALID | 396 | 2.77 |
| NEEDS_CLARIFICATION | 19 | 0.13 |
| TIMEOUT | 2 | 0.01 |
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
- Hard validation pass rate over every returned option: 100.0% (47,276 / 47,276).
- Exports (SVG per floor, PDF, DXF, JSON): 100.0% of 13,035 checked cases.
- Generation time (generated cases): mean 13.35 s, median 7.43 s, P95 47.89 s; peak worker memory 275 MB.
- Vastu: mean official score 75.55; anchor satisfaction 87.1%.

## House types

| House type | Registered | Completed | Valid plans | Exp. infeasible | FAIL | TIMEOUT | Valid-plan % | Mean Vastu | Anchor exact % | Avg runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| independent | 11061 | 11050 | 10629 | 390 | 0 | 0 | 96.2 | 77.86 | 93.8 | 8.41 |
| duplex | 488 | 488 | 447 | 39 | 0 | 0 | 91.6 | 65.3 | 73.0 | 36.68 |
| triplex | 484 | 484 | 413 | 69 | 0 | 0 | 85.3 | 70.01 | 75.1 | 55.47 |
| stilt | 570 | 570 | 503 | 63 | 0 | 2 | 88.2 | 64.54 | 65.6 | 38.65 |
| flats_per_floor | 559 | 559 | 502 | 56 | 0 | 0 | 89.8 | 64.75 | 65.5 | 36.36 |
| twin | 527 | 527 | 323 | 95 | 0 | 0 | 61.3 | 71.02 | 66.2 | 10.85 |
| apartment | 630 | 630 | 218 | 144 | 0 | 0 | 34.6 | 48.97 | 57.1 | 3.38 |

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

- `AI_Floor_Plan_Complete_Test_Report.xlsx` (93.6 MB)
- `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`
- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases

## Sheet row counts

| Sheet | Rows |
|---|---|
| Executive Overview | 98 |
| Test Case Register | 14,319 |
| Generation Results | 47,276 |
| Vastu Overview | 46,890 |
| Vastu Rule Details | 505,348 |
| Critical Anchor Analysis | 148,084 |
| Building Features | 108,536 |
| Failure Investigation | 2 |
| Performance | 14,319 |
| Performance by group | 35 |
| House Type Summary | 7 |
| Plot Dimension Heatmap | 305 |
| Skipped and Inapplicable | 13 |
| API and Persistence | 0 |
| Frontend E2E | 0 |
| Vastu Probe Evidence | 0 |


