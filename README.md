# Planwright — AI Floor Plan Generator

Turn natural-language residential requirements for Indian homes into **dimensioned 2D concept floor plans** and a
**walkable 3D model**: plot boundary, setbacks, exterior/interior walls, doors with swings, windows, a dog-leg
staircase, lifts, parking bays, furniture, room labels with clear sizes and areas, dimension chains, north arrow, a
validation report, per-rule Vastu outcomes with the three critical Vastu anchors, an explainable score, and SVG / PDF /
DXF / JSON exports (plus GLB and a rendered photo from the 3D view). The 3D view is a **design workspace**: themes and
finishes for the whole house, a floor, a room or one object, furniture editing, server-validated room / wall / door
moves by dragging, a Realistic presentation and a third-person character walkthrough.

> **Concept plans only.** Output is not construction-ready, structurally designed, or checked
> against local building regulations. A qualified architect/engineer must review any plan
> before construction or submission. The UI and every export say so.

**The AI never draws.** A language model only reads the user's description (and, on request, suggests a Vastu zone
strategy); every plan is produced by a deterministic constraint engine (slicing trees sized with OR-Tools CP-SAT),
checked by an independent validator, graded for Vastu and scored.

## Repository

```
ai-floor-plan-generator/
├── .env.example            documented settings (copy to .env)
├── .github/workflows/      ci.yml (backend pytest split over 4 runners; frontend lint, vitest, build) · e2e.yml (Playwright)
├── render.yaml             Render Blueprint for the API
├── backend/                Python 3.11+ · FastAPI · OR-Tools CP-SAT · Shapely · ezdxf · reportlab
│   ├── app/
│   │   ├── core/           config, logging, stable error codes, memory budget
│   │   ├── domain/         units, geometry, orientation (3×3 zones, padas), room catalogue, house types, plot shapes,
│   │   │                   canonical plan model, findings, metrics
│   │   ├── schemas/        requirement contracts (raw input + normalized), AI layout-strategy contract
│   │   ├── services/       requirement validation, parsing/merge, jobs, edits, alternatives, narrow-plot fallback,
│   │   │                   AI-guided Vastu recommendations, serialization
│   │   ├── auth/           sign-up/sign-in (Argon2id, JWT + rotating refresh cookie, Google), MongoDB user store
│   │   ├── ai/             shared prompt/schema/guards, OpenAI + Ollama parsers, offline rule parser, layout strategy
│   │   ├── planning/       topology families, CP-SAT sizing, floor stacking, apartments, free placement, walls,
│   │   │                   openings, stairs, scoring, selection, ceiling check, generator
│   │   ├── rules/          versioned Vastu profiles (vastu-common, vastu-detailed, vastu-planwright-priority),
│   │   │                   evaluator, critical anchors
│   │   ├── validation/     independent hard-constraint validator
│   │   ├── drawing/        primitives → SVG / PDF / DXF renderers, furniture, stairs
│   │   ├── persistence/    plan store: SQLite locally, PostgreSQL in production (projects, jobs, versioned plans,
│   │   │                   AI recommendations)
│   │   ├── api/            /api/v1 routes
│   │   └── tests/          unit, property-based, integration and API tests (no LLM, network or GPU)
│   ├── docs/               engine notes (local only: git-ignored)
│   └── scripts/            quality tools: quick_check, vastu_bench, scenario_matrix (+ scenarios/), compare_matrix,
│                           plan_snapshot, anchor_bench, vastu_ceiling, export_demo_fixture, profiling helpers
├── docs/                   reports (git-ignored except docs/vastu-anchor-priority/: implementation report, bug register)
└── frontend/               React 18 · Vite · TypeScript · Tailwind · Zod · three.js + React Three Fiber (3D)
    ├── src/
    │   ├── components/     ui kit, layout, server-wake gate, floor-plan viewer, validation/Vastu/score panels, help
    │   ├── features/       landing, auth, projects, Quick plan + 5-step form, generation (status, compare, free
    │   │                   placement, AI-guided Vastu), editor (2D workspace, 3D page), exports,
    │   │                   viewer3d/ (plan → 3D parts, furniture, facade, surroundings, materials, daylight, scene,
    │   │                   walkthrough and character, minimap, path-traced photo, GLB export; design/ = design
    │   │                   document, finishes catalogue, resolver, saving; workspace/ = panels, drag, floor bar)
    │   ├── lib/            typed API client, auth/session, server wake-up, types, formatting, form schemas, job polling
    │   ├── fixtures/       demo.json — clearly labelled engine-generated demo fixture (+ 3D test fixtures)
    │   └── tests/          Vitest + Testing Library
    ├── blender/            fixtures.py: WC, basin, hob, sink, split AC, geyser, fridge, doors modelled in Blender (CC0)
    ├── scripts/            build_assets.mjs (Poly Haven), build_blender_assets.mjs (Blender + Kenney character)
    └── e2e/                Playwright: create → generate → inspect → 3D → export; AI-guided Vastu flow
```

