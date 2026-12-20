# Planwright – Vastu-First Floor-Plan Generation Upgrade Plan

**Repository:** https://github.com/MohammedBilalTanveer/AI-Floor-Plan  
**Branch reviewed:** `main`  
**Latest repository commit inspected:** `9252bae90b30c9bb75b6e3c6b41aef415176d35c` (full test campaign reports)  
**Campaign engine commit stated in the reports:** `de8359a2ccd9223446654180a725a6082a2c510c`  
**Campaign:** `FTC-2026-12-18`  
**Purpose:** Improve the deterministic plan-generation engine, make the three critical Vastu preferences drive the plan layout from the start, solve known defects, and improve twin/multi-unit generation without sacrificing geometry, functionality, performance or honesty in Vastu reporting.

---

## 0. Instructions and non-negotiable design principles

This document is the implementation specification for the CLI coding session. Read it completely before modifying code.

The goal is **not** to bolt another score onto finished layouts. The three critical Vastu preferences must influence the geometry and topology search from the beginning:

1. **Main entrance:** Northeast (NE), when the plot has a real and permitted north/east access edge.
2. **Kitchen:** Southeast (SE).
3. **Master bedroom:** Southwest (SW).

These three are the highest-priority design objectives. The layout should be designed around them where physically possible, then fit the remaining spaces around those anchors.

However, do not falsify a result. A south-only or west-only road frontage cannot physically provide an exterior NE entrance. An internal passage or foyer cannot change the location of the external gate/main door. A passage can create a separate internal threshold/arrival sequence toward the north/east side of the home, but that must be measured and reported separately. Never report it as an exact NE external main entrance.

The correct optimization order is:

1. Satisfy mandatory site, geometry, room-dimension, access, structural-concept and validation constraints.
2. Satisfy the three critical Vastu anchors that are physically reachable.
3. Minimize anchor compromises and deviations.
4. Optimize the remaining Vastu rules.
5. Optimize usable area, adjacency, circulation, privacy, daylight/ventilation and overall plan quality.

A Vastu score must never make an invalid plan valid. A high score must never hide a hard geometry or access defect.

**Do not simply increase search limits or timeouts.** The supplied investigation explicitly found that a 4× wider search and retaining 30 candidates did not improve the sampled Vastu misses. The main search problem is topology/arrangement discovery for several cases, not merely a small candidate limit.

**Do not replace the deterministic geometry engine with an LLM.** LLMs may interpret a brief or explain an outcome; deterministic topology, geometry, CP-SAT sizing and independent validation must decide the actual plan.

**Do not run the exhaustive test campaign against the hosted Render service.** All generation and regression testing must use local or isolated CI infrastructure. Do not overwhelm the resource-limited Render deployment.

---

## 1. Evidence reviewed and current baseline

The implementation plan is based on the current repository, the uploaded campaign summary, the uploaded Vastu analysis report and the uploaded Excel workbook. Relevant source areas were reviewed, including `generator.py`, `topology.py`, `zone_assign.py`, `prerank.py`, `selection.py`, `solver.py`, `anchors.py`, `vastu.py`, `requirements.py`, `house_types.py`, `apartment.py`, `openings.py`, the scenario runner and the campaign evidence sheets.

### 1.1 What the campaign actually covered

The full campaign registered **14,319 cases** and accounted for all 14,319 (100% of the registry; zero `NOT_RUN`). The dimension registry contains **2,501 unique rectangular plots**, from 20×20 ft through 80×60 ft, in one-foot increments. The A1 sweep tested the independent G / 2BHK / four-facing baseline for all 2,501 dimensions (10,004 cases). Additional tiers added house-type, feature, Vastu, multi-floor and failure-focused cases.

Campaign outcomes:

| Outcome | Cases | Share |
|---|---:|---:|
| PASS | 3,138 | 21.91% |
| PARTIAL | 9,679 | 67.60% |
| FAIL | 55 | 0.38% |
| EXPECTED_INFEASIBLE | 1,023 | 7.14% |
| EXPECTED_INVALID | 393 | 2.74% |
| NEEDS_CLARIFICATION | 19 | 0.13% |
| TIMEOUT | 1 | 0.01% |
| ERROR | 0 | 0.00% |
| NOT_APPLICABLE | 11 | 0.08% |
| NOT_RUN | 0 | 0.00% |

`PARTIAL` means a valid, hard-constraint-passing plan was generated, but a non-mandatory preference or target was not fully satisfied. It must not be counted as a hard geometry failure, but it is an important quality opportunity for this project.

The campaign produced 12,817 valid plans (PASS + PARTIAL). The workbook records 38,429 of 38,430 returned options passing the independent validator; this rounds to 100.0%, but it is not literally 100%. The one option rejected by the checker must remain visible as an outstanding discrepancy until explained. SVG-per-floor, PDF, DXF and JSON export checks were recorded for 12,818 checked cases.

Generation runtime in the campaign: mean 9.1 seconds, median 4.206 seconds, P95 33.922 seconds; peak worker memory recorded at 252 MB. These figures are machine/configuration-specific and are the comparison baseline, not a promise for a different machine.

### 1.2 Vastu baseline

Selected plans with Vastu enabled: **12,712**. Mean official engine score: **72.01**; median: **71.2**. Anchor satisfaction across feasible anchors: **81.6%**.

| Anchor | Selected plans | Exact | Infeasible | Exact among feasible |
|---|---:|---:|---:|---:|
| Main entrance NE | 12,712 | 4,121 | 5,997 | 61.4% |
| Kitchen SE | 12,712 | 11,244 | 0 | 88.5% |
| Master bedroom SW | 12,712 | 11,325 | 0 | 89.1% |

Anchor statuses show 4,121 exact, 2,133 compromise, 461 not met and 5,997 infeasible entrance results. The kitchen has 11,244 exact, 766 compromise and 702 not met. The master bedroom has 11,325 exact, 678 compromise and 709 not met.

### 1.3 Road-facing results – central to this upgrade

| Road facing | Plans | Mean official Vastu score | Entrance exact | Kitchen exact | Master exact | NE entrance infeasible |
|---|---:|---:|---:|---:|---:|---:|
| North | 3,324 | 83.44 | 77.9% | 94.0% | 94.1% | 0.0% |
| East | 3,383 | 84.22 | 45.3% | 83.4% | 92.6% | 0.0% |
| South | 3,017 | 59.60 | 0.0% | 84.0% | 83.5% | 99.8% |
| West | 2,984 | 57.96 | 0.0% | 92.7% | 85.2% | 100.0% |

The south/west NE entrance result is primarily an access-geometry limitation, not proof that every south/west plan is badly designed. The anchor evaluator checks real road-accessible sides. The NE zone touches north/east sides. A plot with only a south road or only a west road cannot have a road-accessible exterior NE door unless an additional legal north/east access is actually present.

The most recoverable entrance gap is **east-facing plots**, where NE is reachable but achieved exactly on only 45.3% of selected plans. North-facing plots are at 77.9%. The investigation found several north/east cases where the full arrangement search found a valid plan with all three anchors exact but the normal topology search did not create it.

### 1.4 House type and height performance

| House type | Plans | Mean Vastu score | Exact entrance | Exact kitchen | Exact master |
|---|---:|---:|---:|---:|---:|
| Independent | 10,491 | 74.3 | 64.7% | 93.9% | 93.1% |
| Duplex | 428 | 60.43 | 54.9% | 76.4% | 61.2% |
| Triplex | 389 | 62.56 | 45.5% | 71.0% | 54.2% |
| Stilt | 457 | 63.36 | 48.5% | 60.8% | 86.7% |
| Flats per floor | 471 | 61.02 | 44.5% | 50.5% | 80.0% |
| Twin | 308 | 61.77 | 43.1% | 57.1% | 62.7% |
| Apartment | 168 | 53.11 | 52.7% | 58.9% | 73.8% |

Single-storey plans averaged 74.78; multi-floor plans (two or more storeys) averaged 60.32. Do not attribute all of this gap to the search algorithm: the reports identify a Vastu profile default mismatch, stair-core competition, unit/frame effects and shared-core geometry as contributors.

### 1.5 Confirmed root causes from the 40 Vastu probes

The campaign re-searched 40 selected plans that missed anchors using the shown options, the pre-ranking pool, a 4× wider search and an arrangement search using the engine's own sizing. Probe classes:

- **B – 11 probes:** a better anchor arrangement existed but the ordinary topology search never generated it. Six north/east examples found a valid arrangement with all three anchors exact, but none appeared in the four shown options, the 30 retained candidates or the 4× search.
- **H – 14 probes:** genuine room/geometry/anchor conflict in the tested arrangement search; the best arrangement matched the selected result.
- **E – 1 probe:** a better anchor candidate was retained but ranked below a weaker plan. Reproduction: 30×60 ft south, `vastu-detailed`; a shown option had two exact anchors while the selected plan had zero.
- **A? – 14 probes:** the investigation could not prove either way; 1,859 structurally valid arrangements were examined in an example but none solved. Do not label these as definitely impossible or definitely a generator bug.
- **A – direct cases:** south/west external NE entrance is genuinely inaccessible on single-road plots. This must be reported as infeasible, not silently scored as an ordinary missed reachable target.

The evidence therefore points to **anchor-aware topology generation and a consistent anchor-priority profile**, not a blanket increase in candidate counts/timeouts.

### 1.6 Existing defects and their status

