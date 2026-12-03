# Vastu anchor priority and AI-guided placement — implementation report

Branch `feature/vastu-anchor-priority`, based on `main` @ `1df14ee`. Nothing is deployed; nothing was run against a
production database. The bug-by-bug audit is in [BUG_REGISTER.md](BUG_REGISTER.md).

## 1. What changed, in one paragraph

A new Vastu profile, **`vastu-planwright-priority`**, makes three placements the critical anchors: main entrance NE,
kitchen SE and master bedroom SW. With it, every part of the engine aims at those zones: door targeting, plot gate,
room estimate, ceiling check and grading. The finished options are ranked **lexicographically**: anchors first, then
strict Vastu breaks, then score. Each option carries an anchor report: target, actual zone, pada, accessibility, an
exact / compromise / not-met / infeasible status per anchor, and a label (Exact Vastu Anchor Match, Anchor Compromise,
Best Feasible Layout, Functional Alternative). **AI-guided Vastu placement** lets a model (OpenAI, local Ollama, or the
built-in rules when there is no key) recommend a zone strategy. The strategy is validated, the user reviews and
accepts it, and the deterministic engine plans it. The result is then compared recommended-against-actual. The model
never produces geometry.

## 2. Root cause of the low NE-entrance rate

The workbook's 12.7% NE door rate came from two defects, not from search weakness:

1. **Pada override.** In `entrance_grade`, a door on a "good" pada counted as a *met* entrance whatever its zone. On the
   north side padas run clockwise from the NE corner, so N3–N5 (the vastu-common good north padas) lie in the N and
   NW zones. The door search maximised the grade and parked doors there, at full credit.
2. **Hard-coded profile in door targeting (B15d).** `assemble.build_floor` and `plot_gate` aimed the door with the
   `vastu-common` pada table regardless of the active profile.

The priority profile sets `entrance_padas.pada_overrides_zone: false`. The zone decides, the pada is reported beside
it and only breaks ties between spots in the same zone, and the active profile is threaded through every door helper.
Legacy profiles keep their documented behaviour, so saved plans grade as before.

## 3. Algorithm changes

| Area | Change | File |
|---|---|---|
| Entrance grade | Zone and pada are separate results; pada only breaks ties (bonus 0.1, was 0.25) when it does not override | `rules/vastu.py` |
| Door / gate targeting | Active profile passed to `main_door_target`, `door_spot`, `plot_gate` from every `build_floor` caller | `planning/assemble.py`, `generator.py`, `apartment.py`, `services/edits.py` |
| Anchor evaluation | New `rules/anchors.py`: accessibility of the target from the road sides; entrance from the gate or the ground main door (porch doors projected); kitchen (open-kitchen counter zone) and master (designated, or the largest lowest-floor bedroom, marked *inferred*); share thresholds `min(0.5, capacity)`; deviation cost; conflicts in words | `rules/anchors.py`, `domain/findings.py` |
| Ranking | `select_final` sorts by `(anchor_tier, rank_tier, deviation, −score)`. `anchor_tier` = (feasible anchors missed + major layout flaws, deviation): a better-scoring plan never outranks one meeting more anchors, and an anchor never buys a plan with a major flaw. Alternatives are plans meeting fewer anchors that work clearly better. Selection is idempotent (I-8). | `planning/selection.py` |
| Labels | Exact only when all three are exact; with an anchor unreachable on the plot, the best plan is "Best Feasible Layout" | `rules/anchors.py`, `selection.py` |
| Ceiling check | Estimator on the user's profile (I-7/VASTU-11) | `planning/ceiling.py` |
| Job time limit | One deadline for the whole job (P-1); timeouts reported as `GENERATION_TIMEOUT` | `generator.py`, `services/jobs.py`, `services/alternatives.py`, `core/config.py` |
| Phantom centre | Centre rules graded only on floors where the home has rooms (VASTU-01) | `rules/vastu.py` |

### Profile `vastu-planwright-priority` (v1.0.0)

- Same grading constants as vastu-common.
- `anchor_policy`: lexicographic; `min_target_share` 0.5; the anchors and their secondary/avoid zones:
  - main entrance: NE (secondary N, E; avoid SW)
  - kitchen: SE (secondary NW; avoid NE, SW)
  - master bedroom: SW (secondary S, W; avoid NE, SE)
