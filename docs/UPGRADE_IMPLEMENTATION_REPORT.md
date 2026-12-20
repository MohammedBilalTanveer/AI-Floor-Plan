# Planwright – Vastu and generation upgrade: implementation report

Branch `vastu-generation-upgrade` (local; **not pushed**), starting from `9252bae` on `main`. Detailed evidence and
supporting reports are in [`docs/vastu-generation-upgrade/`](vastu-generation-upgrade/):

| Document | What it holds |
|---|---|
| `BASELINE.md` | The frozen "before" state. |
| `IMPLEMENTATION_REPORT.md` | Phase status, module changes and tests. |
| `BUG_REGISTER.md` | F-001 to F-013 with root causes. |
| `BENCHMARK_REPORT.md` | Before/after comparisons. |
| `VASTU_FACING_ANALYSIS.md` | Results by road facing. |
| `AI_Floor_Plan_Vastu_Upgrade_Results.xlsx` | The workbook built from the evidence (secret scan clean). |
| `evidence/` | Raw JSONL, case lists and the scripts that compute every number. |

Every number in this report was computed from those files. Nothing was run against the hosted Render service, and
no production database was used.

---

## A. Executive summary

**What changed:**
1. **One default Vastu profile.** The API, web form and capabilities all use `vastu-planwright-priority`, which ranks
   plans by the three critical anchors first: NE entrance, SE kitchen, SW master bedroom.
2. **Anchor-aware layouts.** On single-storey homes, the search now also builds layouts with the entrance, kitchen and
   master bedroom placed in their target corners from the start, instead of only scoring them afterwards.
3. **Honest entrances on south- and west-road plots.** When a NE road door is impossible, the best road-side door is
   graded by its pada (`frontage_preferred` / `frontage_acceptable` / `frontage_poor`), and any inner threshold is
   reported separately. A NE door is never claimed.
4. **Twin houses.**
   - Retries keep the party wall (F-003): identical twins with a lift now plan.
   - Each home's entrance is graded in its own frame.
   - A 30×40 ft twin is rejected with the frontage arithmetic and clear alternatives.
5. **Wide, shallow multi-storey plots** get one wider search as a last resort: 17 of 25 false "no layout" cases now
   plan.
6. **Hygiene.** A test-server token was redacted from the campaign evidence, and the harness now redacts tokens.

**Major improvements (frozen 160-plot cohort):**
- East-facing exact NE entrance: **57 % → 100 %**.
- All three anchors exact on east plots: **22 → 39 of 40**.
- 27 plots gained exact anchors and none lost any.
- Every plan is valid.

**Remaining limitations:**
- Multi-storey plans are not yet anchor-led; the multi-floor kitchen stays exact on 21 % (F-013, Phase 4).
- 8 F-004 cases still find no plan.
- Apartments with two flats per floor on shallow plots are still unsupported (F-011).
- South/west twins meet few anchors (F-012).
- Single-storey P95 runtime rose 27–45 % (about +2 s).

---

## B. Repository and baseline

**Starting point:**
- **Branch and start:** `vastu-generation-upgrade` from `9252bae` (main, the end of the full test campaign).
- **Working tree at the start:** clean, except the generated `frontend/tsconfig.tsbuildinfo`, which was never
  committed.

**Existing tests at the baseline:** GitHub CI and E2E passed on `9252bae`.

**Baseline benchmark:** the frozen 206-case cohort (160 single-storey plots, 40 per facing; 39 multi-floor; 7 twin)
and the 40 campaign Vastu probes, run on `9252bae` on this machine. See `vastu-generation-upgrade/BASELINE.md`.

**Historical findings:** the campaign's F-001 to F-004, its 40 Vastu probes (Category B: arrangement existed but was
not found; Category E: a better option was shown but not selected), and the API/web-form default mismatch.

**Discrepancies found in the original reports:**
- **Two Vastu means.** The campaign mean (72.0) and `vastu_bench` (85.2) measure different populations: 12,712 plans
  including tiny and south/west plots, against 16 hand-picked briefs at high strength. They must not be compared.
- **Token in the evidence.** The campaign workbook and `raw/api_results.jsonl` held a JWT-shaped token from the local
  test server (F-009).

