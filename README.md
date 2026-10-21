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
└── frontend/               React 18 · Vite · TypeScript · Tailwind · Zod
    ├── src/
    │   ├── components/     ui kit, layout, floor-plan viewer, validation panels
    │   ├── features/       landing, projects, requirements wizard, generation, editor, exports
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
prompt + form ─► parse (OpenAI ▸ Ollama ▸ rule parser) ─► merge with form, report conflicts
             ─► validate & normalize (mm, provenance, questions, assumptions)
             ─► per floor: enumerate slicing topologies ─► prune ─► CP-SAT sizing (parallel)
                 ─► mirror variants ─► walls ─► doors/windows ─► stair ─► floor validation
             ─► upper floors solved around the pinned ground-floor staircase
             ─► full validation (hard constraints) ─► Vastu (soft) ─► explainable score ─► rank
             ─► canonical BuildingPlan ─► SVG (viewer + export) · PDF · DXF · JSON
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
| Plot | Rectangle, feet or metres, one primary road side (corner plots recorded), optional setbacks |
| Floors | 1–3, internal dog-leg stair pinned at the same position on every floor |
| Rooms | living, dining, kitchen, bedroom (+attached bath, master), bathroom, staircase, parking, pooja, utility, study, store, family lounge; planner may add lobby, passage, open terrace (labelled *inferred*) |
| Edits | rename room, swap rooms, move a shared interior wall (server-validated, versioned, undo/redo) |
| Exports | SVG, PDF (A4/A3/A2, standard scale, title block, room schedule, report), DXF (beta; ezdxf-audited, mm units, layers), canonical JSON |
| Not supported | Non-rectangular plots, true-north rotation, structural/MEP/fire design, jurisdiction rule packs, accounts |

## Testing

- **Backend (48 tests):** unit conversions and orientation transforms (incl. Hypothesis property
  tests); requirement clarification and conflicts; generator validity for every facing; metric
  plots with setbacks; determinism; infeasibility reports; optional-room dropping; two-floor
  stair alignment; validator mutation tests (overlap, out-of-footprint, minimum size,
  off-wall openings, unreachable rooms, misaligned stairs); Vastu cannot override validity;
  SVG well-formedness and escaping; PDF output; DXF audit, layers and labels; parser
  extraction and the anti-hallucination guard; merge conflicts; the full API flow including
  idempotency, edits, rejected edits and every export format.
- **Frontend:** Vitest tests for formatting, plot-form validation, viewer selection and layers,
  and the offline demo workspace. A Playwright spec covers create → generate → inspect →
  export (`npx playwright install chromium`, then `npm run test:e2e`).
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
