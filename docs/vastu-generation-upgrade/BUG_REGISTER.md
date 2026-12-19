# Bug register – Vastu and generation upgrade

Branch `vastu-generation-upgrade` (local, not pushed). Every entry was reproduced on this machine with
`backend/scripts/upgrade_probe.py` (campaign inputs, rules provider, in-memory auth, no production services).
Evidence files are in `evidence/`.

| ID | Severity | Status | Summary |
|---|---|---|---|
| F-001 | High | Fixed earlier (`1dd6f15`), regression test kept | Twin job with different homes saved plans but was marked failed (job stats key). |
| F-002 | High | Fixed earlier (`3aa1910`), regression test kept | Car lift missing on the ground floor after a strip-passage merge. |
| F-003 | High | **Fixed in this upgrade** | Identical twin, 50×40 ft north, G+1 + lift: no plan (`HABITABLE_NO_WINDOW`). |
| F-004 | Medium | **Partly fixed (17 of 25)** | False `NO_FEASIBLE_LAYOUT` on wide, shallow multi-storey plots. |
| F-005 | Medium | **Fixed (recorded)** | Category-E: a legacy profile selected a 0-anchor plan while a 2-anchor option was shown. |
| F-006 | Medium | **Fixed** | API default Vastu profile differed from the web form (`vastu-common` vs `vastu-planwright-priority`). |
| F-007 | Low | **Fixed** | Twin entrance graded once for the building, not per home. |
| F-008 | Medium | **Fixed** | Seed-preview "seed only" runs were joined by the new anchor-first arrangements. |
| F-009 | Security hygiene | **Fixed in files; history not rewritten** | A JWT-shaped token from the local in-memory test server was stored in the campaign evidence and workbook. |
| F-010 | Low | **Fixed** | `scenario_matrix` failed when `backend/docs/` did not exist. |
| F-011 | Medium | **Open (diagnosed)** | Apartments with two flats per floor on 64–80 × 40–48 ft G+3: no plan. |
| F-012 | Low | Open | South- and west-road twins meet few anchors (e.g. 50×40 ft south: 1 of 6). |
| F-013 | Medium | **Fixed (scope reduced)** | The anchor-aware layouts cost exact anchors and 2–3× runtime on multi-storey wide plots. |

## F-003 – identical twin with a lift (fixed)

**Reproduction:** `B-LP-P-50x40-N-TWN-G+1-L1-PK00-…`, `…-PK10-…`, `…-PKA-…`.

**Root cause (proved):** the twin plans one home on its half with a `FootprintSpec` whose west side is `party`. On this
half the usual search finds nothing and the plan comes from a retry (`_retry`, the rectangular-house retry or the
closed-kitchen retry). All three built a new `LayoutGenerator` **without `context`**, so the retried half treated the
future party wall as an outside wall and put the Master Bedroom's and Bedroom 2's windows on it
(`plot.context = None` on the half's candidates; windows at x = 7,620 mm on the west wall). When both homes were joined,
those windows sat on the party wall: `HABITABLE_NO_WINDOW` ×11 and `OPENING_INVALID` ×1, and no pair passed.

**Fix:** `LayoutGenerator._passed_context()`; every retry keeps the half's (or a flat's) surroundings.
`backend/app/planning/generator.py`.

**Result:** all three campaign cases now plan (16–26 s, valid, entrance exact NE for each). Tests:
`test_campaign_regressions.py::test_f003_*` (both homes on every floor, no opening on any party wall).

## F-004 – wide, shallow multi-storey false infeasibility (partly fixed)

**Diagnosis (measured on `A2-DIMX-P-63x23-S-FPF-G+1-…`):** raising each limit alone,

| Change | Plans |
|---|---|
| layout trees 240 → 960 | 2 (valid) |
| ground early stop 120 → 400 | 0 |
| upper-floor early stop 24 → 80 | 0 |