- Rule changes from vastu-common:
  - V-ENTRANCE: preferred NE only, weight 4
  - V-KITCHEN: weight 4
  - V-MASTER: weight 4
  - V-BEDROOM: S/W/NW preferred, SW only acceptable
  - V-STAIR: S/W preferred, SW only acceptable, so the stair no longer competes with the master for the SW
- Every other rule is unchanged.
- This is a configurable design preference, not an authority; the profile's `source_notes` say so.

## 4. AI-guided Vastu placement

```
user ── POST /jobs/{id}/vastu-recommendations ──► provider chain (OpenAI → Ollama → rules)
                                                   │ raw JSON (untrusted)
                                                   ▼
                                   schema validation (extra=forbid, no markup/coordinates)
                                   brief validation (rooms exist; anchors fixed; areas clamped)
                                                   │ LayoutStrategy (zones only) + notes
                                   stored in layout_recommendations (status proposed)
user reviews cards ── POST /jobs/{id}/ai-vastu-guided ──► accepted once (atomic) → new job:
      same brief + vastu-planwright-priority + strength high + Preferences.vastu_guidance
                                                   │ deterministic engine (search, CP-SAT, validator, Vastu)
GET /vastu-recommendations/{id} ──► recommended vs actual on Option A (+ the plan's own Vastu grade per room)
POST /vastu-recommendations/{id}/feedback, /reject
```

- **The model never draws.** `schemas/layout_strategy.py` forbids extra fields at every level. A provider that sends
  `x`, `y`, `polygon`, `walls` or `svg` is rejected, and free text with markup, drawing commands or the word
  "coordinates" is refused. Only zones, areas (m², bounded), adjacencies, conflicts and alternatives exist.
- **Validated against the brief.**
  - Rooms not in the brief are dropped.
  - The three anchors are forced back to their targets, with a note saying so.
  - An unreachable entrance becomes an explicit conflict.
  - Areas outside `[catalog min, 2.5 × target]` are clamped.
  - Every correction is shown to the user.
- **Execution through the existing engine.** The accepted zones become `Preferences.vastu_guidance`, which
  `effective_preferences` encodes in the profile key (`vastu-planwright-priority~bedroom=W.NW|living=N.E`).
  `load_profile` applies it, so the search estimate, door targeting, ranking and grading all follow the strategy, and
  a saved plan's key re-grades identically after a restart. The anchors cannot be moved this way (`GUIDABLE` excludes
  them).
- **Keys.** Only the server reads `OPENAI_API_KEY`. It goes in the `Authorization` header and never into a prompt, a
  log line, an error or a response; a test asserts this. The prompt carries the room programme, plot size, facing and
  road sides only: no project name, ids or account data.
- **Fallback.** Any provider failure falls back to the rules strategy: no key, timeout, 401/5xx, non-JSON, or a
  schema violation. The response says why in `fallback`, without the model's raw text. Standard generation and Free
  Placement never touch this path.
- **Persistence.** The new table `layout_recommendations` holds id, job_id, project_id, owner_id, status, provider,
  model, prompt_version, strategy_json, notes_json, fallback, guided_job_id, feedback_json and timestamps. It is
  owner-scoped (other users get 404), and accepting is a compare-and-set from `proposed`, so a double click returns
  the same job.

## 5. API changes

| Endpoint | Purpose |
|---|---|
| `POST /jobs/{job_id}/vastu-recommendations` `{provider: auto\|openai\|ollama\|rules}` | Recommend (rate-limited) |
| `GET /jobs/{job_id}/vastu-recommendations` | List the job's recommendations |
| `POST /jobs/{job_id}/ai-vastu-guided` `{recommendation_id, strategy?}` | Accept and generate (rate-limited, idempotency key) |
| `GET /vastu-recommendations/{id}` | Recommendation + comparison when its job is done |
| `POST /vastu-recommendations/{id}/reject`, `/feedback` | Dismiss / rate 1–5 |

Other API changes:

- `/capabilities` gains `features.ai_vastu_guided` and `vastu_default_profile`.
- Candidate summaries gain `vastu.anchors`.
- Job errors may carry `GENERATION_TIMEOUT` and `JOB_INTERRUPTED`.
- `Preferences` gains `vastu_guidance` (optional; default empty, so old payloads are unchanged).

## 6. Frontend changes

