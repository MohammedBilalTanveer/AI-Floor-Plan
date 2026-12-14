# Upgrade baseline

The starting revision was `81f3c793f044a931a1b19c67812474b28c3904cd` on `main`, tracking `origin/main`, with a clean Git status. Ignored local data, credentials and historical reports were already present. The historical anchor report describes earlier revisions. Its percentages are not the baseline for this upgrade. GitHub Actions reported CI and E2E successful at the starting SHA.

## Environment and commands

Windows, Python 3.12.5, pytest 9.1.1, Node 22.13.0, npm 11.7.0 and pnpm 11.25.0. The checkout contains tracked backend/requirements.lock and frontend/package-lock.json and existing installations. The local provider chain has OpenAI credentials and an Ollama model configured. The benchmark uses offline rules. Provider connectivity was not tested. The tests use in-memory authentication and SQLite.

| Directory | Command | Observation |
| --- | --- | --- |
| backend | `.venv/Scripts/python -m pytest -o addopts= -v --durations=15` | 601 tests collected. |
| frontend | `npm test` | 24 files, 146 passed, 1 skipped, 64.38 s. |
| frontend | `npm run lint` | ESLint and TypeScript passed. |
| frontend | `npm run build` | Production build passed, Vite 53.26 s, large chunk warning. |
| frontend | `npm run test:e2e -- --workers=1` | 3 passed, 4.0 min. AUTH_STORE=memory, COOKIE_SECURE=false and APP_ENV=development. Playwright selected the rules provider and e2e SQLite store. Includes PDF download, 3D canvas, GLB export and guided recommendation acceptance. |
| backend | `.venv/Scripts/python scripts/anchor_bench.py generate --backend . --out .scratch/upgrade-baseline/anchors.jsonl --profile vastu-planwright-priority --limit 6 --timeout 12` | Historical workbook subset, distinct distribution and budget from cases.json. |
| repository root | `backend/.venv/Scripts/python docs/upgrade-audit/replay.py docs/upgrade-audit/before.jsonl` | Synthetic case inputs and independent validation results in this directory. Use a fresh output path for each replay. |
| repository root | `backend/.venv/Scripts/python docs/upgrade-audit/guidance_bench.py docs/upgrade-audit/ai-before.json` | Paired rules-provider corpus with the same active profile, strength and search budgets. |

The synthetic search uses one generation worker, sizing seed 7, assignment seed 1, the default 240-tree limit and 0.2 deterministic sizing time, and a 10 s search/whole-job budget. These short runs measure bounded search. A missing option does not establish geometric infeasibility. Wall time includes Python assembly and validation. IDs identify outputs within a run and are not deterministic geometry fingerprints.

## Paths traced

| Request | Input to canonical plan |
| --- | --- |
| Ordinary house | QuickPlanPage or CreatePlanPage and Steps create RequirementsInput. PromptPanel merges parsed fields. Validation expands dimensions, rooms, bath attachments and assumptions. JobManager runs LayoutGenerator. Topology families emit slicing trees, solver sizes their cells, assemble builds walls/openings/access, validate_plan independently checks the resulting geometry, and select_final ranks candidates. |
| Vastu | Preferences select an optional profile, strength (low/balanced/high) and focus. effective_preferences encodes the profile key. ZoneSeeds, zone_assign and VastuEstimator order/propose placements. build_floor aims doors on eligible walls, evaluate_vastu grades the plan, evaluate_anchors measures target shares in the grade frames, selection ranks. Cardinal north is assumed. The NE door, SE kitchen and SW master are preferences in the priority profile. |
| AI guided | A saved job supplies requirements to the recommendations endpoint. strategy_brief, provider and validate_strategy return a constrained strategy. Acceptance persists the strategy and submits guided_requirements as a deterministic job. compare reads its stored candidate. Provider failure can fall back to rules. |
| Legacy twins | The twin normalizer checks half-width. _run_twin solves a single party-wall-constrained half, reflects/translates it, rebuilds both unit-tagged halves together, then validates and grades the building. Unequal programs cannot be represented by the baseline schema. |
| One flat per floor | Normalization expands each level, _make_flats assigns a distinct private unit and a common lobby/stair/lift. The generator stacks different programs around pinned cores and reuses geometry for equivalent programs. may_enter controls common-to-private access. |
| Apartment | The apartment branch normalizes a stilt level and a typical flat program. ApartmentPlanner assembles slots around the common core, records typical-floor repeats, validates and grades each finished building. |
| Duplex/triplex | The house-type contract fixes the storey count. Room expansion adds the interior core and attached baths. _attempt/stack, _repeat, _pins and around_core connect levels while keeping vertical components aligned. |
| Output and edits | The candidate and versioned BuildingPlan are stored by the job service. The 2D viewer and SVG/PDF/DXF writers use drawing primitives. The 3D scene and GLB use canonical cells, walls and openings. Edits rebuild floor data and revalidate before creating a version. |

