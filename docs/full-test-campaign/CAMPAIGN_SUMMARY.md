# Full test campaign – summary

Campaign `FTC-2026-12-18`, engine commit `de8359a2ccd9223446654180a725a6082a2c510c`, report generated 2026-12-19 08:25:03 UTC.

**State: COMPLETE.** 14,319 of 14,319 registered cases accounted for (100.0%); 0 NOT_RUN.

## Outcomes

| Status | Cases | % of registered |
|---|---|---|
| PASS | 3,138 | 21.91 |
| PARTIAL | 9,679 | 67.6 |
| FAIL | 55 | 0.38 |
| EXPECTED_INFEASIBLE | 1,023 | 7.14 |
| EXPECTED_INVALID | 393 | 2.74 |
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
- A1 sweep (independent G, 2BHK, 4 facings, planwright-priority Vastu): 10,004 of 10,004 run; plan found 9,580, expected infeasible 424, unexpected 0.
- Hard validation pass rate over every returned option: 100.0% (38,429 / 38,430).
- Exports (SVG per floor, PDF, DXF, JSON): 100.0% of 12,818 checked cases.
- Generation time (generated cases): mean 9.1 s, median 4.206 s, P95 33.922 s; peak worker memory 252 MB.
- Vastu: mean official score 72.01; anchor satisfaction 81.6%.

## House types

| House type | Registered | Completed | Valid plans | Exp. infeasible | FAIL | TIMEOUT | Valid-plan % | Mean Vastu | Anchor exact % | Avg runtime s |
|---|---|---|---|---|---|---|---|---|---|---|
| independent | 11061 | 11050 | 10537 | 478 | 5 | 0 | 95.4 | 74.3 | 87.6 | 6.0 |
| duplex | 488 | 488 | 441 | 43 | 2 | 0 | 90.4 | 60.43 | 65.7 | 34.73 |
| triplex | 484 | 484 | 399 | 77 | 5 | 1 | 82.4 | 62.56 | 58.8 | 38.46 |
| stilt | 570 | 570 | 470 | 81 | 17 | 0 | 82.5 | 63.36 | 67.5 | 41.22 |
| flats_per_floor | 559 | 559 | 482 | 70 | 6 | 0 | 86.2 | 61.02 | 58.0 | 22.25 |
| twin | 527 | 527 | 319 | 95 | 6 | 0 | 60.5 | 61.77 | 65.3 | 8.43 |
| apartment | 630 | 630 | 169 | 179 | 14 | 0 | 26.8 | 53.11 | 61.3 | 3.57 |

## Smallest A1 plot with a plan, per facing

| Facing | Smallest plot with a plan |
|---|---|
| north | 20 x 30 ft (600 sq ft) |
| east | 20 x 30 ft (600 sq ft) |
| south | 20 x 30 ft (600 sq ft) |
| west | 20 x 30 ft (600 sq ft) |

## A1 plan rate by plot area

| Area band (sq ft) | Run | Plan found | % |
|---|---|---|---|
| 400-799 | 692 | 440 | 63.6 |
| 800-1199 | 1536 | 1528 | 99.5 |
| 1200-1599 | 1828 | 1684 | 92.1 |
| 1600-1999 | 1580 | 1560 | 98.7 |
| 2000-2399 | 1272 | 1272 | 100.0 |
| 2400-2799 | 1000 | 1000 | 100.0 |
| 2800-3199 | 800 | 800 | 100.0 |
| 3200-3599 | 564 | 564 | 100.0 |
| 3600-3999 | 396 | 396 | 100.0 |
| 4000-4399 | 240 | 240 | 100.0 |
| 4400-4799 | 92 | 92 | 100.0 |
| 4800-5199 | 4 | 4 | 100.0 |

## API, persistence and frontend

- In-process API checks: 107 of 107 passed (details: workbook sheet *API and Persistence*).
- Frontend E2E: Local Playwright (Chromium, LLM_PROVIDER=rules, AUTH_STORE=memory, local backend + vite). Run 1: 13 passed, 1 failed (twin journey: real defect F-001), 2 skipped as a consequence. After the fix: journeys E, F, G passed. Every one of the 16 tests has passed on the final code; viewports covered by workspace-ui.spec: 1920, 1440, 1280, 1024, 768, 390 px.

