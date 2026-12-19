# Test matrix specification

Registry code: `backend/scripts/coverage_registry.py` and `backend/scripts/coverage_scenarios/`. It is built
programmatically and deterministically. `python -m scripts.full_coverage_matrix --dry-run` writes every case to
`raw/test_cases.jsonl` and prints the counts below. No case is typed by hand except the named edge cases (tier C)
and the named feature interactions (suite B-INTER).

## 1. Registry at a glance

| Tier | Suite(s) | Cases | Purpose |
|---|---|---:|---|
| A1 | DIM | **10,004** | Exhaustive dimension sweep: every integer plot 20–80 ft wide × 20–60 ft deep (**2,501 plots**, checked unique before execution) × 4 facings (N, E, S, W). Independent house, ground floor only, 2BHK (living, dining, kitchen, master with attached bath, bedroom, bathroom), no parking, no lift. Vastu on with the profile the web form sends by default (`vastu-planwright-priority`, balanced). |
| A2 | DIMX | **2,501** | Every plot a second time with one of 7 multi-floor / multi-home configurations, assigned by the Latin rotation `(width + 2·depth) mod 7`. Each configuration covers 357–358 plots spread over the whole width × depth range. The facing rotates with `(width + depth) mod 4`. Configurations: independent G+1 (2BHK / lounge + 2 en-suites, optional parking); duplex (same, optional parking); triplex (3BHK / lounge + 2 / lounge + 1); stilt G+2 (lift, required parking); flats-per-floor G+1 (2BHK / 1BHK); twin G (2BHK per home); apartment G+3 with 2 flats per floor (2BHK, lift automatic). |
| B | LP | 588 | Phase 4–6 full factorial: house type × storeys × lift {on, off, unspecified} × parking {required, optional, off, unspecified} on 2 plots per type. Apartments use storeys {G+1..G+4} × flats per floor {2, 3, 4, 6, 8} × lift × 3 plots. |
| B | G5 | 12 | G+5 house boundary (independent / stilt / flats) and apartment G+4 / G+5 / G+6 (the second-staircase height), lift on and off. |
| B | BSMT | 115 | Phase 7: {independent G, G+1, duplex, triplex, stilt G+2} × basement {none, below storage (theatre + store), below storage (2 stores), below parking (car lift), ground storage, ground parking} × lift × 2 plots. Also a habitable basement, a basement on a narrow or small plot, basements under flats / twin / apartment, and a basement with no rooms. |
| B | PARK | 24 | Car-bay fit on narrow and shallow plots (20×50 … 80×25), required vs optional, ground-floor vs stilt parking. |
| B | VASTU | 256 | Phase 9: 8 Vastu configurations × 4 facings × 4 plots × 2 programs. The 8 configurations are off, common balanced / high / low, detailed balanced, planwright-priority balanced, focus on the 3 anchors, and an accepted AI strategy given as zone guidance. |
| B | VMULTI | 96 | Vastu off / high / priority × 4 facings for duplex, triplex, stilt G+2, flats G+2, twin G and G+1, apartment G+3 and independent G+2. These are the per-dwelling and per-floor frames. |
| B | ROAD | 27 | Phase 8: corner plots (4 corner pairs × side door on / off × 2 plots), facing left to the engine, opposite and three-road plots, all four sides, and a facing that contradicts the road side. |
| B | SETBK | 44 | Phase 11: setbacks unknown / zero / typical 5-3-3-3 / large 10-6-5-5 / deep front 8-2-3-3 / lopsided 3-3-1-6 / entered but not confirmed × 3 plots × G and G+1. Also setbacks that leave a narrow or an unusable footprint. |
| B | PROG | 38 | Phase 10: 10 programs (1BHK … 3BHK + pooja / study / store, all baths attached, open kitchen, optional rooms, sized rooms with min widths and priorities, family lounge) × 3 plots. Also double-height living (single storey and duplex), open-kitchen duplex and triplex variants. |
| B | TWINU | 28 | Twin homes with their own programs: 2BHK + 1BHK, 2BHK + 2BHK, 3BHK + 1BHK, attached-bath 3BHK + 2BHK, 1BHK + 1BHK, a 60 / 40 frontage split, and G+1 homes that differ, on 4 plots. |
| B | FLATS | 24 | Separate flat per floor: 2/1, 1/2, 3/2, 2/1/3, 1/1/2/2 and 5 × 2BHK (with lift), stilt parking below flats, same_as chains, on 3 plots. |
| B | INTER | 24 | Phase 13 named interactions: lift + parking + G+3, lift + basement, basement + lift + car lift, stilt + lift, corner + side door + Vastu, twin with different homes + Vastu, apartment + lift + 6 flats, apartment lift off at G+4, open kitchen + kitchen anchor, multiple roads + entrance, parking or lift on a 20-ft plot, a tall house without a lift, and more. |
| B | PW | 420 | Pairwise covering array (deterministic greedy all-pairs, 60 rows per type) for each of the 7 house types. Factors: 12 representative plots, 4 facings, 3 lift values, 4 parking values, 5 Vastu configurations, 3 setback sets, 3 storey levels, 3 programs. Every value pair of every two factors appears at least once per type. |
| C | INPUT, UNIT, FLOORS, TYPE, TWIN, VASTU, SMALL | 63 | Phase 20 edge cases. Missing width, length, unit, orientation or floors. Negative or huge sizes, unknown units, room types or fields, room counts of 0 and 9, a stated area that does not match. Metres vs feet. Duplicate floors (same and different rooms), same_as to self, missing and cyclic levels, same_as chains, G+6, parking above the ground, a stilt use above the ground, a lift on one storey, an external stair, units_per_floor on a house. House-type conflicts (duplex 1/3, triplex 2/4, stilt 1, a stilt bedroom, flats 1, a narrow twin, apartment flats None/1/9, apartment G, an apartment that does not fit, no flat rooms). Bad twin shares, an unknown Vastu profile, tiny and huge plots. |
| D | DET | 44 | Determinism: every 97th executable B case and every 499th A case, re-run under a `-DET` id. The report compares the selected candidate's geometry and score with the original run. |
| NA | MODEL | 11 | Combinations the model cannot express, registered with the reason and never run: true-north rotation, several lifts in a house, a car lift without basement parking, apartment parking flags, different flats on one apartment floor, apartment floor-by-floor programs, 3 flats per floor as "flats per floor", an external LLM strategy, irregular plots inside the rectangular sweep, external stair geometry, and a house fire-escape stair. |
| | **Total** | **14,319** | |

