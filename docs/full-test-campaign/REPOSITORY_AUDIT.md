# Repository audit: Planwright AI Floor Plan Generator

Commit audited: `de8359a2ccd9223446654180a725a6082a2c510c` (main, 2026-12-19 00:47 IST). This audit was written
before any campaign code ran. It is based on the code as checked out, not on older documents. No production
logic was changed for the campaign: every new file is under `backend/scripts/`, `frontend/e2e/` or this folder.

## 1. Size and layout

| Area | Contents |
|---|---|
| `backend/app` | ~33 k lines of Python: `domain/` (plan, findings, catalog, house types, orientation, plot shapes), `schemas/requirements.py` (input + normalized contracts), `services/` (requirements normalization, jobs, alternatives, narrow-plot fallback, edits, AI-Vastu recommendations), `planning/` (generator, topology, CP-SAT solver, zone assignment, pre-ranking, selection, apartment, free placement, metrics, scoring, sun, egress, ceiling), `rules/` (Vastu engine, anchors, 3 profiles), `validation/validator.py`, `drawing/` (SVG, PDF, DXF, furniture, stairs), `persistence/store.py` (SQLite / PostgreSQL), `auth/` (MongoDB or in-memory), `ai/` (OpenAI, Ollama, offline rules parser), `api/routes.py` |
| `backend/app/tests` | 67 test modules, 685 tests (pytest) |
| `backend/scripts` | `scenario_matrix.py` + `scenarios/` (named briefs with expected outcomes), `vastu_bench.py`, `anchor_bench.py`, `vastu_ceiling.py`, `profile_memory.py`, `benchmark_parser.py`, ... |
| `frontend/src` | ~25 k lines of TypeScript/React in 134 files: `features/requirements` (quick form, 5-step advanced form, prompt parsing, basement options, irregular outline editor), `features/generation` (job status, compare, AI-guided Vastu, free placement), `features/editor` (2D workspace, 3D page), `features/viewer3d` (three.js scene, cutaway / explode / character / top views, design themes, GLB export), `features/exports`, `features/projects`, `features/auth`, `lib` (API client, types, requirement defaults) |
| `frontend/src/tests` | 36 Vitest files, 274 tests |
| `frontend/e2e` | Playwright: `create-generate-export`, `ai-vastu-guided`, `workspace-ui` (6 viewports). The campaign adds `campaign-journeys` (7 house-type journeys) |
| CI | `.github/workflows/ci.yml` (pytest split into 4 shards; ESLint + tsc, Vitest, build), `e2e.yml` (MongoDB service, uvicorn + Vite, Playwright) |
| Deploy | `render.yaml`: API on Render Starter (0.5 CPU, 512 MB), `GENERATION_WORKERS=1`, `MAX_CONCURRENT_JOBS=2`, `MEMORY_BUDGET_MB=420`, PostgreSQL, MongoDB Atlas for accounts. `frontend/vercel.json`: Vercel site, `/api/*` proxied to Render |

## 2. Generation pipeline (as implemented)

