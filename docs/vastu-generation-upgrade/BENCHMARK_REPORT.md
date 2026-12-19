# Benchmark report – before and after the Vastu and generation upgrade

**Runs compared:**
- **Before:** commit `9252bae`.
- **After:** the final code on branch `vastu-generation-upgrade` (`084855f`).

**Conditions, identical for both:** the same inputs from the campaign registry, this machine, the rules provider,
in-memory auth and database, one worker per case and a 300 s job deadline.

**Sources:** every number comes from the JSONL files in `evidence/`, via `evidence/compare_benchmark.py` and
`evidence/build_workbook.py`. The workbook is `AI_Floor_Plan_Vastu_Upgrade_Results.xlsx`; its secret scan was clean.

## 1. Frozen 206-case cohort

| Group | Cases | Valid plans before → after | Mean Vastu | Exact anchors per plan | NE entrance / SE kitchen / SW master exact, before → after | P50 s | P95 s |
|---|---:|---|---|---|---|---|---|
| North, 1 storey | 40 | 40 → 40 | 86.7 → 88.0 | 2.77 → 2.85 | 85/98/95 % → 90/98/98 % | 3.1 → 4.7 | 5.3 → 7.7 |
| East, 1 storey | 40 | 40 → 40 | 88.8 → **94.9** | 2.55 → **2.98** | **57**/98/100 % → **100**/98/100 % | 3.2 → 4.7 | 4.6 → 6.2 |
| South, 1 storey | 40 | 40 → 40 | 63.3 → 63.5 | 1.90 → 1.90 | 0/95/95 % → 0/95/95 % | 3.6 → 4.8 | 6.3 → 8.0 |
| West, 1 storey | 40 | 40 → 40 | 62.0 → 61.8 | 1.93 → 1.98 | 0/98/95 % → 0/98/100 % | 3.5 → 5.0 | 7.8 → 10.4 |
| Multi-floor | 39 | 39 → 39 | 72.6 → 73.4 | 2.13 → 2.13 | 21/21/74 % → 21/21/74 % | 19.1 → 18.4 | 42.5 → 42.2 |
| Twin | 7 | 7 → 7 | 74.5 → 80.9 | 3.43 → 4.71* | 43 % entrance → 43 % | 3.8 → 4.2 | 16.1 → 15.9 |

**Overall: 27 cases gained exact anchors and none lost any.** Every plan, before and after, passed the independent
validator.

\* **The twin counts are not like for like.** Each home's entrance is now graded in that home's own frame (F-007), so
a twin has 6 critical anchors instead of 5. The higher mean reflects that change in definition as well as better
placement.

## 2. The plan's release targets (§18)

| Target | Result |
|---|---|
| 1. Every returned option passes the validator | **Met** on all benchmark, probe and F-004 runs. |
| 2. No regression in kitchen/master exact rates | **Met.** Kitchen is unchanged; master is equal or better on every facing. |
| 3. East-facing exact NE entrance ≥ 70 % | **Met: 100 %** (57 % on this cohort before; 45.3 % in the campaign). North rose from 85 % to 90 %. |
| 4. Never claim an exact NE door on single-road south/west plots | **Met:** all 80 are `infeasible`. New measure: good-pada doors on west plots went from 28 to 34 of 40, and stayed at 40 of 40 on south plots. |
| 5. Category-B probes discoverable; Category-E fixed | **Met for single-storey probes.** 29×30 N, 30×27 E and 42×50 E reach 3 exact anchors, each covered by a test. Category E is fixed under the default profile and recorded under legacy profiles. |
| 6. South/west matched-cohort improvement | **Partial.** The west master bedroom went from 95 % to 100 %, and frontage padas improved. The kitchen is unchanged. |
| 7. Multi-floor kitchen exact ≥ 85 % | **Not met: 21 %, unchanged.** Phase 4 (group placement) and the multi-storey anchor family are pending (F-013). |
| 8. P95 runtime increase ≤ 15 % | **Not met for single-storey plans:** +27 % to +45 %, about +1.5 to +2.6 s per plan. Multi-floor is unchanged. |
| 9. No false infeasibility on F-004 cases | **Partial:** 17 of 25 fixed; see § 4. |
| 10. Twin: both homes on every level | **Met** on the cases measured. A test checks that every twin option has both homes on every floor. |
| 11. No false certainty | **Met.** Unresolved cases stay reported as infeasible, with evidence. |

## 3. 40 Vastu probes

Before: `evidence/probe_baseline.jsonl`. After: `evidence/probe_final.jsonl`.

| Exact critical anchors | Before | After |
|---|---:|---:|
| 3 | 0 | **8** |
| 2 | 19 | 13 |
| 1 | 19 | 17 |
| 0 | 2 | 2 |

- **10 probes improved and none got worse.** All 40 plans are valid.
- **Runtime:** 170 s → 196 s in total.
- **Mid-upgrade comparison:** before F-013 narrowed the family to one storey, 16 probes improved. The 6 multi-storey
  gains were given up with it. Of the cases measured, two lost all their exact anchors and one gained.

## 4. F-004 – wide, shallow multi-storey plots

The results are in `evidence/f004_final.jsonl`; the 25 cases are listed in `evidence/f004_cases.txt`.

| Outcome | Cases |
|---|---:|
| Plans now, all valid | **17** |
| Still no plan | 8 |

**The 8 still without a plan:**

| Case | Why |
|---|---|
| 30×50 basement triplex | Not wide and shallow, so the wider search does not apply. |
| 60×40 one flat per floor, G+2 | Not wide and shallow, so the wider search does not apply. |
| 73×23 independent G+1; 75×23, 76×26 and 68×23 triplexes; 75×27 and 73×28 stilts | The wider search runs and still finds no layout in the time left. |

The six wide, shallow cases now take about 300 s (the whole job deadline) to report `NO_FEASIBLE_LAYOUT`, against
105–254 s in the campaign. The two other cases take 73–76 s, as before.

**10 controls (wide, shallow plots that already planned):**
- Vastu scores and exact anchors are identical.
- Total runtime is 522 s against 555 s before.

## 5. What was not benchmarked

- **The full 14,319-case campaign was not rerun on this branch.** It took about 13 hours on this machine. The figures
  above cover the frozen cohort, the probes and the F-004 cases, not the whole sweep.
- **Memory was not measured** in these runs. The backend suite's resident-memory checks pass.
- **Apartments with two flats per floor (F-011)** were not changed, so they were not benchmarked again.