| ID | Finding | Status to preserve/check |
|---|---|---|
| F-001 | Different-program twin job could save plans but be marked failed due to job stats lookup (`outcome.stats["floors"]` vs `"twin"`). | Reported fixed in commit `1dd6f15`; keep regression test. |
| F-002 | Ground floor could lose car-lift geometry when a strip passage was merged/rebuilt. Validator now checks basement/ground car-lift alignment. | Reported fixed in commit `3aa1910`; keep regression tests. |
| F-003 | Identical twin homes on a 50×40 ft north G+1 with lift: half plan had windows on side becoming party wall; combined twin failed `HABITABLE_NO_WINDOW` / `OPENING_INVALID`. The no-explanation behavior was fixed, but the actual party-wall-aware half-planning defect remains open. | Must implement the geometry fix, not stop at improved error text. |
| F-004 | False infeasibility on 24 wide-shallow multi-floor cases; 4× wider search finds valid plans. Common prune reasons involve fixed staircase placement/reachability. One 76×26 ft triplex G+2 timed out. | Open. Implement stair-position-aware topology ordering/coverage; do not just raise every budget. |
| Apartment capacity issue | 14 apartment G+3 / two-flats-per-floor cases on 64–80×40–48 ft did not fit even with 4× wider search. | Not proven a defect; reconcile plate-capacity estimate with actual slot model. |
| Stilt shallow-depth cases | Six stilt G+1/G+2 cases with only 23–25 ft depth cannot fit the stair beside parking. | Treat as genuine infeasibility unless a valid alternative access/core is architecturally modelled. |

### 1.7 A critical default-profile inconsistency

The current Pydantic `Preferences` default is `vastu_profile="vastu-common"`, while the web form/campaign default uses `vastu-planwright-priority`. The report records kitchen exactness of 44.6% for `vastu-common` balanced versus 92.5% for `vastu-planwright-priority` balanced in the measured cohort. `vastu-common` reports anchors but does not use the priority profile's lexicographic anchor ranking.

New user requests must not receive different Vastu-generation behavior depending on whether they came from the UI, the API, a parsed prompt or a direct API call. Preserve explicitly selected/saved historical profiles; make the default for new requests consistent and visible.

### 1.8 Twin-house semantics already present in the code

The current code has two twin paths:

- No `RequirementsInput.units`: legacy identical twin. `_run_twin()` plans one half and mirrors/repeats it. Each unit is tagged `a` / `b` in the assembled plan.
- Two `DwellingProgram` entries (`a` and `b`): `_run_twin_units()` plans each home against its own half and pairs the results. Each home's floors are supplied independently.

The current twin model splits the **frontage** into two home widths and requires at least `MIN_TWIN_HOME_WIDTH_MM = 5000` mm per home. This has a direct consequence for a 30×40 ft plot:

- If the road frontage is 30 ft, an even twin split is 15 ft per home, below the 5,000 mm (~16.4 ft) minimum. A two-home twin cannot fit under the current minimum, even though the plot's other dimension is 40 ft.
- If the road frontage is 40 ft, an even split is 20 ft per home, so the minimum width check can pass; room program, setbacks, walls, staircases and openings can still make it infeasible.

The CLI must reproduce the exact 30×40 user request, including which dimension is frontage, road direction, house type, floor programs and whether the user selected `twin`, `flats_per_floor` or `apartment`. Do not assume “twin flats” and “two apartments around a common corridor” are the same building type.

Terminology to enforce in UI and API:

- **Twin / semi-detached:** exactly two homes side by side, sharing one party wall; each has a separate home identity and entrance. A twin home may span multiple storeys.
- **Separate flat on each floor (`flats_per_floor`):** one independent flat per level.
- **Apartment (`apartment`):** multiple flats per typical floor around a common corridor/core; `units_per_floor` is at least two. Current apartment generation uses one typical flat program repeated in the slots; different flat programs within one apartment level are not currently represented by the campaign's test contract.

If the user wants two different flat programs on every floor of a multi-storey building, that is a distinct per-floor multi-unit feature and must not be silently simulated by a legacy twin or a single-flat-per-floor type.

### 1.9 Workbook data-hygiene finding

During inspection of the uploaded workbook, the `API and Persistence` sheet's `auth.signup` row contains a JWT-shaped access token in its response detail cell. It appears to be generated by the campaign's test authentication flow; this inspection does **not** establish that it is a production token. Nevertheless, it should not be published in a test workbook or raw report. Redact the token and scan all campaign artifacts for access tokens, refresh tokens, cookies, connection strings and secrets before retaining or re-publishing the reports. Do not copy the token into logs, source files or this plan. If the test setup used any real signing secret or production credential, rotate/revoke it as appropriate.

---

## 2. Current generation architecture and relevant code

The repository's actual generator is deterministic. It does not ask an LLM to draw a house. The main flow is:

1. Requirements schema validation and normalization.
2. Plot footprint and road-oriented coordinate frame.
3. Room grouping and topology enumeration.
4. Structural pruning.
5. CP-SAT sizing through `solver.py`.
6. Floor assembly: rooms, walls, openings, stairs, lift and parking.
7. Multi-floor stacking / repeated floors / shared core handling.
8. Independent hard-constraint validation.
9. Vastu evaluation and critical-anchor evaluation.
10. Candidate ranking, diversity and selection.
11. 2D/3D rendering and exports.

Key files to inspect before changes:

| Area | Files |
|---|---|
| Requirements defaults and input semantics | `backend/app/schemas/requirements.py`, `backend/app/services/requirements.py`, `backend/app/domain/house_types.py` |
| Geometry and room identities | `backend/app/domain/plan.py`, `backend/app/domain/footprint.py`, `backend/app/domain/orientation.py`, `backend/app/domain/geometry.py` |
| Topology and entrance-hall choice | `backend/app/planning/topology.py`, `backend/app/planning/tree.py`, `backend/app/planning/shape.py` |
| Vastu-aware arrangement families | `backend/app/planning/zone_assign.py`, `backend/app/planning/prerank.py`, `backend/app/planning/seeds/` |
| CP-SAT room sizing | `backend/app/planning/solver.py`, `backend/app/planning/sizing.py` |
| Door/window positioning | `backend/app/planning/openings.py`, `backend/app/planning/assemble.py` |
| Search, multi-floor and twin paths | `backend/app/planning/generator.py`, `backend/app/planning/apartment.py`, `backend/app/planning/structure.py` |
| Ranking and options | `backend/app/planning/selection.py`, `backend/app/planning/scoring.py` |
| Vastu grade and anchors | `backend/app/rules/vastu.py`, `backend/app/rules/anchors.py`, `backend/app/rules/vastu_profiles/*.json` |
| Hard validator | `backend/app/validation/validator.py` |
| Job lifecycle / stats | `backend/app/services/jobs.py` |
| API and UI contract | `backend/app/api/routes.py`, `frontend/src/features/requirements/`, `frontend/src/features/generation/` |
| Existing campaign harness | `backend/scripts/full_coverage_matrix.py`, `backend/scripts/scenario_matrix.py`, `backend/scripts/vastu_bench.py`, `backend/scripts/coverage_investigate.py` |

`topology.entrance_room()` chooses the room/lobby through which the building main door opens. Depending on the plan, this can be a stair lobby, common lobby, Vastu foyer, living room, lobby, dining or family lounge. `enumerate_layouts()` already adds Vastu-grid, zone-assignment, foyer and other arrangement families. The new work must strengthen and coordinate those existing families rather than create a disconnected generator.

`anchors.entrance_anchor()` currently measures the ground-floor building main door or the stilt plot gate against the target zone. It only considers actual road-accessible sides. The anchor model contains a `unit_entry_door` scope value, but `evaluate_anchors()` currently creates one building entrance anchor and per-unit kitchen/master-room anchors; it does not yet provide a complete per-unit entrance anchor collection. This is a specific improvement opportunity for twin homes, flats-per-floor and apartment flats.

`zone_assign.py` currently has bounded search constants (`ZONE_ASSIGN_MAX`, `ZONE_KEEP`, `ZONE_MAX_ITEMS`, deterministic CP-SAT budgets) and assigns room groups into zone-related row/column layouts. The main entrance is not just another room-group rule: its feasibility depends on the entry hub touching a road-accessible external wall and the exact door segment. Treat the entry hub, its road-side edge and its door interval as coordinated decisions.

---

## 3. Target behavior: Vastu-first generation contract

### 3.1 Critical anchor policy

For new plans using the Planwright priority profile:

| Anchor | Preferred target | Accepted compromise | Avoid |
|---|---|---|---|
| External main entrance | NE | N / E, plus a separately reported road-side fallback when NE is unreachable | SW |
| Kitchen / cooking zone | SE | NW | NE / SW |
| Master bedroom | SW | S / W | NE / SE |

Use the active versioned profile as the source of truth. Do not hardcode these values in multiple modules. The current `vastu-planwright-priority.json` version 1.1.0 expresses these targets and records good entrance padas: N3–N5, E3–E4, S3–S4 and W3–W4. Under the current profile, a good pada does not turn a door outside the NE target zone into an exact NE match (`pada_overrides_zone=false`). Keep that distinction.

### 3.2 Lexicographic objective, not a single blended score

Use explicit optimization tiers. Recommended ordering for any candidate that passes hard validation:

