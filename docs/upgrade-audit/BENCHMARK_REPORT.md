# Benchmark evidence

Each row represents a distinct experiment. The 10 s corpus sets both search and job deadlines. The workbook script sets a search budget that can restart on fallback. All rates below use the first returned candidate unless the denominator says options.

## Phase 0 baseline (14 December, starting SHA)

| Experiment | Baseline |
| --- | --- |
| Synthetic corpus | 23 briefs, 20 returned a plan, 57/57 options passed independent validation. |
| Reachable entrance target | 7/13 lead plans achieved every anchor. Exact entrance on 12/13. |
| Timing | Median 10.03 s, p95 16.36 s. Three cases reached the budget without an option. Wall time includes work between deadline checks. |
| Vastu and circulation | Mean Vastu score 69.77, 16 strict violations across leads, mean 5.004 m² unjustified circulation. |
| Existing anchor workbook subset | 2/6 produced a plan, 2/2 valid, 1/2 all exact. See anchor-bench-before.txt. |
| Existing 30 × 40-foot 2BHK with setbacks | North 92.6, east 100.0, south 70.6, west 53.2. See vastu-bench-before.json. |
| Three offline guidance pairs | Two ties. East 30 × 40 changed from 94.1 to 92.8 Vastu and 80.9 to 81.9 functional. Both had three exact anchors. |
| Separate flats with a 120 s job budget | Three valid options with the exact 2/1/3 bedroom counts. The 10 s run found none. |

Reproduce the corpus with replay.py and summarize either run with summarize.py. cases.json fixes inputs. before.jsonl stores candidate identities, rule findings, floor programs, room cells, measured anchor shares and timing. ai-before.json stores the paired strategies and lead metrics. calibration-before.json compares the pre-rank ordering against the measured anchor violation/deviation order on solved and validated ground-floor options. Its positive group is the top score quartile within a brief. A positive missing an anchor and an exact candidate outside that group are counted separately. Unsolved trees have no ground-truth grade. The diagnostic's extra grading work consumes wall time, so its samples are not interchangeable with the corpus run.

## Before and after (15 December, same machine, same session)

To avoid comparing against numbers measured under different load, the old code (`87143c6`, backend identical to the baseline) and the final code (`8f15036`) were run back to back on the same idle laptop with the same commands. The old-code corpus differs from the 14 December baseline (median 2.19 s against 10.03 s, 21 cases planned against 20): the 14 December run was made under heavier load, and this bounded search depends on wall time. Only the paired columns below are compared.

| Gate | Old code | Final code | Verdict |
| --- | --- | --- | --- |
| Quick check, plain profile (7 briefs) | mean Vastu 84.34, 4 breaks | mean Vastu 85.19, 4 breaks; 3 totals up (stilt +3.5, G+2 +2.0, duplex +0.4), none down | pass |
| Vastu benchmark, plain profile (16 runs) | mean 85.67, 8 breaks, 48 misses | identical | pass |
| Scenario matrix (126 scenarios) | 124/126 as expected, 3295 s | 124/126, no outcome changed, 21 plans score higher, none lower, 3442 s (+4%, limit +25%) | pass |
| Anchor-first quick check (7 briefs) | mean Vastu 80.30, 7 breaks | mean Vastu 80.33, 9 breaks; see trade-offs below | trade-off |
| Anchor-first benchmark (16 runs) | common-rules score 80.1, mean Vastu 76.31 | common-rules score 80.4, mean Vastu 76.60, rule outcomes identical but one bath | pass |
| Synthetic corpus (23 briefs) | 21 planned, 66/66 options valid | 21 planned, 67/67 options valid | pass |
| … all anchors exact where the entrance is reachable | 7/13 | 8/13 | better |
| … mean unjustified circulation | 6.54 m² | 4.63 m² | better |
| … mean lead Vastu / strict breaks | 68.58 / 17 | 68.12 / 17 | trade-off (one case) |
| … median / p95 seconds | 2.19 / 12.12 | 2.05 / 11.89 | same |
| AI guidance pairs (rules provider) | see Phase 0 row | identical to Phase 0 | no uplift measured |

Corpus cases whose lead changed:

| Case | Old lead (Vastu, breaks, unjustified m², anchors, major flaws) | Final lead | Why |
| --- | --- | --- | --- |
| 30x40-south | 67.9, 1, 44.9, 2/3, 1 | 58.2, 1, 5.0, 1/3, 0 | P2: the old lead's passages took about half the floor (a major flaw). The final lead works; it gives up one anchor. |
| open-kitchen | 91.7, 0, 5.1, 2/3 | 91.7, 0, 5.1, 3/3 | T2: the open kitchen's worktop is now graded, so the kitchen anchor counts. |

Anchor-first quick check trade-offs:

- **40 × 50 south duplex with parking:** the old lead (total 80.1, Vastu 72.6, 1 break) is now Alternative 1. The new search finds a plan whose anchors are closer to their targets (one fallback zone instead of two), and the anchor-first profile ranks it first (total 73.9, Vastu 70.9, 2 breaks). Both meet 1 of 3 anchors exactly. The old code never found this plan (confirmed by listing every option on both versions).
- **30 × 40 west 2BHK:** total 74.2 → 73.6, Vastu 67.0 → 65.2; same anchors met (2/3). A search difference within the bounded budget.

Regressions found by these gates and fixed before release: P3 (option grouping) and P4 (apartment flats judged alone). See BUG_REGISTER.md.

Evidence: after.jsonl (final corpus), before-rerun.jsonl (old code, same session), ai-after.json, vastu-bench-prio-before.json and vastu-bench-prio-after.json.

## Feature benchmarks

| Experiment | Result |
| --- | --- |
| Twin, 2BHK + 1BHK on a 50 × 40 north plot (`units`) | 36 valid pairs in 51.5 s; lead Vastu 97.8, all 5 anchors met (each home in its own frame). |
| Separate flats 2/1/3 | Validation keeps three different programs (parser and form); planning at 10 s still finds none on this plot, at 120 s it finds three valid options (Phase 0 evidence, unchanged). |
| Separate flats with a parking ground floor | The parking floor stays common parking with one entrance lobby (test). |