## Feature gaps and evidence

- A twin request describes one dwelling and repeats it. This is a missing feature.
- The AI comparison takes the maximum share across rooms and accepts any matching dominant zone. It also grades both twins in a single building frame. The final Vastu evaluator grades each dwelling in its own frame.
- The single-floor pre-selection groups bedrooms by type and zone and discards the remaining layouts before final anchor ranking. Its key cannot distinguish which bedroom is the master or where the entrance lies.
- The floor lookup keeps the last duplicate level. Copy expansion reads only one level of raw rooms. _make_flats assigns flat use even to a parking level.
- Road access to NE is already classified as infeasible on single-road south/west plots. The priority profile already reports pada independently. No true-north survey rotation is supported.
## Fixed-corpus results

The 23 synthetic cases returned 57 options on 20 cases. All 57 passed a second invocation of validate_plan. Three cases reached the short budget without an option (20 × 40 west, pinned duplex and separate 2/1/3 flats). Median elapsed time was 10.03 s and nearest-rank p95 was 16.36 s. The lead plan met every anchor on 7 of the 13 cases where the entrance target was reachable. Among all lead plans the entrance was exact on 12, unreachable on 7 and missed on 1. Kitchens had 17 exact, 4 compromise and 1 missed placement. Masters had 10 exact, 7 compromise and 5 missed placements. Mean lead Vastu score was 69.77, with 16 total strict violations and 5.004 m² mean unjustified circulation. See before.jsonl for individual plans, areas, dimensions, target shares, findings and timings.

All three offline recommendations validated. Two paired cases tied on lead score, anchor count and functional score. On 30 × 40 east the guided lead kept all three anchors, lowered Vastu score from 94.1 to 92.8 and increased functional score from 80.9 to 81.9. This run showed no aggregate Vastu uplift. It did not exercise live providers.

The existing workbook benchmark produced two valid lead options on six cases, one meeting all three anchors. That script gives retries independent search budgets and its 12 s parameter is not a whole-job deadline. See anchor-bench-before.txt. The existing typical-brief benchmark was run separately with `python -m scripts.vastu_bench --only "30x40 G 2BHK" --profile vastu-planwright-priority --procs 1 --json ../docs/upgrade-audit/vastu-bench-before.json`.
A separate 120 s replay of the same separate-2-1-3 request produced three validated candidates in 120.47 s. All three had exactly 2, 1 and 3 bedrooms in the requested order. This confirms independent programs work on this input at the longer budget and distinguishes the 10 s result from program loss. See separate-baseline-120s.json.

A 25 × 40-foot synthetic home with an open kitchen had one kitchen anchor before a rename. The rename lost the open_kitchen flag. The same program on each half of a 50 × 40-foot twin had no kitchen anchors after assembly. See open-kitchen-before.json.
The local backend suite finished with 596 passed, 5 skipped and two warnings in 3024.65 seconds. Chromium also passed 3/3 in 2.8 minutes with local MongoDB authentication (AUTH_STORE=mongo, MONGODB_URL=mongodb://127.0.0.1:27017). Both runs used the starting revision.
