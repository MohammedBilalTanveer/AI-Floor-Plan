# Planwright — AI Floor Plan Generator

Turn natural-language residential requirements into **dimensioned 2D concept floor plans**:
plot boundary, setbacks, exterior/interior walls, doors with swings, windows, a dog-leg
staircase, room labels with clear sizes and areas, dimension chains, north arrow, a
validation report, per-rule Vastu outcomes, and SVG / PDF / DXF exports.

> **Concept plans only.** Output is not construction-ready, structurally designed, or checked
> against local building regulations. A qualified architect/engineer must review any plan
> before construction or submission. The UI and every export say so.

## Repository

```
ai-floor-plan-generator/
├── .env.example            documented settings (copy to .env)
├── backend/                Python 3.11+ · FastAPI · OR-Tools CP-SAT · Shapely · ezdxf · reportlab
│   ├── app/
│   │   ├── core/           config, logging, stable error codes
│   │   ├── domain/         units, geometry, orientation, room catalogue, canonical plan model
│   │   ├── schemas/        requirement contracts (raw input + normalized)
│   │   ├── services/       requirement validation, parsing/merge, jobs, edits, serialization
│   │   ├── auth/           sign-up/sign-in (Argon2id, JWT + rotating refresh cookie, Google), MongoDB user store
│   │   ├── ai/             parser interface, shared prompt/schema/guards, OpenAI + Ollama parsers, offline rule parser, mock
│   │   ├── planning/       topology enumeration, CP-SAT sizing, walls, openings, scoring, generator
│   │   ├── rules/          versioned Vastu profile + evaluator
│   │   ├── validation/     independent hard-constraint validator
│   │   ├── drawing/        primitives → SVG / PDF / DXF renderers
│   │   ├── persistence/    plan store: SQLite locally, PostgreSQL in production (projects, jobs, versioned plans)
│   │   ├── api/            /api/v1 routes
│   │   └── tests/          unit, property-based, integration and API tests (no LLM, network or GPU)
│   ├── docs/               architecture.md · geometry-model.md · generation-engine.md · rule-system.md · api-contracts.md
│   └── scripts/            export_demo_fixture.py (regenerates the frontend demo fixture)
└── frontend/               React 18 · Vite · TypeScript · Tailwind · Zod · three.js + React Three Fiber (3D)
    ├── src/
    │   ├── components/     ui kit, layout, floor-plan viewer, validation panels
    │   ├── features/       landing, projects, Quick plan + 5-step form, generation, editor, exports,
    │   │                   viewer3d/ (plan → 3D parts, furniture, assets, materials, scene, walkthrough, GLB export)
    │   ├── lib/            typed API client, types, formatting, form schemas, job polling
    │   ├── fixtures/       demo.json — clearly labelled engine-generated demo fixture
    │   └── tests/          Vitest + Testing Library
    └── e2e/                Playwright: create → generate → inspect → export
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

Scripts: `npm run dev | build | lint | test | test:e2e` · backend tests: `pytest` (from `backend/`).

**AI providers (for reading descriptions only).** Copy `.env.example` to `.env`, then:

1. **OpenAI (primary):** set `OPENAI_API_KEY` (and optionally `OPENAI_MODEL`, default
   `gpt-4.1-mini`). The key stays on the server. Only the description text is sent to OpenAI;
   plans are always generated locally.
2. **Ollama (backup):** install [Ollama](https://ollama.com), pull a small instruct model, and
   set `OLLAMA_MODEL`. It is used when OpenAI has no key, rejects the key, times out, is rate
   limited or returns unusable output.
3. **Offline rules parser (last resort):** used when neither is available.

`LLM_PROVIDER` sets the order (`openai,ollama` by default; `ollama` for local only; `rules` to
disable AI). Each response says which provider was used and why any were skipped.

**Accounts (MongoDB).** Sign-up and sign-in with email + password or Google are required for
projects, generation and exports; the landing page and demo stay public. Run MongoDB locally
(default `mongodb://localhost:27017`, database `planwright`) and set `JWT_SECRET` in `.env`.
For Google, create an OAuth 2.0 *Web* client ID, add your site under *Authorized JavaScript
origins* and set `GOOGLE_CLIENT_ID`. The **first account created adopts projects made before
accounts existed**. Details: [backend/docs/authentication.md](backend/docs/authentication.md).

## How it works (end to end)

```
prompt + form ─► parse (OpenAI ▸ Ollama ▸ rule parser) ─► fill the form (typed values it changes are listed)
             ─► validate & normalize (mm, provenance, questions, assumptions)
             ─► per floor: enumerate slicing topologies ─► prune ─► CP-SAT sizing (parallel)
                 ─► mirror variants ─► walls ─► doors/windows ─► stair ─► floor validation
             ─► upper floors solved around the pinned ground-floor staircase
             ─► full validation (hard constraints) ─► Vastu (soft) ─► explainable score ─► rank
             ─► canonical BuildingPlan ─► SVG (viewer + export) · PDF · DXF · JSON
                                          └► live 3D model in the browser (same revision) · GLB
```