1. **Anchor feasibility:** determine which requested targets are physically reachable for this plot, unit and floor.
2. **Critical anchor count:** maximize the number of feasible critical anchors met exactly.
3. **Critical anchor deviation:** minimize distance/share shortfall from NE / SE / SW targets and avoid zones.
4. **Facing-aware entrance fallback quality:** only when NE external access is impossible, prefer the best configured/approved entrance segment on the actual road-facing side. This is a fallback tier, never an NE exact match.
5. **General Vastu:** maximize remaining rule compliance and keep centre/Brahmasthan conditions.
6. **Functional quality:** room sizes, access, privacy, adjacency, circulation, stairs/lift and usability.
7. **Efficiency and comfort:** minimize unnecessary passages, residual space, excessive lobby/corridor area, poor daylight/ventilation and awkward furniture fit.
8. **Diversity:** show meaningfully different feasible plans, not small geometric variations of the same weak anchor arrangement.

The exact critical-anchor tie-break order must be explicit and tested. Default should treat NE entrance, SE kitchen and SW master bedroom as the same highest priority when all are feasible; do not allow a high general score to trade away one of these anchors. If the user later chooses a different `vastu_focus`, use a documented configurable policy and preserve the default three-anchor behavior.

Major usability flaws must not be bought away by anchor gains. An invalid plan can never outrank a valid plan. A plan with a huge unjustified passage or inaccessible bedroom must not become the lead simply because its anchor count is higher.

### 3.3 Report two concepts separately

Every plan result must distinguish:

- **Official Vastu rule score:** versioned and reproducible from the active profile.
- **Critical anchor report:** exact / compromise / not met / infeasible per anchor.
- **Frontage entrance quality:** quality of the external door/pada on a road-accessible side.
- **Internal arrival/threshold quality:** an optional foyer/passage/inner threshold arrangement. This is additional information and must never be merged into the external main-door anchor.

Version any scoring-policy change. Do not compare score changes across profile versions without showing the profile/version and a matched baseline.

---

## 4. South- and west-facing plots: entrance strategy and passage design

This section directly addresses the user's proposal.

### 4.1 What is physically possible

For a plot with only a south road, the external building main door must be on the south access boundary. For a plot with only a west road, it must be on the west access boundary. The NE corner is not accessible from those road edges. No internal passage changes that external fact.

There are three different design opportunities:

**A. Actual NE external entrance (only with real access):** If the plot has a north or east side road or another confirmed legal access, generate and validate a north/east external entry that reaches the NE zone. The user must provide the road side; the engine must not invent one.

**B. Best permitted entrance on the actual south/west frontage:** When NE is unreachable, place the external main door in the best configured padas/segments on the actual road-facing wall. The current priority profile records S3–S4 and W3–W4 as good padas, but currently treats padas as tie-break information rather than as an alternative target. Introduce an explicit, versioned, facing-aware fallback policy that uses the selected profile's side-specific allowed/good padas and clearly labels the result as `frontage_preferred` or equivalent—not `NE exact`.

**C. Optional internal foyer/arrival passage:** Offer a configurable two-stage arrival sequence for south/west sites:

`road -> external south/west main door or gate -> entrance lobby/foyer -> connected passage/vestibule -> internal threshold/arrival opening near the north/east/NE portion of the dwelling (when the geometry allows) -> living/home circulation`.

The plan may use an entrance foyer or passage already supported by topology variants. Improve its topology so the corridor has a real purpose and ends at a valid internal threshold, not a dead end. Report the external site entry and the internal threshold separately. The internal threshold may be displayed as an additional Vastu-oriented design feature only if the user enables it and the selected Vastu interpretation permits it. Do not use it to claim that the exterior main entrance is NE.

### 4.2 Entrance passage feasibility constraints

Any generated passage/vestibule must:

- Be entirely within the buildable footprint.
- Connect the real exterior entry to a usable hub/room.
- Have the project's minimum clear width and wall clearances.
- Preserve clear access to all required rooms.
- Not route through bedrooms, kitchens, bathrooms or other private/unsafe spaces unless the rules explicitly allow it.
- Not block door swings, stair landings, lift lobbies, parking access or exits.
- Not create a dead end or an unconnected corridor.
- Avoid consuming the SE kitchen zone or SW master-bedroom zone when a better topology exists.
- Remain below the existing circulation-area/length caps unless a documented alternative is justified.
- Be validated by the independent validator and access-graph checks.
- Be rendered identically in 2D, 3D, SVG, PDF and DXF.

Do not insert a passage just to raise the Vastu score. Compare the passage layout with a direct-entry layout and include it only when it improves the configured Vastu objective without unacceptable functional penalties.

### 4.3 Frontage-aware entrance scoring

Extend the versioned Vastu profile contract rather than hardcoding side-specific logic. Consider fields such as:

```json
{
  "external_entry": {
    "primary_target": "NE",
    "secondary_zones": ["N", "E"],
    "when_target_unreachable": {
      "mode": "best_accessible_frontage_pada",
      "use_profile_pada_table": true,
      "report_as_ne_exact": false
    }
  },
  "internal_threshold": {
    "enabled_by_user": false,
    "preferred_zones": ["NE", "N", "E"],
    "weight": "supplemental"
  }
}
```

This is a proposed schema example, not an instruction to blindly copy it. Design a type-safe Pydantic/config contract and update profile validation.

When NE is unreachable:

- Keep `main_entrance.status="infeasible"` for the NE anchor.
- Add an explicit fallback status/quality field describing the actual south/west entrance and whether it is in a profile-designated good pada.
- Do not count the impossible NE target as a normal missed feasible anchor.
- Do not silently award an exact NE score.
- Let the overall Vastu grading use a clearly documented unreachable-target policy so south/west layouts are not unfairly graded as though a north/east road existed.
- Keep the original raw NE result available for audit and comparison.

For south/west entrances, use the active profile's padas as a configurable preference. The current profile lists S3/S4 and W3/W4 as good, but schools differ; present this as the chosen Planwright profile, not a universal building rule.

### 4.4 Door placement on reachable NE/N/E plots

When NE is reachable, the topology must place an entrance hub that actually touches the NE portion of an accessible exterior wall. Then select a legal door interval within that wall segment.

Door candidate selection must consider:

- NE zone intersection of the accessible wall.
- Profile's good pada within that side.
- Minimum corner clearances.
- Door width and wall length.
- Existing window/door collisions.
- Door swing and usable interior clearance.
- Stair/lift landing and passage clearance.
- Exterior porch setback interpretation.
- Access from the actual road/gate.

If the entry room never touches the NE wall segment, sliding the door cannot fix the plan. Generate another topology/entry-hub arrangement.

---

## 5. Priority 1 – Anchor-aware topology generation

**Main files:** `backend/app/planning/topology.py`, `backend/app/planning/zone_assign.py`, `backend/app/planning/prerank.py`, `backend/app/planning/generator.py`.

### 5.1 Replace score-only hope with explicit anchor-oriented seeds

Build explicit topology families for combinations of the critical anchors. On a plot where NE is reachable, at minimum generate a family in which:

- The selected entrance hub/foyer touches the road-accessible NE band.
- The kitchen group (including attached utility where grouped) is placed in the SE corner/region.
- The master-bedroom group (including attached bath where grouped) is placed in the SW corner/region.
- The staircase is placed in a feasible non-conflicting south/west or other allowed zone.
- The centre remains clear where required by the active profile.

Generate the meaningful alternatives in both row/column axes, handedness/mirror variants, front/middle/rear entry positions and two-band/two-column partitions. Do not create a single rigid template that fails on other aspect ratios.

When NE is unreachable on a south/west single-road plot, seed a **frontage-fallback family**:

- Entry hub against the actual road edge.
- Main door in an allowed/high-quality road-side pada.
- Optional foyer/passage route toward a north/east internal threshold if feasible and enabled.
- SE kitchen and SW master bedroom preserved as the top room anchors.

### 5.2 Improve `ZoneSeeds` and `zone_assign_family`

The current zoning family focuses on room groups, row/column dimensions and room Vastu. The external entrance needs to become a first-class coupled placement decision with the entry hub and door segment.

Extend the assignment model to reason about:

- Entry hub location and accessible edge interval.
- Kitchen group and its minimum/target room dimensions.
- Master bedroom plus attached bath as one placement group.
- Staircase/lift/core group and its position.
- Parking bay and car-access edge.
- Kitchen/utility adjacency.
- Bedroom/bathroom adjacency.
- Living/foyer/passage connectivity.
- Centre blocked/open constraints.
- Room group dimensions after wall thickness and clear dimensions.

The solver must know when a group fits into a zone cell; do not merely assign a label to a zone and hope that the downstream sizer can make it fit.

Keep a Pareto/diverse set of assignments: anchor-complete candidates, best two-anchor candidates, best kitchen/master combination, and best frontage fallback. A single greedy assignment can hide a better combination when kitchen and master compete for a corner.

### 5.3 Anchor-combination seeding

The seed generator should explicitly track which anchor combination each topology is intended to support. Keep separate pools such as:

- `NE+SE+SW` exact target family (when all reachable).
- `NE+SE` / `NE+SW` / `SE+SW` two-anchor families.
- Best feasible entrance fallback + `SE+SW` for south/west access.
- Master/kitchen alternatives when narrow frontage creates a genuine conflict.
- Staircase-sensitive variants for multi-floor plans.

Candidate generation must not stop after it finds several functionally valid but Vastu-poor topologies if a critical anchor seed has not yet been attempted.

### 5.4 Search diversity and early stopping

Record structural coverage before stopping:

- Entry hub location and accessible wall segment.
- Staircase pocket / position.
- Row vs column topology.
- Zone assignment signature.
- Kitchen and master anchor feasibility.
- Whether a foyer/passsage variant was attempted.

Use a coverage-aware early-stop condition. Do not treat 100 similar plans with the same stair/entry arrangement as sufficient search coverage.