| Change | File |
|---|---|
| "AI-guided Vastu placement" panel beside Free Placement: recommend → review cards (entrance, every room's zone and second choices, critical badges, conflicts, notes, fallback reason) → accept or dismiss | `features/generation/AiVastuGuided.tsx` |
| Guided job page (`?rec=`): recommended-vs-actual table with the plan's own Vastu grade per room, entrance result, a 1–5 rating | same |
| Anchor strip on every option card: label, "n of 3 exact", each anchor's target → actual and status, *inferred* master | same, `GenerationStatusPage.tsx` |
| Profile picker lists the priority profile first; new drafts default to it (saved projects keep theirs) | `Steps.tsx`, `lib/requirements.ts` |
| Basement text no longer promises a ramp (FE-01) | `BasementOptions.tsx` |
| API client and types | `lib/api.ts`, `lib/types.ts` |

## 7. Database migration

- **Additive only.** `Store.__init__` runs `CREATE TABLE IF NOT EXISTS layout_recommendations` plus an index, on
  SQLite and PostgreSQL alike.
- No existing table or row is altered.
- Rolling back is safe: older code ignores the table.
- At start-up the API fails jobs a previous process left running (`reconcile_jobs_on_start`, default on). If several
  API processes share one database **and** run jobs, set `RECONCILE_JOBS_ON_START=false`, or one process will fail
  another's live jobs. API-02 (in-process coordination) is still open.

## 8. Configuration / API keys

| Variable | Default | Meaning |
|---|---|---|
| `OPENAI_API_KEY` | unset | Server-side only. Never in the frontend, localStorage, responses or logs. Without it AI-guided placement uses the rules strategy. |
| `LLM_PROVIDER` | `openai,ollama` | Provider chain for parsing and strategies; `rules` disables AI entirely. |
| `OPENAI_MODEL`, `OPENAI_TIMEOUT_SECONDS`, `OLLAMA_BASE_URL`, `OLLAMA_MODEL`, `OLLAMA_TIMEOUT_SECONDS` | as before | |
| `JOB_TIME_LIMIT_SECONDS` | 300 | One job's whole search budget (0 = off) |
| `RECONCILE_JOBS_ON_START` | true | See §7 |

Put keys in the gitignored `.env` (or the host's secret store); never commit them.

## 9. Deployment

1. Merge after review. The repository had no CI before this branch; it now has two workflows, both run on pushes to
   `main`, on pull requests and by hand, and neither needs secrets:
   - `.github/workflows/ci.yml`:
     - backend `pytest`, split by test across 4 runners (the suite runs real plan searches, the slowest for minutes);
     - frontend ESLint + `tsc` (`npm run lint`), `vitest` and the production build.
   - `.github/workflows/e2e.yml`: the Playwright suite.
   Neither has run on GitHub yet; the first push or pull request starts them.
2. Deploy to a staging environment with a copy of the configuration (no production data needed). The table is
   created on first start.
3. Smoke test:
   - generate a 30×40 east 2BHK with the priority profile;
   - recommend → accept → check the comparison;
   - repeat with `LLM_PROVIDER=rules`.
4. Production, only with your go-ahead. The migration is additive; keep the previous image for rollback.

## 10. Test results

All runs were local, on Windows with Python 3.12 and Node 22, and none touched a production database.

| Suite | `main` @ `1df14ee` (baseline) | This branch |
|---|---|---|
| Backend `pytest` (full) | 548 passed, 1 failed, 5 skipped | **595 passed, 0 failed, 5 skipped** (~40 min) |
| Frontend `vitest` | — | **146 passed, 1 skipped** (24 files) |
| Frontend `npm run lint` (ESLint + `tsc`) | — | clean |
| Frontend `npm run build` | — | builds |
| Playwright e2e (Chromium, rules provider) | — | **3 of 3 passed** |

- **The baseline failure is a test artefact, not a defect on `main`.** The new profile JSON was added while the baseline
  run was in progress. Profiles are read lazily, so `test_vastu_v2`'s check of the available profiles also saw it.
- **The branch adds 46 backend tests** across these files:
  - `test_anchor_priority.py`
  - `test_ai_vastu.py`
  - `test_api_hardening.py`
  - `test_job_deadline.py`
  - `test_misc_fixes.py`
  - an updated `test_vastu_v2.py`
- **The frontend gains** `aiVastuGuided.test.tsx` and the e2e spec `ai-vastu-guided.spec.ts`.
- **The slowest backend tests are real plan searches** (multi-storey doors, stilt/lift houses), at 25–150 s each. CI
  therefore splits the backend suite across 4 runners (§9).

## 11. Benchmark

`backend/scripts/anchor_bench.py` on a fixed, stratified subset of the workbook (`docs/e2e-report-6-types/results.jsonl`).
The subset has 44 planned cases: 6 to 12 per house type, plus east-, south- and west-facing plots, since the workbook
is mostly north-facing.

- **Before**: `main` @ `1df14ee` (a separate worktree) with its default profile.
- **After**: this branch with `vastu-planwright-priority`.
- Both runs used the rules provider and an in-memory database.
- Both runs were graded by the same evaluator (this branch's `rules/anchors.py`), so the two columns are measured the
  same way.

| Metric | Before | After |
|---|---|---|
| Plans found | 100% (44/44) | 100% (44/44) |
| Valid first option | 100% (44/44) | 100% (44/44) |
| **Entrance NE, exact** | 20.5% (9/44) | **59.1% (26/44)** |
| … where an NE door can reach the road | 24.3% (9/37) | **70.3% (26/37)** |
| Kitchen SE, exact | 56.8% (25/44) | 70.5% (31/44) |
| Master bedroom SW, exact | 59.1% (26/44) | 72.7% (32/44) |
| **All three exact** | 6.8% (3/44) | **34.1% (15/44)** |
| All reachable anchors exact | 9.1% (4/44) | 40.9% (18/44) |
| Anchor report agrees with the grading | n/a | 100% (44/44) |
| Seconds, mean / p50 / max | 47.2 / 34.7 / 235.6 | 23.9 / 19.1 / 103.3 |
| Peak resident memory | 196 MB | 185 MB |
| Errors | 0 | 0 |

**Door zones.**
- Before: N 16, NW 11, NE 9, SE 4, W 2, E 1, S 1.
- After: NE 26, NW 7, N 6, S 2, SE 1, E 1, W 1.

The N/NW pile-up from the pada override (§2) is gone.

**All three exact, by house type (before → after):**

| House type | Before | After |
|---|---|---|
| Independent | 0/12 | 5/12 |
| Flats per floor | 0/6 | 4/6 |
| Stilt | 2/6 | 4/6 |
| Twin | 1/6 | 1/6 |
| Triplex | 0/6 | 1/6 |
| Duplex | 0/8 | 0/8 |

Duplex and twin homes did not improve. Their narrow plots and the stair/lift core leave little room to hold all three
corners at once, and this is the main target for further search work (L-1–L-7).

**Caveats.**
- Timings are indicative only. The "before" run shared the CPU with the full baseline `pytest` run, so its times are
  inflated, and the "after" run partly overlapped the e2e runs. Do not read the speed-up as a measured improvement.
- 44 cases is a sample, not the 588-case workbook.
- Reproduce with:
  - `python scripts/anchor_bench.py generate --backend <checkout>/backend --out before.jsonl`
  - `... --out after.jsonl --profile vastu-planwright-priority`
  - `python scripts/anchor_bench.py report before.jsonl after.jsonl`

## 12. Limitations (honest)

- 67 of the 96 audited IDs are **open**: listed, not worked on in this pass (see BUG_REGISTER.md).
- True-north rotation is unsupported; zones assume a cardinally aligned plot (`orientation_assumed: true`).
- Adjacency recommendations are advisory; the engine does not enforce them, and the comparison says so.
- An unreachable anchor stays unreachable: a west- or south-facing plot cannot have an NE door that opens to the
  road. The report says *infeasible* and why, never *exact*.
- The search is still wall-clock bounded (N-1), so results on a slow, busy machine can differ from a quiet one.
- Playwright e2e runs locally only (Chromium, rules provider, throwaway `e2e.db`): 3 of 3 pass.
  - The new spec, `frontend/e2e/ai-vastu-guided.spec.ts`, covers the anchor strip on the options and the flow
    recommend → review → accept → recommended-vs-actual → rating.
  - Two existing defects in the specs were fixed:
    - Signup race. The tests went to `/new` before signup had finished, and the first test's URL check already
      matched `/signup?next=%2Fnew`. They now wait for the redirect to exactly `/new`.
    - Timeout. The 120 s test limit was too tight for a full generation on a busy machine. The tests that generate
      plans now allow 300 s, matching the job limit.
  - CI: `.github/workflows/e2e.yml` runs the suite on Ubuntu, with MongoDB 7 as a service, the backend venv built from
    `requirements.lock` and Playwright's Chromium. It needs no secrets, retries once in CI, and uploads the HTML
    report and traces on failure. It has **not run on GitHub yet**: it starts with the first push or pull request
    (FE-17 stays partly fixed until it has passed there).