With 960 trees the ground floor still has only **2 valid layouts of 1,676 trees** (most are pruned: "entrance room is
not on the road side", "room … missing from topology"); with 240 it has none. The workable arrangement is tree number
1,127 in the enumeration order (family `core-front`). Re-ordering by staircase position (tried, round robin over 12
position buckets) did **not** reach it, because many trees share that corner position; it was removed.

**Fix (final design):** one wider search at the **end** of the fallback chain, only when everything else has failed.
`LayoutGenerator._wide_search()` in `backend/app/planning/generator.py`:

- **When it runs:** only for a footprint with more than one storey, at least twice as wide along the road as it is deep
  (`WIDE_SHALLOW_RATIO = 2.0`), and with no cut-outs.
- **What it does:** reruns the whole generation once with 4× the layout trees (`WIDE_SEARCH_FACTOR`), capped at 960
  (`WIDE_SEARCH_TREES_MAX`), in the time left before the job deadline (at least `MIN_WIDE_SEARCH_S` = 20 s).
- **It never escalates twice,** and it keeps a twin half's or flat's surroundings (`_passed_context`).
- **What is unchanged:** the early-stop limits and every other plot.

This is a scoped budget change used only as a last resort, **not** the structural staircase-pocket enumeration the plan
describes; that remains the recommended next step.

Designs tried and dropped:

| Design | Result |
|---|---|
| Round robin over staircase positions | No gain. |
| Wider search on every wide, shallow plot from the start | 14 of 16 fixed, but 2–4× runtime on plots that already planned. |
| Wider search on the ground floor only | Still slow, and lost 60×24. |

**Result on the final code** (`evidence/f004_final.jsonl`, 2 cases in parallel, 300 s job deadline):

- **17 of 25 now plan, and every plan is valid.**
  - Fixed: 63×23, 70×23, 77×23, 56×23 and 75×24 one flat per floor; 74×23 duplex; 80×30 duplex, triplex and stilt;
    and eight stilt G+2 plots from 60×24 to 79×25.
- **8 still find no plan:**
  - 73×23 independent G+1;
  - 75×23, 76×26 and 68×23 triplex;
  - 75×27 and 73×28 stilt;
  - the 30×50 basement triplex;
  - the 60×40 one-flat-per-floor G+2 case.
  The last two are not wide or shallow, so the wider search does not apply to them. The six wide, shallow ones now use
  the whole job deadline (about 300 s) before reporting `NO_FEASIBLE_LAYOUT`; in the campaign they gave up after
  105–254 s.
- **The 10 wide, shallow plots that already planned** have identical Vastu scores and exact anchors. Each runs 0–9 %
  faster (522 s in total against 555 s), because the wider search never runs for them.

Tests: `test_wide_shallow.py` (63×23 ft one flat per floor now plans; the wider search is scoped and never runs twice).

## F-005 – Category-E selection (fixed by default; recorded for legacy profiles)

`B-PW-P-30x60-S-IND-G-…-VDB-2BHK-r12` (`vastu-detailed`): the selected plan met 0 anchors while a shown option met 2.

Making every profile rank anchor-first (selection policy 2) was implemented and **rejected on evidence**: 9 existing
tests failed for real quality reasons, e.g. a west-road 30×45 ft 2BHK dropped from Vastu score ≥ 75 to 57.8 and a
north-road G+1 door moved to the north-west. The legacy profiles grade a good-pada door as a met entrance; the anchor
policy does not, so the two objectives fight each other. The plan (§6.2) allows an explicitly chosen legacy profile to be
a different preference mode.

**Fix:** (1) the default profile is anchor-first (F-006), so a request that does not choose a profile selects the
two-anchor plan; (2) under a legacy profile, when the lead option meets fewer critical anchors than another shown
option, the lead option's ranking notes and compromises now say so (`selection._anchor_mode_note`). Tests:
`test_vastu_anchor_topologies.py::test_category_e_*`.

## F-006 – one default profile

`Preferences.vastu_profile` defaulted to `vastu-common` while the web form and `/capabilities` used
`vastu-planwright-priority`. Now `DEFAULT_VASTU_PROFILE = "vastu-planwright-priority"` in
`backend/app/schemas/requirements.py`. Saved requests keep their stored profile (persistence dumps every field).
Existing tests written for the old default now name `vastu-common` explicitly (pinned, not weakened): 22 added lines
in 7 test files, including the shared helpers `conftest.make_input` and `conftest.two_floor_outcome`, so every test
built on them runs under `vastu-common` as before. Each pinned test was first run with the old default restored and
passed; see `IMPLEMENTATION_REPORT.md` § Tests.

## F-007 – per-home entrances

`evaluate_anchors` measured one building entrance (whichever main door it found first). Each home now has an
`EntranceAnchor` with `scope="unit_entry_door"` in its own frame (`AnchorReport.unit_entrances`). For a twin, both road
doors replace the single building entrance in the anchor counts (2 entrances + 2 kitchens + 2 masters). For flats whose
doors open off a common lobby, the door is reported (`infeasible`, not a road entrance), never counted.
Example: 50×40 ft east twin, the old building entrance was a "compromise"; both homes' own doors are exact NE in their
own frames.

## F-008 – seed preview

`scripts/seed_preview.run_seed_only` replaced the enumerator, but the new anchor arrangements are added beside it. The
seed-only run now turns them off, and seed briefs name `vastu-common`, the profile the seeds were approved against.

## F-009 – token in campaign evidence

`docs/full-test-campaign/raw/api_results.jsonl` (check `auth.signup`) and the workbook's API sheet
(`xl/worksheets/sheet14.xml`) contained the first 200 characters of an access token issued by the **local in-memory
test server** started by `scripts/coverage_api.py` (not production). Both are redacted to `<redacted token>`; the
harness now redacts any JWT-shaped text before recording it. A scan of `docs/` and `backend/scripts` finds no token,
connection string or key. **The token remains in the history of the already-pushed commit `9252bae`.** Rewriting
published history needs the owner's decision; the token was signed with the local test server's key and grants nothing
on the hosted service.

## F-011 – apartments with two flats per floor (open)

`A2-DIMX-P-80x40-N-APT-G+3-U2-…`: the apartment slot model places the two flats as a road-side row and a rear row, each
**80 ft wide and 16 ft 8 in deep**, and fails with "no hall meets the corridor" (180 trees). It does not try the two
flats side by side around a central core, which this shallow footprint suits. An engine limitation, not a capacity
fact. Recommended: add the side-by-side slot pattern to `planning/apartment.py` and a capacity preflight that reports
which pattern was tried.

## F-012 – south/west twins (open)

With per-home entrances graded, the 50×40 ft south twin meets 1 of 6 anchors (entrances infeasible by road; kitchens and
masters mostly missed). The anchor-first family does not run for twins (it needs one home per floor). Recommended:
plan each half with the anchor family in its own frame.

## F-013 – anchor-aware layouts on multi-storey plots (fixed by narrowing the scope)

Found while measuring F-004. With the anchor-aware family (Phase 3) on, two of ten multi-storey wide plots that already
planned got worse; one got better:

| Case | Exact anchors without → with | Vastu score | Runtime |
|---|---|---|---|
| `A2-DIMX-P-61x23-N-TRI-G+2-…` | 2 → 0 | 63.5 → 27.4 | 49 s → 150 s |
| `A2-DIMX-P-68x26-S-DUP-G+1-…` | 1 → 0 | 41.3 → 34.4 | 46 s → 89 s |
| `A2-DIMX-P-56x21-E-IND-G+1-…` | 2 → 3 | 63.4 → 80.1 | 76 s → 73 s |

**Root cause (measured on 61×23):** the anchor-led ground floors are solved first and lead the stacking. Their upper
floors failed to stack around the staircase, so every candidate was a door arrangement, which set off the "relaxed
circulation" retry and then the compact retries; the anchor jobs ran again in each (`_anchor_jobs` called at 2 s, 73 s
and 144 s). With the family turned off, the same case takes 48 s with no relaxed retry.

**Fix:** `_anchor_jobs` runs only for a single-storey home (`n_floors == 1`). All three cases return to their baseline
scores. Single-storey results are unchanged (the 160-plot benchmark gained 27 exact anchors and lost none).
Test: `test_vastu_anchor_topologies.py::test_the_anchor_family_is_for_a_single_storey_only`.

**Still open:** a multi-storey version needs the anchor ground floors to be tried *after* the usual ones have stacked,
or to carry their staircase position into the upper-floor search. That would recover gains like the 56×21 case's.
Evidence: `evidence/f004_before_f013.jsonl` (with the family) against `evidence/f004_final.jsonl` (without).