Retain deterministic limits and bounded resource use. Use deterministic solver effort where possible and document any wall-clock budgets. A candidate family should have a bounded per-family budget so a slow variant cannot consume the whole job.

### 5.5 Regression tests from campaign probes

Turn all 11 Category-B Vastu probes into named regression fixtures. Acceptance: for every probe, the normal production search reaches at least the best anchor count found by the arrangement search, where the arrangement search actually solved and validated a candidate. For cases where the arrangement probe did not solve, retain an `A?` uncertainty label and do not assert an impossible exact outcome.

Keep the six explicitly documented north/east all-three-anchor cases (29×30 N, 30×27 E, 33×24 N, 42×50 E, 56×49 E, 62×44 E) as high-priority tests. Add the remaining B probes by reading `evidence/vastu_probes.jsonl` and matching their source inputs, not by manually recreating approximate briefs.

---

## 6. Priority 2 – Consistent Vastu profile defaults and ranking

**Main files:** `backend/app/schemas/requirements.py`, `backend/app/services/requirements.py`, `frontend/src/features/requirements/`, `backend/app/planning/selection.py`, `backend/app/rules/vastu_profiles/`.

### 6.1 One default across every entry path

New Vastu-enabled plans must use `vastu-planwright-priority` by default in:

- Pydantic `Preferences`.
- Quick-plan UI.
- Advanced form UI.
- Parsed prompt flow when the user enables Vastu but doesn't name a profile.
- API requests that omit `vastu_profile`.
- Campaign/test fixture builders.

Preserve an explicitly selected profile and the profile saved with a previously generated plan. Do not silently rewrite old saved plan grades.

Add contract tests proving that UI, parser, API and direct schema construction normalize to the same profile when the user does not specify one.

### 6.2 Anchor-first ranking for every applicable profile

The campaign showed that `vastu-common` does not rank by critical anchors. The API default therefore gave multi-floor and non-independent plans a weaker search objective than the web UI. The priority profile already has lexicographic anchor ranking.

Make the user-facing behavior unambiguous:

- The primary default profile uses anchor-first ranking.
- A user-selected non-anchor-first profile must be clearly described as a different preference mode.
- Consider making anchor tier a configurable selection policy independent of the display/grading profile, so users can retain a detailed rule profile without losing the three critical anchors.
- If changing selection behavior for all profiles, version the policy and test historical saved plans.

### 6.3 Rank the selected options correctly

Re-test `planning/selection.py` with the 30×60 south `vastu-detailed` Category-E probe. The selected plan must not have zero exact anchors when a shown valid candidate has two exact anchors, unless a hard functional issue justifies the trade-off and is explicitly recorded.

Ensure ranking keys do not accidentally truncate fractional anchor deviation or treat multiple dwelling anchors incorrectly. A plan that meets more feasible critical anchors should outrank a plan that meets fewer, subject to hard validity and major functional flaws.

---

## 7. Priority 3 – Door position and entrance foyer/passage generation

**Main files:** `backend/app/planning/topology.py`, `backend/app/planning/openings.py`, `backend/app/planning/assemble.py`, `backend/app/rules/anchors.py`, `backend/app/domain/findings.py`, `backend/app/validation/validator.py`.

### 7.1 Separate entry entities

Introduce explicit report entities, without conflating them:

1. `site_entry` – plot gate or external building main door accessible from the street.
2. `unit_entry` – door from a common lobby/corridor into an individual dwelling/flat.
3. `internal_threshold` – optional inner opening/threshold from foyer/passage to the home’s principal living zone.

Use the appropriate `scope` and `unit`/`level` identifiers. The existing anchor schema already anticipates scopes such as `building_main_door`, `plot_gate` and `unit_entry_door`; complete the evaluation and serialization for per-unit entries.

### 7.2 Per-unit entrance anchors

For twin houses, separate flats per floor and apartment flats, evaluate each dwelling's actual entry door in its own Vastu frame. Do not evaluate one building door and imply that every flat's entry is covered.

For apartment buildings, separately report:

- Building site/gate entrance.
- Common-core/corridor arrival.
- Each flat's unit entry from the corridor.

For `flats_per_floor`, report the entry on each floor/flat. For twins, report Home A and Home B's external unit doors separately.

Update `AnchorReport`, output schemas, UI, exports and test workbook/report fields. Keep compatibility for old serialized plans where new fields are absent.

### 7.3 Foyer and passage variants

Use and improve the existing foyer families in `topology.py` (including the existing entrance-foyer room variants). Generate:

- Direct external door into living/hall.
- External door into a compact foyer then living.
- External door into foyer plus a meaningful passage to an internal threshold, where feasible.
- Shared stair lobby to unit foyer/entry for builder-floor configurations.

Do not force the passage if it consumes too much usable area or creates poor circulation. Preserve the existing circulation scoring and add explicit checks for passage length, width, connected endpoints and dead ends.

### 7.4 Exact door interval solver

Replace “entry room touches road wall, then any generally acceptable door position” with a ranked set of legal intervals on the road-accessible wall. Generate door-centre candidates at legal padas and target-zone boundaries; filter by geometry and clearances; let the search choose the best feasible candidate.

For NE-reachable plots: NE wall interval first, then configured acceptable north/east positions. For NE-unreachable south/west plots: selected profile's best accessible frontage pada, plus optional internal threshold. Record the exact selection reasoning.

### 7.5 Door/foyer regression checks

- Door is on an actually accessible external wall.
- Door centre falls in the intended zone/pada when claimed.
- Door is connected to the entry room/foyer.
- Door swing is valid and collision-free.
- Foyer/passage is connected and has valid width.
- No route passes through private/unsafe rooms.
- The entrance anchor and unit-entry anchors match the geometry actually drawn.

---

## 8. Priority 4 – Kitchen SE and master bedroom SW search improvement

**Main files:** `backend/app/planning/zone_assign.py`, `topology.py`, `prerank.py`, `solver.py`, `selection.py`, `rules/anchors.py`.

### 8.1 Place room groups, not room labels

Kitchen placement should account for:

- Kitchen clear dimensions.
- Utility room if required/attached.
- Dining adjacency.
- Open kitchen counter location when the kitchen is open.
- Plumbing adjacency and access.
- Door openings and worktop placement.

Master-bedroom placement should account for:

- Master bedroom minimum/target area.
- Attached bathroom as part of a grouped placement.
- External wall/window access.
- Door and privacy access.
- Other bedroom positions.

A room must not be reported as SE/SW compliant based only on a cell label or centre point. Use the existing area-overlap and capacity-share calculation against the final room geometry.

### 8.2 Reserve anchor zones early, but don't make impossible hard constraints

When the anchor room fits in its target region, generate a topology that reserves that region before distributing secondary rooms. Keep at least one flexible topology pool for cases where SE/SW overlap or stair/lift/parking needs create a genuine conflict.

Use soft constraints for Vastu preferences and hard constraints for real room/building requirements. If an anchor target is too small for the requested clear dimensions, calculate the capacity share and explain the maximum achievable overlap rather than rejecting the whole plan.

### 8.3 Multi-floor master-bedroom identity

Ensure each dwelling has the intended master bedroom explicitly identified. If the user marks a master bedroom, preserve that identity through normalization, repeated floors, twin assembly and serialization. If no master is marked, retain the existing inference behavior but expose the assumption clearly and allow the user to confirm/change it.

Do not accidentally treat every bedroom on every floor as a separate master anchor unless the input says so. Confirm the intended rule for one master per dwelling versus multiple master suites and encode it explicitly.

### 8.4 Per-floor anchor optimization

For multi-floor homes, kitchen and master room anchors must be evaluated on the actual floor and correct dwelling frame. Avoid pinning every upper floor to an unnecessarily identical topology if the user has different room programs per floor. The stair/lift core may be vertically fixed, but the rest of each floor should still be optimized around its own room program and anchor requirements.

---

## 9. Priority 5 – Fix F-004 wide/shallow multi-floor false infeasibility

**Main files:** `backend/app/planning/generator.py`, `topology.py`, `solver.py`, `structure.py`, `prerank.py`.

### 9.1 Required diagnosis

The campaign found 24 false-infeasibility cases where the standard search reported `NO_FEASIBLE_LAYOUT`, but a 4× wider search found valid plans. The affected family includes wide/shallow footprints (about 56–80 ft wide and 23–31 ft deep) across stilt, `flats_per_floor`, duplex and triplex programs. A 76×26 ft triplex G+2 case also hit the 300-second job deadline.

Common prune reasons include:

- Staircase cannot sit in its fixed position.
- Staircase cannot be reached in this arrangement.

### 9.2 Required improvement

Introduce stair-position-aware topology enumeration:

- Identify feasible stair pockets from footprint dimensions, wall thickness, flight/landing geometry and access.
- Enumerate several distinct stair positions/columns/rows before the ordinary early-stop condition.
- Seed ground-floor topologies around each viable stair pocket.
- For each ground-floor stair candidate, check whether upper-floor room programs can be stacked around that stair before spending the full solve budget.
- Preserve diversity across stair positions, entry hubs and anchor placements.
- Use a staged process: inexpensive structural reachability pre-check, then CP-SAT sizing, then final cross-floor validation.
- Keep deterministic bounds; do not simply multiply `max_layout_trees`, candidate limits and timeouts globally.

### 9.3 Acceptance

