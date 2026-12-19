# Baseline – Vastu and generation upgrade

The baseline is the code on `main` at **`9252bae`** (the last commit of the full test campaign). It was frozen before
any change, in a separate worktree, and every "before" number in this folder comes from running that commit on this
machine. Nothing was run against the hosted Render service.

**Configuration:**
- `LLM_PROVIDER=rules`, in-memory auth, `sqlite:///:memory:`, no MongoDB.
- One generation worker per case and a 300 s job deadline.
- `backend/scripts/upgrade_probe.py` builds every input from the campaign registry
  (`docs/full-test-campaign/raw/test_cases.jsonl`), so no case input was retyped.

**Machine:** 4 CPUs, Linux container, Python 3.13 (backend venv).

## 1. Campaign baseline (from `docs/full-test-campaign`)

| Measure | Value |
|---|---:|
| Registered cases | 14,319 |
| PASS / PARTIAL | 3,138 / 9,679 |
| FAIL / TIMEOUT | 55 / 1 |
| Mean official Vastu score (plans with Vastu on) | 72.01 |
| NE entrance exact, where reachable | 61.4 % |
| SE kitchen exact | 88.5 % |
| SW master bedroom exact | 89.1 % |

### Why the campaign score (72.0) differs from `vastu_bench` (85.2)

The two figures measure different things:
- `scripts/vastu_bench.py` runs 16 hand-picked briefs at **high** strength, with setbacks, on mid-sized plots.
- The campaign mean covers 12,712 plans, including every plot from 20×20 ft and south- and west-facing roads, where a
  north-east road entrance is impossible.

Neither number is wrong. They must not be compared with each other.

## 2. Frozen benchmark cohort (206 cases)

The case list is `evidence/benchmark_cases.txt`; the results are `evidence/benchmark_before.jsonl`.

The cohort has three parts:
- **160 single-storey plots:** 40 per road facing, drawn from the 2,501-plot sweep (2BHK, default campaign profile
  `vastu-planwright-priority`).
- **40 multi-floor cases:** drawn from tiers B and C.
- **6 twin cases.**

| Group | Cases | Plans | Valid | Mean Vastu | Exact anchors / plan | NE entrance / SE kitchen / SW master exact | P50 s | P95 s |
|---|---:|---:|---:|---:|---:|---|---:|---:|
| North, single storey | 40 | 40 | 40 | 86.7 | 2.77 | 85 % / 98 % / 95 % | 3.1 | 5.3 |
| East, single storey | 40 | 40 | 40 | 88.8 | 2.55 | **57 %** / 98 % / 100 % | 3.2 | 4.6 |
| South, single storey | 40 | 40 | 40 | 63.3 | 1.90 | 0 % (unreachable) / 95 % / 95 % | 3.6 | 6.3 |
| West, single storey | 40 | 40 | 40 | 62.0 | 1.93 | 0 % (unreachable) / 98 % / 95 % | 3.5 | 7.8 |
| Multi-floor | 39 | 39 | 39 | 72.6 | 2.13 | 21 % / 21 % / 74 % | 19.1 | 42.5 |
| Twin | 7 | 7 | 7 | 74.5 | 3.43 | 43 % / – / – | 3.8 | 16.1 |

The multi-floor and twin groups hold 46 cases between them (39 + 7), not the 40 + 6 the case list names, because the
grouping places one twin case under "twin". The comparison script is `evidence/compare_benchmark.py`.

## 3. Frozen probe set (40 cases)

These are the campaign's 40 Vastu root-cause probes (`evidence/probes_all.txt`), with results in
`evidence/probe_baseline.jsonl`.

| Exact critical anchors in the selected plan | Probes |
|---|---:|
| 2 | 19 |
| 1 | 19 |
| 0 | 2 |

The total runtime was 170 s.

## 4. Defects reproduced before any change

| ID | Reproduced on `9252bae` |
|---|---|
| F-003 | `B-LP-P-50x40-N-TWN-G+1-L1-*`: no plan (`HABITABLE_NO_WINDOW` ×11 on the party wall). |
| F-004 | 25 wide, shallow multi-storey cases with `NO_FEASIBLE_LAYOUT` (`evidence/f004_cases.txt`). |
| F-005 | `B-PW-P-30x60-S-IND-G-…-VDB-2BHK-r12`: a 0-anchor plan selected while a 2-anchor option was shown. |
| F-006 | API default profile `vastu-common`; the web form sends `vastu-planwright-priority`. |
| F-009 | A JWT-shaped token from the local test server in `raw/api_results.jsonl` and the workbook. |
| F-011 | Apartments with two flats per floor, 64–80 × 40–48 ft, G+3: no plan. |

## 5. Test suites at the baseline

| Suite | Result on `9252bae` |
|---|---|
| Backend `pytest`, frontend lint, typecheck, Vitest and build | Passed in GitHub CI on `9252bae`. |
| Playwright E2E | Passed in GitHub E2E on `9252bae`. |

The full backend suite was not rerun locally on `9252bae`; the GitHub runs above are the baseline evidence.