### Exhaustive dimension registry vs the full factorial

The **dimension registry is exhaustive**: all 2,501 integer plots are in A1, each with 4 facings (10,004 cases), and
again in A2 (2,501 cases). No plot is replaced by a sample.

The **full factorial of every configuration factor is not executed and is not claimed**. Take 2,501 plots × 4
facings × 37 house-type/storey combinations (independent 5, duplex 1, triplex 1, stilt 4, flats 4, twin 2,
apartment 4 storeys × 5 flat counts) × 3 lift × 4 parking × 6 basement × 8 Vastu × 7 setbacks × 10 programs. That
is about 5 × 10¹⁰ cases, or about 2.5 × 10¹¹ CPU-seconds at the measured 5–23 s per case.

The factors are covered as follows:

* Dimensions are exhaustive, with 2 configurations per plot (A1, A2).
* House type × storeys × lift × parking is a full factorial on representative plots (B-LP).
* Every other pair of factors is covered by the per-type pairwise array (B-PW).
* The specific interactions named in the brief are run explicitly (B-INTER).

## 2. Factor levels as used

| Factor | Levels |
|---|---|
| Plot width (frontage) | 20…80 ft (A); 20, 22, 25, 30, 35, 40, 50, 60, 80 (B) |
| Plot depth | 20…60 ft (A); 20…80 ft (B, apartment plates up to 80 deep) |
| Facing / road | N, E, S, W; corner pairs; opposite roads; three and four roads; facing left to the engine |
| House type | independent, duplex, triplex, stilt, flats_per_floor, twin, apartment |
| Storeys | G (1) … G+4 (5) for every compatible type; G+5 boundary; G+6 invalid; incompatible counts for duplex / triplex / stilt / flats on purpose |
| Lift | `true`, `false`, `null` (unspecified) |
| Parking | `{parking: true, required: true}`, `{true, false}`, `{false, false}`, `{null, false}` |
| Basement | none, below/storage (2 programs), below/parking (car lift), ground/storage, ground/parking |
| Vastu | V0 off; VB common balanced; VH common high; VL common low; VDB detailed balanced; VPP planwright-priority balanced; VF focus on entrance / kitchen / master; VG accepted AI strategy (zone guidance, strength high) |
| Setbacks | unknown (provisional, confirmed); 0; 5/3/3/3; 10/6/5/5; 8/2/3/3; 3/3/1/6; entered but unconfirmed |
| Program | 1BHK, 2BHK, 3BHK, 2BHK + pooja + utility, 3BHK + pooja + study + store, 3BHK all attached, open kitchen, optional rooms, sized rooms, lounge; upper floors: lounge + 2 en-suites, lounge + 1 en-suite, lounge + study + en-suite; stilt floor: empty, store, store + bath, bedroom (invalid) |

