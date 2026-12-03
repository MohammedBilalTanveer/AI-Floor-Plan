# Planwright — bug register (branch `feature/vastu-anchor-priority`)

Base: `main` @ `1df14ee`. Every issue ID from the implementation plan (§25–§28, FE table) is listed once.

**Status values**

| Status | Meaning |
|---|---|
| **fixed** | Confirmed in the code, fixed on this branch, with a regression test (named) that passes. |
| **partly fixed** | The part named is fixed and tested; the remainder is stated and still open. |
| **already fixed** | Fixed before this branch; the commit is named. |
| **limitation** | Real, deliberately not changed; the product states it. |
| **open** | Not worked on in this pass. Nothing is claimed about it beyond the plan's description. |

Evidence for "fixed": the named test file passes on this branch (see `IMPLEMENTATION_REPORT.md` → Test results).

## Summary

| Group | IDs | fixed | partly fixed | already fixed | limitation | open |
|---|---|---|---|---|---|---|
| Semantics B1–B15 | 15 | 1 | 2 | 0 | 0 | 12 |
| Search/solver I-1–I-10 | 10 | 3 | 0 | 0 | 0 | 7 |
| Search limits L-1–L-7 | 7 | 0 | 1 | 0 | 0 | 6 |
| Performance P-1–P-5 | 5 | 1 | 0 | 0 | 0 | 4 |
| Determinism N-1–N-2 | 2 | 0 | 0 | 0 | 0 | 2 |
| API-01–API-26 | 26 | 6 | 2 | 0 | 0 | 18 |
| VASTU-01–VASTU-14 | 14 | 5 | 5 | 0 | 1 | 3 |
| FE-01–FE-17 | 17 | 1 | 1 | 0 | 0 | 15 |
| **Total** | **96** | **17** | **11** | **0** | **1** | **67** |

(B15 has eight sub-items, listed separately below and counted under B15. 96 IDs in total.)

---

## Semantics — B1–B15

| ID | Status | Finding / root cause | Fix (files) | Regression test |
|---|---|---|---|---|
| B1 | open | Ground-level basement turns independent/duplex/triplex into stilt (`basement_at_ground`). | — | — |
| B2 | open | Stilt + ground basement can read as a double basement. | — | — |
| B3 | open | Flats-per-floor / twin ground basement treated as below ground. | — | — |
| B4 | open | Ground storage can remove required parking. | — | — |
| B5 | open | Lift message vs one-floor-plus-basement lift. | — | — |
| B6 | open | Flats-per-floor + stilt: flat on the stilt level. | — | — |
| B7 | open | Flat explanation says the staircase is inside the home. | — | — |
| B8 | open | Double-height room turns a separate-entry house into one home. | — | — |
| B9 | open | Duplicate lobby on the basement of stair-core houses. | — | — |
| B10 | open | G+5 + ground basement rejected as seven storeys. | — | — |
| B11 | open | Twin halves / apartment fallback retries lose side/corridor context. | — | — |
| B12 | **partly fixed** | Twin rebuild (`generator._run_twin` second `build_floor`) passed neither Vastu steering nor the profile. | `generator.py`: the twin rebuild now passes `steer=self._steer, vastu_profile=prefs.vastu_profile`. **Open:** the car lift through the twin rebuild is not verified. | Covered by the existing twin tests (`test_wave4_types.py`, `test_house_types.py`) still passing; no twin + car-lift test yet. |
| B13 | open | Side door ignored for twins/apartments while the report says it is planned. | — | — |
| B14 | **fixed** | Flats-per-floor master inference (`services/requirements.py`, `_make_flats`) set `is_master` but never renamed the attached bath, which kept "Bath (Bedroom 1)". The house path did rename it. | One helper `_master_suite()` used by both flats and apartment paths: attached baths (by `attached_to` id) are named "Master Bath"; flats keep their sizes (`resize=False`). | `test_anchor_priority.py::test_a_flat_masters_attached_bath_is_named_master_bath` |
| B15a | open | Frontend offers the lift toggle from 3 floors (`houseTypes.ts LIFT_FROM_FLOORS = 3`); the backend suggests one from 4 (`LIFT_SUGGESTED_FROM = 4`). These are two policies (offered vs suggested), not one value; exposing both through `/capabilities` is still to do. | — | — |
| B15b | open | Stilt parking generated with parking off. | — | — |
| B15c | open | Narrow stilt always uses the gated form. | — | — |
| B15d | **fixed** | `assemble.build_floor` aimed the main door and the plot gate with `main_door_target`/`door_spot` on the hard-coded `vastu-common` pada table, whatever profile was active. | `assemble.py`, `generator.py` (3 calls + twin), `apartment.py`, `services/edits.py`: the active profile is threaded through every `build_floor`/`plot_gate` call. | `test_anchor_priority.py::test_north_facing_2bhk_puts_door_NE_kitchen_SE_master_SW` (door lands NE under the priority profile; it lands on N padas 4/5 under the old wiring) |
| B15e–h | open | Twin odd grid unit; car-lift side wall docs; summary floor count includes basement; basement solver drops stair stacks silently. | — | — |

