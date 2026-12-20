# Bug register – Vastu and generation upgrade

Branch `vastu-generation-upgrade` (merged into `main` at `234d74b`); follow-up fixes on branch `product-fixes-2`. Every entry was reproduced on this machine with
`backend/scripts/upgrade_probe.py` (campaign inputs, rules provider, in-memory auth, no production services).
Evidence files are in `evidence/`.

| ID | Severity | Status | Summary |
|---|---|---|---|
| F-001 | High | Fixed earlier (`1dd6f15`), regression test kept | Twin job with different homes saved plans but was marked failed (job stats key). |
| F-002 | High | Fixed earlier (`3aa1910`), regression test kept | Car lift missing on the ground floor after a strip-passage merge. |
| F-003 | High | **Fixed in this upgrade** | Identical twin, 50×40 ft north, G+1 + lift: no plan (`HABITABLE_NO_WINDOW`). |
| F-004 | Medium | **Fixed for 23 of 25** (product-fixes-2) | False `NO_FEASIBLE_LAYOUT` on wide, shallow multi-storey plots. Two remain open (F-015). |
| F-005 | Medium | **Fixed (recorded)** | Category-E: a legacy profile selected a 0-anchor plan while a 2-anchor option was shown. |
| F-006 | Medium | **Fixed** | API default Vastu profile differed from the web form (`vastu-common` vs `vastu-planwright-priority`). |
| F-007 | Low | **Fixed** | Twin entrance graded once for the building, not per home. |
| F-008 | Medium | **Fixed** | Seed-preview "seed only" runs were joined by the new anchor-first arrangements. |
| F-009 | Security hygiene | **Fixed in files; history not rewritten** | A JWT-shaped token from the local in-memory test server was stored in the campaign evidence and workbook. |
| F-010 | Low | **Fixed** | `scenario_matrix` failed when `backend/docs/` did not exist. |
| F-011 | Medium | **Fixed** (product-fixes-2) | Apartments with two flats per floor on 64–80 × 40–48 ft G+3: no plan. |
| F-012 | Low | **Improved** (product-fixes-2) | South- and west-road twins met few anchors (50×44 ft south: Vastu 43.6 → 63.3). |
| F-013 | Medium | **Fixed; multi-storey family restored** (product-fixes-2) | The anchor-aware layouts cost exact anchors and 2–3× runtime on multi-storey wide plots. |
| F-014 | Medium | **Fixed** (product-fixes-2) | Most solver calls went to layouts whose rooms could never fit; multi-storey jobs ran 33–60% longer than needed. |
| F-015 | Low | Open (diagnosed) | 60×40 ft flats G+2 with an 8 ft front setback and the 30×50 ft basement triplex still find no plan. |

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


---

# Follow-up fixes (branch `product-fixes-2`)

Measured with `backend/scripts/upgrade_probe.py` on the campaign inputs (rules provider, in-memory auth, no production
services), 2 cases in parallel. Evidence: `evidence/product-fixes-2/` (`*_before.jsonl` from `main@234d74b`,
`*_after.jsonl` from this branch).

## F-014 – most solves were spent on layouts that could never fit (fixed)

**Measured:** on `A2-DIMX-P-61x23-N-TRI-G+2-…` the solver ran 14,505 times in one job. 12,916 of those trees (89%) were
rejected by a size test built from the rooms' own minimums, and they took 32.5 s of the 39.3 s spent solving.

**Fix:** `backend/app/planning/fitbound.py`, called at the start of `solver.solve_tree` (not in its explain mode). It is
a lower bound on the space a slicing tree needs:

- each room's minimum short and long side, minimum area and aspect limit;
- the wall material the solver adds round each cell (`side_insets_mm`);
- the stair-core orientation rules;
- the solve's own caps (growth, circulation area, the core-lobby depth).

Rooms side by side share one band depth (or column width); that shared extent is tried in a few ranges, after a cheap
single-range pass. A tree it rejects is one the solver would find INFEASIBLE, so it cannot lose a plan; it is not a
search limit or a timeout.

**Soundness (measured):** every solve of 41 cases (single-storey, multi-storey, stilt, flats, apartments, twins) was
also run with the check switched off. Over 243,031 solver calls, the check never rejected a tree the solver sized
(26 cases and 171,315 calls on the first version, before the shared-extent ranges; 15 cases and 71,716 calls on the
final one).
Tests: `app/tests/test_fitbound.py` (a real generation must never have a sized tree the check rejects).

**Effect:** identical plans where a plan was found before, much less time:

| Set | Before | After |
|---|---|---|
| 30 multi-storey Vastu cases (`ms30_*`) | 809 s | 461 s; 29 identical, 39×40 west better (Vastu 23.1 → 45.4, 1 → 2 exact) |
| 25 F-004 cases (`f004_*`) | 4,158 s, 17 planned | 2,636 s, 23 planned; every case that planned before kept its score |
| 46 multi-floor, twin and apartment cases (`multi46_*`) | 837 s | 797 s; no case worse, 3 twins better |

## F-004 – remaining wide, shallow cases (fixed for 23 of 25)