## Files

- `AI_Floor_Plan_Complete_Test_Report.xlsx` (78.1 MB)
- `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`
- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases

## Sheet row counts

| Sheet | Rows |
|---|---|
| Executive Overview | 106 |
| Test Case Register | 14,319 |
| Generation Results | 38,430 |
| Vastu Overview | 38,066 |
| Vastu Rule Details | 412,219 |
| Critical Anchor Analysis | 119,898 |
| Building Features | 106,540 |
| Failure Investigation | 56 |
| Performance | 14,298 |
| Performance by group | 35 |
| House Type Summary | 7 |
| Plot Dimension Heatmap | 305 |
| Skipped and Inapplicable | 12 |
| API and Persistence | 107 |
| Frontend E2E | 20 |
| Vastu Probe Evidence | 40 |

## Defects found by the campaign

| ID | Severity | What | Evidence | Root cause | Status |
|---|---|---|---|---|---|
| F-001 | High | A twin house with **different** homes: the job is marked *failed / INTERNAL_ERROR* although its plans were saved | Local E2E journey E; through the API the job failed while the generator alone returned 4 candidates | `services/jobs.py` logged `outcome.stats["floors"]`; a twin of different homes keeps its stats under `"twin"`, so a `KeyError` went to the generic handler after the job was saved (category: API/job handling) | **Fixed** in `1dd6f15`, with a regression test in `test_twin_units.py`. GitHub CI and E2E green on `51ef54d` |
| F-002 | Medium | Basement parking below ground: on some options the **ground floor loses its car lift** (`FloorPlan.car_lift = None`) while the basement keeps it, so the 2D/3D drawings and exports of that floor omit the car lift | `B-INTER-P-40x60-E-IND-G+1-…-basement+lift+carlift`: Option A has `car_lift` on level -1 only; Options B and C have it on both | `LayoutGenerator._strip_merged` rebuilds a floor with `build_floor` when it merges a strip passage into the living room; the rebuilt `FloorPlan` drops `car_lift` (category: Floor stacking / Rendering). The validator does not check that the car lift is the same on both floors | **Fixed** after the measurement run: `_strip_merged` keeps `car_lift`; the validator now refuses a plan whose car lift differs between level -1 and the ground floor (`CAR_LIFT_MISALIGNED`). Regression tests in `test_campaign_regressions.py` |
| F-003 | Medium | Twin with **identical** homes, G+1 with a lift, 50x40 ft north: **no plan and no explanation** | `B-LP-P-50x40-N-TWN-G+1-L1-PKA-…`, `…-PK10-…`. Half plans are found (2), but every joined twin fails validation: `HABITABLE_NO_WINDOW` (bedrooms), `OPENING_INVALID` (a window on the party wall) | (a) The half plan is sized with windows on the side that becomes the party wall (category: Door/opening connectivity). (b) `_twin` returns `None if out else half.infeasibility`, and the half search succeeded, so the failure carries **no infeasibility report** (category: Final validation / API explanation) | (b) **Fixed**: the job now returns an explained NO_FEASIBLE_LAYOUT naming the window clash (regression test). (a) Open, as a recommendation: plan the half with the party-wall side closed, as the different-homes path does |
| F-004 | Medium | **False infeasibility** on some multi-floor shapes: the engine reports NO_FEASIBLE_LAYOUT, but a 4x wider search (960 layout trees, higher early-stop limits) finds a valid plan | `B-BSMT-P-30x50-N-TRI-G+2-L1-PKA-BGS[BSMT-STORE2]-…` (prune reason: "staircase cannot sit in its fixed position"), `B-PW-P-80x30-N-DUP-G+1-L1-PK11-…-r27` (prune reason: "Staircase cannot be reached in this arrangement") | The default budget (240 layout trees, early stop at 120 valid multi-floor ground layouts) prunes or never reaches the stair-compatible arrangements on these shapes: wide-shallow (80x30) and a ground-level basement under a triplex (category: Candidate pruning / Search budget) | Open: report as a recommendation (stair-position-aware ordering of the topology enumeration), not changed during measurement |