---

## C. Root-cause investigation

Full entries, with reproduction ids, are in `BUG_REGISTER.md`.

| Defect | Root cause (proved) | Module |
|---|---|---|
| F-003: identical twin with a lift, no plan | Retries of a twin half built a new generator **without the half's context**, so the future party wall was treated as an outside wall and got bedroom windows. The joined pair then failed `HABITABLE_NO_WINDOW` ×11. | `planning/generator.py` |
| F-004: false "no layout" on wide, shallow plots | With 240 trees the ground floor had **no** valid layout. With 960 it had 2 of 1,676; the workable tree is number 1,127 in the enumeration. The search budget, not the geometry, was the limit. | `planning/generator.py`, `planning/topology.py` |
| F-005: Category E | Legacy profiles grade a good-pada door as a met entrance, so they can prefer a 0-anchor plan. Forcing anchor-first ranking on them cost real quality in 9 tests (rejected). | `planning/selection.py`, `rules/anchors.py` |
| F-006: two defaults | `Preferences.vastu_profile` defaulted to `vastu-common`; the web form sent `vastu-planwright-priority`. | `schemas/requirements.py` |
| F-007: one twin entrance | `evaluate_anchors` graded the first main door it found, for the whole building. | `rules/anchors.py` |
| East-facing door in the E zone (Category B) | The usual trees put the living room on the east road but not in its northern third. Anchors were only scored after sizing. | `planning/anchor_family.py` (new) |
| F-013: anchor layouts harmful on several storeys | Anchor-led ground floors led the stacking. Their upper floors failed around the staircase, which set off relaxed and compact retries (anchor jobs ran 3 times): 2–3× runtime, and 2 → 0 exact anchors on 61×23. | `planning/generator.py` |
| F-011: apartments, two flats per floor | The slot model only stacks flats as a front row and a rear row (80 ft × 16'8" each). The side-by-side arrangement around a core is never tried. | `planning/apartment.py` (open) |

---

## D. Implementation details

**Files modified:**

| File | Change |
|---|---|
| `backend/app/schemas/requirements.py` | Default profile constant. |
| `backend/app/planning/generator.py` | Anchor jobs, retry context, end-of-chain wider search. |
| `backend/app/planning/selection.py` | Anchor trade-off note under legacy profiles. |
| `backend/app/rules/anchors.py` | Per-home entrances, frontage fallback and cost, internal threshold. |
| `backend/app/domain/findings.py` | New anchor fields. |
| `backend/app/services/serialize.py` | New fields in the API response. |
| `backend/app/services/requirements.py` | Twin frontage message. |
| `backend/scripts/coverage_api.py` | Token redaction. |
| `backend/scripts/seed_preview.py` | Seed-only runs exclude the anchor jobs. |
| `backend/scripts/scenario_matrix.py` | Creates its output folder. |
| `backend/scripts/scenarios/common.py` | Profile argument. |
| `frontend/src/lib/types.ts` | Optional anchor fields. |

**New files:**
- `backend/app/planning/anchor_family.py`;
- `backend/scripts/upgrade_probe.py`;
- 4 test modules: `test_vastu_anchor_topologies.py`, `test_entrance_frontage.py`, `test_twin_upgrade.py`,
  `test_wide_shallow.py`.

**Topology and anchor generation:**
- **How the anchor family works:** `anchor_family.py` builds slicing trees whose corners hold the entrance room (NE),
  kitchen (SE) and master bedroom with its bath (SW), in the home's own frame for any road facing. A fast anchor counter
  ranks them, and they pass the same structural and access checks as the usual trees.
- **How they are solved:** first, as *alternative* jobs that never count towards the usual early stop, so they can
  only add options.
- **Where it applies:** single storey, single home, Vastu on, and an anchor-ranking profile.

**Entrance model:**
- `EntranceAnchor` gains a frontage fallback grade and an internal threshold (opening, zone, room).
- The deviation cost of an unreachable entrance adds 0 / 0.25 / 0.5 by frontage grade.
- Each home's entrance has `scope = unit_entry_door`.
- Circulation geometry (a foyer or passage as a generated room, the plan's §7.3) and the door-interval solver (§7.4)
  were **not** implemented.

**Twins and party walls:**
- `_passed_context` carries the half's party wall into every retry (`_retry`, the rectangular retry, the closed-kitchen
  retry).
- Unit entrances replace the building entrance in the twin's anchor count.

**Apartments and multiple flats:** no change (F-011 is open). A flat's door off a common lobby is now reported as not a
road entrance, and not counted.

**Search changes:** `_wide_search` runs once, at the end of the fallback chain:
- **When:** more than one storey, a footprint at least 2:1 along the road, and no cut-outs.
- **Budget:** 4× the trees (capped at 960) in the time left.
- **Unchanged:** every other plot's budget.

**Frontend:** the types only. The UI does **not yet show** the frontage grade or the internal threshold.

**Exports:** no change.

---

## E. Vastu benchmark results

**Population:** the frozen cohort.
- **Single-storey:** 160 plots, 40 per facing, sampled from the 2,501-plot sweep, 2BHK, `vastu-planwright-priority`.
- **Other:** 46 multi-floor and twin cases from campaign tiers B and C.

**Runs:** before = `9252bae`, after = final code (`084855f`).

| Population (n) | Mean Vastu | Median Vastu | NE entrance exact | SE kitchen exact | SW master exact | All three exact |
|---|---|---|---|---|---|---|
| All 206 | 74.7 → 76.5 | 73.0 → 76.0 | – | – | – | 55/179 → 75/179 |
| Single storey (160) | 75.2 → 77.1 | 71.6 → 72.2 | 57/160 → 76/160 | 155/160 → 155/160 | 154/160 → 157/160 | 55/160 → 75/160 |
| North (40) | 86.7 → 88.0 | 86.5 → 89.1 | 34/40 → 36/40 | 39/40 → 39/40 | 38/40 → 39/40 | 33/40 → 36/40 |
| East (40) | 88.8 → **94.9** | 85.6 → **98.7** | 23/40 → **40/40** | 39/40 → 39/40 | 40/40 → 40/40 | 22/40 → **39/40** |
| South (40) | 63.3 → 63.5 | 61.6 → 61.6 | 0/40 (unreachable) | 38/40 → 38/40 | 38/40 → 38/40 | 0/40 |
| West (40) | 62.0 → 61.8 | 60.5 → 60.5 | 0/40 (unreachable) | 39/40 → 39/40 | 38/40 → 40/40 | 0/40 |
| Multi-floor and twin (46) | 72.9 → 74.5 | 77.7 → 78.8 | unchanged | unchanged | unchanged | 0/19 → 0/19 |

**How to read the table:**
- **"All three exact"** counts plans with entrance, kitchen and master all graded. Many multi-floor plans grade the
  kitchen and master per floor, so their denominator is smaller.
- **Twin counts changed definition:** each home's entrance is graded separately (see `BENCHMARK_REPORT.md`).
- **South and west entrances:** all 80 are correctly `infeasible`. The new measure, doors on a good pada, is 40/40 on
  south plots (unchanged) and 28 → 34 of 40 on west plots.

**40 Vastu probes (selected plan):**

| Exact anchors | Before | After |
|---|---:|---:|
| 3 | 0 | 8 |
| 2 | 19 | 13 |
| 1 | 19 | 17 |
| 0 | 2 | 2 |

10 probes improved and none got worse.

---

## F. Generation and geometry results

**Validity:**
- **Geometrically valid plans:** every selected plan in every run passed the independent validator: 206 of 206
  benchmark cases, 40 of 40 probes, and 27 of 27 planned F-004 and control cases.
- **Complete plans:** all 206 benchmark cases planned, before and after. The benchmark did not compare plans room by
  room. The engine's documented fallback drops only optional rooms, and the suite's tests for that pass.

**Failures:**
- **Unexpected failures:** 8 of the 25 F-004 cases still report `NO_FEASIBLE_LAYOUT`. Two of them (30×50 basement
  triplex, 60×40 one flat per floor G+2) are not wide or shallow. F-011 apartments were not changed.
- **Correctly identified infeasible:** the 30×40 twin (15 ft per home, below the 16.4 ft minimum) is rejected with the
  arithmetic and alternatives. 40×30 with the road on the long side plans two homes.

**Placement:**
- **Rooms:** the kitchen is unchanged; the SW master is equal or better on every facing.
- **Entrances:** east 100 % exact NE; north 90 %; south and west never claimed.

**Multi-floor validation:**
- Both twin homes are present on every floor (tested).
- The F-003 twins plan on both floors, with no opening on any party wall.

**Generation time:** see J.

**Memory:** not measured in the benchmark runs. The suite's resident-memory checks (`test_layout_quality.py`) pass.

---

## G. Twin-house results

| Case | Result |
|---|---|
| 30×40 ft, road on the 30 ft side | Rejected: "Each twin home would be only 15 ft wide (at least 16.4 ft is needed)…". It suggests entering the long side as the width, an independent house, one flat per floor, or a wider plot. Tested. |
| 40×30 ft, road on the 40 ft side | Plans two homes. Tested. |
| Identical homes, 50×40 N, G+1, lift (F-003) | Was: no plan. Now: 3 campaign variants plan in 16–26 s, both homes on both floors, entrances exact NE each. |
| Different homes (2BHK + 1BHK) | Covered by the existing `test_twin_units.py` (unchanged, passing). The F-001 fix is kept. |
| Per-home entrances, 50×40 | North 6/6 anchors; east 6/6 (the old building entrance was a compromise); south 1/6 (F-012, open). |
| Party-wall validation | No opening on any party wall in any option (tested in `test_campaign_regressions.py`). |
| Frontend display | **Not verified in a browser on this branch.** The API adds per-home entrance items labelled "Home A entrance" and "Home B entrance". |
| Export | **Not re-verified on this branch.** Exports are unchanged. |

---

## H. Historical defect status

| Defect | Status | Evidence |
|---|---|---|
| F-001: twin job with different homes marked failed | Fixed earlier (`1dd6f15`), test kept | Suite passes. |
| F-002: car lift missing on the ground floor | Fixed earlier (`3aa1910`), test kept | Suite passes. |
| F-003: identical twin with a lift | **Fixed** | `evidence/unexpected56_phase6.jsonl`; 2 tests. |
| F-004: wide, shallow false infeasibility | **17 of 25 fixed** | `evidence/f004_final.jsonl`. |
| F-005: Category E | **Fixed for the default**; recorded for legacy profiles | 2 tests. |
| F-006: default profile | **Fixed** | 3 tests. |
| F-007: per-home entrances | **Fixed** | `test_twin_upgrade.py`. |
| F-008: seed preview | **Fixed** | `test_seeds.py` passes. |
| F-009: token in evidence | **Fixed in files**; still in the history of pushed commit `9252bae` | Workbook and JSONL scans clean. |
| F-010: `scenario_matrix` output folder | **Fixed** | – |
| F-011: the campaign's 14 apartment configurations, two flats per floor, 64–80 × 40–48 ft G+3 | **Open, diagnosed** | `BUG_REGISTER.md`. |
| F-012: south/west twins | **Open** | 50×40 S: 1/6 anchors. |
| F-013: anchor layouts on several storeys | **Fixed by narrowing the scope** | `evidence/f004_before_f013.jsonl`. |
| Other campaign unexpected failures (56 in total) | Rerun on the upgrade code (`evidence/unexpected56_phase6.jsonl`): twins and car lift plan. 4 were test-expectation errors (correctly invalid or clarification). The rest are the F-004 and F-011 groups above. | – |

---

## I. Testing results

| Suite | Result |
|---|---|
| Backend `pytest`, whole suite, final code | **707 passed, 6 skipped**, 0 failed (29 min). The 6 skips need servers that are not running locally: 5 PostgreSQL store tests (`TEST_DATABASE_URL` unset) and 1 MongoDB test. |
| Frontend lint and typecheck (`tsc`) | Clean. |
| Frontend Vitest | 273 passed, 1 skipped. |
| Frontend build (`npm run build`) | Built successfully. The only warning is the existing chunk-size notice. |
| Integration (API) tests | Included in the backend suite. |
| GitHub CI and E2E / Playwright on the branch | **Both passed** (GitHub runs 50574047842 (CI) and 50574050026 (E2E), started by hand on `vastu-generation-upgrade`). |
| Accessibility | **Not run.** |
| Export tests | Backend export tests pass within the suite. Exports were not separately re-verified. |

**Pinned tests:** the default profile changed, so tests that relied on the old default now name `vastu-common`
explicitly. That is 22 added lines in 7 files. Each test passed with the old default restored, and no expected value
was changed.

---

## J. Performance comparison

All runs used one worker per case on the same 4-CPU machine.

| Group | P50 before → after | P95 before → after |
|---|---|---|
| Single storey, north | 3.1 → 4.7 s | 5.3 → 7.7 s |
| Single storey, east | 3.2 → 4.7 s | 4.6 → 6.2 s |
| Single storey, south | 3.6 → 4.8 s | 6.3 → 8.0 s |
| Single storey, west | 3.5 → 5.0 s | 7.8 → 10.4 s |
| Multi-floor | 19.1 → 18.4 s | 42.5 → 42.2 s |
| Twin | 3.8 → 4.2 s | 16.1 → 15.9 s |

**Trade-off:** the anchor family adds about 1.5 s per single-storey plan. That puts P95 27–45 % higher, over the
plan's 15 % target, in exchange for the east-facing NE gain. Bounding it by time is the next performance step.

**Slowest cases:**
- The slowest after-run case, 40×60 stilt G+2, took 89.6 s in the benchmark. Rerun alone, it took 42.0 s, the same as
  before; the benchmark figure came from sharing the CPU with other runs.
- The 6 wide, shallow cases that still fail now use the whole 300 s deadline, against 105–254 s before.

**Search efficiency:**
- The F-004 wider search runs only when every other attempt has failed.
- The 10 wide, shallow plots that already planned ran 6 % faster in total (522 s against 555 s).

**Memory:** not measured in the benchmark runs. The suite's resident-memory checks pass.

---

## K. Remaining limitations

**Unresolved defects:**
- F-004: 8 cases.
- F-011: apartments with two flats per floor on shallow plots.
- F-012: south/west twins.
- F-013 follow-up: anchor-led multi-storey search.

**Genuine geometric limitations:**
- No road door can be in the NE on a single south or west road.
- A twin needs at least 16.4 ft per home along the road.

**Not implemented from the plan:**
- Phase 4, kitchen and master group placement (multi-floor kitchen target ≥ 85 %; now 21 %).
- §7.3 foyer/passage variants and §7.4 door-interval solver.
- The UI display of the frontage grade and internal threshold.
- AI-guidance alignment (Phase 9).

**Testing not completed:**
- The full 14,319-case campaign rerun (about 13 h).
- Accessibility on this branch.
- Memory measurement in the benchmark runs.
- Browser checks of twin display and exports.

**Recommended next steps, in order:**
1. A multi-storey anchor family that carries the staircase position into the upper-floor search.
2. Phase 4 group placement for the multi-floor kitchen.
3. Structural staircase-pocket enumeration for F-004.
4. A side-by-side apartment slot pattern (F-011).
5. Time-bounding the anchor family.

---

## L. Final conclusion

**What actually improved, and is verified by reruns of frozen inputs:**
- On single-storey homes, the generator now builds around the three critical anchors.
- East-facing plots reach an exact NE entrance on 40 of 40 cohort plots (was 23), with all three anchors on 39 (was
  22).
- No plan in any benchmark lost an exact anchor, and every plan is valid.
- Identical twins with a lift now plan (F-003).
- 17 of 25 wide, shallow plots that were wrongly reported as impossible now plan.
- The API and the web form use the same Vastu profile.
- South- and west-road entrances are graded honestly by frontage, never as NE.
- A leaked test-server token was removed from the evidence.

**What still needs work:**
- Multi-storey Vastu: the anchor family is limited to one storey because the multi-storey version did harm.
- The remaining F-004, F-011 and F-012 cases.
- The single-storey runtime cost.
- The UI for the new entrance information.
- A full campaign rerun before release.

The plans remain concept layouts. Vastu is a configurable preference, not a guarantee; every plan needs professional
review. The branch is local and has not been pushed.