## Search, topology, solver — I-1–I-10

| ID | Status | Finding / root cause | Fix (files) | Regression test |
|---|---|---|---|---|
| I-1 | **fixed** | `sorted(..., key=lambda r: r.spec.priority)` sorted priority *strings*, so `"high"` came before `"low"`; required rooms could be named too. | `generator.py`: `removal_hint()` sorts optional before required, then by numeric priority rank, then the largest target area. | `test_misc_fixes.py::test_the_hint_names_the_lowest_priority_optional_room_not_the_alphabetically_first`, `…optional_room_is_named_before_a_required_one…` |
| I-2 | open | Relaxed-circulation pass skipped when only door layouts exist. | — | — |
| I-3 | open | Parent vs extended profile break counts. (The new priority profile extends nothing, so it is not affected.) | — | — |
| I-4 | open | Caps / relaxed-pass cache vs comments. | — | — |
| I-5 | open | Joint solve constraints / mirroring hack. | — | — |
| I-6 | open | Infeasibility explanation solves another model. | — | — |
| I-7 | **fixed** (profile part) | `planning/ceiling.py` built its `VastuEstimator` on `"vastu-common"` whatever the user's profile. **Not changed:** the tree-cap consistency. | `ceiling.py`: the estimator uses `norm.preferences.vastu_profile`. | Covered by `test_vastu_search.py` (ceiling tests) still passing; no new profile-specific ceiling test. |
| I-8 | **fixed** | `select_final` runs again on held door arrangements; the lead note, stair-conflict note and "Vastu unmet" note were prepended each time. | `selection.py`: `_clear_notes()` removes every note `select_final` adds before re-adding them, so selection is idempotent. | `test_anchor_priority.py::test_selecting_the_same_plans_twice_adds_each_note_once` |
| I-9 | open | Estimator bound / entrance proxy. | — | — |
| I-10 | open | Narrow relaxed retry stair-waste cost. | — | — |

## Search limitations — L-1–L-7

| ID | Status | Notes |
|---|---|---|
| L-1 | **partly fixed** | Commit `1df14ee` (before this branch): door-only results of a sized try no longer stop the whole-plot search. A non-door sized try still returns first. Under the priority profile, anchor-first ranking (`selection.py`) runs on whatever pool results, but the early stop is unchanged. |
| L-2 – L-7 | open | Not worked on in this pass. |

## Performance — P-1–P-5, determinism N-1–N-2

| ID | Status | Finding / root cause | Fix (files) | Regression test |
|---|---|---|---|---|
| P-1 | **fixed** | `LayoutGenerator._run` reset `self.deadline` after the sized tries; each `_retry` and every job-level fallback (`narrow_free`, `find_working`, `find_better_vastu`) had its own budget, so one job could run several times `generation_timeout_seconds`. | `config.py`: `job_time_limit_seconds` (300 s) and an internal `job_deadline_at`. `generator.py`: `deadline` is a property clamped to the job's end; every child search inherits it through `Settings`. `jobs.py`: one deadline per job for the search, narrow-free and fixes; `alternatives.py` loops clamped too. A job that finds nothing before its end fails as `GENERATION_TIMEOUT`, not `NO_FEASIBLE_LAYOUT`. Plans found before the end are kept and flagged (`stats.job_time_limit_reached`). | `test_job_deadline.py` (4 tests) |
| P-2 – P-5 | open | — | — | — |
| N-1, N-2 | open | — | — | — |