## Harness faults found and corrected (not engine defects)

1. **Second staircase:** a G+5 building has two staircases per floor. The stair-alignment check compared single
   rectangles; it now compares each floor's set of stairwells.
2. **Stair-inside fallback:** on a tight plot the generator moves the staircase inside the home and drops the stair
   core's lobby, saying so in the plan's notes. `required_rooms` now accepts that documented fallback.
3. **Parking's outside walls:** parking is an open room type with no recorded `exterior_sides`. Road access is now
   measured on the footprint.
4. **Basement at ground level:** the engine plans it as a stilt house, so the home moves up one storey
   (`services/requirements.basement_at_ground`). `floor_count` now expects that extra floor.
5. **Stale edit (API):** an edit on an old version is applied unless the request sets `expect_latest`. The API check
   now sets it.

Cases judged by an older harness were re-run (`--rerun-stale`, `--rerun-ids`). The reports use each case's last run.

## Script defect (outside the engine)

- `scripts/scenario_matrix.py` crashes at its end when `backend/docs/` does not exist, because it does not create
  the folder.
- The existing matrix expects two briefs to fail that the engine now plans. Both are stale expectations.

## The 56 unexpected outcomes (55 FAIL, 1 TIMEOUT), investigated one by one

Every one was re-run alone on the final code, then with a 4x wider search (960 layout trees, higher early-stop
limits) and with free placement (`scripts.coverage_investigate failures`; evidence in `evidence/investigation.jsonl`,
inputs in `evidence/reproduction_cases/`).

| Root cause | Cases | What the evidence shows | Verdict |
|---|---:|---|---|
| Candidate pruning | 24 | wide, shallow plots (56–80 ft wide, 23–31 ft deep): stilt G+2, flats per floor, duplex, triplex. The engine says NO_FEASIBLE_LAYOUT; the 4x wider search finds a valid plan. The top prune reasons are "staircase cannot sit in its fixed position" and "staircase cannot be reached" | **Engine defect F-004 (false infeasibility).** Not fixed during measurement; recommendation: order the topology enumeration by stair position on wide-shallow footprints so the stair-compatible trees come within the default budget |
| Topology enumeration | 15 | 14 apartments with 2 flats per floor, G+3 on 64–80 x 40–48 ft ("Choose fewer flats per floor"), and an 80x24 triplex. No plan even with the wider search and free placement | **Undetermined: engine limit or optimistic expectation.** The campaign's expectation model said the flats fit by area. The engine's own slot model says they do not, and no wider search disagrees. Reported as a capacity-estimate gap, not as a proven defect |
| Staircase placement | 6 | stilt G+1/G+2 on 62–80 x 23–25 ft. No plan with any search | **Genuine: a 23–25 ft deep stilt floor cannot fit the stair beside the parking.** The expectation was optimistic. The engine's explanation is correct |
| Final validation | 3 | F-003, identical twin 50x40 G+1 with a lift | (b) **fixed** (an explained failure); (a) open |
| Test expectation (engine correct) | 4 | two twins with a 60/40 split give a home under 16.4 ft (rejected correctly); a G+1 brief with rooms for one floor only (clarification asked correctly); setbacks leaving 12 ft (rejected correctly) | **Not engine defects:** the campaign's own briefs or expectations were wrong |
| Basement conflict | 1 | 40x60 G+1 basement + lift + car lift | **F-002, fixed** (car lift lost on the ground floor) |
| Floor stacking / parking / room dimension | 3 | 30x50 ground-level store basement under a stilt G+2; 30x50 basement parking; 60x50 twin G+1 of different homes. No plan with any search | **Genuine or capacity limit**; the engine explains each |
| Solver timeout | 1 | 76x26 triplex G+2: no answer within the 300 s job deadline | **Performance defect on wide-shallow multi-floor plans** (same family as F-004) |

