# Test matrix

| Case ID | Requirement | Old behavior | Expected behavior | Test path | Command | Baseline result | Evidence | Notes |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| FE | Existing React UI | Existing tests | Preserve behavior | frontend/src/tests | npm test | 146 passed, 1 skipped | 24 files, 64.38 s | Reference picture suite conditionally skipped. |
| WEB | Type checking, lint, build | Existing production app | Build successfully | frontend | npm run lint and npm run build | PASS | 2402 modules transformed | Chunk size warning. |
| E2E | Form, generation, AI, drawing, 3D, GLB and PDF | Existing workflows | Complete in Chromium | frontend/e2e | npm run test:e2e -- --workers=1 | 3 passed | 4.0 min | Local in-memory authentication. |
| MATRIX | Orientation and geometry | 20 successful leads | Independently valid saved candidates | docs/upgrade-audit/cases.json | python docs/upgrade-audit/replay.py OUTPUT | 57/57 returned options valid | before.jsonl | 10 s shared budget. |
| AI | Recommendations and output | Two ties, one mixed score change | Measure with identical limits | docs/upgrade-audit/guidance_bench.py | python docs/upgrade-audit/guidance_bench.py OUTPUT | Three pairs | ai-before.json | Rules provider. |
| FLAT | Three separate flat programs | Generates 2/1/3 on larger budget | Counts match every level | separate-2-1-3 in cases.json | replay.run(case,120) | Three valid options | separate-baseline-120s.json | 120.47 s. |
| DOOR | Partial final door interval | Centre x=5950 on N | Choose legal NE x>=6000 | test_door_regression.py, scratch baseline | python -m pytest -q .scratch/upgrade-baseline/test_door_regression.py | 1 failed | Expected NE, got N | New red regression. |
| BE | Entire backend suite | Baseline | Preserve existing behavior | backend/app/tests | python -m pytest -o addopts= -v --durations=15 | 596 passed, 5 skipped, 2 warnings | 3024.65 s | SQLite plan store. |