- Reproduce all 24 F-004 cases from the report's `evidence/reproduction_cases/`.
- Standard configured search must find at least one independently validated candidate for each case where the 4× wider search produced a valid candidate, unless a documented changed constraint explains why it is no longer valid.
- Resolve or explicitly classify the 76×26 triplex G+2 timeout.
- No new hard-validator failures.
- Compare P50/P95/P99 runtime and memory to baseline; set an acceptable regression ceiling before implementation (recommended P95 increase no more than 15% on the same machine/configuration).
- Preserve genuine shallow-stilt infeasibility cases (23–25 ft deep with no room for stair beside required parking) as clear expected infeasible, not forced invalid plans.

---

## 10. Priority 6 – Twin houses and the 30×40 “only one flat” issue

**Main files:** `backend/app/schemas/requirements.py`, `backend/app/services/requirements.py`, `backend/app/planning/generator.py`, `backend/app/domain/footprint.py`, `backend/app/planning/assemble.py`, frontend house-type requirements UI, serialization and rendering.

### 10.1 Reproduce before changing code

Find or request the exact 30×40 failing request from the user's latest project/job if available in local fixtures or user-provided evidence. Do not query or modify production data. Capture:

- `plot.width`, `plot.length`, unit.
- `plot.facing`, `road_sides`.
- Which dimension the UI treats as frontage along the road.
- `building.house_type`.
- `building.floors`.
- `building.units_per_floor` if present.
- `floors[]` room programs.
- `units[]` and each `DwellingProgram.floors[]` if present.
- `share_pct` for both homes.
- Normalized requirements output.
- `generation.stats`, candidate plan floors and each room's `unit` value.
- UI result rendering and serialized plan output.

Determine whether “only one” means:

A. Only Home A was generated and Home B is absent from `BuildingPlan.floors[].rooms`.

B. Both A and B exist in the backend plan, but the frontend hides/filters one unit.

C. The request was not encoded as `house_type="twin"` with two homes, or the UI interpreted the request as `flats_per_floor`/`apartment`.

D. The split is invalid because the frontage half is below `MIN_TWIN_HOME_WIDTH_MM`.

E. One half is feasible but the pair is rejected due to party-wall windows, wall/opening assembly or validation.

F. The selected result is a single dwelling because of `units` normalization or legacy twin behavior.

Do not patch the wrong layer.

### 10.2 Make twin semantics explicit

The current semantics are:

- `twin` with no `units`: one room program is planned once and mirrored/repeated into Home A and Home B (`_run_twin`).
- `twin` with `units` A and B: independently specified programs are planned on their own shares (`_run_twin_units`).
- Each `DwellingProgram` has its own floors. When both homes occupy a level, the combined level must contain rooms tagged for both `a` and `b`.

Add a request validator and generation assertions that each occupied floor has the expected units. Do not return a successful twin plan with only one requested dwelling.

### 10.3 Explain the 30×40 frontage rule in the UI

Because the split is along frontage:

- 30 ft frontage → 15 ft per home in a 50/50 split, below the current 5,000 mm (~16.4 ft) minimum.
- 40 ft frontage → 20 ft per home, above the minimum before setbacks/wall effects.

The UI should show which dimension is frontage and a live split preview with each home's width. If the split is too narrow, explain the minimum and offer a supported alternative (wider frontage, a different permitted split, fewer rooms or a different building type). Do not generate one home silently.

The minimum itself must be reviewed against the room catalogue and real geometry: do not lower it just to make the 30×40 example pass. If a valid, code-minimum, independently validated compact twin can fit below the current heuristic, change the minimum only with evidence and a regression suite.

### 10.4 Two different product concepts must not be confused

If the user asks for “two twin homes on each floor”, support two homes A/B on each occupied level when the chosen `twin` model and floor programs request that. Each level should contain A and B rooms, with a party wall and two separate dwelling identities.

If the user instead wants two flats per floor around a common corridor/stair/lift, that is an apartment-building use case (`house_type="apartment"`, `units_per_floor=2`), not a twin. Today the apartment generator plans a typical flat program and repeats that program into slots. If different flat room programs are required in the same apartment storey, add a separate future per-slot dwelling program rather than pretending it is twin housing.

If the user wants exactly one independent flat on each floor, that is `flats_per_floor`, not “two flats per floor”.

Improve the requirement UI descriptions, review summary and validation messages so users know which model they selected.

### 10.5 Fix remaining party-wall issue F-003

The identical twin path still needs the actual planning fix:

- Plan each half with its future party-wall edge treated as closed for windows/doors from the start.
- Preserve outside-wall access on the other sides so habitable rooms still receive valid external openings.
- When mirroring/repeating a half, ensure the party-wall face is the shared middle wall and no window/door is emitted on it.
- Validate that habitable rooms have required legitimate window/opening access.
- Explain genuine infeasibility if the only possible window wall becomes party wall.

Add the original 50×40 ft north G+1 twin + lift case, both identical and unequal-program twin cases, and 30×40 orientation/frontage split cases.

### 10.6 Twin acceptance tests

For each floor level that both homes request:

- Exactly two unit identities (`a`, `b`) exist.
- Each has the expected room counts and master identity.
- Each has its requested entrance.
- No cross-unit doors.
- No windows/doors on the party wall.
- Party wall is continuous and has correct thickness.
- Both homes pass hard validation.
- Vastu is evaluated per dwelling and per unit entry.
- The UI displays both homes and both room sets.
- SVG/PDF/DXF/JSON and 3D show both homes.
- Failure of one half returns a truthful, specific explanation; it must not return a one-home “success”.

---

## 11. Priority 7 – Multi-unit and multi-floor Vastu accuracy

### 11.1 Correct entrance anchor count

Current `evaluate_anchors()` builds one building entrance anchor and then kitchen/master anchors for each dwelling. Complete per-unit entrance evaluation:

- Twin: Home A and Home B entrance at every requested entrance level.
- Flats per floor: each flat's door from the shared landing on each level.
- Apartment: each flat's corridor door on the typical floor, plus the building's site entrance/gate.
- Independent separate-entry building: building exterior door plus each floor unit's entry door from the common landing when present.
- Stilt: plot gate/external building entry, and any separate dwelling entry above.

Store unit/floor/scope and local frame for every entry. Avoid double-counting the building door as every flat's entry.

### 11.2 Per-dwelling Vastu frames

Retain the current correct concept of grading a dwelling's rooms in its relevant frame. Add tests proving that every unit/floor's Vastu report references the correct frame and coordinates. A room in Home A must not be graded against Home B's zone frame or the whole building frame unless the selected profile explicitly requests it.

### 11.3 Apartment capacity diagnostics

The campaign found that some apartment G+3 / two-flats-per-floor cases with 64–80 ft frontage and 40–48 ft depth did not fit even at 4× search; the engine's slot model said the rear flats were too narrow. The campaign expectation model based mainly on area was optimistic.

Improve the preflight capacity estimator to use the same geometry rules as `planning/apartment.py`:

- Flat slot width/depth after corridor/core/party wall.
- Minimum clear room widths.
- Outside wall requirement for windows.
- Common corridor width.
- Lift/stair core dimensions.
- Number of rows/slots.
- Stilt/parking plate impact.

The validation UI should explain which dimension/slot is limiting. Do not label all 14 cases as generator bugs until the plan can be proven to fit by a valid geometry arrangement.

### 11.4 Multi-floor anchor ranking

Test G through G+4 for all applicable house types, with different room programs per floor, repeated floors, lift on/off/auto where allowed, parking and basement variants. Verify:

- Stair position chosen for ground floor is reachable on all floors.
- Vertical core and lift align.
- Each floor's kitchen/master anchors are evaluated.
- Master bedroom identity is not accidentally inferred differently per floor.
- Unit entries are measured per flat/home.
- A Vastu improvement on ground floor does not create unacceptable upper-floor infeasibility.

---

## 12. Priority 8 – Ranking, selection and diversity

**Main files:** `backend/app/planning/selection.py`, `scoring.py`, `generator.py`.

The report found one ranking probe where a displayed candidate with two exact anchors lost to a selected candidate with zero. Add that probe as a strict regression.

Requirements:

- Hard-valid candidates only in the normal result set.
- Anchor tier applied before weighted overall score when the active user mode says anchors are top priority.
- Compare only feasible anchors when calculating “anchors missed”; preserve infeasible as a separate state.
- Include frontage fallback and internal threshold as separate tie-break dimensions, not substitutes for NE exactness.
- Compare all three anchors per dwelling; a twin plan must not be considered anchor-complete because Home A is strong while Home B is weak.
- Keep candidate diversity by topology, entry position, stair position, zone assignment and room/door arrangement.
- Avoid returning duplicate plans with only tiny geometric shifts.
- Preserve an overall functional-quality guard: a major circulation flaw cannot be purchased by a Vastu score.

Expose an explanation for why Option A was selected over the next candidate: anchor count, anchor deviation, Vastu score, functional trade-off and any infeasible target.

---

## 13. Priority 9 – Fix all campaign defects and unresolved harness issues

Create a bug register from the campaign and mark each item accurately:

1. F-001 – verify regression test remains and job status no longer fails after twin plans are saved.
2. F-002 – verify ground-floor car-lift preservation through strip merges, validator alignment and all render/export paths.
3. F-003 – implement party-wall-aware half generation; the explanation fix alone is insufficient.
4. F-004 – implement stair-position-aware topology ordering; reproduce all 24 cases and one triplex timeout.
5. Fix the scenario-matrix script's missing `backend/docs/` directory behavior (`mkdir` safely or write into the campaign docs directory). The prior summary says the legacy scenario script crashes at the end because a folder is missing.
6. Update the two legacy scenario expectations that are stale because the engine now produces valid plans; do not weaken them—set the correct expected outcome based on verified current behavior.
7. Review the one candidate rejected by the independent plan checker (38,429 / 38,430) and either fix the candidate or correct a proven checker issue. Do not leave it unexplained.
8. Review the 14 apartment capacity failures and 6 genuine stilt shallow-depth cases; ensure each gets the correct invalid/infeasible explanation.
9. Ensure the campaign's `NOT_APPLICABLE` handling is not misreported as a pass.

