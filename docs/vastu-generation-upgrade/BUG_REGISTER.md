# Bug register – Vastu and generation upgrade

Branch `vastu-generation-upgrade` (merged into `main` at `234d74b`); follow-up fixes on branch `product-fixes-2`. Every entry was reproduced on this machine with
`backend/scripts/upgrade_probe.py` (campaign inputs, rules provider, in-memory auth, no production services).
Evidence files are in `evidence/`.

| ID | Severity | Status | Summary |
|---|---|---|---|
| F-001 | High | Fixed earlier (`1dd6f15`), regression test kept | Twin job with different homes saved plans but was marked failed (job stats key). |
| F-002 | High | Fixed earlier (`3aa1910`), regression test kept | Car lift missing on the ground floor after a strip-passage merge. |
| F-003 | High | **Fixed in this upgrade** | Identical twin, 50×40 ft north, G+1 + lift: no plan (`HABITABLE_NO_WINDOW`). |
| F-004 | Medium | **Fixed** (product-fixes-2) | False `NO_FEASIBLE_LAYOUT` on wide, shallow multi-storey plots: 23 of 25 by F-014, the last two by F-015. |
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
| F-015 | Low | **Fixed** (product-fixes-2) | 60×40 ft flats G+2 with an 8 ft front setback and the 30×50 ft storage-floor triplex found no plan. |
| F-016 | Feature | **Added** (product-fixes-2) | South/west roads: a north-east main door reached by a walkway along the east (or north) setback. |
| F-017 | Low | **Improved slightly; open** | Multi-storey kitchens are exact in the south-east less often than single-storey ones (64% against 96% on the priority profile). Anchor-first ground floors now also plan round a staircase the floor above fixed (62.5% → 63.9%), and upper floors retry with the looser room-growth cap (→ 65.3% exact on the same 60 cases, mean Vastu 55.5 → 57.2, nothing lost). Flat-per-floor floors and south roads are the main remaining gap. |
| F-018 | Medium | **Fixed** (product-fixes-2) | Anchor-first layouts that missed an anchor stopped the usual retries; on flats they crowded out apartment layouts (e.g. 20×40 N Vastu 70.4 → 92.9). |
| F-019 | Low | **Fixed** (product-fixes-2) | A single-storey house with basement parking under a car lift (30×50 ft north) found no plan. |
| F-020 | Medium | **Fixed** (product-fixes-2) | Twins of two different homes, G+1 (60×50 ft west): no plan; each home got a common stair lobby and its ground floor used the whole time limit. |
| F-021 | Low | **Fixed: 10 of 10** | Wide, shallow plots (23–30 ft deep, about 2× as wide) with stilt parking and a lift, or a triplex: an upper floor no usual arrangement can size gets a linear arrangement (two rows of rooms beside the stair core, open terrace beyond), the stilt floor offers a core the floor's whole depth, and a short hall row ends in a terrace. All 10 campaign-v3 cases plan (13–216 s). |
| F-025 | Medium | **Improved (product-fixes-11); open on hosts with hyperthreading under heavy load** | The same input could get a weaker plan on a busy machine: the search's budgets read the wall clock. They now count the CPU time of the search's own threads, so a CPU shared out in turns (Render's case) no longer changes the plan; a test making every solve 5 ms slower in wall time keeps the plan on the new clock and loses the master bedroom on the old. Not fixed: where processes share physical cores (hyperthreading), CPU time itself grows ~10%, and a plan sitting at a budget's edge still flips (45×58 W house, 3+ runs at once on 4 vCPUs). |
| F-024 | Medium | **Fixed** | A big plot is first planned as a house sized to its rooms. If that try's best house was a door arrangement but a weaker usual house also planned, the whole plot was never searched (60×40 G+3, lift, ground-level basement parking: Vastu 62.2 instead of 84–85). Seen on Python 3.13; Render and CI run 3.12, which took the other path. |
| F-022 | Medium | **Fixed (baths, kitchens, pooja rooms, lobbies); stores partly; partly open** | Spare floor area piled into service rooms (1.9 × 5.2 m baths, a 37 m² kitchen, 4.8 × 2.3 m pooja rooms, 4.8 × 3.4 m lobbies, 3 × 5.6 m stores). Such a room is cut back to a usual size; the rest joins a room beside it or becomes a store, kept only where the plan stays valid and no worse. Samples: baths/kitchens 58 → 9 of 48 plans; pooja rooms 10 → 1 and lobbies 3 → 1 of 60 plans; stores 15 → 14 of 60 plans (product-fixes-6); then, sizing an option's oversized store again held to 2× its target, 21 → 17 oversized stores over every option of 59 plans, no Vastu score or key placement worse and one option 0.1 lower overall (product-fixes-12). The rest are wedged by the layout. |
| F-023 | Medium | **Mostly fixed (product-fixes-7, product-fixes-9); open on floors with storeys above** | Spare floor area piled into one hall (a 19'5" × 44'4" dining room beside 9 × 13 ft bedrooms, 40 × 60 ft). Surplus past 2× a room's size now weighs more (product-fixes-7), and a hall over 2.5× its size is cut back: the rest joins a bedroom or study beside it, or, on a top floor, becomes an open court with a gallery along one or both sides (product-fixes-9). 60 plans: halls over 4× 27 → 10, over 3× 51 → 26, no plan lost, Vastu of all options 65.1 → 65.2, overall score 75.9 → 76.4. |
| F-026 | High | **Partly fixed (product-fixes-14, -15, -16)** | Campaign v4: 150 cases scored 5+ Vastu points lower than in v3. Fixed in three rounds (ranking tie, wide-plot fallbacks, upper-floor retry timing, room-size measure in the search, the door guard and apartment flats on the linear measure, the relaxed pass after linear rows). Of the 15 multi-storey plans "not found" after round 2: 5 recovered, 3 are not lower when run alone on the same machine, 4 now lead with a plan meeting more critical anchors, 3 still lower (70 x 21 W, 75 x 23 S and 77 x 22 W triplex). Cost: wide stilt plots take about twice as long (median 85 -> 163 s, slowest 284 s). |
| F-027 | Medium | **Partly fixed (product-fixes-17)** | Wide stilt plots took about twice as long after F-026 round 3 (median 85 -> 163 s on the 35 wide multi-storey benchmark cases, slowest 284 s). Two causes cut: the usual search repeated after the linear rows found nothing (558 runs, 3 successes), and the whole plot's search plus its retries running a full time limit each. On the 35 cases the median is now 122 s and no plan was lost; the slowest is still about 290 s, because the search runs until its deadline. |
| F-028 | High | **Fixed (product-fixes-18)** | South- and west-facing houses were marked down because their road door could not reach the north-east; corner plots never compared their roads. The main door is now graded by a facing-aware nine-pada rule on its own side (FACING_ENTRANCE_RULE.md), and corner plots are planned with the door on each road. 28-plot matrix: doors on an approved pada 25 -> 28, kitchen and master bedroom exact unchanged (27 / 27), no plan lost. |
| F-029 | Medium | **Open** | With F-028, a 73 x 30 ft two-storey west-road house leads at 64.6 Vastu with the master bedroom out of the south-west, where the previous code's plan (every anchor exact; 70.8 when regraded) is no longer found. Test kept as a strict expected failure. |
| F-030 | Medium | **Fixed** | Campaign v5: two plots planned before F-028 and no longer did (65 x 21 ft north single-storey house; 42 x 23 ft east building with a flat on each floor). Both plan again (90.6 with every anchor exact; 68.3), and 69 x 20 ft east gains a plan. See F-030 below. |
| F-031 | Medium | **Partly fixed** | Shared-staircase buildings (flats on each floor, stilt) keep their common door in the road-side corner (pada 1–2, a fallback under F-028). The ground floors that put it on an approved pada (staircase along the road, lobby beside it) had no upper floor that could stand on that staircase. An upper-floor arrangement for it is added; it wins where it is the better house. Stilt floors with the staircase mid-front still get none. |
| F-032 | Medium | **Open (investigated)** | Stilt buildings whose shared staircase stands mid-front keep the door in the road corner: no upper floor fits on that staircase with the layouts the generator has. Two fixes to the F-031 layouts made on the way (a lost kitchen, columns on one side only). See F-032 below. |
| F-033 | Medium | **Fixed** | Living rooms with no window when the main door sits in the middle of their only outside wall (306 v5 cases, 137 of them the plan shown first). See F-033 below. |
| F-034 | Low | **Partly fixed** | Twin homes dropped their optional car bay even where one fits (40 x 60 ft east twin). See F-034 below. |
| F-035 | Low | **Fixed** | Character view: neighbouring houses filled the view, and the staircase rose over the cut walls. See F-035 below. |
| F-036 | Low | **Partly fixed (5 of 8)** | Living rooms still without a window after F-033: the window beside a door lost 50 mm at both ends of its gap. See F-036 below.
| F-037 | Medium | **Improved** | A kitchen or master bedroom missed its zone although a room of about its size stood there on the same floor. Rooms now trade places after sizing where that is better and no worse. See F-037 below. |
| F-038 | Low | **Improved** | A service room's spare piece too big for a store stayed in the room (a 23 m2 kitchen). On a floor nothing is built over, it now becomes an open court. See F-038 below. |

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

## F-004 – remaining wide, shallow cases (fixed: 23 of 25 here, the last two in F-015)

With the solve time no longer spent on impossible trees, the existing searches reach further within the same deadline.
Newly planned (all valid): 73×23 independent G+1, 75×23 and 76×26 triplex, 68×23 triplex, 75×27 and 73×28 stilt
G+2. No limit or timeout was raised.

## F-015 – the two cases without a plan (fixed)

Two generic causes, one per case. Both fixes add plans only where none were found before.

**1. A footprint too shallow for the stair core run front to back.** `B-PW-P-60x40-W-FPF-G+2-…-SB-FR-…`: separate flats
on three floors, an 8 ft front setback, so the footprint is 54 × 30 ft (9.1 m deep). Every arrangement had the shared
core as a lobby with a whole flight run back behind it (1.5 + 3.8 m); with a passage and a bedroom row behind them that
needs 9.8 m. The second floor's 3BHK was never sized, and the time limit ran out before the arrangements tried last.

- `topology._core_too_deep()` spots such a footprint (lobby + flight + passage + bedroom + walls deeper than it).
- `LayoutGenerator._turned_search()` is the **last** retry, run only when every other search (the retries and the
  wider search for shallow storeys) found nothing. It searches again with each arrangement followed by the same rooms
  with the core turned across the road (lobby beside the flight, one flight deep): `topology._turned_first()`,
  `LayoutVariant.turned_core`. Within it, turned layouts are kept on a floor only where the usual ones found nothing,
  and a floor pinned to a staircase that runs back from the road does not try them.
- A first version tried them inside the usual search. The full test suite caught two side effects: a stilt house lost
  its lobby-door ground floor, and the 63×23 ft flats were planned by the compact-rooms retry (1 plan, 34 s) instead of
  the wider search (2 plans, 10 s). Hence the last-retry design; both tests pass unchanged.

**2. A stair core sized among thin walls, pinned among thick ones.** `B-BSMT-P-30x50-N-TRI-G+2-…-BGS[BSMT-STORE2]-…`:
the ground storage floor is all shared rooms, so its staircase was sized with half an inner wall on each side
(57.5 mm). On the floors above, pinned to the same cells, the home's rooms meet the shared core with a party wall
(115 mm each side): the flight came out 3.79 m against the 3.80 m minimum, one 25 mm grid step short, and all 1,126
first-floor arrangements were INFEASIBLE.

- `solver.side_insets_mm(…, core_party=True)` gives the shared staircase, lift and core lobby the party-wall allowance
  on their inner sides.
- `LayoutGenerator._core_party()` asks for it on a floor of shared rooms only, under a floor where a home meets the core.
  It is a retry in `_run_house` (`_core_margin`), taken when nothing stacked, before any optional room is dropped.

| Case | Before | After |
|---|---|---|
| 60×40 west flats G+2, 8 ft front setback | no plan | 1 valid plan, 44 s (the last retry) |
| 30×50 north storage-floor triplex G+2 | no plan (66 s) | 2 valid plans, Vastu 78.7, kitchen and master bedroom exact, 28 s |
| 30×50 north storage-floor duplex G+1 (control) | 83.2 | 83.2 |
| 67×28 west flats G+1 (control: shallow, planned before) | 30.1 | 30.1 (same time, 12 s) |

**No other plan changed:** on the 76 multi-floor, twin and apartment benchmark cases every result is identical; total
time 1,258 s → 1,306 s (+4%, measured while the test suite ran alongside). Evidence: `evidence/product-fixes-2/f015_after.jsonl`, `bench76_after_f015.jsonl`.
Tests: `test_stair_core_fits.py` (both causes, and both buildings planned and valid; their briefs are
`scripts/scenarios/regression_60x40_west_flats_shallow.json` and `regression_30x50_storage_triplex.json`).

## F-016 – walkway to a north-east main door on a south or west road (added)

A south or west road cannot reach the north-east: a door on the road is at best a compromise there. A walkway along the
east setback (south road) or the north setback (west road) can lead to a main door in the north-east.

- `LayoutGenerator._side_path_entry()` / `_with_side_path()`: with Vastu on and an anchor-ranked profile, for one home
  (not a twin, an apartment or a stilt or parking ground floor), the house is also planned as if the walkway side were
  the road, then put back on the real road. It is validated and graded again there; the door counts as reachable only
  because the plan records the walkway (`Entrance.via = "side_path"`). Both sets of plans go to the final ranking.
- It runs where that setback is already at least 3 ft; with **"Walkway to a north-east door"** on (preferences step,
  `preferences.side_path_entrance`), a 1 m walkway is kept even with no setback, and the house gets narrower.
- The 2D plan, PDF and DXF draw the walkway and its centre line from the road to the door.

| 35×45 ft, 3.5 ft side setbacks | Before | After |
|---|---|---|
| South road, single storey | entrance infeasible | Vastu 92–94, all three anchors exact |
| West road, single storey | entrance infeasible | Vastu 98.8, all three exact |
| South road, G+1 | Vastu 49, 1 exact | Vastu 55.6, 2 exact (entrance and kitchen) |
| West road, G+1 | 2 exact | the road plan still ranks first (2 exact) |
| South road, no setback, walkway asked for | entrance infeasible | Vastu 98.4, 3 exact |

Tests: `test_side_path_entrance.py` (4), `frontend/src/tests/sidePathEntrance.test.tsx` (3). `test_explain.py`'s
ceiling-note job now uses the legacy `vastu-common` profile on its west plot: the note is only added when the plan shown
breaks a strict rule, and with the default profile that plot now gets its north-east door and breaks none.

## F-017 – multi-storey kitchens in the south-east (improved slightly; open)

**Campaign (all multi-storey cases, priority profile):** kitchen exact 69%, against 96% on single-storey plots. The
`vastu-common` profile (the API default before F-006) is lower still (31% multi-storey, 65% single). The misses cluster on
south and west roads, where the south-east is on or near the road side. The engine's own reason names what holds it:
the living room (61 south-road cases), the staircase (41), the car parking (33).

**Re-measured on the current code** (60 random multi-storey priority cases, twins and apartments aside, 72 kitchens):
exact 64%, compromise 10%, not met 26%, the same as the campaign on those cases. Two changes were tried and **not kept**:

| Trial | Kitchens exact | Other effect |
|---|---|---|
| Upper floors chosen by their anchor misses first (then score and wall alignment) | 64% (unchanged) | 5 cases lost Vastu score, 2 gained; +5% time |
| Kitchen and master bedroom pulled to their zones while sizing, at every strength | 64% (unchanged) | 4 worse, 6 better, +22% time |

**Why (measured):** the kitchen is not missed by ranking or sizing. The floors found simply have no south-east
kitchen to choose from. Example: `A2-DIMX-P-74x49-W-FPF-G+1-…`. The plot is far larger than the rooms, so the house is
sized to them (14.0 × 10.4 m), and the 52×39, 67×56, 74×49 and 79×36 west plots all give the same building (Vastu 32.8).
Its ground floor yields 2 layouts (kitchen exact in one); the first floor, pinned or leading, yields 4, none with
the kitchen exact. A roomier sized house (2.2× or 2.6×) does not help (18.9 and 30.4).

**Next step (not done):** an anchor-first arrangement family for upper floors and pinned floors (today only free ground
floors have one, `anchor_family.py`), built round the staircase cell, so a floor whose kitchen fits the south-east is
among the layouts at all. Evidence: `evidence/product-fixes-2/kitchen60_*.json*`.

**Third trial (after campaign v2, not kept):** upper-floor layouts cut round the pinned staircase were allowed for flat
floors too, with the stair-core lobby placed in a front/back or left/right strip. On the same 60 cases kitchens were exact
61.1% against 62.5% before, the mean Vastu score fell 54.7 → 53.8, 3 cases got worse (one 41.4 → no anchors met) and 1
better. Evidence: `kitchen60_after_f018.jsonl`, `kitchen60_trial_core_lobby.jsonl`. F-017 stays open; the anchor-first
upper-floor family above is still the recommended next step.

**Fourth step (product-fixes-10, kept): anchor-first ground floors under a fixed staircase.** On two storeys the upper
floor can lead: it fixes the staircase and the ground floor is planned round it. The anchor-first family sat out those
ground floors (`not fixed`), so a duplex whose plan came that way only had the usual families. Now:

- `generator.solve_floor`: the anchor-first trees are also built for a ground floor whose only fixed room is the
  staircase; `make_job` still drops every tree that cannot hold the stairs in that cell.
- `anchor_family.anchor_variants(balanced=True)` for those floors: the lane assignments are tried most-even first
  (by the rooms' target area). In the plain order nearly all of the 2,500 capped trees crowded one band and none could
  sit round fixed stairs (explain mode: `min_short`/`min_long` clashes); the even order only reorders the same trees.
  A free ground floor keeps its order (the even order there cost one case its south-west master bedroom).
- Their own time budget (`_pinned_clock`, the same 8% share). On the shared budget they used up the time of the
  anchor ground floors stacked later: 45×58 W two-storey fell 41.4 → 0.0 (master bedroom off the south-west).

Same 60 cases, old and new code on this machine, 2 at a time:

| | Before (`b282b04`) | After |
|---|---:|---:|
| Kitchens exact | 45/72 (62.5%) | 46/72 (63.9%) |
| Master bedrooms exact | 54/72 | 54/72 |
| Plans lost / gained | | 0 / 0 |
| Mean Vastu score | 55.5 | 56.1 |
| Scores changed | | 2, both higher: 57×21 S duplex 12.5 → 37.7 (kitchen not met → exact), 36×28 N duplex 73.8 → 86.1 |
| Total time | 1,270 s | 1,322 s (+4%) |

Tried in the same round and **not kept**:
- flat floors (a flat on each floor) in the free ground floors' anchor-first family: on the 11 flat-per-floor cases
  of the set, kitchens 11/23 → 9/21 exact and the 34×27 E building lost its plan (`fpf11_trial_flat_anchor.jsonl`);
- around-core upper floors for flat floors, with the shared landing lobby stacked in front of the stairs: the trees
  build (3,624, 395 pass the checks) but every one is infeasible at the area caps; the full set of edits together gave
  60.0% exact and lost the same plan (`kitchen60_trial_all_edits.jsonl`, `trial_all_edits.diff`).

**What is left:** of the 26 kitchens still not exact, 12 are on flat-per-floor buildings (their ground floors get no
anchor-first layouts, and the flat-floor trees cannot fit the shared stair core and lobby at the room-area caps) and
most of the rest are on south roads, where the south-east is the road side the car parking and entrance take. The next
step is an anchor-first family for flat floors that places the shared stair core first and fits the flat round it.
Evidence: `evidence/product-fixes-10/`. Tests: `app/tests/test_pinned_anchor.py`.

**Fifth step (product-fixes-13, kept): upper floors retry with the looser room-growth cap.** A house sized to its
rooms on a big plot keeps each room within 2.0x / 1.6x of its standard size (`ROOM_GROWTH`). When a ground floor finds
no layout within that, it is planned again with the looser cap (`ROOM_GROWTH_LOOSE`). Upper floors re-applied the usual
cap on their retry, so the retry was the first try over. Traced on `A2-DIMX-P-74x49-W-FPF-G+1-…` (2BHK below a 1BHK):
the first floor pinned over each ground layout found nothing (739 and 1,478 trees, all infeasible at the cap), so the
house came from the 4 layouts the free first floor gave (kitchen zones S, S, N, N), none with a south-east kitchen.
With the looser cap the same pinned floor finds 4-9 layouts, kitchens in the south-east among them.

- `generator._caps_base`: an upper floor's retry (`ground_room_caps` not True) takes the looser cap. It never drops the
  cap altogether, as the next retry of a ground floor does.
- Floors found on that retry are marked `loosened`. A house whose every stacking needed one also has its upper floor
  lead (`_upper_led`, as when those floors found nothing), and the usual ranking picks between them. Without this the
  four 2BHK-over-1BHK west buildings took a both-kitchens-exact plan scored 9.9 (master bedrooms off the south-west)
  in place of the 32.8 one; with it the 32.8 plan stays first and the kitchens-exact plan is shown as an alternative.
- A sized try whose best house has such a floor no longer returns at once: like the door houses it is held and ranked
  beside the whole plot's houses (`_loosened_cands`, `_run`). Found by the full suite: on the 60 x 40 ft four-storey
  building with a lift and a ground-level basement the sized house now planned (62.2 Vastu) and came back in place of
  the whole plot's 83.2 (`test_multistorey_door`). Rooms grown past the sized house's cap defeat the point of sizing it.

Same 60 cases, old and new code on this machine, 2 at a time:

| | Before (`e278842`) | Looser retry only | + upper floor leading | Kept (+ sized try held) |
|---|---:|---:|---:|---:|
| Kitchens exact | 45/72 (62.5%) | 55/72 (76%) | 47/72 | 47/72 (65.3%) |
| Master bedrooms exact | 54/72 | 45/72 | 52/72 | 53/72 |
| All anchors exact | 117 | | | 120 |
| Plans lost / gained | | 0 / 0 | 0 / 0 | 0 / 0 |
| Mean Vastu score | 55.5 | 55.7 | 56.6 | 57.2 |
| Total time | 1,943 s | 1,664 s | 1,759 s | 2,126 s (+9%) |

The second column was not kept: its 10 extra exact kitchens cost 9 master bedrooms, and 4 buildings fell 32.8 -> 9.9.
The third lost the 60 x 40 ft building's whole-plot plan. In the kept version 7 cases changed, each to a plan the
engine's own ranking places higher:

| Case | Score | Change |
|---|---|---|
| 72x46 S stilt G+2 | 25.5 -> 42.2 | kitchen not met -> compromise |
| 73x39 N flats per floor | 67.8 -> 91.0 | entrance compromise -> exact |
| 49x32 E duplex | 84.7 -> 75.1 | entrance compromise -> exact |
| 80x60 N triplex | 15.5 -> 51.4 | master bedroom not met -> exact |
| 70x32 S duplex | 31.7 -> 49.7 | kitchen not met -> exact; master bedroom exact -> compromise |
| 64x46 S triplex | 65.3 -> 68.9 | kitchen compromise -> exact; master bedroom exact -> compromise |
| 62x54 N triplex | 60.5 -> 73.5 | same anchors |

The improved cases take 47-62 s longer (the whole plot is now searched after the sized try), all well inside the
300 s limit.

**Still open:** 25 of 72 kitchens are not exact. The flat-per-floor misses on west roads (4 buildings, 8 kitchens) now
have a kitchens-exact alternative, but it loses both master bedrooms, so it is not the first option. The south-road
misses remain where the parking and entrance take the south-east road side. Evidence: `evidence/product-fixes-13/`.
Tests: `app/tests/test_upper_loose.py`, `app/tests/test_multistorey_door.py`.

**Full campaign v4 (all 14,319 cases, `5d14728`, against v3 at `a85bea7`):** kitchens exact 85.9% -> 86.8% of feasible,
master bedrooms 88.8% -> 90.1%, entrances 82.4% -> 83.4%; on G+2 kitchens 60.3% -> 66.8%, on G+4 27.4% -> 43.2%. These
numbers include PRs #9-#13 as well. One case dropped because of this change: 65x57 S flats per floor, 46.9 -> 20.6, the
whole plot's plan ranked over the held sized house by anchor deviation cost (same 3 exact anchors). See
`docs/full-test-campaign-v4/evidence/investigation.md`.

**Found on the way: plan quality depends on machine speed.** The anchor-first stacking runs on time budgets (8% of the
time limit, and a reserve before the deadline). On GitHub CI, and here with 6 runs at once, the 45×58 W two-storey house
misses its south-west master bedroom on the **old code as well** (6 of 6 runs), while it is exact on an idle machine.
So a busy or slower server (such as the Render instance) can return weaker Vastu plans for the same input. The budget
test therefore checks the two budgets directly, not that case's outcome. See F-025.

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

## F-018 – anchor-only results stopped the retries (fixed)

**Measured (campaign v2, 67 cases at least 5 Vastu points below the first campaign):** when every layout found was an
anchor-first one (`ANCHOR_FAMILY`) that still missed an anchor, `_run` returned them and the usual fallbacks (caps
relaxed, other families) never ran. On 20×40 ft north the usual search, once allowed to run, finds a plan with no
anchor missed. On apartment flats (a corridor on one side) the anchor-first arrangements took the time the flat
layouts needed.

**Fix (`generator.py`):** such results are held back (`_anchor_only`, `_without_candidates`); the fallback chain runs,
and both sets go to the final ranking together (`_with_anchored`), so nothing found is discarded. Flats with a corridor
side no longer get the anchor-first family (`_anchor_jobs_timed`).

**Rerun of the 2,298 affected campaign cases:** 4 PARTIAL → PASS; mean Vastu +0.2; 21 better by 5+ points, 2 worse
(both identical on the unchanged engine on this machine, i.e. timing). Drops of 5+ against the first campaign: 26 → 13.
Kitchen exact 89.1 → 89.3%, master bedroom 90.0 → 90.5%. Examples: 20×40 N 70.4 → 92.9; 72×24 N duplex 30.4 → 57.6.
Evidence: `evidence/product-fixes-2/f018_rerun_*`. Tests: `test_anchor_held.py` (3).

## F-019 – single-storey house with basement parking (fixed)

`A1-…-30x50-N-IND-G-…-B1` found no plan: no basement arrangement put the staircase touching only a side wall behind the
car-lift bay, which is where it must stand to align with the ground floor. **Fix (`topology.py`):**
`_basement_under_car_family()` – the car bay (with the lift) and the other bays across the front, and behind them three
arrangements of stair, lobby and an extra parking strip. It joins the basement's stilt families. **Result:** no plan →
4 valid candidates in about 5 s; other basement cases in the rerun gained 5–31 Vastu points, none lost a plan.
Test: `test_campaign_v2_gaps.py::test_a_single_storey_house_gets_its_parking_basement_under_the_car_lift`.

## F-020 – twins of two different homes (fixed)

**Measured on 60×50 ft west G+1:** each home was validated as an independent house with several floors, so it got the
separate-entry stair-core lobby meant for flats on each floor; and the ground solve used each home's whole time share,
so its upper floor was never tried.

**Fix:**
- `requirements.py`: a home of a twin keeps its inside staircase (no common lobby), via a context flag set while
  validating each home.
- `generator.py`: the ground floor of a multi-storey building may use at most half of the time left once it has usual
  layouts (`GROUND_TIME_SHARE = 0.5`); the batches it skips are counted as `SKIPPED_TIME_SHARE`.

**Result:** 60×50 W: no plan → 2 valid plans (about 85–90 s). 40×60 E twin 65 s → 50 s (Vastu 70.6 → 73.8); 50×40 N
153 s → 82 s (80.0 → 78.3); 35×50 S still correctly reported as not fitting. Tests: `test_campaign_v2_gaps.py` (2).

**Rerun of 230 stratified cases (twins, basements, slow multi-storey) against campaign v2:** 2 FAIL → PARTIAL, PASS and
PARTIAL otherwise unchanged; mean Vastu +0.59 (13 better by 5+, 5 worse); master bedroom exact 67.3 → 71.0%, entrance
24.8 → 23.0%, kitchen 58.3 → 57.3%. Three cases timed out: each was rerun alone on this machine (slower than the campaign
host) with the unchanged engine and gave the same result (75×22 E G+1 and 76×26 S triplex time out on both at 300 s;
56×22 S triplex 292 s on both). The rerun's runtimes (p50 29 → 40 s) were taken with 2 workers on a busier, slower machine and are not a
like-for-like comparison. Evidence: `evidence/product-fixes-2/f019_f020_rerun_*`.

## F-021 – remaining wide, shallow stilt + lift and triplex cases (measured; fixed below)

Seven cases still have no plan (e.g. 80×24 ft triplex, 73×28 ft stilt + lift). Measured: the pinned stilt core leaves
about 1.7 m behind the staircase on a 7.6 m-deep floor; two parking lanes plus a passage need more than 7.6 m; a
full-length passage breaks the passage proportion limit. With the staircase left free and only the lift pinned the upper floor
plans, so the next step is to plan the upper floor first and fit the stilt floor to its core. Two attempts (a
core-block arrangement and a lane-aware cut round the core) gave no plan and were reverted.

## F-021 – second attempt (product-fixes-3, not kept)

**80×25 ft north stilt + lift, G+1 (`B-PARK-…-PK10/PK11-…`).** Traced: on the 7.6 m-deep floor the first floor is only
ever planned with its lift in front of the staircase in a column in the middle of the floor, and only in the wider
search with the staircase inside the home (`stair_inside`, `compact_stair`). The stilt floor had no arrangement with its
core away from a side wall and its lobby beside the lift and stairs, so `_upper_led` found no ground floor under it.

- Tried: a stilt arrangement with the lobby the full length of a lift-over-stairs column in the middle of the parking,
  open floor behind it sized as the second parking area, used only on a floor pinned to a core above (`pinned_only`).
- Result: both 80×25 cases planned (2 valid plans; 163 s and 296 s). The **ground floor is sound** (core mid-front,
  lobby beside it, parking on both sides), but the **first floor is not**: it fits only with the size limits relaxed,
  giving a 22 × 12 ft common bathroom and a 23 ft kitchen (`evidence/product-fixes-3/f021_trial_80x25_*.png`). It passes
  validation, but it is not an accurate plan, so the change was **reverted**.
- **G+2 stilt + lift on 23 ft (7.0 m) deep plots:** the first floor finds no layout at all with the lift in front of the
  stairs (lift + flight + a bedroom row need more than 7.0 m). With the lift beside the stairs it plans (12 layouts),
  but only by stretching the lift shaft to about 4.4 × 3.5 m, and the stilt floor still could not match it. Not kept.
- A first version of the stilt arrangement, tried in every search, turned a 62×23 ft case from an explained "does not
  fit" (254 s) into a timeout (302 s); limiting it to pinned floors removed that cost. Recorded so it is not repeated.

**Next step (not done):** a linear arrangement family for wide, shallow upper floors (one row of rooms on a front or
rear passage, the core in line with them), sized under the strict caps, so the floor above a stilt has sensible layouts
for the parking floor to follow.

## F-021 – linear arrangement for wide, shallow upper floors (fixed: 10 of 10; product-fixes-8)

**Cause (measured on 80×25 ft N, stilt + lift, 2BHK above).** The stilt floor has 4 valid layouts; the first floor over
any of them had 0 valid of 341 arrangements (all INFEASIBLE, also with the room caps lifted). The usual families stack
rooms from the road to the rear and spread them across the full width, so on a 7.6 m deep, 24 m wide floor every
bedroom and hall would have to be far longer than its proportion limit allows.

**Fix.** `topology._linear_family`: on an upper floor at least twice as wide as deep, the home stands in two rows, each
one room deep. Halls and kitchen are in one row; bedrooms (each bath beside its bedroom) and the other rooms are in the
other. The stair core (lift, lobby, stair) stands in line, so it can sit wherever the floor below puts it. Behind the
stair goes an open terrace, a small room, or nothing. The rest of the width becomes an open terrace beyond the home's
far end, its target sized to the spare area, so rooms aren't stretched to fill it.
`LayoutGenerator.solve_floor` asks for these arrangements **only when no usual arrangement of that upper floor sizes**,
so a floor that plans today never sees them.

**Measured** (local, `LLM_PROVIDER=rules`, 300 s job deadline, 4 processes sharing 4 cores):

| Campaign-v3 case | Before (main 06c7b96) | After |
|---|---|---|
| 80×25 N stilt G+1, lift (2 cases) | no plan | valid plan, 25–31 s |
| 80×24 N triplex G+2 | no plan | valid plan, 121 s |
| 73×28 E, 75×27 S stilt G+2, lift | timeout | valid plan, 81–98 s |
| 62×23 E, 69×23 N, 76×23 W stilt G+2, lift | no plan | valid plan, 272–287 s |
| 76×26 S triplex G+2 | timeout | timeout |
| 80×30 E stilt G+2 (expected infeasible) | timeout | plan in 204–210 s when run with fewer processes; timeout in the loaded run |

**No-regression sample:** 40 valid multi-storey cases from campaign v3 on footprints ≥ 2× as wide as deep, seed 3,
old and new code run side by side.
- Valid plans: 38 → 39 (74×24 S stilt went from a timeout to a plan in 23 s). None lost.
- 30 of the 38 plans are identical. Mean Vastu went 42.7 → 43.6, with 57 → 56 exact anchors.
- 3 plans scored lower: 68×27 W stilt 24.0 → 14.2, 67×24 W stilt 18.3 → 14.4, 80×30 N triplex 69.9 → 67.8. On
  68×27 W (repeatable on both codes), an upper floor over the first stilt layout now plans in linear rows, so the
  house is found in 26 s instead of 87 s. The search no longer goes on to the later layout that the old code found,
  which scored higher on Vastu.
- 5 scored higher (up to +26.4). Some of the swing is the old code itself varying with machine load: 68×34 S gave
  14.6 and 43.4 on two runs.
- Median run time 42.9 → 39.8 s.

Evidence: `evidence/product-fixes-8/` (plans of 80×25 N and 80×24 N, rerun log, sample comparison).

**Follow-up (same branch): the last two cases and the slow ones.** 76×23 W planned only on its 11th retry (125 s
alone). Traced:
1. On a 7 m deep floor the lift and lobby on the road and the staircase behind them take the floor's whole depth. The
   stilt floor had no layout for such a core: every one put parking behind the staircase. It now also offers that core
   with all the parking beside it (`topology._stilt_family`).
2. The second floor (a lounge and two bedrooms with baths) had one hall in front of a 9.6 m row of rooms, so the lounge
   would have had to be about 2.7 times as long as it is deep. Where the room row is more than twice the halls' area,
   the hall row now ends in an open terrace sized to the difference (`LINEAR_SHORT_HALLS`), with the rest of the width
   open beyond the home. (A first version allowed this on any short hall row, without the end terrace: on 80×25 it gave
   a higher Vastu score, 72.9, but a 207 sq ft kitchen and 17 ft bedrooms, so it was narrowed.)
3. The usual search of such a floor tried about 1,500 arrangements at every stair position the stilt floor offered,
   all failing, before the linear rows. Once it has failed at 2 stair positions on a floor and planned at none, the
   linear rows go first there (`LINEAR_FIRST_AFTER`). A floor whose usual search plans anywhere keeps the usual order.

76×23 W now plans on its first search in 17–20 s, with no retries, but scores 0.0 on Vastu against 14.6 on the old
code's 11th retry. Its home sits east of the stair core, so the kitchen and master bedroom are out of their zones.

| Campaign-v3 case (final code, 4 processes on 4 cores) | Before (main) | After |
|---|---|---|
| 80×25 N stilt G+1, lift (2) | no plan | 12 s |
| 69×23 N, 76×23 W, 62×23 E stilt G+2, lift | no plan | 18–20 s |
| 80×30 E stilt G+2 | timeout | 25 s |
| 80×24 N triplex | no plan | 54 s |
| 73×28 E, 75×27 S stilt G+2, lift | timeout | 68–74 s |
| 76×26 S triplex | timeout | 182 s |

**No-regression sample, final code** (`evidence/product-fixes-8/no_regression_sample_40_final.txt`):
- valid plans 38 → 40 (75×23 S triplex and 74×24 S stilt went from timeouts to plans);
- mean Vastu 42.7 → 42.6, essentially unchanged; exact key placements 57 → 59;
- median time 43 → 22 s;
- 24 of 40 plans identical; of the 14 that changed, 7 scored higher and 7 lower.

The largest drops are 68×27 W stilt (24.0 → 15.0) and 77×22 W triplex (54.7 → 46.6). On the old code these took the
plan of a later, slower retry; on the new code a plan with linear rows on the upper floor is found 2–4× faster and the
retries don't run. 78×39 E triplex also shows 70.6 → 42.5 in this loaded run. Its usual search plans at some stair
positions and fails at others. Run alone on old and new code (`--workers 1`), it gives the same plan (70.6, 30 s on
both). Under load, time limits cut the usual search short, which on the new code can switch the linear rows on first.
The rule already applies only while the usual search has planned nowhere on that floor.


## F-025 – plan quality depended on the machine's load (improved; open under hyperthreading)

**Symptom.** A 45×58 ft west-road two-storey house got its master bedroom exactly south-west on an idle machine, but
not on GitHub CI, and not here with six runs at once (old code and F-017 code alike).

**Cause.** Every budget of the search read the wall clock (`time.monotonic`): the overall time limit, the ground floors'
share, the anchor-first budget (8%), the reserves kept for later steps (anchor ground floors are stacked only while 35%
of the time is left), the sized tries' share. Each solve is fixed work (one CP-SAT thread, a seed and a
deterministic-time cap), but a busy machine fits fewer of them into each budget, so the search stops at another point.
Render runs one worker on a shared CPU with two plans at once, so it is exposed the same way.

**Change.** `app/planning/workclock.py`: the search's clock counts the CPU time of its own threads (the generator's
thread, plus the pool workers' CPU time divided by their measured overlap, ~1.4 for two workers); every budget in
`generator.py` and `apartment.py` reads it (33 places). Kept on the wall clock: the job's own end
(`job_time_limit_seconds`; past it the clock reads infinity, and no deadline is set past it) and a backstop (the clock
never reads less than a third of the wall time elapsed). The CPU reading is capped at the wall time before the pace
is applied, so an idle machine searches exactly as long as before and only time the search did not get is given back.
Without the cap, one GitHub CI run of four returned a smaller sized-house plan (`test_multistorey_door.py`); the
likely cause, not proven, is solver threads overlapping more there than the 1.4 measured here, which runs the clock
ahead of the wall. Settings: `GENERATION_CLOCK=wall` restores the old behaviour;
`GENERATION_SPEED` scales CPU seconds for a host much faster or slower than the reference (default 1, exactly
repeatable; 0 times a benchmark at start-up, which spreads about ±15% between processes). Without per-thread CPU clocks
(Windows) it is the wall clock.

**Measured** (this machine, 4 vCPUs; tests on Python 3.12):

| Run | Result |
|---|---|
| Busy-machine test: every solve 5 ms slower in wall time (a CPU shared out in turns) | new clock: master bedroom exact; old clock: not met |
| 60 multi-storey cases, two at a time | new and old clock both give the idle plans, 60 of 60 |
| 45×58 W house, 3, 4 and 6 at once | both clocks miss the master bedroom (new: 1 of 4 exact at 4 at once) |

Why the last row stays open: the traces (`house45x58_trace_*.txt`) are the same solve for solve until the anchor
ground floors are stacked. Idle, 15.2 s of that 42 s step is left; under load, 13.2 s; they are stacked only while 35%
(14.7 s) is left. Runs sharing a physical core run slower in CPU time too (the benchmark: 0.11 s idle, up to 0.21 s
with six at once), so the CPU clock drifts ~10% and a plan this close to an edge still flips. A clock counting work done
(solver calls, layouts checked) would remove it; a first fit of such costs to the wall time was off by up to 5× per
case, so it is not done yet.

Tests: `app/tests/test_workclock.py` (8). The busy-machine test compares the same house with and without the
slowdown on one machine, since which plan an unslowed run reaches depends on the machine's own speed; it fails on the
wall clock. The ground-floor time-share test (`test_campaign_v2_gaps.py`) now runs at a set half-speed pace: a
machine twice as fast as this one finishes that ground floor inside its share (measured), so whether the share was
used depended on the CI runner. Evidence: `evidence/product-fixes-11/` (measured before the wall-time cap, with one
worker, where the CPU reading stays below the wall time anyway).

**Found on the way:** while wrapping `run()`, a method name clash made it skip the side walkway, the "why no plan"
explanation and the oversized-room trims; 7 tests caught it, fixed before any commit.

**CI, same branch:** the E2E workflow's MongoDB pull failed again, the AWS public mirror refusing anonymous pulls
("Data limit exceeded") as Docker Hub had. A service container names one image only, so a step now starts `mongo:7`
from the first of mirror.gcr.io, ECR Public and Docker Hub that serves it (mirror.gcr.io served it on the first run).

## F-024 – a sized try's weaker usual house stood in for the whole plot (fixed)

**Found** through the test `test_door_houses_of_a_sized_try_do_not_stand_in_for_the_whole_plot_search`, which passes
on GitHub (Python 3.12) but failed on the local Python 3.13 with Vastu 62.2 instead of ≥ 83.2. This isn't timing: the
run takes 61 s of its 120 s, and the result is the same for every hash seed. On 3.13 the sized try (a house sized to
its rooms, on a plot bigger than they need) planned a door arrangement (62.2) and also a weaker usual house (61.0).
The rule "return the sized try unless all its houses are door arrangements" then returned it, and the whole plot,
which plans at 84–85, was never searched. On 3.12 the sized try planned door arrangements only, so the whole plot was
searched. Render runs Python 3.12.5 (`render.yaml`), so the live service took the good path for this case. But the
rule depended on which weaker houses a try happened to find.

**Fix** (`LayoutGenerator._run`): the sized try is returned only when its **best** house is a usual one. When its best
is a door arrangement, all its houses are held and the whole plot is still searched, then ranked together
(`_with_held`, `_door_guard`).

**Measured:**
- The 60×40 case: Python 3.13 now gives Vastu 84.0 (was 62.2); Python 3.12 is unchanged at 85.0.
- 30 valid campaign-v3 cases on plots of at least 2,800 sq ft, old and new code on Python 3.12 (seed 5): all 30 plans
  identical, median time 8.5 → 8.3 s (`evidence/product-fixes-8/sized_try_sample_30_py312.txt`).

**Note:** on 3.13 this test still fails one assertion. The best house (84.0) now comes from the second sized try
(188 m²), not the whole plot, and the test checks the footprint is at least 95% of the plot. On 3.12, the version CI
and Render use, it passes as written.

## F-022 – spare floor area piling into service rooms (baths and kitchens fixed)

Found while checking the F-021 trial. 48 valid plans sampled from campaign v2 (4 per house-type group, seed 7) were
regenerated and every bathroom, toilet, kitchen, store, utility, pooja room, lobby and lift compared with its target
area: **15 plans** have at least one more than 2.5 times its target (37 bathrooms, 14 kitchens, 8 lobbies, 5 stores,
2 pooja rooms, counting both candidates). Examples: `B-SETBK-…40x60-E-IND-G+1…` first floor: two 1.93 × 5.18 m baths
beside 6.38 × 5.18 m bedrooms; `B-G5-…40x60-E-FPF-G+5…`: a 9.0 × 4.1 m (37 m²) kitchen. Evidence:
`evidence/product-fixes-3/oversize_sample48.jsonl`.

**Why (measured on the 40×60 G+1 case):** the upper floor holds only a lounge and two bedroom suites on a 13 m-deep
footprint, and its arrangement has no open terrace; the rear row's depth is shared by each bedroom and its bath, so the
bath takes the row's full 5.18 m. Strict caps limit a bath's area (10 m²), not its length, and the relaxed retry lifts
every cap. Two changes were tried on this case and **not kept**:

| Trial | First floor of 40×60 E G+1 |
|---|---|
| Before | baths 1.93 × 5.18 m beside 6.38 × 5.18 m bedrooms |
| Soft cost on a bath's / kitchen's length beyond 3.0 m / 4.8 m | unchanged (the only other place for the depth is an already oversized lounge) |
| Growth cap (2.0× halls, 1.6× rooms) on any upper floor over 2× its rooms' target areas | baths 5.64 × 1.91 m, and the slack moves into a 2.67 × 10.36 m passage |

Both show the same cause: the arrangement has nowhere sensible for the spare floor to go.

**Next step (not done):** give upper floors with much spare area an open-terrace leaf in their arrangements (as
`around_core` and sized houses already do), and keep a size cap on service rooms when caps are relaxed, measured on a
full campaign rerun so that no plan that exists today is lost.

### Fix (product-fixes-4): stretched baths and kitchens cut back (`planning/stretched.py`)

The search is unchanged. On the options a run returns (once, in the outermost `run()`, never inside the searches it
makes), each floor is checked for a bathroom longer than 3.0 m or a kitchen longer than 4.2 m that is also over 1.8×
its target area. Such a room is cut back along its length to 1.25× its target area (at least its own minimums) and
the rest of its cell becomes a store:

- off an attached bath: a **Dress / Store** area entered only from that bath's bedroom;
- off a kitchen: a **Pantry** entered from the kitchen;
- off a common bath: a **Store** off the hall beside it, or else entered only from the bedroom it backs onto.

A cut is only made where the room keeps its own door and its outside wall (for its window or ventilator), the store
can have a door, and the store is between 2 and 12 m² (a cut leaving a larger "store" would only move the problem).
Both ends of the room are tried. The floor is rebuilt (walls, doors, windows), the whole plan validated and scored
again, and the best cut is kept only when the plan stays valid with no new strict Vastu break, no exact anchor lost,
no new major layout flaw, the Vastu score not lower and the total at most 0.5 lower. Otherwise the option is kept
exactly as planned, and the order of the options never changes.

**Measured** on the same 48 sampled plans, unchanged code against new code, on the same machine
(`evidence/product-fixes-4/oversize_sample48_{before,after}.jsonl`):

| | Before | After |
|---|---:|---:|
| Baths / kitchens over 2.5× their target (both options of each case) | 58 | 9 |
| Plans with one | 10 | 6 |
| Options returned | 141 | 141 |
| Stores added (2.2–10.2 m²) | – | 85 |
| Total run time (3 cases at a time) | 1,263 s | 1,370 s |

`40×60 E G+1` first floor: each bath 1.93 × 5.18 m → 1.93 × 2.34 m with a 1.93 × 2.84 m dress / store area off its
bedroom; the first option's Vastu 83.5 → 88.1 (its one strict break, a long bath reaching into the south-west, is
gone), total 84.8 → 86.3 (`evidence/product-fixes-4/f022_40x60_first_floor_{before,after}.png`).

**What is still oversized, and why** (each checked case by case):

- `35x44 W` and `52x32 N` flats on each floor: kitchens 6.6 × 3.1 and 8.1 × 3.8 m. The only cut that keeps the
  kitchen's door costs its exact south-east anchor (and 3.8 Vastu points), so it is not made.
- `25x60 S` flats: a 4.9 × 1.9 m common bath. The only end that keeps its door is the inner one, which would leave the
  bath without an outside wall for its ventilator.
- `40x60 E` stilt G+2 with lift: 5.5 × 1.85 m baths, where every cut costs more than the allowed 0.5 (a wet wall that
  two baths share is split by the store).
- `40x60 E` triplex with a basement theatre: a 12.2 × 4.2 m bath; cutting it would leave a 44 m² store (over the 12 m²
  limit). This floor needs a different arrangement (an open terrace), not a cut.
- Lobbies, stores and pooja rooms over 2.5× their target (13 rooms in the sample) are not addressed by this change.

**Tests:** `app/tests/test_stretched_rooms.py` (the cut, rooms left alone, no lost door, no room-sized store, the
40×60 case end to end). Two tests changed, with the reason in each: `test_explain` now uses a brief whose first
option still breaks a strict rule (the 30×40 west plan's only break was its long common bath, now cut, 59.6 → 66.0
Vastu), and `test_seeds` compares the generator with the seed's plan as the search finds it (the cut, applied only
to returned options, would lift the seed's own 30×40 plan from 89.7 to 98.5 while the search's copy of that layout
does not get it).