## Quick start

**Backend** (Windows PowerShell shown; use `source .venv/bin/activate` on macOS/Linux):

```bash
cd backend
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"          # exact tested versions: pip install -r requirements.lock
uvicorn app.main:app --reload    # http://localhost:8000/docs (OpenAPI)
```

**Frontend:**

```bash
cd frontend
npm install
npm run dev                      # http://localhost:5173 — /api is proxied to :8000
```

Scripts: `npm run dev | build | lint | test | test:e2e | assets` · backend tests: `pytest` (from `backend/`).

**AI providers (for reading descriptions and suggesting Vastu strategies only).** Copy `.env.example` to `.env`, then:

1. **OpenAI (primary):** set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`, default
   `gpt-4.1-mini`). The key stays on the server (never in the browser, a prompt, a log or a response). Only the
   description text and the room programme are sent to OpenAI; plans are always generated locally.
2. **Ollama (backup):** install [Ollama](https://ollama.com), pull a small instruct model, and
   set `OLLAMA_MODEL`. It is used when OpenAI has no key, rejects the key, times out, is rate
   limited or returns unusable output.
3. **Offline rules (last resort):** used when neither is available.

`LLM_PROVIDER` sets the order (`openai,ollama` by default; `ollama` for local only; `rules` to
disable AI). Each response says which provider was used and why any were skipped. Every plot number a model returns
must literally appear in the user's text, or it is dropped.

**Accounts (MongoDB).** Sign-up and sign-in with email + password or Google are required for
projects, generation and exports; the landing page and demo stay public. Run MongoDB locally
(default `mongodb://localhost:27017`, database `planwright`) and set `JWT_SECRET` in `.env`.
For Google, create an OAuth 2.0 *Web* client ID, add your site under *Authorized JavaScript
origins* and set `GOOGLE_CLIENT_ID`. The **first account created adopts projects made before
accounts existed**.

**Job limits.** `GENERATION_TIMEOUT_SECONDS` (default 120) is one search's budget; `JOB_TIME_LIMIT_SECONDS` (default
300, 0 = off) caps a whole job, its retries and fallbacks included (an over-time job reports `GENERATION_TIMEOUT`). At
start-up, jobs a previous process left running are marked failed (`RECONCILE_JOBS_ON_START`, default on; turn it off
only if several API processes share one database and run jobs).

## How it works (end to end)