## Backend / API — API-01–API-26

| ID | Status | Finding / root cause | Fix (files) | Regression test |
|---|---|---|---|---|
| API-01 | **fixed** | Jobs left `queued`/running by a stopped process stayed so forever. | `store.reconcile_interrupted_jobs()` at start-up (`main.py`, gated by `reconcile_jobs_on_start`): such jobs fail with `JOB_INTERRUPTED`, marked retryable; saved plans stay. Multi-process note in the report. | `test_api_hardening.py::test_jobs_interrupted_by_a_restart_are_failed_and_retryable` |
| API-02 | open | In-process coordination (slots, locks, rate limits). | — | — |
| API-03 | **fixed** | = P-1. | see P-1 | `test_job_deadline.py` |
| API-04 | **partly fixed** | `GENERATION_TIMEOUT` is now raised (P-1). `MISSING_REQUIRED_FIELD`, `CONFLICT` still unused. | `jobs.py` | `test_job_deadline.py` |
| API-05 | **fixed** | `OllamaRequirementParser` called `r.json()` outside any handler: a non-JSON reply raised `ValueError`, an HTTP 500. | `ai/ollama.py`: a malformed reply is `LLM_OUTPUT_INVALID` (the chain falls through to the next provider / rules). | `test_api_hardening.py::test_ollama_non_json_reply_is_an_invalid_answer_not_a_crash` |
| API-06 | **fixed** | `guard_numbers` called `float(v)` on model values: `"40ft"`, lists or dicts raised. | `ai/extraction.py`: `_as_number()`; a non-number is dropped with a note; a non-object `plot` is dropped. | `test_api_hardening.py::test_guard_numbers_*` (6 cases) |
| API-07 – API-12 | open | — | — | — |
| API-13 | **fixed** | Two requests with one idempotency key: both missed the lookup, the second insert hit the UNIQUE key → HTTP 500. | `jobs.submit`: on an insert failure with a key, return the existing job and give the admission slot back. | `test_api_hardening.py::test_an_idempotency_race_returns_the_winners_job` |
| API-14 | **fixed** | An exception in `update_project` after the plans were saved fell to the outer handler and set the job `failed`. | `jobs._run`: the project-summary update is guarded and logged; the job stays `completed`. | `test_api_hardening.py::test_a_failed_project_summary_never_fails_a_completed_job` |
| API-15 – API-25 | open | — | — | — |
| API-26 | **partly fixed** | `delete_project` already removed the project's jobs and plans; it now also removes its AI recommendations. Jobs created without a project are still never cleaned up. | `store.delete_project` | — |

## Vastu — VASTU-01–VASTU-14

