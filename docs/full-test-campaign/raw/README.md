# Raw campaign data

One JSON object per line. Files over 5 MB are stored gzip-compressed (`*.jsonl.gz`); read them with
`zcat` or Python's `gzip.open`. A case can have more than one row in `results.jsonl` when it was re-run;
the reports use each case's last row (and the detail rows carrying that row's `attempt`).

| File | Rows |
|---|---|
| test_cases | the 14,319 registered cases with their exact input |
| results | one row per executed attempt (status, runtime, checks, failure reason) |
| candidates | every returned option |
| checks / features | per-check and per-feature validation records |
| vastu_overview / vastu_rules / anchors | official Vastu score, every rule outcome, every anchor |
| vastu_results | the selected plans' Vastu summary used by the Markdown report |
| failures | rows of unexpected outcomes as first recorded |
| performance | per-case timing and memory |
| api_results | the 107 in-process API and persistence checks |