```
RequirementsInput (API / form / parsed prompt; values in the user's unit)
  └─ services/requirements.validate_requirements
       • schema limits (pydantic, extra fields forbidden)
       • plot: unit, facing / road sides (corner plots → side entrance), stated-area check, setbacks
         (unknown → provisional footprint that must be confirmed), irregular outlines → fitted rectangle / shaped footprint
       • house type rules: duplex = 2 storeys, triplex = 3; stilt / flats need ≥ 2; houses ≤ 6 storeys (G+5);
         apartments 2..40 storeys, 2..8 flats per floor, no basement, plate fit checked here (apartment.plate)
       • twin homes ≥ 5 m wide each; per-home programs (units A / B) validated as two independent homes
       • floors: duplicate levels, same_as chains (cycle-safe), stilt floor contents (store / bath only), parking only on G
       • basement: below (storage rooms, or parking reached by a car lift) or at ground level (becomes a stilt-type house)
       • common stair core + lobby (+ lift) for separate-entry houses (independent / stilt with > 1 floor)
       • master bedroom designation, lift suggestion (≥ G+3), capacity warning (min areas vs 86 % of footprint)
     → status ok | needs_clarification (questions) | invalid (fail findings)  +  NormalizedRequirements (mm, m²)
  └─ planning/generator.LayoutGenerator.run   (deterministic: CP-SAT single worker, fixed seed, deterministic time)
       • footprint in the local road frame on a solver grid (25.4 mm; coarsened beyond 600 units)
       • per floor: topology.enumerate (slicing-tree families: front band + spine, spine, vastu-grid, zone_assign
         CP-SAT zone family, foyer pairs, corridor, around-core …) → structural pruning (exterior walls, reachability,
         fixed stair position) → prerank (Vastu estimate + anchor estimate + door-pair prior) → CP-SAT sizing in batches
         of 8 (solver.py) → walls + openings → floor validation
       • early stop: 48 valid ground layouts (single storey) / 120 (multi), 24 per upper floor; ≤ 240 trees per floor
       • multi-storey: upper floors solved around the ground stair (pinned), up to 40 stair positions, stair-first search
         under strict Vastu, upper-led fallback, joint solve as last resort; twins solved per home and paired;
         apartments: one typical flat per slot planned as a single-storey home on its rectangle, copied / mirrored
       • building validation → Vastu (rules/vastu.evaluate_vastu: 3×3 grid per frame; anchors via rules/anchors.py)
         → scoring (15 components) → selection.select_final (≤ 4 options + ≤ 2 "alternatives")
       • nothing valid: optional rooms dropped (lowest priority first), retries (compact stair, stair inside,
         landing stair, gated stilt, relaxed caps), then an infeasibility report with explained clashes and suggestions
  └─ services/jobs (API only): job deadline 300 s, narrow-plot free-placement fallback (≤ 45 s), "alternatives that
     work" when nothing fits, "better Vastu alternatives" and a Vastu-ceiling note after success; persistence of each
     candidate as a versioned plan
  └─ drawing: SVG per floor, multi-page PDF (with the validation / Vastu report), DXF (R2018, layers), JSON;
     the frontend builds the 3D model (and GLB) from the same JSON
```

### Ranking and Vastu

* **Profiles** (`rules/vastu_profiles/`): `vastu-common` 1.3.0 (API default; 13 rules: entrance N/E/NE preferred,
  kitchen SE (NW acceptable), master SW, other bedrooms, pooja NE, stair S/W/SW, baths NW/W, living N/E, dining,
  parking, utility, study, centre kept free); `vastu-detailed` (finer rules); `vastu-planwright-priority` 1.1.0
  (**the profile the web form sends by default**, `frontend/src/lib/requirements.ts:15`): entrance must be NE
  exactly, kitchen SE, master SW, carrying an `anchor_policy` with lexicographic ranking.
* **Strength**: `low` (gentle preference), `balanced` / `high` = *strict*: plans are ordered by strict-Vastu breaks
  before score; `high` also pulls rooms toward their zones in the solver (VASTU_PULL) and widens the search.
* **Anchors** (`rules/anchors.py`) are measured on every plan for every profile (NE entrance, SE kitchen, SW master;
  statuses exact / compromise / not_met / infeasible / not_evaluated, with capacity share, pada and road
  accessibility). **They change the ranking only under `vastu-planwright-priority`** (`selection.anchor_tier`).
  Under `vastu-common` an entrance in the N or E is "met" by the general rule but "not met" as an anchor.
* Frames: one 3×3 grid per dwelling for twins, flats and apartment flats (`VastuReport.frames`); true north is not
  modelled (`orientation_assumed`).
* Optional user focus (`vastu_focus`) doubles the weight of chosen rules; an accepted AI strategy arrives as zone
  guidance (`vastu_guidance`, encoded into the profile id with `~`).

## 3. Supported features (drawn today)