With the solve time no longer spent on impossible trees, the existing searches reach further within the same deadline.
Newly planned (all valid): 73×23 independent G+1, 75×23 and 76×26 triplex, 68×23 triplex, 75×27 and 73×28 stilt
G+2. No limit or timeout was raised.

## F-015 – two cases still without a plan (open, diagnosed)

- `B-PW-P-60x40-W-FPF-G+2-…-SB-FR-…`: separate flats on three floors, an 8 ft front setback, so the footprint is
  54 × 30 ft (9.1 m deep). The second floor's 3BHK round the shared stair lobby is never sized (1,642 arrangements
  INFEASIBLE). **With a 4 ft front setback (10.4 m deep) the same brief plans (2 plans, 26 s).** The engine's message
  names the clash (master bath, master bedroom and staircase). Not proved impossible at 9.1 m; recorded as open.
- `B-BSMT-P-30x50-N-TRI-G+2-…-BGS[BSMT-STORE2]-…`: a 30 × 50 ft basement triplex; the first floor's arrangements
  round the staircase fixed by the ground floor are all INFEASIBLE (1,126) or oversized (116).

Recommended next step for both: carry the hardest upper floor's staircase position into the ground floor's search
(an upper-floor-led stacking with the shared stair lobby), not a larger budget.

## F-011 – apartments with two flats per floor (fixed)

`planning/apartment.py`: a second plate for two flats a floor, `side_plate()`. The two flats stand side by side, each
the full depth with an outside wall on three sides; between them is the core, its lobby on the road side and the stairs
(and lift) behind it. A flat class that cannot be planned now drops only the plates that need it, so the building fails
only when no plate is left. The workspace shows such a flat as "beside the core".

**Result:** all 14 campaign apartment cases that had no plan now plan, and every plan is valid (5.7–16.7 s).
Tests: `test_wave6_apartment.py::test_two_flats_side_by_side_tile_the_floor_round_a_central_core`,
`::test_a_wide_shallow_two_flat_building_is_planned_side_by_side`.

## F-012 – south/west twins (improved)

**Measured on `A2-DIMX-P-50x44-S-TWN-G-…`:** each half already got anchor-first layouts (7 of 16 sized), but identical
twins were only ever Home A and its mirror image or repeated copy:

- the mirror put Home B's south-east kitchen in its south-west corner;
- the copy put B's windowed rooms against the party wall, so the kitchen-exact half had no valid copy.

**Fix:** `LayoutGenerator._twin_own_frame()`. With an anchor-first Vastu profile, Home B is also planned on its own half
(party wall on its other side, ranked in its own Vastu frame) and paired with Home A's best plans. These pairs join the
mirrored and repeated ones, and the final ranking chooses.

| Case | Vastu before → after | Anchors per home |
|---|---|---|
| 50×44 ft south | 43.6 → 63.3 | before: both kitchens missed; after: none missed (one exact, one compromise each) |
| 66×22 ft north | 80.9 → 85.2 | 6 exact, unchanged |
| 75×28 ft west | 67.3 → 71.7 | 4 exact, unchanged |
| 42×34 ft north | 86.1 → 89.5 | 6 exact, unchanged |

Cost: Home B's own search adds time to some twins (75×28 west 6.4 s → 14.2 s, 65×40 east 6.4 s → 14.5 s; no score lost).
Test: `test_anchor_priority.py::test_a_south_road_twin_plans_each_home_in_its_own_vastu_frame`. South and west road
entrances remain infeasible for the north-east target, as before; that is a property of the plot.

## F-013 – multi-storey anchor family (restored, bounded)

- **Restored:** the anchor-first family runs on multi-storey ground floors again. Their layouts are stacked only
  **after** the usual ones, at most 6 staircase positions, and they never block the caps-relaxed retry.
- **Bounded:** a time share of 8% of the job's limit is shared by every generator of one job (`ANCHOR_TIME_SHARE`,
  `anchor_clock`). Only trees that pass `fitbound` are ranked.

**Result:** on the 30 multi-storey cases one improved (39×40 west, 1 → 2 exact anchors) and none got worse; the cases that regressed under F-013 (61×23,
68×26) keep their baseline; 56×21 keeps its gain (2 → 3 exact).

**Why it rarely adds anchors (measured):** on 72×41 ft east G+1 every ranked anchor tree is INFEASIBLE. The road-side
band must hold the parking, the stair core and the south-east kitchen together. The solver's clash core is the
staircase's long side, the lobby, the parking's long side and the kitchen's size cap, plus door access. On 47×44 west the
family produces 44 valid ground floors, but the west road already rules out the entrance target and the other two
anchors were exact. This is the arrangement's geometry, not the search budget.
Test: `test_vastu_anchor_topologies.py::test_the_anchor_family_runs_on_several_storeys_within_its_time_share`.

## Not changed, by design

The stilt parking's columns, infill walls and gate are drawn in the 3D view only. `viewer3d/structure.ts` calls them a
concept visualisation with indicative sizes, not a structural design; the 2D plan, PDF and DXF are the drawings a
builder works from, so they keep the parking open rather than show a guessed structure.