---

## 14. Vastu diagnostics and observability

Add structured diagnostics to every generation job. For each candidate/topology, record bounded summaries of:

- Anchor seed requested.
- Entry hub selected.
- NE access reachable true/false and why.
- Main door candidate intervals considered.
- Best frontage pada and actual door pada.
- Foyer/passage family attempted/selected/rejected.
- Kitchen and master room-group target regions.
- Target area overlap/capacity estimate.
- Stair/lift/parking conflict summary.
- Topology enumerated / structurally pruned / sent to solver / solver infeasible / solved / validator rejected / retained / final-ranked.
- Candidate anchor tuple and overall score.

Do not write full huge solver models or unbounded logs. Use structured, size-bounded traces, case IDs and correlation IDs. Never log auth tokens, user secrets or connection strings.

A Vastu miss must be explainable as one of:

- `NE_UNREACHABLE_FROM_ROAD` – NE external edge cannot be entered from given roads.
- `ACCESSIBLE_NE_NOT_GENERATED` – no candidate topology reached NE though independent probe shows one exists.
- `ENTRY_ROOM_NOT_TOUCHING_TARGET_EDGE` – entry room did not reach the correct wall segment.
- `DOOR_INTERVAL_BLOCKED` – target wall segment existed but door clearances/collisions prevented it.
- `KITCHEN_ZONE_CAPACITY` / `MASTER_ZONE_CAPACITY` – target region too small for room dimensions.
- `ANCHOR_ROOM_GROUP_CONFLICT` – attached bath, utility or other room group blocks the zone.
- `STAIR_CORE_CONFLICT` / `LIFT_CONFLICT` / `PARKING_CONFLICT`.
- `TOPOLOGY_NOT_ENUMERATED` – needed arrangement was never generated.
- `TOPOLOGY_PRUNED` – arrangement pruned; include exact prune reason.
- `SOLVER_INFEASIBLE` – CP-SAT reports infeasible for a concrete topology.
- `CANDIDATE_VALIDATION_REJECTED` – candidate failed independent validator.
- `CANDIDATE_RANKED_LOWER` – candidate existed but was not selected; show rank reason.
- `GENERATION_BUDGET_EXHAUSTED` – search reached deterministic budget before coverage was achieved.
- `GENUINE_CONSTRAINT_CONFLICT` – supported by actual geometry/solver evidence.
- `UNRESOLVED` – insufficient evidence; do not invent a cause.

---

## 15. AI-guided Vastu integration

Keep AI as a structured advisor, not a geometry generator.

The AI may:

- Explain the user's requirements.
- Propose preferences for non-anchor rooms.
- Suggest whether a foyer/passage might be worth considering.
- Explain why an external NE entry is unreachable from the supplied road sides.
- Offer the best available frontage entry option when NE is impossible.

The AI must not:

- Invent a north/east road or access right.
- Change the three critical anchors without explicit user action.
- Invent plot dimensions or setbacks.
- Place rooms by outputting arbitrary coordinates.
- Override minimum room geometry or validator findings.
- Claim an internal threshold is an external NE entrance.

Pass deterministic feasibility to the AI: reachable edges, feasible zone capacity, room-group constraints, possible entrance padas and known conflicts. Validate the AI response against the same approved profile and geometry before it can be accepted. Compare AI-guided results against normal deterministic generation and report actual uplift; a valid JSON response is not proof of improvement.

---

## 16. Implementation phases and sequence

Do these in order. Keep each phase independently testable and commit locally in logical chunks. Do not use parallel agents or rewrite unrelated UI/3D features in this generation-focused task.

### Phase 0 – Audit, data hygiene and frozen baseline

- Confirm current HEAD and working tree; preserve existing user changes.
- Read this plan, all campaign report sheets/raw evidence and relevant source modules.
- Re-run focused reproduction cases locally before changing code.
- Create `docs/vastu-generation-upgrade/BASELINE.md` with exact commit, dependencies, commands and results.
- Verify current profile defaults in API, UI and parser.
- Identify/sanitize the JWT-shaped token in the published campaign workbook and any equivalent secrets in raw files; verify it was generated by test auth, not production. Do not copy any token into reports.
- Keep Render untouched.

**Exit gate:** reproducible fixtures for south/west entrance, east-facing missed NE, all 11 Category-B probes, Category-E ranking, F-003 twin, F-004 wide/shallow cases and the 30×40 twin request.

### Phase 1 – Profile/default consistency and anchor contract

- Unify the new-request Vastu profile default to `vastu-planwright-priority` across API, UI and parser.
- Preserve explicit legacy profile IDs on saved plans.
- Version the policy/profile changes.
- Make the anchor priority policy independent enough that a detailed grading profile can still use the three anchor priorities when the user asks for them.
- Add schema tests and API tests for default/explicit profile behavior.

**Exit gate:** same input with omitted profile receives same Vastu policy through UI/API/parser; old saved plan profiles remain unchanged.

### Phase 2 – Facing-aware external entrance and door interval model

- Preserve NE exactness rules when NE is actually accessible.
- Add explicit best-accessible-frontage fallback for south/west-only access using configured padas.
- Add separate external site entry, unit entry and internal threshold data.
- Implement legal door interval enumeration and clearance validation.
- Add the optional internal foyer/arrival passage preference and geometry checks.
- Do not let passage status rewrite external main-door status.

**Exit gate:** south/west cases report NE as infeasible, but rank/grade the best permitted external entrance on the real road frontage; optional interior threshold is independently reported. North/east plots still prioritize exact NE.

### Phase 3 – Anchor-aware topology/zone search

- Seed NE+SE+SW topologies when reachable.
- Seed frontage-fallback + SE + SW topologies when NE is unreachable.
- Improve group-aware `zone_assign` constraints.
- Add entry-room/edge coupling and anchor candidate retention.
- Keep diversity across row/column, mirror, stair and entry arrangements.
- Implement coverage-aware early stopping and structured topology diagnostics.

**Exit gate:** all solved Category-B probes reach their best known anchor combinations in normal configured search; no hard-validity regression.

### Phase 4 – Kitchen/master group placement and multi-floor scoring

- Improve attached bathroom/kitchen utility group placement.
- Preserve master-bedroom identity.
- Add per-floor and per-dwelling anchor evaluation.
- Test upper-floor room programs with pinned shared stair/lift cores.
- Ensure per-unit entrance metrics on twin/flats/apartments.

**Exit gate:** anchor reports correctly identify the exact room, floor, unit/frame, area share and reason; no cross-unit contamination.

### Phase 5 – Stair-position-aware topology and F-004

- Add stair pocket precomputation.
- Enumerate alternative stair locations early for wide/shallow footprints.
- Couple ground-floor stair choice with upper-floor solvability.
- Keep deterministic bounded work rather than global timeout inflation.
- Fix and test all 24 F-004 cases and the 76×26 triplex timeout.

**Exit gate:** no false `NO_FEASIBLE_LAYOUT` on cases where the wider baseline search produced a valid plan; performance stays within agreed regression limit.

### Phase 6 – Twin generation and “two flats on each floor” behavior

- Reproduce the exact 30×40 UI/API request.
- Correct any UI/schema normalization issue.
- Verify both `a` and `b` exist on each requested level.
- Make frontage split preview and minimum width explanation accurate.
- Fix party-wall-aware opening placement for identical twins (F-003).
- Add unit-entry Vastu evaluation and separate unit panels/results.
- Clarify twin vs flats-per-floor vs apartment semantics.
- If the actual requested feature is two different units on each apartment storey, design a distinct `ApartmentUnitProgram`/slot program schema only after assessing scope; never map it silently to `twin`.

**Exit gate:** no successful twin result with one dwelling missing; 30×40 behavior is correctly generated or correctly rejected with dimensional evidence and a clear alternative.

### Phase 7 – Ranking and selection

- Ensure anchor tuple is used before general score when enabled.
- Fix Category-E 30×60 south detailed selection.
- Compare all homes/units, not just the best unit.
- Maintain a functional flaw guard.
- Add candidate diversity by anchor/entry/stair/zone signature.

**Exit gate:** a candidate with more exact feasible anchors wins over a weaker one unless an independently documented hard/major functional flaw justifies it.

### Phase 8 – Fix campaign defects and other root causes

- Keep F-001 and F-002 regression tests.
- Finish F-003 party-wall geometry.
- Fix F-004 topology coverage.
- Fix scenario runner missing-output-directory behavior.
- Update stale scenario expectations based on current verified engine behavior.
- Explain or fix the one validator-rejected candidate.
- Improve apartment capacity preflight and stilt shallow-depth explanations.

**Exit gate:** all confirmed engine defects fixed or explicitly documented with reproducible evidence and user-facing explanation; harness faults removed.

### Phase 9 – AI-guidance alignment and API/UI messaging

- Provide deterministic feasibility summaries to AI.
- Separate external entrance from inner threshold in AI prompt/schema/UI.
- Prevent AI from altering critical anchors silently.
- Add accepted/rejected strategy regression tests and measure AI uplift.

**Exit gate:** AI suggestions never invent access or geometry and cannot weaken anchor constraints without user consent.

### Phase 10 – Full regression, benchmark and reporting