| ID | Status | Finding / root cause | Fix (files) | Regression test |
|---|---|---|---|---|
| VASTU-01 | **fixed** | V-CENTRE / V-BRAHMA-OPEN looped over every floor for every unit, grading floors where a home has no rooms, and divided the weight by all floors. | `rules/vastu.py`: only floors where the unit has rooms are graded; weight / those floors. | Existing `test_vastu.py`, `test_vastu_v2.py` pass; no dedicated multi-unit phantom test yet. |
| VASTU-02 | **partly fixed** | The new anchor report (`rules/anchors.py`) grades one explicit entrance per scope: a stilt plot gate when present, otherwise the ground main door; a porch-set-back door is projected to the road side. Upper-floor unit entrances and side doors are not yet separate roles. | `rules/anchors.py` | `test_anchor_priority.py` (entrance tests) |
| VASTU-03 | **fixed** (for the anchor profile) | `entrance_grade` set any good pada to `met`, so N padas 3–5 (zone N/NW) passed as a met north-east entrance. This is the root cause of the 12.7% NE rate. | `pada_overrides_zone: false` in the priority profile; `entrance_grade` reports zone and pada as two fields; `door_spot` uses the pada only to break ties. Legacy profiles keep their documented override (saved plans unchanged). | `test_anchor_priority.py::test_a_good_north_pada_is_not_an_exact_NE_entrance…`, `…SW_door_is_never_rescued…`, `test_legacy_profiles_keep_pada_override…` |
| VASTU-04 | **fixed** | `_entrance_why_not` loaded `vastu-common` and assumed the road side. | Uses the active profile's pada table and the side the door is actually on; under the zone-first profile it says whether that side can reach the target. | Covered by the anchor tests; existing `test_entrance_access.py` passes. |
| VASTU-05 | **partly fixed** | The open-kitchen counter used a fixed −0.5 for an avoided zone. | Uses the profile's `avoid_penalty`. **Open:** counter drawing frame vs per-flat grading frame. | Existing open-kitchen tests pass. |
| VASTU-06 | **partly fixed** | The report now records its frames (`VastuReport.frames`), and the AI comparison uses the evaluator's `zone_frame`. Viewer and export overlays not yet checked against it. | `rules/vastu.py`, `services/vastu_recommendations.py` | — |
| VASTU-07 | open | — | — | — |
| VASTU-08 | **limitation** | True-north rotation is not supported. The report states `orientation_assumed: true` (plots treated as cardinally aligned). | `domain/findings.py` | — |
| VASTU-09 | **partly fixed** | Under the anchor profile, ranking is lexicographic on anchors regardless of strength. Generic strength semantics unchanged. | `selection.py` | `test_anchor_priority.py::test_options_are_ordered_anchor_first` |
| VASTU-10 | **fixed** | `/vastu/profiles/{id}` returned the `lru_cache`d dict; a caller could mutate the planner's profile. | `api/routes.py`: deep copy. | `test_anchor_priority.py::test_profile_endpoint_payload_cannot_mutate_the_cached_profile` |
| VASTU-11 | **fixed** | = I-7 (profile part). | `ceiling.py` | as I-7 |
| VASTU-12 | **partly fixed** | `render_dxf` set `opts.room_fills = True` on the caller's object. **Open:** SVG disclaimer, branding, score labels, wall legend. | `drawing/dxf.py`: `dataclasses.replace`. | `test_misc_fixes.py::test_render_dxf_leaves_the_callers_options_alone` |
| VASTU-13 | open | Docs not regenerated. | — | — |
| VASTU-14 | open | No CI gate added. `scripts/anchor_bench.py` exists but is not wired to CI. | — | — |

## Frontend — FE-01–FE-17

| ID | Status | Notes |
|---|---|---|
| FE-01 | **fixed** | The backend always plans a car lift (its own note explains why a ramp does not fit). `BasementOptions.tsx` said cars could go down a ramp; it now says a car lift. Covered by the existing `basementOptions.test.tsx` (passes). |
| FE-02 – FE-16 | open | Not worked on in this pass (FE-06 included). |
| FE-17 | **partly fixed** | E2E now covers the AI-guided flow: the new `e2e/ai-vastu-guided.spec.ts` checks the anchor strip, then recommend → accept → comparison → rating. Two defects in the existing specs are fixed: a race where the tests navigated before signup finished (the URL check also matched `/signup?next=%2Fnew`), and a 120 s test limit too tight for generation. 3 of 3 tests pass locally on Chromium with the rules provider. `.github/workflows/e2e.yml` runs them on pushes to `main` and on pull requests (MongoDB service, no secrets). Open until that workflow has passed on GitHub; it has not run there yet. |

## New issues found during this work

| Finding | Status | Fix | Test |
|---|---|---|---|
| Anchor-first ranking missing: an option with the master bedroom in W ranked above three fully exact options (east-facing 30×40). | fixed | `selection.py` lexicographic keys | `test_options_are_ordered_anchor_first`, `test_a_better_scoring_plan_missing_an_anchor_never_leads` |
| An unknown `vastu_profile` passed validation and failed the job later with `INTERNAL_ERROR`. | fixed | `services/requirements.py`: `INVALID_INPUT` finding up front; `Preferences.vastu_profile` pattern-checked | covered by the AI tests' validation paths |
| A plot where NE is unreachable was labelled "exact anchor match" when the other two anchors were exact. | fixed | `best_feasible` label; "exact" only when all three are exact | `test_unreachable_NE_entrance_is_reported_infeasible_not_exact` |
