# Implementation report

Starting revision for the generation upgrade: `87143c6`. Its backend is identical to the Phase 0 baseline `81f3c79`; the commits in between changed only the 3D frontend. Each phase is one local commit.

| Phase | Commit | Scope |
| --- | --- | --- |
| 0 | `b8a202c` | Audit, baseline, reproductions (this directory). |
| 1 | `40cd7f2` | Vastu-aware search and ranking. |
| 2 | `f2f19fe` | AI-guided Vastu that can be checked and measured. |
| 3 | `797864f` | Twin houses with a different program in each home. |
| 4 | `8571bff` | A separate flat on each floor, each with its own program. |
| 1 fix | `2403724` | Option-grouping regression introduced in Phase 1, found by the Phase 5 gates (P3 in BUG_REGISTER.md). |
| 1 fix | `8f15036` | Apartment flats ranked on flaws they do not have in the building, found by the Phase 5 gates (P4). |
| 1 fix | `584ebd5` | Seed preview stand-in rejected the enumerator's new keyword, found by the full backend suite (P5). |
| 5–6 | docs commit | Regression results, benchmarks, documentation. |

## Phase 0

Recorded the starting Git state, local toolchain, successful upstream CI runs, request paths, independent validation outputs and synthetic reproduction cases. Baseline data distinguishes a failed bounded search from an invalid room program. A longer run already produces the requested three different floor programs on the reference plot. The rules-only AI benchmark measures guidance without external model variability or credentials. Results and commands are in BASELINE.md and BENCHMARK_REPORT.md.

## Phase 1: Vastu-aware search and ranking

- **Door centre (V1).** `door_spot` also tries the last legal centre of the final stretch, so a target inside a short last interval is reachable.
- **Retention (V2).** Single-floor retention keeps one representative per (layout family, exact anchors met). With the anchor-first profile, two plans are duplicates only if rooms, master identity, rectangles and entrance doors all match. A single-floor search with no all-exact plan runs two more batches before stopping.
- **Pre-rank.** Partial anchor credit, so trees that place two of three anchors are not discarded with trees that place none.
- **Zone diagnostics.** Topology reports why a zone could not hold a room (capacity, adjacency). The anchor report's conflict notes use them.
- **Open kitchen (T2).** `planning/counter.py` places the open kitchen's worktop once and the plan stores it, so twins, apartments, renames and exports keep it and the kitchen anchor is graded.
- **Privacy per floor (P1, the "house one" report).** Privacy is the mean over floors with bedrooms or a living room, not a sum across floors. A flat whose only bedroom opens off its living room costs half a shared-hall bedroom. A 30 × 40 G+2 with one 1BHK per floor now leads with the plan whose bedroom and kitchen open off the living room (no passage); the passage plan is still offered.
- **Flaws before anchors (P2).** With the anchor-first profile, plans are grouped by validity, then major layout flaws, then missed anchors, then strict breaks. A plan whose passages take half the floor no longer leads because it meets one more anchor.
- **Grouping fix (P3, `2403724`).** The exact (decimal) anchor deviation orders plans inside a group and is no longer a group key.
- **Apartment flats (P4, `8f15036`).** A flat planned on its own against a corridor is not ranked on its flaws; the finished building is.

Profile: `vastu-planwright-priority` 1.1.0. Vastu is reported as a configurable preference with measured shares, never as "compliant".

## Phase 2: AI-guided Vastu

- **Feasibility before the model.** `strategy_brief` carries, per anchor, whether the target zone is reachable on this plot (road side, zone capacity), with a reason code. The model only chooses zones; it never draws.
- **Validation (AI1).** A recommendation for a floor the brief does not have moves to the room's only floor or is dropped, with a note. Conflicts carry a typed `code`.
- **Comparison (AI2).** Recommended vs actual is graded per room, in that room's own home frame, with the profile's share threshold, and agrees with the plan's own anchor report. Rows carry the floor and a by-floor summary.
- **Measured uplift.** `POST /api/v1/vastu-recommendations/{id}/baseline` generates the same brief without guidance (409 unless the recommendation was accepted; idempotent). `uplift` compares the two leads on Vastu, anchors and functional score, with a functional tolerance of 2.0 points and a Vastu tie band of 1.0.
- **Feedback.** Rejection takes a reason; feedback takes useful/reason with an optional rating. A `baseline_job_id` column is added on start-up if missing.
- **Panel.** Feasibility badges, profile and version, "exact target … second choice …", a Floor column, the uplift summary and a "Compare with normal generation" button.

## Phase 3: twin houses with different programs (T1)

- **Contract.** `RequirementsInput.units: list[DwellingProgram]` (id `a`/`b`, label, floors, `share_pct` 25–75), additive. Without `units` the legacy twin runs and its fingerprint is unchanged.
- **Validation.** Each home is validated on its own program; findings and questions are prefixed ("Home A: …", `units.0.…`). Identical programs fall back to the legacy path with an assumption note. A share too narrow for its program is refused with the width it would get.
- **Planning.** `_run_twin_units` plans each home with its own generator on its share of the frontage, with the party wall on the shared side. Widths are tried in proportion to each home's largest floor and as an even split, with both homes on both sides. Pairs are graded per home frame and ranked as one building. Room ids are prefixed `a_`/`b_`.
- **Edits.** An edit that would move rooms of both homes, or swap rooms across the party wall, is refused with a reason.
- **Form.** "Same rooms in both homes" / "Different rooms for each home", with a card per home.
- Example: 2BHK + 1BHK on a 50 × 40 north plot gave 36 valid pairs in 51.5 s; the lead had Vastu 97.8 with all five anchors met.

## Phase 4: a separate flat on each floor (F1–F3)

- **F1.** A level given twice with different rooms is refused with a reason; identical duplicates are accepted.
- **F2.** A copy follows a chain of copies to the floor with rooms; a loop is asked about; a floor with its own rooms never takes a copy.
- **F3.** A parking floor under the flats stays parking, common to every flat, with one entrance lobby.
- **Form.** Floor drafts above the chosen count are kept when the count drops; "same as below" sets `same_as`; each floor is labelled "{Floor} flat".
- The offline parser keeps a 2/1/3-bedroom per-floor request as three different programs.