- Run backend tests.
- Run the complete 14,319-case campaign or an updated registry that accounts for every old case plus new regression cases.
- Run Vastu benchmarks by facing, house type, height, feature and profile.
- Run local Playwright journeys.
- Run SVG/PDF/DXF/JSON consistency checks.
- Re-run failure probes and compare matched results to baseline.
- Generate fresh Excel and Markdown reports; sanitize all outputs.
- Keep raw case/result JSONL (compressed if needed) and reproduction fixtures.

**Exit gate:** no case silently omitted; no unverified claim of success; reports reproduce from raw outputs; Render production service untouched.

---

## 17. Test matrix required after implementation

### 17.1 Entrance tests by road facing

For every test, record `road_side`, `road_sides`, `facing`, external door/gate position, door zone, pada, target accessibility, frontage fallback and internal threshold separately.

| Facing/access | Expected entrance behavior |
|---|---|
| North-only road | NE external door prioritized; legal N padas considered if exact NE cannot be built |
| East-only road | NE external door prioritized; east NE interval searched before general east placements |
| South-only road | NE external door is infeasible; choose best configured south frontage pada; optional NE/N/E inner threshold only as a separate feature |
| West-only road | NE external door is infeasible; choose best configured west frontage pada; optional NE/N/E inner threshold only as a separate feature |
| South + north roads | NE may become reachable from the north road; verify actual legal access and selected entrance road |
| West + north/east roads | NE may become reachable only if a north/east access edge is actually supplied |
| Corner plot with secondary road | Evaluate each actual access edge and side-door option; do not infer roads from facing alone |

### 17.2 Critical Vastu fixtures

- All 11 Category-B probes.
- The 14 Category-H genuine-conflict probes.
- The one Category-E ranking probe.
- The 14 A? inconclusive probes with uncertainty retained.
- North/east exact-NE success fixtures.
- South/west unreachable-NE fallback fixtures.
- Kitchen SE and master SW conflicts with stairs, parking, utility and attached baths.
- Open kitchen: evaluate cooking counter separately from the hall.
- Multi-floor homes and each individual flat/unit.

### 17.3 Geometry/floor/feature cross-product

Test applicable combinations across:

- Plot sizes from the existing 20×20 through 80×60 registry.
- All four road directions.
- Independent, duplex, triplex, stilt, flats-per-floor, twin and apartment.
- G through G+4 where that house type supports the storey count.
- Lift true, false and unspecified/automatic where allowed.
- Parking required, optional and disabled.
- Basement below-ground / ground-level where supported.
- Car lift where supported.
- Setbacks unknown, zero and representative values.
- 1BHK/2BHK/3BHK and additional room programs.
- Different twin home programs.
- Separate flat programs on different floors.
- Apartment units per floor and slot capacity.

Use a complete dimension registry and a resumable campaign. Do not require every mathematically possible Cartesian combination if the campaign is impractical; use documented pairwise/covering arrays for secondary feature interactions while preserving the exhaustive 2,501-plot dimension sweep and all high-risk targeted cases.

### 17.4 Hard validity and export tests

For every generated candidate:

- Independent validator passes.
- No room overlaps or boundary violations.
- Required room identities/counts retained.
- Main door/each unit door connects to the correct entry hub.
- Access graph connects all required rooms.
- Party-wall openings absent.
- Stair/lift vertical alignment valid.
- Parking/car lift aligned and accessible.
- Passage not dead-ended or oversized without explanation.
- SVG/PDF/DXF/JSON exports render and preserve room/floor/unit IDs.
- 2D/3D geometry agrees with canonical `BuildingPlan`.

### 17.5 Performance/resource tests

Measure per case and by cohort:

- Requirement validation time.
- Topology enumeration count/time.
- Structural prune count/reasons.
- CP-SAT time/status.
- Candidate count/retention.
- Vastu evaluation time.
- Validator time.
- Export time.
- Total wall time.
- Peak RSS memory.
- Timeout/cancellation.

Use fixed machine/configuration for paired baseline comparisons. Do not increase all production Render budgets because local exhaustive tests are slow.

---

## 18. Required benchmark definitions and release targets

Keep baseline and new policy results separately versioned. Where an outcome definition changes (such as frontage fallback scoring), publish both the old comparable metric and the new metric.

Recommended acceptance goals:

1. **Hard validity:** every returned option passes the independent validator; zero silently invalid candidates.
2. **Critical anchors:** no regression in kitchen/master exact rates on the matched `vastu-planwright-priority` cohort. Aim for at least a 5 percentage-point improvement on eligible south/west kitchen/master cohorts where the probes show a feasible improvement.
3. **NE-reachable entrance:** raise the east-facing exact NE entrance rate from the 45.3% baseline toward at least 70% on the same benchmark cohort; retain/improve the north-facing 77.9% baseline.
4. **NE-unreachable entrance:** never claim an exact NE external entrance on single-road south/west plots. Measure instead the percentage of eligible cases using a profile-preferred frontage pada, and separately measure optional internal-threshold quality. Establish the baseline for these two new metrics before setting a numeric release target.
5. **Anchor probe coverage:** all solved Category-B arrangement probes become discoverable in the standard search under bounded budgets; Category-E ranking regression selects the better anchor candidate where functionally valid.
6. **South/west overall quality:** demonstrate a matched-cohort improvement in kitchen, master, room layout and accessible-frontage quality without changing the interpretation of NE exactness. Do not inflate score by reclassifying impossible NE doors as exact.
7. **Multi-floor:** default profile uses anchor-first ranking; kitchen exactness target ≥85% on the same B-tier multi-floor cohort, matching the campaign's previously documented proposed target, subject to feasibility and no hard-validity regression.
8. **Performance:** P95 total runtime should not increase by more than 15% on the same machine/configuration without explicit evidence that the quality gain justifies it. Peak memory must remain within local/production configuration limits.
9. **Generation coverage:** no false infeasibility on the F-004 cases where the wider-search baseline found a valid plan.
10. **Twin:** every returned twin contains exactly two requested dwelling identities on every level each home occupies; no one-home success.
11. **No false certainty:** A? and genuinely infeasible cases remain uncertain/infeasible until evidence proves otherwise.

These are targets for controlled matched benchmarks, not promises that every Vastu preference can be met on every plot.

---

## 19. Required new tests and fixtures

Add focused tests in the existing modules rather than duplicating the whole test suite in a new disconnected package.

Suggested files (adapt to existing naming conventions):

- `backend/app/tests/test_vastu_facing_entrance.py`
- `backend/app/tests/test_vastu_anchor_topologies.py`
- `backend/app/tests/test_vastu_frontage_fallback.py`
- `backend/app/tests/test_vastu_internal_threshold.py`
- `backend/app/tests/test_vastu_profile_defaults.py`
- `backend/app/tests/test_unit_entrance_anchors.py`
- `backend/app/tests/test_stair_position_search.py`
- `backend/app/tests/test_twin_party_wall.py`
- Extend `test_twin_units.py` with 30×40 frontage/road cases and two-home-per-floor invariants.
- Extend `test_apartment.py` / apartment scenario tests for two flats per floor and capacity explanation.
- Extend `test_anchor_priority.py` with all probe and ranking regressions.
- Extend `test_zone_assign.py` with anchor-family and diversity checks.
- Extend `test_flats_per_floor_programs.py` with different floor programs and entry anchor tests.
- Extend scenario modules and `coverage_matrix` registry with named cases.

Property-based checks are recommended for coordinate/room ordering and all orientations. For every orientation, transforming the plot must preserve the intended world-zone calculations.

---

## 20. Reports and artifacts to regenerate

Create a new run folder rather than overwriting prior campaign evidence:

`docs/vastu-generation-upgrade/`

Recommended structure:

```text
 docs/vastu-generation-upgrade/
   BASELINE.md
   REPOSITORY_AUDIT.md
   IMPLEMENTATION_REPORT.md
   BUG_REGISTER.md
   TEST_MATRIX.md
   BENCHMARK_REPORT.md
   VASTU_FACING_ANALYSIS.md
   raw/
     cases.jsonl.gz
     results.jsonl.gz
     candidate_results.jsonl.gz
     vastu_rules.jsonl.gz
     anchors.jsonl.gz
     failures.jsonl.gz
     performance.jsonl.gz
   evidence/
     reproduction_cases/
     entrance_probes.jsonl
     vastu_probes.jsonl
     stair_probes.jsonl
     twin_30x40_reproductions/
   AI_Floor_Plan_Vastu_Upgrade_Results.xlsx
   AI_Floor_Plan_Vastu_Upgrade_Results.md
```

The final workbook should include:

- Executive dashboard.
- Test case register with original input JSON and normalized input summary.
- Candidate results (every candidate, not only the selected plan).
- Official Vastu score and rule outcomes.
- Three critical anchors with exact/compromise/not-met/infeasible, zone shares, padas and feasibility.
- External site entrance vs unit entry vs internal threshold.
- Per-dwelling and per-floor anchor results.
- House type / floor / orientation / lift / parking breakdowns.
- 2,501 plot heatmaps.
- Twin 30×40 focused analysis.
- F-003/F-004 investigation.
- Failure root causes.
- Performance and memory.
- Export/validator results.
- Skipped / NA / timeout / not-run records.
- Data dictionary.

The Markdown report must explain why each major Vastu issue occurred and identify the exact source modules and proposed correction. Every summary number must be computed from the raw case outputs, not typed manually.