## 3. Expected outcome (fixed before execution)

Each case carries `expected`, `expected_reason` and `accept`, the statuses that count as "as expected".
`coverage_scenarios/base.py::expectation` decides them without running the solver:

1. **Documented rules** give `EXPECTED_INVALID` / `NEEDS_CLARIFICATION`:
   * a footprint side under 4 m, or a twin home under 5 m;
   * duplex ≠ 2 or triplex ≠ 3 storeys (invalid or clarify);
   * stilt or flats with 1 storey, or a habitable room on a stilt floor;
   * houses taller than G+5;
   * apartment limits: storeys, flats per floor, basement, flats not given;
   * an external stair, or units per floor on a house;
   * an unconfirmed provisional footprint.
2. **Capacity estimate**. Take the catalog minimum areas of the requested rooms, plus the stair, core lobby, lift and
   ground parking where they apply, divided by 0.86 for walls. Compare that with the footprint: per home for a twin,
   and for an apartment with each flat's share of 70 % of the plate.
   * Above 100 % → `EXPECTED_INFEASIBLE`. Planning anyway also counts as expected, since it is not a defect.
   * Up to 60 % with a short side of at least 7 m → `PASS` (a valid plan must be produced).
   * Otherwise, or on a narrow footprint → `BORDERLINE`: a valid plan or a clearly explained infeasibility are
     both accepted.
   * For apartments, "does not fit" is reported while the brief is read (`FOOTPRINT_TOO_SMALL`), so it is
     accepted there as `EXPECTED_INVALID`.
3. Named cases override with their own expectation where the rule is not documented (`EITHER`).

## 4. What one case runs and checks

The real job pipeline runs in-process: schema → `validate_requirements` → `LayoutGenerator.run()`. The job deadline
is 300 s, as in the app. If no plan is found, the narrow-plot fallback runs, as `services/jobs.py` does. The "find
better Vastu alternatives" extras run by the job runner do not change the plans shown, so they are not run.

Every candidate is checked by `coverage_metrics.check_candidate`. **Hard checks** (any failure makes the case
`FAIL`):

* the validator re-run;
* floor levels and count (storeys and repeats for apartments) and unique floor names;
* unique room ids, required rooms present (per home for twins, per flat type for apartments), the master bedroom,
  and attached baths with a door to their bedroom;
* the stair on every floor in the same well;
* a requested lift on every floor and aligned, no lift when switched off (houses), and the lift count by the core
  rule (apartments);
* required parking present, a parking room that fits a 2.4 × 4.8 m bay, and no parking nobody asked for;
* main doors (1, or 2 for twins) on a road side or behind a car porch;
* openings that refer to existing walls and rooms;
* independent room overlap and footprint containment;
* an access graph that reaches every room from a door or a stair;
* the basement on level −1, and a car lift in the same place on G and −1;
* twin homes, the party wall (thickness, no openings) and flat identity;
* a JSON round trip.