```
prompt + form ─► parse (OpenAI ▸ Ollama ▸ rule parser) ─► fill the form (typed values it changes are listed)
             ─► validate & normalize (mm, provenance, questions, assumptions, house-type rules)
             ─► job (thread pool, one time limit) ─► per floor: enumerate slicing topologies ─► prune
                 ─► CP-SAT sizing (parallel) ─► walls ─► doors/windows ─► stair ─► floor validation
             ─► upper floors solved around the pinned ground-floor staircase (and lift), basement below it
             ─► full validation (hard constraints) ─► Vastu (soft) + critical anchors ─► explainable score ─► rank
             ─► no plan? retries (compact stair, stair inside, compact rooms, …) ▸ narrow-plot free placement
                 ▸ tested changes that would work ▸ a plain-words explanation
             ─► canonical BuildingPlan ─► SVG (viewer + export) · PDF · DXF · JSON
                                          └► live 3D model in the browser (same revision) · GLB · photo
```

1. **The LLM never draws.** It only extracts requirements (or, in AI-guided placement, zones). Its output is
   schema-validated, and every plot number it returns must literally appear in the user's text.
2. **Nothing critical is invented.** Missing size, unit, facing or per-floor rooms become
   questions. Inferences (e.g. "2BHK", an attached bath, a provisional footprint) are shown with
   provenance, and the risky ones need explicit confirmation.
3. **Geometry is solved, not guessed.** Each layout topology is a slicing tree that tiles the
   footprint exactly. CP-SAT finds integer room sizes that satisfy minimum clear sizes,
   areas, aspect ratios and door-width adjacency, with a rank-based reachability tree that
   guarantees every room can be entered. On a plot far larger than the rooms need, a house sized to them is tried
   first, with the open space to the north/east under Vastu; the whole plot is still searched.
4. **Everything is re-checked independently.** The validator re-derives containment, overlaps,
   coverage, minimum sizes, opening placement, reachability, entrance side, stair geometry and
   multi-floor stair alignment from the canonical model. Invalid candidates are discarded, and
   if none survive the user gets an infeasibility report with concrete suggestions and, where possible, changes
   already tested to work.
5. **Preferences rank valid plans only.** Area fit, daylight, circulation, privacy, proportions,
   plumbing grouping, wall stacking, entrance, stairs and Vastu are separate, explained components. Up to 4 options are
   offered, plus up to 2 "alternatives" that break Vastu but work clearly better.

## Vastu

- **Grid.** The house footprint is split into a 3 × 3 grid (NW N NE / W C E / SW S SE); north is assumed to be
  straight up (true-north rotation is not modelled). A room is *met* when enough of it lies in a preferred zone,
  *partly met* in an acceptable zone, *not met* otherwise; the explanation says why a room is not met (including a
  room mostly in an acceptable zone that spills into an avoided one). Multi-home buildings (twins, builder floors,
  apartments) grade each home in its own part of the building.
- **Profiles** (`backend/app/rules/vastu_profiles/`):
  - `vastu-planwright-priority` — **the default for new plans.** Three critical anchors: **main entrance NE,
    kitchen SE, master bedroom SW**. Options are ranked anchors first (feasible anchors missed, then their deviation),
    then strict Vastu breaks, then score; a valid plan with a major layout flaw (a passage taking half the floor) is
    ranked below every plan without one, whatever its Vastu. Every option carries an
    anchor report (target, actual zone, entrance pada, reachable from the road or not, exact / compromise / not met /
    infeasible) and a label: *Exact Vastu Anchor Match*, *Anchor Compromise*, *Best Feasible Layout* or *Functional
    Alternative*. The door's zone decides its grade; a good pada only breaks ties.
  - `vastu-common` — the common residential rules (saved projects keep it); a door on a good pada counts as met.
  - `vastu-detailed` — vastu-common plus open centre, stair turn, openings, mass balance and open space.
- **Strength:** Flexible / Balanced / Strict. Balanced and Strict rank plans by the Vastu rules they break first; Strict
  also pulls rooms toward their zones during sizing. "Most important to you" items count double.
- **Main door.** Multi-storey, stilt, lift and basement houses can put the stair and its lobby in a row along the road
  so the main door reaches the NE/N; that arrangement is kept only when it costs neither Vastu nor more than one score
  point.