**Next step for the rest:** an open-terrace leaf on roomy upper floors (unchanged from above).

### Fix (product-fixes-5): pooja rooms and lobbies too

The same step now covers **pooja rooms** (longer than 2.4 m and over 1.8× their 2.5 m² target, cut back to 1.25×) and
**lobbies** (longer than 2.7 m and over 2.5× their 4 m² target: a lobby's cap allows about twice its target; cut back
to 1.5×). Changes to the step, which also apply to baths and kitchens:

- **The spare piece may join a room beside it** (living, dining, family lounge, bedroom or study of the same home, not
  one open to the floor above) when the two make a rectangle, instead of becoming a store. The guard picks whichever is
  best.
- **Both sides of a room are tried**, so a nearly square lobby can give a strip to the room beside it.
- What is kept still meets the room's own minimum sizes (inside its walls) and its proportion limit.
- A pooja room's store opens off the hall the pooja room opens off, or else off the pooja room itself
  (**Pooja Store**, for the puja things). A lobby's store opens off the lobby. Only baths and kitchens must keep an
  outside wall; for a lobby, that every room is still reachable is checked by validating the rebuilt floor.
- **Floors laid out on the finer base grid** (flats on each floor and other sub-searches) were skipped before
  because their rooms looked off the run's own grid; each floor is now read on whichever of the two grids it sits on.

