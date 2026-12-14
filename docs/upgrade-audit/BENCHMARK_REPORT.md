# Benchmark evidence

Each row represents a distinct experiment. The 10 s corpus sets both search and job deadlines. The workbook script sets a search budget that can restart on fallback. All rates below use the first returned candidate unless the denominator says options.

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