**Recorded checks** (shown, not failing): lift door and size, parking road access, gate on a road side, windows in
habitable outside rooms, walls inside the plot, wall thickness.

**Exports** of the selected candidate: an SVG of every floor (XML well-formed), a PDF (header, EOF, pages), a DXF
(recovered and audited, entities), and a JSON round trip of the candidate. Any export failure → `FAIL`.

**Vastu**: the engine's own `VastuReport` is copied for every candidate: the score, every rule outcome with
shares, avoid hits, why-not and conflict, and the anchors with status, feasibility, pada, capacity and required
share. The score is recomputed from the plan as a consistency check. A diagnostic band (A ≥ 85, B ≥ 70, C ≥ 55, D) is
reported separately, because the engine has no letter grade.

## 5. Status classification

| Status | When |
|---|---|
| `PASS` | A valid plan and every hard check and export passes; no soft target missed |
| `PARTIAL` | As PASS, but a non-mandatory target was missed: a feasible Vastu anchor not exact, a strict-Vastu break, optional rooms dropped, optional parking not planned, or the narrow-plot fallback's relaxations |
| `FAIL` | Any hard check or export fails; a plan for a brief that must be rejected; a rejection or clarification of a brief expected to plan; no plan for a `PASS`-expected brief; or no explanation with a rejection or infeasibility |
| `EXPECTED_INFEASIBLE` | No plan, with an explanation, for a brief whose `accept` includes it |
| `EXPECTED_INVALID` / `NEEDS_CLARIFICATION` | Rejected or questioned with a message, as expected (a schema 422 counts as invalid) |
| `TIMEOUT` | No plan by the 300 s job deadline, or the worker killed at deadline + 150 s |
| `ERROR` | An exception, or a worker process that died |
| `NOT_APPLICABLE` | Registered NA rows |
| `NOT_RUN` | Registered but not executed when the report was built |

A case is "as expected" when its status is in `accept`. Every `FAIL` / `ERROR` / `TIMEOUT` goes to
`raw/failures.jsonl` with its input, stage and reason, and is re-run in isolation by `coverage_investigate.py`.

## 6. Execution

`python -m scripts.full_coverage_matrix --resume --workers N --timeout 300` runs the cases. Each case runs in a
worker process. A process is recycled every 150 cases and killed if it hangs. Results are appended to `raw/*.jsonl`
as each case finishes, and `checkpoints/progress.json` is updated every batch. `--resume` skips recorded cases.

The order is C (and the N/A rows), then A1, B, A2 and D. A fixed shuffle is applied inside each tier, so an
interrupted sweep still covers the whole range evenly. (The first runs used C, B, D, A2, A1. A1 was moved to the
front once the per-case times were known, so the dimension sweep, the campaign's core requirement, is never the
part a time limit cuts off.)

**Harness versions and re-runs.** Every result row carries `harness` (the version of the checks that judged it)
and every row of a run carries one `attempt` id. Three harness faults were found and fixed during the run (version
2). They are described in `CAMPAIGN_SUMMARY.md`. `--rerun-stale` re-runs every case last judged by an older harness, and the
reports use each case's last run only.

**Investigation.** `python -m scripts.coverage_investigate failures` re-runs every FAIL / ERROR / TIMEOUT alone, then
with a 4x wider search and with free placement, and classifies a root cause from that evidence.
`... vastu --sample N` probes a stratified sample of single-storey anchor misses: 30 kept options, a 4x search, and
every two-band / two-column ground-floor arrangement (`planning/ceiling.py`'s search), graded per anchor.

**Reports.** `python -m scripts.coverage_report` counts everything from `raw/*.jsonl` and writes the workbook (and
`_partN` companions if a sheet passes 1,000,000 rows), the Vastu report and this folder's summary.

Pilot (30 cases, 2 workers): A1 4.8 s, A2 19.5 s, B 23.2 s and D 21.9 s per case. That projects to about 38
CPU-hours for the whole registry.