**Measured** on 60 valid plans from campaign v2 (30 with a pooja room, 30 multi-storey; seed 11), unchanged `main`
against new code on the same machine (`evidence/product-fixes-5/oversize_sample60_{before,after}.jsonl`):

| Over 2.5× target (both options of each case) | Before | After |
|---|---:|---:|
| Pooja rooms | 10 (6 plans) | 1 (1 plan) |
| Lobbies | 3 (2 plans) | 1 (1 plan) |
| Baths and kitchens | 14 (7 plans) | 13 (7 plans) |
| Options returned | 159 | 158 (the one case returns 2 on both when run alone) |

`60x40 S` ground floor: pooja room 4.47 × 2.03 m (14'8" × 6'8") → 1.47 × 2.34 m with a Pooja Store beside it, and
the 5.3 × 2.7 m entrance foyer → 2.1 × 2.7 m with a store off it (`evidence/product-fixes-5/f022_pooja_60x40_{before,after}.png`).

**Tests:** `app/tests/test_stretched_rooms.py` adds the pooja room, the lobby giving its strip to a bedroom, a room
open to the floor above left alone, and the store names. Full backend suite: 740 passed, 6 skipped.

**Still oversized, and why:**

- `60x40 N` pooja room 2.4 × 5.2 m (one of two options): every cut is rejected by the guard.
- `59x25 N` flats' common lobby 8.4 × 2.7 m: it is the hall between the living room at one end and the staircase at
  the other, so it cannot be shortened; its strip would make a 17 m² store (over the 12 m² limit).
- Stores and utility rooms over 2.5× their target (15 in this sample, mostly basement and stilt-floor storage) are not
  addressed.

### Fix (product-fixes-6): stores and utility rooms, partly

**Stores and utility rooms** over 2.0× their 3 m² target are now cut back to 1.5×. Their strip never becomes another
store (a store off a store helps nobody): it is only given to a living, dining, lounge, bedroom or study beside it.
Two general additions to the step, which apply to every room type it covers:

- **The kept part is lengthened just enough to keep its door** (up to the size at which it would count as stretched
  again), where the room it opens off meets only part of its side.
- **A strip that lines up with a room along the side** is given to that room (the two make a rectangle). When what is
  left would then be too short, the room borrows the little it needs from the room across its other end, which must
  keep its own minimum sizes and proportion. Example, 40 × 60 ft south, second option (`evidence/product-fixes-6/f022_store_40x60_{before,after}.png`):
  a 9'0" × 18'4" store whose door to the dining room is only along its far end; the living room beside it takes
  most of it (19'5" → 28'10" wide), and the store (now 9'0" × 4'7") keeps its door by taking 1'4" from the study
  (14'3" → 12'11").

As before, every change is kept only where the plan stays valid and no worse. Tests: `app/tests/test_stretched_rooms.py`
(store joins, no store from a store, the lengthened kept part, the side join with a borrow). Full backend suite: 745
passed, 6 skipped.

**Measured** on the same 60 plans (unchanged `main` at `89cabbf` against new code, same machine,
`evidence/product-fixes-6/oversize_sample60_{before,after}.jsonl`): stores over 2.5× their target **15 → 14** (9 → 8
plans); pooja rooms, lobbies unchanged (1, 1). Baths and kitchens counted 11 → 13 and options 157 → 159 because two
cases returned one more option in this run; each, run alone on both codes, returns the same options with no oversized
room, so the difference is machine load, not the change.

**Not fixed, and why** (every remaining store in the sample was traced):

- **Store between a study and a pooja room or bath** (30 × 40 E, 30 × 50 S): the dining room it opens off meets it
  only near the study; the only room that could take its strip is the study, at that same end.
- **Long, shallow store** with a study across one long side and the pooja room across the other (60 × 40 S, 4.78 ×
  1.93 m): no cut leaves a store within its proportion limit that a neighbour can take the rest of as a rectangle.
- **Store between the kitchen and a bath** (60 × 40 W and N, 2.03 × 4.98 m): the rooms at its ends are wider than it.

These come from how the floor is divided in the first place (the store shares a column with rooms whose sizes are
tied to the rooms beside them), so trimming afterwards cannot fix them. The fix would be a layout family that puts
the store in a pocket of its own size (beside the kitchen or the stair), or letting a store open off the living room
(a catalogue change for every plan). Not done in this round.

### Fix (product-fixes-12): stores sized again, held to a usual size

**Change** (`app/planning/generator.py`, `_held`). After the options are chosen, each option whose store or utility room
is over 2.5× its target has that floor's own arrangement (the same slicing tree, mirror image, staircase and caps)
sized again with the room held to 2× its target. The held version takes the option's place only where:

- the floor alone is no worse: floor score, Vastu score, every key placement (exact / compromise), strict Vastu breaks,
  and no bath, toilet, kitchen, pooja room, lobby, store or utility room is oversized that was not already;
- the whole building still passes every check and scores no lower, overall and for Vastu (every rule graded as well,
  every key placement as good).

The options shown and their order are never changed. Houses only (twins and apartments are planned by other paths).

**Measured** (60 sample plans, every option, `main` at `507965f` against new code, same machine; one case timed out on
both; `evidence/product-fixes-12/sample60_main.jsonl` and `sample60_held_stores.jsonl`):

| | `main` | Now |
|---|---:|---:|
| Stores and utility rooms over 2.5× their target | 21 | 17 |
| Baths and kitchens / pooja rooms / lobbies over 2.5× | 14 / 4 / 1 | 14 / 4 / 1 |
| Options (59 plans) | 156 | 156 |
| Best plan: mean Vastu, exact key placements | 71.87, 102 | 71.87, 102 |
| Plans unchanged | – | 56 of 59 |
| Time, median ratio per case | – | 1.06 (1.04 on cases the step never touches: machine variation) |

The 4 options changed (40 × 60 S twice, 40 × 60 E): each has a usual store, the same key placements, and Vastu equal or
higher (one +0.5). One is 0.1 lower overall (83.7 → 83.6): the check is made before the later room trims, which then
treated the two versions slightly differently.

**Two earlier versions, rejected** (evidence kept): sizing every oversized store again *during* the search and letting
both versions compete (`sample60_rejected_try_unguarded.jsonl`) fixed 21 → 14 stores, but one first plan lost its
exact south-east kitchen (30 × 50 S, Vastu 96.1 → 95.1, because the overall score still rose), a third option was
replaced by a much weaker one (40 × 60 S, Vastu 25.7 → 0), and a new oversized pooja room appeared. Guarding it
inside the search (`sample60_rejected_try_in_search.jsonl`) still changed which third option was shown. On 30 × 50 W
the held store only moved its spare area into the pooja room (cut into a "Pooja Store" later): the same storage under
another name, so it is not counted as fixed and the guard now turns it down.

**Still oversized (17), and why:**

- 10 on the three 60 × 40 ft houses (W, N, S, every option): every held sizing of their arrangements is infeasible (the
  store shares a column with rooms whose sizes fix it: 2.03 × 4.98 m beside the kitchen; 4.78 × 1.93 m between the
  study and the pooja room). Holding to 2.45× instead found layouts for 60 × 40 N, but they rank lower and are never
  shown.
- 7 on other houses (30 × 50 S three options, 30 × 50 N, 30 × 50 W, 40 × 60 W, 40 × 60 E's third option): the held
  version was infeasible or turned down. Traced: 30 × 50 S (its first option would lose the exact south-east kitchen)
  and 30 × 50 W (the spare area would only move into the pooja room). The other five were not traced one by one. Splitting such a store into a "pantry" and a store off the same kitchen was considered and not done:
it would put a wall through the same 10 m² of storage and change the count, not the house. What remains needs a layout
that gives the store a pocket of its own size (beside the kitchen or the stair). Tests: `app/tests/test_held_store.py`.

## F-023 – spare floor area piled into one hall (mostly fixed; open on floors with storeys above)

**Seen:** 40 × 60 ft south, 3BHK + pooja, study, store, single storey, second option: a 19'5" × 44'4" (863 sq ft)
dining room beside 9 × 13 ft bedrooms. The plot is about twice what the rooms need, so half the floor is spare.

**Why (measured):** two things together.

- When a floor is sized, growth past a room's target costs `over_weight / target` per m², lowest for the living and
  dining rooms (0.06 and 0.14 per m² past 1.3×, against 0.21 for a bedroom and 0.36 for the study), so the spare
  area goes to them. In this layout the dining room is a full-depth column, and widening the side columns would grow
  the baths and pooja room too, which costs more.
- The **room-size score** (`scoring.area_fit`) was linear: 60 m² of surplus in one room scored the same as 15 m² in
  each of four rooms. So neither the floor search nor the final ranking could prefer the balanced layout.

**Fix:** `scoring.area_fit` weighs the part of a room's surplus past 2× its target at 2.0 instead of 0.75
(`FAR_OVER_STEP`, `FAR_OVER_FACTOR`). That part also counts in the measure's base, so one swollen room cannot pin the
score at 0. Passages and lobbies keep their linear measure (the stretched-room step and the halls' caps see to them).
Nothing is capped and no layout is removed: balanced layouts are preferred where they exist.

**Measured** on the 60 sampled plans, unchanged `main` (`a85bea7`) against new code, same machine
(`evidence/product-fixes-7/sizes_sample60_{before,after}.jsonl`):

| | Before | After |
|---|---:|---:|
| Options with a hall over 4× its target | 33 | 27 |
| Options with a hall over 3× its target | 57 | 50 |
| Options returned / cases with no plan | 158 / 0 | 162 / 0 |
| First option: mean Vastu | 70.5 | 70.4 |
| First option Vastu lower by more than 2 points | | 1 (40 × 60 E, *low* Vastu strength: 93.4 → 85.5) |
| Best Vastu among the options (mean) | 70.9 | 71.4 (5 better, 2 lower by ≤ 7.9) |
| Run time, 60 cases | 899 s | 944 s |

On the 40 × 60 ft south plot the user asked about, the first option is unchanged (hall 3.8× its target, Vastu 60.4).
The second option's dining room is now 17'7" × 38'1" (671 sq ft, 6.5× its target) instead of 19'5" × 44'4" (863 sq ft,
8.4×), and its Vastu 79.6 instead of 38.1 (`evidence/product-fixes-7/f023_40x60_south_option2_{before,after}.png`).
That is better but still far too large: the third option (its mirror image) keeps a 7.9× hall, and its Vastu fell
38.2 → 26.6. (An unbounded version of the weighting gave a 350 sq ft dining room here, but it pinned some plans' size
score at 0 and so was not kept.)

**Tests:** `test_layout_quality.py::test_area_fit_prefers_spare_area_shared_out_to_one_room_swallowing_it`.
`test_multistorey_door.py::test_door_houses_of_a_sized_try_do_not_stand_in_for_the_whole_plot_search` asserted a total
of 81.9; the unchanged code returns the same plan (Vastu 85.0, the whole plot's footprint, the same arrangement), scored
83.2 there and 80.0 now, because its upper floors' rooms are well past twice their size. The test now checks the
Vastu and that the plan covers the whole plot (what it guards: the sized try's smaller house must not stand in).

**Tried and not kept:**

| Trial | Result |
|---|---|
| A flat cost per m² for any room past 2× its target, in the sizing model | Hall 8.4× → 7.4×; two options lost 11 and 34 Vastu points |
| Capping rooms (2× halls, 1.6× others) on any floor with 1.7× the area its rooms need | The spare area moved into a 306 sq ft foyer and a 434 sq ft lobby; with the lobby capped too, the caps found no layout and the uncapped retry returned the same |
| Sizing the house to its rooms from 1.9× (not 2.3×) the rooms' area | A 278 sq ft lobby; Vastu of the options 50 / 15 / 9 |
| The new weighting from 3× (not 2×), or on passages and lobbies too | Fewer halls fixed; with passages, the 30 × 40 E benchmark's 100-Vastu plan lost first place to a 99.5 one |

**Still open:** the remaining over-size halls come from layouts whose full-depth hall column has no balanced
alternative. Foyers and parking also take spare area on such plots (221 and 398 sq ft in the second option above). A
layout family for roomy ground floors that leaves an open court or garden inside the footprint would be the next
step.


### Second step: swollen halls cut back, the spare area an open court (product-fixes-9)

The weighting above made balanced layouts win where the search had one; it could not help where every layout the
floor's search found had one full-depth hall column (the 6.5× and 7.9× dining rooms above). Such a hall is now cut back
after the plan is made, by the same step that cuts back stretched baths, kitchens and stores (`planning/stretched.py`):

- **Which halls:** a living room, dining room or family lounge more than 2.5× its target area and longer than 6 m
  (`HALL_TYPES`, `STRETCH_AREA_FACTOR`). It keeps 1.6× its target, and at least its own minimum sizes, allowing
  450 mm for an outside wall (`HALL_WALL_MM`; with 250 mm the 40 × 60 ft third option's kept dining room came out
  7'8" wide, under its 7'10½" minimum).
- **Where the rest goes:**
  - to a bedroom or study beside it, only while that room stays within 2× its own target (it never just swells
    another room) and never to another hall;
  - or, on the top floor, an **open court** off the hall, open to the sky. Where rooms opened off the hall along the
    cut part, a 1.2 m gallery runs along one side of the court, or one along each side with the court between them
    (at least 2 m wide), so every room is still entered as before. A gallery is passage the floor did not have, so
    it is offered only for a hall over 3× its target (`GALLERY_FROM_FACTOR`): on a compact 30 × 40 ft floor whose
    bedroom and kitchen open off a 2.8× living room, a passage is wasted floor (`test_privacy_passage`, from a
    reported house), and the room is left as it is.
- **No court with a floor over it:** only on the top floor, and not on a typical floor that stands for several
  (an 80 × 60 ft G+4 apartment's first floor stands for four; a first version put courts there).
- **Repeated floors keep their layout:** a floor the generator repeated from the one below (the same rooms, solver
  status `REPEATED`) keeps its halls as they are, so it still matches the floor below (`test_tall_houses`).
- **The options are ordered again:** this step runs after the options are chosen, and a cut can raise an option's
  overall score (option 4 of a test house went 90.8 → 92.8 and sat last). `selection.reorder` orders the same options
  again by `select_final`'s rules, with its labels, ranks and notes; which options are shown never changes (an
  attempt to re-run `select_final` itself changed which alternatives qualify, from the smaller pool).
- **Kept only when no worse:** the plan must stay valid, with no new strict Vastu break, no exact anchor lost, no new
  major layout flaw, the total at most 0.5 lower, and no Vastu rule falling to a worse outcome. Vastu may be at most
  1.0 point lower for a hall (`HALL_VASTU_TOL`): a dining room swollen over much of the house covers more of its
  preferred zone than a usual one, so its own credit drops a little (0.84 → 0.62 on the 40 × 60 ft south plot; the
  rule stays "partly met"). Otherwise the option is kept exactly as planned.

**The 40 × 60 ft south plot the user asked about** (`evidence/product-fixes-9/f023_40x60_south_option{1,2,3}_{before,after}.png`):

| Option | Before | After |
|---|---|---|
| A | largest hall 3.8× its target, Vastu 60.4, total 71.7 | largest hall 2.5×, a 154 sq ft open court between galleries; Vastu 60.4, total 75.5 |
| Alternative 1 | 671 sq ft dining room (6.5×), Vastu 79.6, total 80.2 | dining room 1.6×, a 214 sq ft open court between galleries; Vastu 78.7, total 82.2 |
| Alternative 2 | 808 sq ft dining room (7.9×) and a 458 sq ft living room, Vastu 26.6, total 64.1 | dining room 1.7× with a 303 sq ft court; living room 241 sq ft with an open forecourt; Vastu 25.7, total 67.4 |

**Measured** on the same 60 sampled plans, `product-fixes-8` (`a49df60`) against the new code, same machine
(`evidence/product-fixes-9/halls_sample60_{before,after}.jsonl`, `halls_sample60_ids.txt`):

| 60 cases, 160 options | Before | After |
|---|---:|---:|
| Options with a hall over 2.5× its target | 69 | 46 |
| … over 3× | 51 | 26 |
| … over 4× | 27 | 10 |
| Options returned / cases with no plan | 160 / 0 | 160 / 0 |
| Options unchanged | | 113 |
| Vastu, mean of all options | 65.1 | 65.2 |
| Total, mean of all options | 75.9 | 76.4 |
| First option: mean Vastu | 70.4 | 70.6 |
| Options with lower Vastu (each case's options matched best to best) | | 5, by at most 0.9 |
| Cases whose first option changed | | 14, each to an option with a higher total |
| Run time, 60 cases (2 at a time) | 832 s | 879 s |

In 14 cases the first option shown changed, because the cut raised another option's total past it: for example
40 × 60 ft west, from Vastu 90.0 / total 84.0 with a 7.7× hall to Vastu 97.9 / total 86.4 with a 1.6× hall.

**Still open:** the 10 options still over 4× (`halls_sample60_after.jsonl`). Their halls are on floors with storeys
above (a 40 × 60 ft G+4 house's 8.1× halls, an 80 × 60 ft G+4 apartment's typical floor, a 57 × 31 ft G+1's ground
floor), where a court would have a floor over it and no bedroom beside the hall can take the area; or every cut was
worse (40 × 60 ft east, 4.05×). A lightwell through every storey, or a balcony or sit-out on the floors above, would
be the next step there.

**Tests** (`test_stretched_rooms.py`): the court and its galleries keep the old cell exactly and the way to every
room; no court where a floor is built over the hall, nor on a typical floor that stands for several; a hall's spare
area never moves into another hall or swells a bedroom past 2×; and the 40 × 60 ft south plot's three options all
valid with every hall at most 2.6× its target. The existing ranking, privacy and repeated-floor tests
(`test_selection`, `test_generator_validator`, `test_privacy_passage`, `test_tall_houses`) caught the three problems
above and pass unchanged.
## F-026 – the 150 Vastu score drops between campaigns v3 and v4 (partly fixed)

**What.** Campaign v4 (engine `5d14728`) against v3 (`a85bea7`): 150 cases scored 5 or more Vastu points lower. 107 kept the
same critical anchors, 32 lost one, 11 gained one.

**How it was traced.** The 16 largest drops and 8 single-storey ones were run at every engine commit between the two
campaigns (`evidence/product-fixes-14/bisect_16_largest.txt`). The drops came from four changes:

| Commit | Change | Effect |
|---|---|---|
| `573825a` | room sizes (F-023 part 1) | overall scores moved; a plan 1.5 points behind with 11.4 more Vastu (39×31 N, 98.8) stopped leading |
| `323abbf` | linear rows for wide, shallow floors (F-021) | 6 wide two- and three-storey plots: the linear houses ended the search, so the retries that planned their better houses never ran (73×30 W: 57.9 -> 11.4) |
| `efcf885` | hall trim, options ordered again | a trim removed a strict break on another option, which then led by the rule "fewer strict breaks first" (six 48×23 S plots: 64.5 -> 53.4) |
| `5d14728` | looser upper-floor retry (F-017 round 5) | its retries ran first and used the time the fallbacks had (60×40 N stilt: 71.5 -> 57.2; 65×57 S flats) |

**Fixed.**

1. *Ranking tie* (`selection._lead`): a plan with clearly more Vastu may lead when it is behind overall by up to 1 point per
   5 Vastu points of lead (at most `NEAR_TIE_HIGH`, 4 points), not a flat 1 point. 39×31 N is back to 98.8.
2. *Wide-plot fallbacks* (`generator._run`, `_fallback_chain`): houses whose upper floor stacked only with the linear rows
   and that miss a critical anchor are kept, and the retries still run (one full time limit for them, never past the job's
   end), the best of all shown. 73×30 W is back to 57.9, 59×28 W to 31.9; 54×27 E 51.6 -> 71.2, 64×29 E 66.4 -> 73.1.
   Cost: these plots take 80-180 s instead of 10-30 s (v3 took 90-290 s). All 10 F-021 plots still plan; 9 keep or
   raise their Vastu, 75×27 S drops 27.0 -> 18.2.
3. *Looser retry timing* (`generator._attempt`): an upper floor that finds nothing at the room-growth cap is no longer
   retried at the looser cap during the stacking; the retries run once the usual stacks and fallbacks are done. 60×40 N
   stilt is back to 71.5 (the kitchen fix's tests still pass: 74×49 W flats 32.8, 70×32 S duplex 49.7).

**Measured** (`evidence/product-fixes-14/set450_comparison.txt`; the 150 drop cases and 300 random valid v4 cases, old
and new code on this machine, Python 3.12, 4 at a time):

| | Before (`5d14728`) | After |
|---|---:|---:|
| 150 drops: plans | 150 | 150 |
| 150 drops: mean Vastu | 64.05 | 66.16 |
| 150 drops: within 5 points of v3 | 20 | 49 |
| 150 drops: up / down 5+ | – | 31 / 4 |
| 150 drops: exact anchors | 299 | 303 |
| 300 random: plans, mean Vastu, exact anchors | 300, 75.11, 702 | 300, 75.13, 702 |
| 300 random: up / down 5+ | – | 1 / 1 |
| P95 time, drops / random | 119 / 62 s | 157 / 55 s |

**Not fixed: 101 still 5+ points below v3.**

- *49 single-storey houses* (mostly 21-25 ft deep south plots and 28-52 ft north plots): the v3 plan is still found and
  offered, but another option now scores higher overall, because the hall cut back to an open court raised its score
  (30×50 N: the 98.8 plan is Option C at 87.6 overall, Option A 91.4 Vastu at 89.9). On the south plots the leading option
  breaks fewer strict placements, which the ranking puts first by design. Changing either is a ranking decision, not a
  defect; it was left as it is.
- *Tried and reverted:* keeping the old lead when a trimmed option overtakes it (restored six 48×23 S plots) broke the rule
  that options breaking fewer strict placements come first (`test_selection`), so it was not kept.
- *About 50 multi-storey cases* (triplexes, stilt, two-storey houses, flats): not traced one by one. 75×23 S triplex stays
  at 22.2 (v3 53.5) and runs at the 300 s limit.
- *Load:* on wide multi-storey plots the result still varies with machine load (F-025): 79×32 W stilt gave 37.0 alone and
  6.4 with 4 runs at once (before: 33.4).

### Round 2 (product-fixes-15): the multi-storey drops

After round 1, 43 of the remaining drops were multi-storey. All 43 were run at each engine commit since v3 (first four
versions complete: `evidence/product-fixes-15/bisect_multistorey_43.txt`). Causes: the room-size measure `573825a` 19,
the wide-plot change `323abbf` 11, the hall trim and reordering `efcf885` 8.

1. *Room-size measure in the search* (`scoring.area_fit`, `generator._floor_score`): since F-023 a room's surplus past
   twice its target weighs 2.0, and the search ranked single floors with it too, so good-Vastu layouts with one large
   room were dropped before any plan was assembled. The trims after selection now cut swollen halls back, so the search
   ranks floors with the linear measure again; the final ranking keeps the heavier one. 43 x 31 ft, two storeys, south
   road: 23.8 -> 46.6 (v3 46.6).
2. *Linear houses never end the search* (`generator._linear_only`): round 1 held them only when they missed an anchor; a
   linear house that meets every anchor it can also stopped the retries that found better plans. 42 x 21 ft west: 37.5
   -> 60.3 (v3 44.9); 76 x 26 ft triplex 24.2 -> 44.4. Cost: some wide plots take longer (77 x 22 W 90 -> 265 s, no gain).

**Measured** (`evidence/product-fixes-15/set450_comparison.txt`, same 450 cases, same machine, 4 at a time):

| | `5d14728` (v4) | product-fixes-14 | Now |
|---|---:|---:|---:|
| 150 drops: mean Vastu | 64.05 | 66.16 | 67.75 |
| 150 drops: within 5 points of v3 | 20 | 49 | 70 |
| 150 drops: exact anchors | 299 | 303 | 309 |
| 43 multi-storey drops within 5 of v3 | – | 0 | 18 |
| 300 random: plans / mean Vastu / exact anchors | 300 / 75.11 / 702 | 300 / 75.13 / 702 | 300 / 75.12 / 703 |
| 300 random: median / P95 time | 10.3 / 61.7 s | 9.9 / 54.7 s | 9.2 / 46.2 s |

Oversized halls, 60-plan sample (`halls_sample60_*`): halls over 4x their target 13 -> 15 options, over 3x 31 -> 34;
first-option Vastu 71.65 -> 71.79; no plan lost.

**Still lower: 25 multi-storey cases.**

- *10: the v3-quality plan is offered but ranked lower* by the existing rules: another option breaks fewer strict
  placements (the 30 x 50 ft north houses with a basement: 72.9 first, the 85.9 plan second, with a bathroom in the
  south-west), or scores higher overall. Changing that is a ranking decision.
- *15: not found.* Wide plots (54 x 27 E, 64 x 29 E, 79 x 24 W, 79 x 25 N stilt, 75 x 23 S and 77 x 22 W triplex, 60 x 23
  and 61 x 26 W duplex, 70 x 21 W), two apartment buildings (70 x 59 E, 78 x 55 E), 39 x 41 N and 74 x 34 N triplex, 64 x
  52 N, 30 x 50 N with a basement store. Turning off "linear rows first" (`LINEAR_FIRST_AFTER`) did not help the wide
  ones; not traced further.
- *Load:* five 40 x 60 ft north stilt buildings reach an 80+ plan only when the machine is slow (about 100 s); alone,
  old and new code both stop at about 44 s with 72-73 (F-025).

### Round 3 (product-fixes-16): the 15 multi-storey plans not found

Each of the 15 was traced on main and on the engine before F-023 (`573825a` worktree). Evidence:
`evidence/product-fixes-16/isolated_reruns.txt`.

1. *Door guard on the heavier measure* (`generator._door_guard`): the stair-row-with-entry-lobby houses are kept only
   within DOOR_TOTAL_SLACK (1 point) of the best usual house's overall score, compared before the trims cut swollen rooms
   back. With F-023's measure, a door house with 13 more Vastu was 1.4 points behind. The guard now compares with the
   linear measure. 30 x 50 ft north, basement store: 77.8 -> 89.2.
2. *Apartment flats on the heavier measure* (`apartment._solve_class`, `scoring.LINEAR_SIZES`): each flat is planned on
   its own and its layouts ranked before the building is put together. The flats are now ranked with the linear
   measure; the building is scored as a whole with the final one. 78 x 55 ft east: 61.9 -> 69.3; 70 x 59 ft east: 62.2 ->
   69.5.
3. *Linear houses get the relaxed pass* (`generator._run_house`): a first pass whose houses all have a floor in the
   linear rows (F-021) now also gets the relaxed pass (a larger lobby, a wider passage), as door and turned-stair houses
   do. Its houses never end the search on their own either, since the usual search failed on that floor at usual sizes
   (42 x 21 ft west: the relaxed pass's 44.9 would otherwise stop the retry that plans 60.3). 54 x 27 ft east stilt 71.2
   -> 83.5, 79 x 25 ft north stilt 50.9 -> 68.9, 79 x 32 ft west stilt 6.4 -> 63.2.

**Measured.** 450 cases (4 at a time; `set450_round3a_*`, before the relaxed-after-linear rule): the 150 drops' mean
Vastu 67.75 -> 68.90, within 5 points of v3 70 -> 78, the 43 multi-storey drops within 5 of v3 18 -> 24, exact anchors
309 -> 312, 0 plans lost. 300 random: 0 lost, 4 changed; the 4 drops there were rerun alone and are the same on both
versions (load). The 35 wide multi-storey cases of the 450 on the final code (`wide35_final.jsonl`): 0 lost, none 3+
lower, 7 higher, mean 49.2 -> 54.1; **median time 85 -> 163 s, slowest 284 s** against the 300 s limit.

**Not fixed.**

- *Anchor ranking (4):* 64 x 29 E stilt builds an 84.8 plan, ranked below 73.1 for missing one more critical anchor; 60 x
  23 W, 74 x 34 N triplex and 79 x 24 W now lead with plans meeting all three critical anchors, where v3's higher-Vastu
  plans missed one. These follow the documented ranking.
- *Still lower (3):* 70 x 21 W (37.4 vs 43.4, same anchors), 75 x 23 S triplex (27.2 vs 52.4) and 77 x 22 W triplex (46.6
  vs 48.2). v3 planned their first floor the usual way at a later staircase position; the linear rows now take that
  floor after LINEAR_FIRST_AFTER (2) failed positions. Never switching to the linear rows first restores 75 x 23 S (53.5),
  but at 297 s, and undoes F-021's time saving, so it was not kept.
- *Time:* the relaxed pass doubles the search on wide stilt plots. Bounding it (for example, only the floors the linear
  rows took) is the next step.

## F-027: wide stilt plots slow (after F-026 round 3)

**Measured first** (`evidence/product-fixes-17/`): each wide stilt case runs the whole plot's search (a first pass and a
relaxed pass, 50-70 s each), then up to three retries, each doing both passes again, until the deadline. Two parts did no
useful work:

1. *The usual search after the linear rows found nothing* (`generator.solve_floor`). Once a wide, shallow upper floor's
   usual search has failed at LINEAR_FIRST_AFTER stair positions, the linear rows go first; where they find nothing, the
   usual search ran again, then the linear rows a second time. Over the 35 wide multi-storey benchmark cases that usual
   search ran 558 times and planned 3 (42 x 21 W, 66 x 23 E, 53 x 20 E, none over a stilt floor), about 1.3 s for each
   failure, 30-70 s on each wide stilt case. It now stops on a floor after USUAL_AFTER_LINEAR_MAX (3) failures in a row (a
   success resets the count), and the linear rows are not searched twice at one stair position.
2. *Retries after a full search* (`generator._run`). When the whole plot planned only linear houses, the retries got a
   further full time limit. Where the search itself had used its whole limit (51 x 25 N, 58 x 25 W, 74 x 24 S, 79 x 25 N
   stilt) those retries found nothing better. The search and its retries now end LINEAR_TOTAL_SHARE (1.6) time limits
   after the whole plot's search began, still at least MIN_LINEAR_RETRY_S. Where retries helped (79 x 32 W, 78 x 29 W,
   73 x 30 W) the search ended early and they keep their time.

**Results**, 35 wide multi-storey cases, 4 at a time, against product-fixes-16:

| | product-fixes-16 | Change 1 | Changes 1 + 2 |
|---|---:|---:|---:|
| Plans lost | – | 0 | 0 |
| Mean Vastu | 54.05 | 54.53 | 53.83 |
| Total time | 4,711 s | 4,522 s | 4,141 s |
| Median / P90 / max | 163 / 245 / 284 s | 132 / 236 / 289 s | 122 / 225 / 287 s |

Every case that moved 5+ points in the 4-at-a-time runs was rerun alone:

- 78 x 29 W stilt: 55.2 on both versions (product-fixes-16 also gave 63.5 in an earlier lone run; the result depends on
  where its last retry stands at the deadline). Change 1: 240 -> 221 s.
- 79 x 32 W stilt: 55.9 on both versions.
- 59 x 28 W stilt: 61.4 with and without change 2.
- Change 2 alone, on the four cases it applies to: 51 x 25 N 65.2 (134 s), 79 x 25 N 68.9 (185 s), 74 x 24 S 39.3 (194 s),
  58 x 25 W 18.2 (193 s); product-fixes-16 gave 65.2, 68.9, 25.5 and 16.3 at 193-246 s.

**Not fixed.** The slowest wide cases still take 220-290 s: the search uses the time it is given. A pass over a wide stilt
floor is 50-70 s, about half of it stacking the upper floor on each of the 10-28 layouts the linear rows return.
Limiting that, or giving each retry its own share, would cut further, at some risk to the plans these retries find.

## F-028: facing-aware entrance rule

**Problem.** Under the anchor policy the main door was exact only in the north-east zone. A south- or west-facing house
could not reach it from its road, so its entrance was "infeasible", V-ENTRANCE scored it not met (or avoided), and the
whole Vastu score dropped. Corner plots planned only the road the brief named first (west before south on a south-west
corner).

**Change.** The rule, its sources, numbering and measurement are in `FACING_ENTRANCE_RULE.md`. In short: each side has
its own nine padas, counted from its own corner; the door's pada class decides the grade; the north-east is reported but
does not decide. The search aims the entrance hall at those padas, and corner plots plan the door on every road side and
rank the results together.

**Results** (`evidence/product-fixes-18/`): 28 single-storey plots, 20 x 30 to 50 x 80 ft, N / S / E / W, plus eight
corner plots; previous code (product-fixes-17) against this:

| | Before | After |
|---|---:|---:|
| Valid plans | 28 / 28 | 28 / 28 |
| Door on an approved pada of its own side | 25 | 28 |
| Kitchen exact SE / master bedroom exact SW | 27 / 27 | 27 / 27 |
| Pooja room met (rule V-POOJA) | 21 | 21 |
| Mean Vastu score | 76.8 | 88.3 |
| Median / max time | 8.4 / 20.6 s | 10.2 / 21.0 s |

- **Score rise is mostly grading.** 25 of the 28 doors were already on an approved pada (the planner had aimed at the old
  table's good padas). The rise is mostly south- and west-facing houses no longer marked down; the layouts are the same.
- **Doors that moved:** three north-facing doors at the north-east corner (pada 2, conditional) moved to pada 3, which
  is approved and still in the north-east zone.
- **Corner plots** took about 16 s instead of 6 s, because both roads are planned. Five of the eight picked the other
  road. Ranking compares all criteria, so the pick is not always the higher Vastu score: on the 30 x 40 ft north-east
  corner the east door (Vastu 96.4) beat the north door (98.9) on the overall score.

**Tests changed.** Eight existing tests asserted the north-east-only rule this replaces, or an outcome it changed:

- **Entrance grade:** a south or west road door "infeasible"; a north-east corner door met; the side walkway's door in
  the north-east zone. These now assert the pada grade.
- **Score threshold (`test_lead_vastu`):** the 43 x 31 ft two-storey south house now needs 37 instead of 45. The plan
  that scored 46.6 had its door on south pada 6 (avoided); regraded under the new rule it scores 33.7 with three anchors
  missed. The plan chosen now misses two (door on conditional pada 2) at 39.3.

- **Twin houses (`test_twin_upgrade`):** a south twin's two doors were required to be "infeasible". Each is now graded
  on its own home's south padas: both doors are on conditional padas (1 and 3), so "compromise". The test checks that the
  grade follows the pada class and is never exact off an approved pada.
- **30 x 40 ft east house (`test_zone_assign`):** the 100-Vastu plan had to come first. The search now also finds a plan
  with every anchor exact and the door on approved pada 3, Vastu 97.7, with better room sizes (room-size fit 85.6 against
  73.3). It is 1.2 points ahead overall, outside the 1.0-point near tie where Vastu decides, so it leads and the 100 plan
  is second. The test requires the 100 plan in the first two, and a lead with no missed anchor on an approved pada.
- **73 x 30 ft west house (`test_wide_shallow`):** not passing; F-029, kept as a strict expected failure.

**New tests:** `test_facing_entrance.py` (12), covering:

- the numbering and corner of every side;
- the grade of all 36 side/pada pairs;
- a south door on pada 4 met though not in the north-east;
- the 30 x 40 ft house on each road: door exact on an approved pada, kitchen SE and master SW exact, and the SVG, PDF and
  DXF exports;
- the south-west corner plot comparing both roads.

**Not done:**
- a pooja niche instead of a room on small homes;
- separate children's and guest bedroom zones (the brief has no such rooms; all secondary bedrooms keep V-BEDROOM's
  S / W / NW);
- solar shading or verandahs;
- pada marks on the 2D drawing;
- the AI-guided Vastu strategy still describes the entrance by zone.

## F-029: a 73 x 30 ft west house loses its all-anchors-exact plan (open)

**What happens.** Two storeys, west road, parking, 2BHK below and a lounge with two bedrooms above. The previous code
led with an anchor-first plan, kitchen and master bedroom exact, 57.9 Vastu (graded under F-028 it is 70.8 with every
anchor exact, the door on approved west pada 6). With F-028 the lead is 64.6 with the master bedroom out of the
south-west, so `test_linear_houses_still_let_the_retries_run` fails on its anchor check.

**Cause, traced.** That plan comes from the stair-first search (the staircase fixed first, the ground floor fitted round
it), one ground floor per staircase position, from a capped set of anchor-first layouts. The new rule puts the predicted
door in the middle of the west wall instead of where the old pada table put it. That changes the pre-ranking's
stair-to-door estimate, so a different set of layouts is solved first: all four have every anchor exact but a wasted
passage band (space use 39 against 100), so they carry a major layout flaw and rank below the corridor plan. The
flaw-free layout the old code solved is not reached in the cap.

**Tried, not kept.**

- Ordering the stair-first ground floors by missed anchors before strict-rule breaks, as the final ranking does: the
  all-exact floor is then stacked, but it is one of the flawed ones.
- Picking the ground floor under an upper-floor-first staircase by anchors first: no effect.
- Turning off the new grade in the anchor counter, the pre-ranking, or both: no effect.

**Next step.** Let the anchor-first family rank its layouts by their wasted passage area before solving, so the cap is
spent on flaw-free layouts; check it on the multi-storey sample before keeping it.

## F-031: shared-staircase buildings keep the main door in the road-side corner (partly fixed)

**What happens.** In campaign v5, the main door of flats-per-floor and stilt buildings was exact on 24% and 23% of plans
(54% and 45% in v4). Their shared entrance is the stair core's lobby, and that lobby stands in a front corner of the
ground floor, so the door is in pada 1 or 2 of the road side: the north-east zone on a north or east road, which the
old rule counted as exact and F-028 counts as a fallback (compromise).

**Cause, traced on 12 sampled cases.**

- The search does find ground floors with the door on an approved pada:
  - **Staircase along the road (topology `core-door`):** the lobby sits beside the staircase, off the corner, with a
    normal staircase and no Vastu breaks; stilt floors score 62–83. No upper floor could be stacked on that staircase.
    Every upper-floor arrangement kept the rooms beside the staircase in its front row, as deep as the staircase
    (2.36 m), and no bedroom is that shallow. The solver's explanation: the pinned staircase against Master Bedroom's
    minimum width.
  - **Lobby stretched along the road:** the staircase beside it stretches too, to 3.2 m across, and the oversized-
    staircase filter drops the layout. Those are kept dropped.
- The lobby-door arrangements on a pinned floor were also capped (16) before the pin was checked, so the cap was filled
  by row orders that put the staircase elsewhere.

**Fix.**

- `topology._enumerate`: on an upper floor with a shared stair core, an arrangement with the staircase heading a column
  of its own (a passage, a room or the open terrace behind it), the lobby (and lift) heading the next column with the
  home's entry room behind, the other rooms in full-depth columns.
- `enumerate_layouts(fits_pins=...)`: those arrangements (family `core-door-column`) are tried only on a floor whose
  staircase is pinned, only those that can put it there, at most 4 (`COLUMN_MAX`), on top of the lobby-door
  arrangements, never sharing their cap. A first version shared the cap (16) and filtered it by the pin: four 46–57 ft
  south stilt buildings then lost 14.9 Vastu each and two 31–33 ft north stilt buildings 12–13, because the lobby-door
  arrangements those houses were stacked on were crowded out.
- Nothing else changes: these houses still pass `_door_guard` (no lower Vastu, at most 1 point of overall score behind
  the best usual house) and the anchor-first ranking, so they lead only where they are the better plan.

**Measured** (old and new code side by side, two at a time each, on this machine):

- 48 of the 403 affected cases (stilt and flats-per-floor, door on pada 2 in campaign v5): no plan lost, mean Vastu
  55.84 to 56.44, 3 better by 5+ and 1 worse. Better: 49 x 30 ft west flats per floor 36.0 to 47.9 (the shared door on
  approved west pada 4, exact); 40 x 60 ft north stilt G+3 72.9 to 82.5; 48 x 58 ft south stilt 31.0 to 45.9. Median
  time per plan 27.6 to 30.0 s.
- 150 other shared-staircase, apartment, twin and basement cases: no plan lost, mean Vastu 67.17 to 67.18, the same
  exact main door, kitchen and master bedroom counts; median time 16.4 to 15.9 s.
- The three cases worse by 5+ in those runs (46 x 52 ft south stilt, 67 x 24 ft west stilt, 40 x 60 ft north G+3
  flats with a lift) give the same plan on old and new code when run alone: machine load (F-025).

**Still open.**

- Stilt floors whose staircase stands mid-front (parking on its other side): the upper floor needs rooms on both sides of
  the staircase, reached by a passage behind it, and none of the arrangements tried could reach them all.
- Most corner doors stay: where the upper floor can be planned, the house it gives usually has a lower Vastu score
  (the upper flat's master bedroom or kitchen out of its zone) and `_door_guard` keeps the corner house, rightly. On the
  41 x 34 ft west flats building, for example, the door house is 59.7 Vastu against 65.8.

## F-029: 73 x 30 ft west house (still open, traced further)

Traced against the code before F-028 (`113c4ec`). Both versions try the same staircase cells in the stair-first search
and stack two houses. The old code's winning house (every anchor exact when regraded, 70.8) stood on the ground floor
`v(u(parking, living, stair, bed1, bath1), u(bed2, bath2, dining, kitchen))` round the first cell. The new code no longer
produces that ground floor round that cell: all seven it finds there have a passage across the middle
(`f0_pass_auto`), whether or not the door estimate orders the search (tried with it off).

Two things found on the way:

- The stair-first walk stacks one ground floor per cell, sorted by Vastu break count only, while the other ground-floor
  walks sort by the critical anchors first. Changed to anchors first as a test, it stacked a house with every anchor
  exact (65.6) but with a major layout flaw (the passage), which the anchor-first ranking correctly puts below working
  plans; the options shown did not change. Not kept: no measured benefit.
- **Cause, confirmed (product-fixes-21).** The old plan's ground floor is an anchor-first layout. Before F-028 the
  anchor count estimated 2 for it and its rivals alike (the door could not reach the north-east), and it came 8th of
  104 tied layouts on the tie-break, inside the cap of 16. Under F-028 the door counts as exact almost anywhere along
  the west wall, so it and 101 others estimate 3, and it comes 18th: two places outside the cap. Switching the
  tie-break's own door estimate off does not move it in. Letting it in would mean raising the cap, or a rule shaped
  for this plot; neither is done. The general weakness is that the door count no longer separates layouts on west and
  south roads, so the cap is filled on the tie-break alone.

## F-030: two plots lost their plan under the facing-aware door rule (fixed)

**Cause.** Two separate effects of the F-028 door grade on the search order:

- **65 x 21 ft north house.** The anchor-first layouts are capped (16, `ANCHOR_MAX`), best estimated anchor count
  first. Under F-028 every tree with the hall mid-front is estimated to meet all three anchors, and there are more of
  them than the cap; on a 6.4 m deep house none of them can be sized. The tree with the hall in the road corner (door
  on fallback pada 1–2, one anchor short in the estimate) is the plan this house had, and it was never tried.
- **42 x 23 ft east flats.** The ordinary search's pre-ranking now includes the door's pada credit, which moves a
  different set of arrangements to the front of each capped batch; all of them fail on this shallow plot. Run with the
  same search ordered without the door's estimate, the plot plans.

**Fix** (both only when a first attempt finds nothing, so a house that plans today is untouched):

- `generator.py`: after an attempt with no plan, and after the existing retries (relaxed circulation, the stair core
  sized for the floors above) found nothing either, one more with the pre-ranking's door estimate switched off
  (`_door_unranked`), before any optional room is dropped. Run before the stair-core retry, it took that one's place on
  houses it would have planned.
- One consequence, on the 43 x 31 ft south two-storey house in `test_lead_vastu.py`: its first attempt finds nothing;
  the old code then dropped the optional car parking and planned without it (39.3), the retry plans it with the car bay
  (36.3, the same two anchors missed). The test asserted 37.0 for the plan without the bay; it now asserts the bay is
  kept and 35.0 (the failure it guards against scored 23.8).
- `anchor_family.rank_anchor_variants(reserve=...)`: in that retry, up to 4 anchor-first trees one estimated anchor
  short are tried on top of the capped list (`ANCHOR_RESERVE`). A first version did this on every house: the 31 x 57 ft
  west house then lost its plan with every anchor exact (84.8 to 80.9), so it is limited to the retry.

**Measured** (old and new code side by side, see "Measured together" below): both plots plan, and 69 x 20 ft east
gains a plan (75.7, every anchor exact). Tests: `test_shallow_house_with_the_door_in_the_road_corner_plans_again`,
`test_flats_on_a_shallow_plot_plan_again` (both fail on the old code).

## F-032: mid-front stilt staircase (open, investigated)

**What the user sees.** On a stilt building whose shared staircase stands in the middle of the road side (parking on
one side, the lift on the other), the common door stays in the road corner.

**Investigated** on 59 x 42 ft east (staircase 4.3 m wide at the middle of the front, lift at the right edge):

- Two bugs in the F-031 staircase-column layouts were found and fixed: the kitchen, set aside to go at the end of the
  hall's column, was never put back (every such layout was dropped unsolved: "room missing"), and rooms could only be
  placed on one side of the staircase. Their cap of 4 was also filled with layouts that could not reach every room,
  and with one shape only (all rooms in one column); layouts are now checked for structure and access before the cap,
  and the cap takes the best layout of each column count first.
- With those fixes the mid-front layouts reach the solver, and none can be sized: one column of rooms left of the
  staircase is too narrow for a bedroom, two columns cannot both be reached from the landing, and a passage behind a
  4.3 m staircase is longer than the passage limit. Raised to 40 layouts as a test only, none solved either. A
  side-wing-with-corridor shape was tried and removed.

**Still open.** It would need a new upper-floor shape (rooms in front of the staircase line, reached by a landing
that turns), or a ground floor that places the staircase off-centre on such plots. The changes above are kept: on the
342-case measurement they changed no plan.

## F-033: living rooms with no window when the main door is in the middle of their wall (fixed)

**What happens.** v5's only failing product check was `windows_habitable`: 430 options in 306 cases, 137 of them the
plan shown first, mostly single-storey houses on west and south roads. The living room's only outside wall is a short
stretch of the front with the 1 m main door in its middle. The window planner tried the wall's start, end and centre,
and each of those overlapped the door.

**Fix.** `openings.py`: when those spots fail, the window goes into the longest stretch of the wall still clear of the
openings on it (`free_gaps`, `_place_in_gap`), as wide as the stretch allows and at least the room's minimum window.
Test: `test_a_living_room_with_the_main_door_in_its_wall_still_gets_a_window` (fails on the old code). On the
34 x 48 ft south house the living room now has the door and a 1.09 m window on its south wall.

**Measured:** living-room window flags 76 to 9 on the 342 cases, with no plan lost. The 9 left are walls too short for
a door and a window side by side.

## F-034: twin homes drop their optional car bay (partly fixed)

**Cause.** A twin's half is planned as a house with a party wall on one side. The car-porch layouts were deduplicated
with their mirror image, which is right for a free-standing house but not here: the car on the open side needs the
house behind it the other way round (its bedrooms' windows on the open side), and that version was discarded.

**Fix.** `topology._porch_family(one_sided=True)` (set when one side of the footprint is a party wall) keeps both
versions. Test: `test_twin_homes_keep_their_optional_car_bay` (40 x 60 ft east twin; each home now has a 5.2 x 3.6 m
bay; fails on the old code).

**Measured:** dropped optional car bays 12 to 9 on the 342 cases. The rest are small plots where no bay fits beside
the house.

## F-035: character view (fixed)

From the user's screenshot (bedroom 2, ground floor):

- The neighbouring context houses stood beside the plot as large grey blocks filling a third of the view. They are
  hidden in Character mode (the street and road stay), as they already were in Top view (`Scene.tsx`).
- The staircase's flight rose above the walls cut at 1.2 m and covered the rooms round it. In the cut-open views
  (cutaway, top, character) the flight is now shown up to the cut, as a plan draws it (`build.ts`). Test: "shows the
  cut storey's stair flight only up to the cut" (fails on the old code). The walking path up the stairs is separate
  geometry and unchanged.

Checked in a browser on the demo plan at 1920 x 1080: `evidence/product-fixes-20/character_view_after.png` (the
user's screenshot alongside as `character_view_before_user.webp`).

## Measured together (F-030, F-032 changes, F-033, F-034)

342 cases, old code (main `b827e3c`) and new code side by side on this machine, two at a time each: 40 sampled v5
cases with a living-room window flag, 30 twins (10 that dropped the car bay), the 48 shared-staircase sample, 20
expected-infeasible cases, 60 random plot-size cases and the 150-case regression set. Data in
`evidence/product-fixes-20/`.

| | Old | New |
|---|---:|---:|
| Cases with a plan | 283 | 286 |
| Mean Vastu (cases planned on both) | 70.18 | 70.11 |
| Exact key placements (same cases) | 798 | 793 |
| Living-room window flags | 76 | 9 |
| Optional car bays dropped | 12 | 9 |
| Median time per case | 10.5 s | 11.0 s |

Every case 5+ points apart was run again alone on both: the 40 x 60 ft north buildings that moved between about 73
and 83 (both ways) give the same plan on old and new code; their score depends on how far the search gets before its
time runs out (F-025). The lower exact count is entirely two of them (-10); elsewhere exact placements rose by 5. The
three 40 x 60 ft east twins that now keep a car bay in each home score 2.1 lower (52.3 to 50.2), with one more exact
placement each: the bay takes the space a room had in the zone it is graded on.

## Not changed, by design

The stilt parking's columns, infill walls and gate are drawn in the 3D view only. `viewer3d/structure.ts` calls them a
concept visualisation with indicative sizes, not a structural design; the 2D plan, PDF and DXF are the drawings a
builder works from, so they keep the parking open rather than show a guessed structure.

## F-036: windows beside a door lost 100 mm (partly fixed, product-fixes-21)

After F-033, 8 of the 342 sampled cases still had a living room with no window. In 5 of them the clear stretch beside the
main door was just long enough (34 x 31 ft south: 985 mm for a 900 mm window), but the gap placement took a jamb's width
(50 mm) off both ends, although the end at the door is already kept `MIN_GAP` (100 mm) clear of it. Now only an end at
the wall's corner keeps the 50 mm, as `place` does everywhere else.

The 8 cases rerun: the same plans and Vastu scores, and 5 of them now have the window. The other 3 are genuinely tight:

- 31 x 21 ft west and 27 x 23 ft west: the living room's outside wall is about 2.8 m, and the 1 m door in its middle (its
  pada) leaves 780–800 mm either side, under the 900 mm minimum. Moving the door would change its pada.
- 40 x 30 ft duplex with parking: the living room's only outside wall opens onto the car parking; windows open only to
  the outside or onto a terrace.

Regression test: `app/tests/test_product_fixes_21.py` (fails on the old code).

## F-017 lead found (product-fixes-21): anchor-first ground floors of a sized multi-storey house

On independent multi-storey houses on big plots (62 x 60 ft south, G+1: Vastu 33.8, kitchen not in the south-east), the
planner first sizes the house to its rooms (15.2 x 11.3 m here). The anchor-first family makes 2,500 ground-floor
layouts for it and all of them fail the size pre-check: the rooms may not grow past their limits (2x for halls, 1.6x for
the rest), and a staircase beside its lobby must run along the road. With neither rule in force 96 of them would fit;
with the even-split order the count stays at 0. Loosening either rule would weaken a check, so it is left; the fix needs
anchor-first layouts with an open court or terrace on the ground floor to take the spare area (as F-023 does after
sizing).


## F-037: rooms swapped into their Vastu zones after sizing (improved, product-fixes-22)

A sized plan's kitchen or master bedroom could miss its zone while a room of about its size stood in that zone on the
same floor: the search had tried the arrangement with the two the other way round too late, or not at all.
`planning/swap.py` now takes each option after the trims and tries trading such a room (and then any room of a Vastu
rule not fully met) with another room of the same home, its attached bath trading with the other's. A swap is kept
only where:

- both rooms meet their own minimum sizes and proportions in their new places;
- the floor, rebuilt, passes validation;
- no Vastu rule, key placement, layout flaw or score gets worse (the F-022 `_no_worse` test), and it meets more key
  placements exactly, or the same ones with a Vastu grade at least 0.5 higher;
- a kitchen stays next to its dining room, the dining room next to the living room, wherever they were before;
- the room a home is entered through never moves (a first version traded a living room for the dining room, and the
  house was then entered through its dining room: rejected).

Measured, old (`9f2c656`) and new code on the same machine:

| Sample | Plans lost | Mean Vastu | Exact kitchens |
|---|---:|---|---|
| 24 multi-storey cases whose kitchen missed the south-east | 0 | 44.0 → 46.65 | 4 → 7 |
| 114 cases (every third of the 342-case set) | 0 | 71.48 → 71.54 | 85 → 85 |

The 342-case run of an earlier version showed four multi-storey cases lower; run alone, one at a time, old and new
code gave the same plans (machine load, F-025). Regression tests: `app/tests/test_product_fixes_22.py`.

## F-038: a stretched service room's spare piece becomes a court (improved, product-fixes-22)

A bath, kitchen, pooja room or store stretched across a roomy floor is cut back and the cut piece becomes a store
(F-022). A piece bigger than a store (36 x 36 ft south: a 3.3 x 7 m kitchen, 23 m2) stayed in the room when no room
beside it could take it. On a floor nothing is built over, it now becomes an open court entered from a bedroom, hall or
court beside it (same home). Also, the trim looked at each room once per floor: a room whose spare piece touched
nothing it could join was never looked at again after another trim changed the floor round it. It is now, up to 12
trims a floor.

On the 114 cases: oversized baths and kitchens in all options 35 → 29, nothing else changed in size, no plan lost.
Still open: the 3.3 x 8.2 m upper bath of the 45 x 30 ft west house. A court there would touch the other bath, and
their shared wall would become a thicker outside wall, below that bath's minimum size; validation rejects it.

## F-017 and F-023 (product-fixes-22 attempts)

- Letting the anchor-first family's staircase run front to back beside its lobby (as the stilt door layouts may)
  passed 168 of its 2,500 ground floors through the size check on the 62 x 60 ft house, but none of them sized, nor
  any of 168 when all were solved. On 24 multi-storey kitchen misses it changed nothing. Reverted. F-037 is the part
  that helps.
- A hall's spare area on a floor with storeys above could be a covered verandah (sit-out) under the floor above, but
  terraces are drawn and exported as "Open terrace (no roof)": that needs a roofed room type through drawings, 3D and
  exports. Not done.