| Feature | Support |
|---|---|
| House types | independent, duplex (2), triplex (3), stilt + home above (≥ 2), separate flat per floor (≥ 2), twin (same / mirrored / different programs A + B, frontage share 25–75 %), apartment (2–8 flats per floor, G+1 … G+39, one typical floor) |
| Storeys | houses up to G+5 (6); apartments up to G+39. Second (fire) staircase for apartments taller than 15 m |
| Lift | houses: user switch (on = lift beside the stair on every floor; ignored with a warning on one storey; suggested from G+3). Apartments: forced from G+4 (5 storeys) even when switched off, 1 per 40 flats, 2 from G+10 |
| Parking | ground-floor parking (optional or required), stilt floor parking, basement parking by car lift (below-ground), gate on open stilt floors |
| Basement | below ground (storage / home theatre / habitable with a daylight warning, or parking) or at ground level (house becomes a stilt-type house); not for apartments |
| Rooms | living, dining, kitchen (or open kitchen), bedrooms (master, attached baths), bathrooms, pooja, utility, study, store, family lounge, staircase, parking; double-height halls with voids; priorities, required / optional, target area, min width |
| Plots | rectangles in ft / m / other units, setbacks (confirmed or provisional), corner / multi-road plots with side entrances, irregular outlines (L, T, U, Z, trapezoids) |
| Outputs | SVG, PDF (with reports), DXF, JSON, GLB (frontend); 2D workspace with edits and versions; 3D (exterior, top, cutaway, explode, character walk) |
| AI | requirement parsing (OpenAI → Ollama → offline rules parser); AI-guided Vastu strategy (LLM or built-in rules), accepted strategy re-planned by the deterministic engine |

## 4. Not supported / known limitations (from the code)

* Outside staircases (`UNSUPPORTED_FEATURE`); parking on any floor but the ground; a stilt floor above the ground.
* Apartments: no basement or podium parking; all flats share one program; one typical floor stands for all floors;
  concept only (no structural grid, fire approval, FAR / height checks).
* Houses: one lift at most, one staircase; no G+6 or taller.
* True-north rotation is not modelled; Vastu zones are the plot-aligned 3×3 grid of the house (or dwelling) footprint.
* Validation is a concept-level check: structure, bye-laws, fire / MEP are reported as unverified.
* Several flats per floor are only possible as an apartment building, not as "flats per floor".

## 5. Existing test coverage (before the campaign)

* **pytest (685)**: requirements normalization and conflicts, house types (wave 4–6), stilt homes, twin units,
  apartments, basements, tall houses, lift core, stair core / landing / first, narrow plots, irregular plots, corner
  plots, entrance access, Vastu (v1, v2, search, anchors, AI-guided, feasibility), selection, layout quality, egress,
  structure, sun, exports and parser, API (flow, hardening, deadlines), auth, stores (SQLite / Mongo).
* **Scenario matrix**: ~100 named briefs with expected outcomes (works / fails / either / clarify / invalid), every
  "works" plan re-validated and exported; regressions compared with `scripts/scenarios/baseline.json`.
* **Vastu bench**: 4 briefs × 4 facings at strength high.
* **Frontend**: 274 Vitest tests; 3 Playwright specs (sign-up → generate → export, AI-guided Vastu, workspace at 6 viewports).
* **Gaps the campaign fills**: no sweep over plot dimensions; lift / parking / basement combinations only spot-tested;
  no per-rule Vastu statistics across plots; no browser journeys for stilt, twin, flats-per-floor or apartment plans.

## 6. Environment safety (how the campaign is isolated)

* All generation runs in-process with `Settings(_env_file=None, llm_provider="rules", auth_store="memory",
  database_url="sqlite:///:memory:", mongodb_url="mongodb://127.0.0.1:1")`: no `.env` is read, no LLM, no database
  except a throwaway SQLite file for the API slice, and no connection to Render, PostgreSQL or MongoDB Atlas.
* The browser tests start their own uvicorn (port 8001, `e2e.db`) and Vite (port 5175) as `playwright.config.ts`
  does; `AUTH_STORE=memory` replaces the MongoDB service CI provides.
* No request of any kind was sent to `ai-floor-plan.onrender.com` or the Vercel site.