1. **The LLM never draws.** It only extracts requirements. Its output is schema-validated, and
   every plot number it returns must literally appear in the user's text.
2. **Nothing critical is invented.** Missing size, unit, facing or per-floor rooms become
   questions. Inferences (e.g. "2BHK", an attached bath, a provisional footprint) are shown with
   provenance, and the risky ones need explicit confirmation.
3. **Geometry is solved, not guessed.** Each layout topology is a slicing tree that tiles the
   footprint exactly. CP-SAT finds integer room sizes that satisfy minimum clear sizes,
   areas, aspect ratios and door-width adjacency, with a rank-based reachability tree that
   guarantees every room can be entered.
4. **Everything is re-checked independently.** The validator re-derives containment, overlaps,
   coverage, minimum sizes, opening placement, reachability, entrance side, stair geometry and
   multi-floor stair alignment from the canonical model. Invalid candidates are discarded, and
   if none survive the user gets an infeasibility report with concrete suggestions.
5. **Preferences rank valid plans only.** Area fit, daylight, circulation, privacy, proportions,
   plumbing grouping, wall stacking and Vastu are separate, explained components.

Full details: [backend/docs/generation-engine.md](backend/docs/generation-engine.md).

## Supported scope

| Area | Supported now |
|---|---|
| Plot | Rectangle or irregular (corner points; the house goes in the largest rectangle that fits after setbacks, the rest stays open), feet or metres, optional setbacks; corner plots get a side door on the second road |
| House types | Independent house, duplex, triplex (labelled on the sheet); stilt houses (open parking floor with an entrance lobby + staircase core, indicative car bays, the home above); twin / semi-detached houses (one home planned against a party wall, the other mirrored or repeated; one party wall, a front door per home, Vastu graded per home). builder floors (a separate flat on each floor, each with one front door off a common lobby beside the shared staircase / lift; identical flats reuse the same layout); apartment buildings as a concept (see below) |
| Apartment buildings | 2–8 flats per floor, up to G+39, over stilt parking. One typical floor plan stands for every floor: a row of flats on the road side, a common corridor across the floor, and a rear row of flats with the core (lift lobby, lifts, staircase, a fire-escape staircase above 15 m, services) set into it. You choose one flat's rooms (living and dining become one hall); each distinct flat (end / middle, front / rear) is planned once by the house planner and copied or mirrored, every flat gets one front door off the corridor, bedrooms keep outside walls. Lifts follow the height (from G+4, about one per 40 flats, two from G+10). Area statement (carpet per flat, corridor and core, efficiency) on screen and in the PDF. Concept only: no structural grid, fire approval, FAR / height rules, podium or basement parking |
| Floors | Houses 1–6 (up to G+5; apartment buildings up to G+39), a dog-leg stair and an optional home lift, pinned at the same position on every floor; floors with the same rooms reuse the layout below (walls and bathrooms line up) |
| Staircase and lift | One main entrance. An **independent** or **stilt** house of several floors has its staircase *outside* the homes: the front door opens into an entrance lobby on the road, with the lift beside it and the staircase behind it, and every floor's home (the ground floor's too) is entered through its own door off its lobby, so nobody walks through a home to reach the stairs. On the ground floor the parking, the lobby and the home's entry (its living room, or a foyer on a narrow plot) stand side by side on the road; upstairs the same lobby opens into the living room. A **duplex / triplex** (one home over several floors, also any house with a double-height room) keeps an inside staircase. A plot too tight for a stair lobby gets an inside staircase and a note saying so. A lift always opens onto a hall (the validator rejects one that opens only into the staircase); the sheet draws the car in its shaft, the counterweight and the sliding landing doors. A corner plot has a side door only when it is asked for |
| Rooms | living, dining, kitchen, bedroom (+attached bath, master), bathroom, staircase, parking, pooja, utility, study, store, family lounge; planner may add lobby, passage, open terrace (labelled *inferred*) |
| Form pictures | Beside each question of the Quick plan and the Advanced form: a live sketch of the plot (its proportions, setbacks or corner points), the plot on its street with the road side(s) and the entrance, an elevation of the floors (basement, stilt, a tall building's typical floors), the Vastu directions, and example pictures of each house type (outside and inside), room layouts (1/2/3BHK), parking, basements and double-height halls — examples Planwright generated and rendered itself (`frontend/public/reference/`, regenerated with `scripts/render_references.cjs`) |
| Edits | rename room, swap rooms, move a shared interior wall (server-validated, versioned, undo/redo) |
| Exports | SVG, PDF (A4/A3/A2, standard scale, title block, room schedule, report), DXF (beta; ezdxf-audited, mm units, layers), canonical JSON |
| Basement | Optional level below ground: retaining walls (no windows), the staircase and lift continue down, spare space becomes open storage; habitable rooms there get a lightwell / ventilation warning; no basement parking (no ramp) |
| 3D live view | Built in the browser from the same plan revision as the 2D sheet (never from a drawing): walls with their real thickness, split around every door and window (real gaps with frames, glass, sills, open door leaves, sunshades), slabs with stair wells, dog-leg stairs, plinth and entrance steps, roof and parapets, stair cabins and lift machine rooms, a repeated apartment floor drawn once per storey. On a page of its own (**View in 3D** on the plan page; **2D plan** goes back to the same floor and room). Exterior, top (plan, north up), interior (look round in place), cutaway and first-person walkthrough (drag to look, W A S D / arrows to walk, out into the garden, up and down the stairs); a **Go to** menu jumps to any side of the building or into any room; roof / ceilings / walls / doors / windows / furniture / labels / site toggles; four material presets, day and evening light, standard / high quality; GLB export of what is shown. Looks like a photograph: a photographed sky lights the scene, photo-scanned floors, tiles, timber, stone and fabric at real size, real furniture models (sofas, tables, chairs, fans, lamps, plants) fitted to each room, made beds, fitted kitchens and bathrooms, curtains, skirting, gates and planting; ambient occlusion on. All assets are CC0 (Poly Haven, see frontend/public/3d/LICENSES.md), rebuilt with `npm run assets`, loaded only when the 3D view opens (about 10 MB, cached), with plain fallbacks until they arrive. Furniture and cars are indicative and never change the plan. Details: [frontend/src/features/viewer3d/README.md](frontend/src/features/viewer3d/README.md) |
| Double height | A living room, lounge or dining can open to the floor above: a void is planned there, pinned exactly over the room, drawn crossed and labelled |
| Not supported yet | Houses taller than G+5, L-shaped houses, L / U-shaped flats or courtyard apartment plates, basement parking, outside staircases, split-level mezzanines, parking on a corner plot's side road, true-north rotation, structural/MEP/fire design, jurisdiction rule packs |

## Testing

- **Backend (~100 tests):** unit conversions and orientation transforms (incl. Hypothesis property
  tests); requirement clarification and conflicts; generator validity for every facing; metric
  plots with setbacks; determinism; infeasibility reports; optional-room dropping; two-floor
  stair alignment; validator mutation tests (overlap, out-of-footprint, minimum size,
  off-wall openings, unreachable rooms, misaligned stairs); Vastu grading over the house
  footprint and Vastu cannot override validity; option selection (at most 4, distinct);
  SVG well-formedness and escaping; PDF output; DXF audit, layers and labels; parser
  extraction (incl. floors named after their rooms) and the anti-hallucination guard; Extract filling the
  form vs. keeping typed values; auth; the full API flow including
  idempotency, edits, rejected edits and every export format.
- **Plan snapshot (refactors):** `cd backend && python -m scripts.plan_snapshot --out before.json`, change the code, then
  `python -m scripts.plan_snapshot --out after.json --compare before.json` proves every option of every scenario is
  unchanged (geometry, openings, scores). Run it on an otherwise idle machine: the largest briefs come close to the
  120 s generation limit, and a busy machine can cut their search short.
- **Scenario matrix:** `cd backend && python -m scripts.scenario_matrix --compare scripts/scenarios/baseline.json`
  runs ~80 realistic briefs (plot sizes × programs × floors × facings, setbacks, parking, Vastu, input
  problems) with expected outcomes and per-plan checks (lobby size, stair placement, option count), and
  compares Vastu placement, circulation and timing with the stored baseline. Scenarios live in
  `backend/scripts/scenarios/` (one module per topic).
- **Frontend:** Vitest tests for formatting, plot-form validation, viewer selection and layers,
  and the offline demo workspace; the 3D geometry is tested on engine output (every door and window
  is a real gap, no doubled wall junctions, stairs climb one storey through a slab opening, roof
  parapets follow the roof edge, furniture stays in its room, a repeated apartment floor stacks and
  cuts correctly, the GLB export loads back with semantic names) and the viewer's WebGL fallback,
  2D page → separate 3D page links, camera framing, the Go to targets and walking (doorways passable, outside on each side, up the stairs). A Playwright spec covers create → generate → inspect →
  3D view → GLB → export (`npx playwright install chromium`, then `npm run test:e2e`).
- **PostgreSQL:** the suite uses SQLite by default. Set `TEST_DATABASE_URL` to a PostgreSQL server
  (e.g. `postgresql://postgres@localhost:5432/postgres`) to run the store and API tests against it;
  each test app gets a throwaway database that is dropped afterwards.

## Deploying (Vercel + Render)

The website runs on Vercel and the API on Render (`render.yaml` is a Render Blueprint for it).
`frontend/vercel.json` rewrites `/api/*` to the Render API and every other path to `index.html`,
so the browser sees one origin and the `SameSite=Strict` login cookie keeps working.

On a free Render plan the API sleeps after 15 idle minutes and takes 30–60 s to start. The website
pings `/health` first and, if the server is asleep, shows a "the server is waking up" screen
(explaining the free plan, with a timer) and continues by itself once it answers; requests that hit
a sleeping server wait and retry once. The free-plan wording is on by default in production builds;
set `VITE_FREE_HOSTING=false` on Vercel after moving to a paid plan. Plans are stored in PostgreSQL when `DATABASE_URL` is a `postgresql://` URL —
use the database's **Internal Database URL** — and in SQLite otherwise. Production values are
listed at the end of `.env.example`.