- **AI-guided Vastu placement** (on the results page, beside free placement): a model (or the built-in rules without
  a key) proposes a zone strategy for the rooms; it is validated (zones only, rooms from the brief, anchors fixed to
  their targets, areas clamped), the user reviews and accepts it, and the deterministic engine plans it with the
  priority profile. The brief the model sees carries feasibility the application computed (zone sizes, each room's
  minimum size, which anchors the road can reach or a zone can hold); a recommendation for a floor the brief does not
  have, a duplicate, a wanted-and-avoided zone or a tampered anchor is corrected and said, and known conflicts carry
  codes. The guided job shows recommended against actual room by room, per floor and per home, measured in each
  home's own grid with a share threshold. **Compare with normal generation** plans the same brief without the
  strategy (same profile, strength and time) and credits the AI only when the guided plan is better with no
  functional regression (improved / no difference / mixed / worse). Feedback records the measured outcome.
- After a job: "changes that would meet Vastu better" (tested), and a *ceiling* note when another ground-floor
  arrangement could break fewer rules.

## Supported scope

| Area | Supported now |
|---|---|
| Plot | Rectangle or irregular (corner points; the house follows an L / T / U / Z shape when that gains enough area, else the largest rectangle after setbacks, the rest stays open), feet or metres, optional setbacks; corner plots can have a side door on the second road |
| House types | **Independent** house (one floor, or several with a common stair lobby so every floor's home has its own door); **duplex / triplex** (one home over 2 / 3 floors, inside staircase); **stilt** (open parking floor with an entrance lobby + stair core, the homes above; narrow stilt plots get a gated stilt with the stair at the back); **flats per floor** (a separate flat on each floor off a common lobby, each floor its own program, e.g. 2BHK / 1BHK / 3BHK; a copy of the floor below only when asked for, `same_as`); **twin / semi-detached** (both homes alike: one home planned against a party wall, the other mirrored or repeated; or **each home its own rooms**, e.g. a 2BHK beside a 1BHK, via `units` — each planned on its share of the frontage, one party wall with no opening, its own road entrance, rooms labelled "(A)"/"(B)", Vastu graded per home); **apartment buildings** as a concept (see below) |
| Apartment buildings | 2–8 flats per floor, up to G+39, over stilt parking. One typical floor plan stands for every floor: a row of flats on the road side, a common corridor, and a rear row of flats with the core (lift lobby, lifts, staircase, a fire-escape staircase above 15 m, services). Each distinct flat is planned once by the house planner and copied or mirrored; every flat gets one front door off the corridor. Lifts follow the height (forced from G+4, about one per 40 flats, two from G+10). Area statement on screen and in the PDF. Concept only: no structural grid, fire approval, FAR / height rules, podium or basement |
| Floors | Houses 1–6 (up to G+5; apartment buildings up to G+39), a dog-leg stair and an optional home lift pinned at the same position on every floor; floors with the same rooms reuse the layout below |
| Basement | **Below ground**: retaining walls, the stair (and lift) continue down; for **storage** (spare space becomes open storage; habitable rooms get a daylight warning) or **parking** (cars by a **car lift** from the road-side parking — no ramp is drawn). **At ground level** on an independent / duplex / triplex house: the house becomes a stilt house (parking or storage on the ground floor, the home moves up a storey) |
| Rooms | living, dining, kitchen (or open kitchen in the hall), bedroom (+attached bath, master), bathroom, staircase, parking, pooja, utility, study, store, family lounge, double-height hall; the planner may add lobby, passage, foyer, open terrace (labelled *inferred*) |
| Narrow plots | Porch / narrow / rear-core arrangements; when nothing fits, separate homes on a narrow plot are placed freely at code-minimum sizes with every relaxation listed (and a "works from N ft wide" hint) |
| Free placement | Experimental: re-plan a job's brief by placing rooms on a grid instead of slicing trees (opt-in, 30–60 s) |
| Edits | rename room, swap rooms, move a shared interior wall in 3″ / 10 cm steps (server-validated, each edit a new saved version; undo/redo switches versions). From the 3D workspace also: move a room, move a door or window along its wall, resize or flip it (typed commands, validated the same way, refusals explained; undo restores the version before) |
| Exports | SVG, PDF (A4/A3/A2, standard scale, title block, room schedule, optional report pages), DXF (beta; ezdxf-audited, mm units, layers), canonical JSON; from the 3D view: GLB and a path-traced photo (JPG) |
| 3D live view | Built in the browser from the same plan revision as the 2D sheet (never from a drawing): real wall thicknesses split around every door and window, slabs with stair wells, dog-leg stairs, lifts, roof and parapets, furniture and cars (indicative), facade details and the surrounding street. Exterior, top (north up), interior, cutaway and first-person walkthrough (W A S D / arrows, up and down the stairs, take the lift; touch joystick on phones); **Go to** any side or room; layer toggles; five style presets; time-of-day slider (6:00–21:00, lights come on in the evening); minimap; quality Low / Standard / High; GLB export of what is shown. All assets are CC0 (Poly Haven, fixtures modelled in Blender, the Kenney Mini Characters walker; see `frontend/public/3d/LICENSES.md`), rebuilt with `npm run assets` and `npm run assets:blender`, loaded only when the 3D view opens (about 10 MB, cached) |
| 3D design workspace | `/plans/:id/3d`: toolbar, floor bar (all floors, up to selected, current only, exploded) and a Customise panel (Themes, Interior, Exterior, Selected). 13 themes and 106 finishes (paints, tiles, marble, granite, wood, stone, metal, glass, fabric) set for the building, a floor, one storey of a repeated floor (linked or on its own), a room or a single object, most specific first; preview, apply, reset, undo / redo. Click any wall, floor, ceiling, door, window, stair or piece of furniture to edit it; move, turn, scale, swap, remove or add furniture (checked in the room); drag rooms, interior walls, doors, windows and furniture with a live preview, committed on release. The design is saved beside the plan (`GET`/`PUT /plans/{id}/design`, versioned, conflicts refused), never inside it, so 2D / PDF / SVG / DXF stay architectural; GLB and Photo use it. Theme cards show the theme on a room and on the house front, and finish swatches show the material itself. A Street view (Go to) shows the house from across the road. Standard or Realistic presentation: Realistic adds 2k textures with occlusion maps, the room's own light and reflections indoors, mirror-like polished floors, soft shadows and Blender-modelled panelled doors (rasterised, not path-traced; Photo is the path-traced still). Character mode: a third-person Kenney character walks the house, its stairs and lift |
| Form pictures | Example pictures beside the form questions exist in `frontend/public/reference/` (`scripts/render_references.cjs`) but are switched off for now (`SHOW_FORM_PICTURES = false`) |
| Not supported yet | Houses taller than G+5, outside staircases, several flats per floor on a non-apartment, L / U-shaped or courtyard apartment plates, apartment basements, parking on a corner plot's side road, true-north rotation, structural / MEP / fire design, jurisdiction rule packs |

## Testing

- **Backend (about 600 tests):** units and orientation (incl. Hypothesis property tests); requirement checks,
  clarifications and conflicts; every house type, basements, lifts, stilt and narrow plots; generator validity for
  every facing; multi-storey stair alignment and main-door placement; validator mutation tests; Vastu grading,
  profiles, anchors and AI-guided strategies (schema, fallback, key never leaked); option selection; exports (SVG,
  PDF, DXF audit); parser extraction and the anti-hallucination guard; auth; the full API flow; job time limits and
  API hardening. Real plan searches make some tests take minutes; CI splits the suite over 4 runners.
- **Quality gates (run on an idle machine; the search is time-limited, so a busy machine changes results):**
  - `python -m scripts.quick_check` — 7 briefs, Vastu strict: options, score, Vastu, breaks, validity.
  - `python -m scripts.vastu_bench` — 4 briefs × 4 facings: mean Vastu, strict breaks, misses.
  - `python -m scripts.scenario_matrix` — 126 realistic briefs with expected outcomes and per-plan checks
    (`--compare scripts/scenarios/baseline.json`); `scripts.compare_matrix` compares two runs (regressions, time).
  - `python -m scripts.plan_snapshot --out before.json` / `--compare before.json` — proves a refactor changed no plan.
  - `python scripts/anchor_bench.py` — the three critical anchors on a stratified sample of the e2e workbook, before
    vs after.
- **Frontend:** Vitest (32 files): formatting, forms, house types, auth rules, server wake-up, job pages, Vastu
  panels, AI-guided placement, the viewer and the demo workspace, and the 3D geometry, assets, navigation and UI;
  the design workspace: document and precedence, picking in merged meshes, themes, finishes per floor / storey /
  room / object, furniture editing, drag, geometry edits and undo, saving and conflicts, GLB export and Photo with
  the design, Realistic mode and its 2k textures, the Street view, theme pictures and swatches, and the character
  and first-person walks.
  `npm run lint` (ESLint + `tsc`) and `npm run build` must pass.
- **Playwright** (`npx playwright install chromium`, then `npm run test:e2e`; needs MongoDB): create → generate →
  inspect → 3D view → GLB → PDF export; the Advanced form shares the draft; AI-guided Vastu recommend → accept →
  recommended vs actual → rating.
- **CI:** `.github/workflows/ci.yml` and `e2e.yml` run on pushes to `main`, on pull requests and by hand; no secrets
  needed.
- **PostgreSQL:** the suite uses SQLite by default. Set `TEST_DATABASE_URL` to a PostgreSQL server
  (e.g. `postgresql://postgres@localhost:5432/postgres`) to run the store and API tests against it;
  each test app gets a throwaway database that is dropped afterwards.

## Deploying (Vercel + Render)

The website runs on Vercel and the API on Render (`render.yaml` is a Render Blueprint for it). Pushing `main`
redeploys both. `frontend/vercel.json` rewrites `/api/*` to the Render API and every other path to `index.html`,
so the browser sees one origin and the `SameSite=Strict` login cookie keeps working.

On a free Render plan the API sleeps after 15 idle minutes and takes 30–60 s to start. The website
pings `/health` first and, if the server is asleep, shows a "the server is waking up" screen
(explaining the free plan, with a timer) and continues by itself once it answers; requests that hit
a sleeping server wait and retry once. The free-plan wording is on by default in production builds;
set `VITE_FREE_HOSTING=false` on Vercel after moving to a paid plan. Plans are stored in PostgreSQL when `DATABASE_URL`
is a `postgresql://` URL — use the database's **Internal Database URL** — and in SQLite otherwise (new tables, such
as the AI recommendations table, are created at start-up). Production values are listed at the end of
`.env.example`.

## Known limitations

Concept plans only (no structure, MEP, fire or bye-law checks; Vastu is a configurable preference, not an authority).
Plans on small plots (15×30, 20×40 ft) rarely fit a stair, parking and several bedrooms; twin houses need a plot of
about 33 ft or more; duplex and twin homes rarely reach all three critical anchors at once. A twin's frontage share
can be set through the API (`units[].share_pct`) but not yet in the form; twin homes must have the same number of
floors. Rooms in the AI comparison are graded on the guided plan's first option. In the 3D workspace,
doors and windows are parametric (not modelled), geometry moves are limited to what the edit commands allow and are
refused rather than adapted, and the Realistic presentation is rasterised, not path-traced
(`frontend/src/features/viewer3d/README.md`). The open bug and issue
list is in `docs/vastu-anchor-priority/BUG_REGISTER.md`.
