# Baseline (before any campaign change)

Every result below was actually executed in this campaign's container on 2026-12-18 (UTC). Nothing is copied from
earlier documentation. The engine was **not** modified for these runs. The only change before the E2E rerun was a
test-timeout change in `frontend/e2e/workspace-ui.spec.ts` (see E2E).

## Environment

| Item | Value |
|---|---|
| Repository | MohammedBilalTanveer/AI-Floor-Plan, branch `main` |
| Baseline commit | `de8359a2ccd9223446654180a725a6082a2c510c` (3D: stilt parking walls and gate) |
| Python | 3.13.18 (local venv from `requirements.lock` + `-e .[dev]`; CI uses 3.12) |
| Node | v22.23.5; `npm ci` added 453 packages in 60 s |
| OS | Linux 6.18.44 x86_64, glibc 2.39 (isolated cloud container) |
| CPU / RAM | Intel Xeon @ 2.30 GHz, 4 vCPU / 15.7 GB (14.8 GB available) |
| Services | none external: `LLM_PROVIDER=rules`, `AUTH_STORE=memory`, temporary SQLite; no MongoDB, no PostgreSQL, no OpenAI, no Ollama. The production Render service was never contacted. |

## Backend unit and integration tests

`python -m pytest -o addopts= -q`, split into 2 shards run side by side (CI's own way of splitting, 2 shards instead of 4):

| Shard | Result | Wall time |
|---|---|---|
| 1 | 337 passed, 6 skipped | 1,223.7 s |
| 2 | 342 passed | 1,312.3 s |
| **Total** | **679 passed, 6 skipped, 0 failed (685 tests)** | about 22 min |

## Existing scenario matrix

`python -m scripts.scenario_matrix --procs 1` ran **126 scenarios in 1,426 s** of generation time (the slowest
took 91.4 s):

| Outcome | Count |
|---|---|
| works, as expected | 98 |
| fails (NO_FEASIBLE_LAYOUT), as expected | 7 |
| clarify, as expected | 11 |
| invalid, as expected | 8 |
| **unexpected (`!!`)** | **2** |

Both unexpected results are expectations that have fallen behind: the engine now *plans* two briefs that the
matrix still expects to fail. These are "G, 20x30 ft east, 2BHK" (2 options, score 86) and "REPORTED: lift +
basement parking below, 30x42 ft north" (2 options, score 80). Neither is a defect.

The script then stopped with `FileNotFoundError` while writing its Markdown summary to `backend/docs/scenario-matrix.md`.
`docs/` is gitignored, and this fresh checkout has no `backend/docs/` folder. This is a script defect (it does not
create the folder), not an engine one. All 126 results had been printed by then; the log is in
`evidence/baseline_scenario_matrix.log`.

## Vastu benchmark

`python -m scripts.vastu_bench --procs 1` ran 16 runs (4 briefs x 4 facings) in 182 s. **Mean score 85.2, 8 strict
breaks, 52 misses.** West-facing plots score lowest (30x40 2BHK west: 59.6 with 1 break, against 91–100 on the other
facings). The full output is in `evidence/baseline_vastu_bench.json`.

## Frontend

| Command | Result | Time |
|---|---|---|
| `npm run lint` | clean (0 problems) | 18 s |
| `npm test` (Vitest) | **36 files, 273 passed, 1 skipped (274)** | 34 s |
| `npm run build` | built (2,439 modules) | 28 s |

## End-to-end (Playwright, local)

On GitHub, the E2E run for the baseline commit failed. "desktop 1920" timed out twice at
`workspace-ui.spec.ts:61` (45 s picture-decode wait, 2.6 and 3.2 min). "sign-up → export" passed on retry (flaky).
CI's tally was 7 passed, 1 failed, 1 flaky. The wait was raised to 180 s, a test-only change.

The first local run could not start at all: Playwright 1.49's pinned headless shell is not installed in this
container. A local-only config pointing at the pre-installed Chromium was used and was not committed.

Local run 1, on the baseline engine with the timeout change, 16 tests, 2 workers, 4.8 min:

- **13 passed**: the 9 existing tests (AI-Vastu guided flow, create → generate → export, Advanced form, and the
  workspace at 1920 / 1440 / 1280 / 1024 / 768 / 390 px) plus campaign journeys B, C (lift + parking), C (no lift,
  no parking) and D (stilt).
- **1 failed: campaign journey E, twin homes 2BHK + 1BHK.** The job ended `INTERNAL_ERROR`. This was a **real
  defect** (F-001, below).
- **2 skipped** (journeys F and G): Playwright skips the rest of the file after a failure.

## Defect found while establishing the baseline

**F-001: a twin house with different homes ends as INTERNAL_ERROR.**

- **What happens:** `services/jobs.py` logged `outcome.stats["floors"]` after saving the plans and marking the job
  completed. Twin homes with different programs keep their statistics under `"twin"` only, so the `KeyError` sent
  the job to its generic handler. The handler overwrote the job as *failed / INTERNAL_ERROR* although its plans
  were saved.
- **Reproduction:** the generator on its own returns 4 valid candidates. Through the job API the job fails.
- **Fix:** commit `1dd6f15` ("Jobs: a twin of different homes no longer ends as INTERNAL_ERROR"). It adds
  `stats_summary()` and the test `test_twin_units.py::test_a_twin_of_different_homes_completes_as_a_job`.
- **Verified:** journeys E, F and G then passed locally. The in-process API check `job.twin different homes`
  passes. GitHub CI passed on `c9024b9`, which contains the fix.

The generation algorithm was not changed.