Sanitize reports. No JWTs, refresh tokens, cookies, API keys, database connection strings or secrets may appear in any cell, text, JSONL, trace or screenshot. The previous campaign workbook's `API and Persistence` `auth.signup` detail included a JWT-shaped access token; fix the generator/redaction path before publishing new artifacts.

---

## 21. Render and production safety

The repository's Render Blueprint defines a constrained API deployment. The test campaign must use local settings equivalent to the existing campaign harness (rules provider, isolated in-memory/temporary auth, SQLite in memory or isolated temp DB, one worker where needed, no production credentials). The current Render service must not receive the 14k+ case sweep or high-concurrency generation loops.

Do not:

- Run full-matrix requests against `https://ai-floor-plan.onrender.com`.
- Use production MongoDB/PostgreSQL for test projects/jobs.
- Run high-concurrency Playwright generation against Render.
- Change Render environment settings during testing.
- Dump production data into reports.
- Commit `.env`, signing keys or tokens.

Run exhaustive backend tests and local Playwright against a locally started backend/Vite frontend, using `LLM_PROVIDER=rules` and isolated auth/database. External LLM tests should use mocked provider responses, not real paid API calls.

A read-only health check is not necessary for this task. Do not perform even that unless the user separately authorizes a production smoke test.

---

## 22. Work discipline for the CLI session

- Use one sequential implementation session; do not create parallel agents.
- Start by reading this entire plan and the campaign artifacts in `docs/full-test-campaign/`.
- Confirm `git status`, current HEAD and uncommitted user changes.
- Do not overwrite user work or reset branches.
- Do not modify the code during baseline capture.
- Do not silently change tests' expected outcomes to make them pass.
- Preserve raw case inputs and reproduction fixtures.
- Make one logical commit per completed phase if safe; do not push unless explicitly authorized.
- After every phase, run focused tests and record results.
- At the end, run the complete relevant backend/frontend/E2E and matrix regression suites.
- If a case times out, mark it as TIMEOUT and investigate; do not relabel it expected infeasible without evidence.
- Never state “100% Vastu” or “architecturally guaranteed”. Vastu is a configurable design preference and the plans remain concept layouts requiring professional review.

---

## 23. CLI master execution prompt

Read `AI_Floor_Plan_Vastu_and_Generation_Upgrade_Plan.md` completely. Also read the latest campaign materials in `docs/full-test-campaign/`, especially `CAMPAIGN_SUMMARY.md`, `AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md`, `REPOSITORY_AUDIT.md`, `TEST_MATRIX_SPECIFICATION.md`, the raw Vastu probe evidence and failure investigations. Verify the current code and commit history; do not trust an earlier session summary where code and reports differ.

Execute the phases in this specification sequentially. The primary objective is to make the three critical Vastu anchors—NE external entrance where truly accessible, SE kitchen and SW master bedroom—drive topology generation from the start, while providing a truthful best-available frontage entry strategy for south/west-only plots. Implement the optional internal foyer/passage as a separate arrival-threshold feature; never misreport it as an exterior NE main entrance.

Fix the confirmed F-003 party-wall planning issue and F-004 wide/shallow staircase/topology false infeasibility. Resolve the default profile mismatch across UI/API/parser. Improve candidate generation, retention, ranking and per-unit/per-floor anchor reporting. Reproduce and fix or correctly explain the 30×40 twin-house case; verify both home identities are present on every requested level. Distinguish twin homes from two apartment flats per floor and one flat per floor.

Do not simply increase all search limits. Use the campaign probes to prove that the new topology families discover previously missed valid arrangements and keep runtime/resource use bounded. Keep independent validation as the final authority.

Run all tests locally or in isolated CI. Do not send the exhaustive campaign to Render. Redact the JWT-shaped token discovered in the prior test workbook and scan all generated artifacts for secrets before publishing.

Do not stop at an audit or proposal. Implement, test, compare against the frozen baseline, generate fresh reports, and document any genuinely infeasible or unresolved cases with reproducible evidence. If the full campaign cannot finish in one session, checkpoint it and report exact completion; never claim it is complete while required cases remain unrun.

Final deliverables: working code changes, regression tests, `BASELINE.md`, `IMPLEMENTATION_REPORT.md`, `BUG_REGISTER.md`, `BENCHMARK_REPORT.md`, `VASTU_FACING_ANALYSIS.md`, a sanitized Excel results workbook, and raw reproducible evidence. Report actual results only.

---

## 24. Definition of done

This upgrade is complete only when:

- New Vastu-enabled requests use the same documented Planwright priority policy regardless of input channel.
- The NE entrance is treated as a hard-to-miss priority when north/east access exists and is honestly marked unreachable when it does not.
- South/west-only plots get an optimized, profile-aware external frontage door/pada and optional internal arrival/foyer strategy that is clearly reported separately.
- SE kitchen and SW master bedroom participate in topology generation, not only post-generation scoring.
- The Category-B anchor arrangements are discovered by the normal bounded search where the probe proved a valid solution.
- The Category-E ranking regression is fixed.
- F-004 wide/shallow false infeasibility is fixed or individually explained by evidence; no blanket timeout inflation.
- F-003 party-wall windows are prevented during half-plan generation, not just reported after validation.
- Twin plans never silently contain only one requested home; 30×40 behavior is correctly generated or rejected with frontage math and a clear alternative.
- Twin, flat-per-floor and apartment semantics are distinct and correctly represented in the UI/API.
- Every dwelling/unit entry, kitchen and master anchor is evaluated in the correct frame and level.
- No returned candidate violates hard validation.
- Runtime and memory remain within agreed limits.
- All relevant backend, frontend, E2E, scenario, Vastu, export and persistence tests pass.
- Fresh benchmark reports include every registered case and no secrets.
- The Render production service was not used for exhaustive testing.

**Final principle:** Build around the three anchors when they are physically achievable; when they are not, optimize the best real alternative and explain why. Do not improve the score by pretending an impossible external entrance exists.

---

## 25. Implementation status (updated after the first implementation pass)

This section was added after implementation on branch `vastu-generation-upgrade` (local, not pushed; base `9252bae`).
Everything above is the original specification and is kept unchanged. Evidence:
- `IMPLEMENTATION_REPORT.md`, `BUG_REGISTER.md`, `BENCHMARK_REPORT.md`, `VASTU_FACING_ANALYSIS.md` and `evidence/`;
- `../UPGRADE_IMPLEMENTATION_REPORT.md` (sections A–L).

### 25.1 Phases

| Phase | Status |
|---|---|
| 0 – Audit, hygiene, frozen baseline | **Completed** |
| 1 – One default profile, anchor contract | **Completed** |
| 2 – Facing-aware entrance | **Partial.** Frontage grade, cost, internal threshold and per-home entrances are done. The door-interval solver (§7.4) and generated foyer/passage variants (§7.3) are pending. |
| 3 – Anchor-aware topology | **Completed for single-storey homes.** The multi-storey version is pending (F-013). |
| 4 – Kitchen/master groups, multi-floor scoring | **Pending** |
| 5 – Staircase-aware search, F-004 | **Partial:** 17 of 25 fixed with an end-of-chain wider search. Staircase-pocket enumeration is pending. |
| 6 – Twins | **Mostly completed:** F-003 fixed; 30×40 explained; per-home entrances; both homes tested. F-012 is open. |
| 7 – Ranking and selection | **Partial:** anchor-first for the default profile; legacy profiles record the trade-off. |
| 8 – Campaign defects | **Partial:** F-011 and F-012 are open. |
| 9 – AI guidance, API/UI messaging | **Partial:** API fields only. No UI display yet; AI guidance unchanged. |
| 10 – Regression, benchmark, reports | **Completed for the frozen cohort**, with one gap: the full 14,319-case rerun was not run. GitHub CI and E2E passed on the branch. |

### 25.2 Updated technical decisions

- **§6.2, anchor-first for every profile: rejected on evidence.** It was implemented, then reverted after 9 existing
  tests showed real quality loss (for example, a west 30×45 ft plan fell from Vastu 75+ to 57.8). Legacy profiles keep
  their ranking, and the lead option now states when another shown option meets more anchors. The default profile is
  anchor-first.
- **§9.2, F-004 search: a last resort, not a wider default budget.** The wider search (4× trees, capped at 960) runs
  only at the end of the fallback chain, on multi-storey footprints at least 2:1 along the road. Widening every
  wide-plot search from the start cost 2–4× runtime on plots that already planned.
- **§5, anchor family: single storey only for now.** On several storeys, anchor-led ground floors led the stacking
  and caused retries; two wide plots fell from 2 and 1 exact anchors to 0.

### 25.3 New findings

- **F-013:** see above and `BUG_REGISTER.md`.
- **Two Vastu means:** the campaign mean (72.0) and `vastu_bench` (85.2) measure different populations and must not
  be compared.
- **Single-storey P95 runtime** rose 27–45 % (about +2 s), over the §18 target of 15 %. The east-facing NE entrance
  rose from 57 % to 100 % on the cohort.

### 25.4 Remaining implementation work, in priority order

1. A multi-storey anchor family that carries the anchor ground floor's staircase into the upper-floor search, so it
   no longer leads the stacking.
2. Phase 4 group placement (multi-floor kitchen exact: 21 % against a target of ≥ 85 %).
3. Staircase-pocket enumeration for the 8 remaining F-004 cases.
4. Side-by-side apartment slots (F-011).
5. Anchor family per twin half (F-012).
6. A time bound on the anchor family (P95 target).
7. UI display of the frontage grade, internal threshold and per-home entrances.
8. The §7.3/§7.4 entrance geometry.
9. A full campaign rerun before release.
