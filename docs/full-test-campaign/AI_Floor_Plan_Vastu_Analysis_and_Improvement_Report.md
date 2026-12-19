# AI Floor Plan – Vastu Analysis and Improvement Report

Campaign `FTC-2026-12-18` · engine commit `de8359a2ccd9` · generated 2026-12-19 08:25:03 UTC · **campaign state: COMPLETE** (100.0% of 14,319 registered cases accounted for; 0 NOT_RUN).

All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis text (sections marked *Analysis*) was written from those figures and the probe evidence in `evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).

## Computed overview

- Selected plans with Vastu enabled: **12,712**; mean official score **72.01** (median 71.2).
- Anchor satisfaction (exact / feasible anchors on the selected plans): **81.6%**.
- Score distribution (selected plans): 0–9: 23, 10–19: 88, 20–29: 231, 30–39: 364, 40–49: 351, 50–59: 781, 60–69: 4320, 70–79: 1187, 80–89: 3694, 90–99: 1673.
- Diagnostic band (campaign's, not the engine's): A: 4813, B: 1741, C: 4805, D: 1353.

| Anchor | Selected plans graded | Exact | Infeasible (target not reachable) | Exact % of feasible |
|---|---|---|---|---|
| main_entrance | 12712 | 4121 | 5997 | 61.4 |
| kitchen | 12712 | 11244 | 0 | 88.5 |
| master_bedroom | 12712 | 11325 | 0 | 89.1 |

Anchor statuses on the selected plans:

| Anchor | exact | compromise | not_met | infeasible | not_evaluated |
|---|---|---|---|---|---|
| main_entrance | 4121 | 2133 | 461 | 5997 | 0 |
| kitchen | 11244 | 766 | 702 | 0 | 0 |
| master_bedroom | 11325 | 678 | 709 | 0 | 0 |

### By road facing

| Facing | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Entrance infeasible % |
|---|---|---|---|---|---|---|
| north | 3324 | 83.44 | 77.9 | 94.0 | 94.1 | 0.0 |
| east | 3383 | 84.22 | 45.3 | 83.4 | 92.6 | 0.0 |
| south | 3017 | 59.6 | 0.0 | 84.0 | 83.5 | 99.8 |
| west | 2984 | 57.96 |  | 92.7 | 85.2 | 100.0 |

### By house type

| House type | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| independent | 10491 | 74.3 | 64.7 | 93.9 | 93.1 | 0.89 |
| duplex | 428 | 60.43 | 54.9 | 76.4 | 61.2 | 2.52 |
| triplex | 389 | 62.56 | 45.5 | 71.0 | 54.2 | 2.75 |
| stilt | 457 | 63.36 | 48.5 | 60.8 | 86.7 | 2.28 |
| flats_per_floor | 471 | 61.02 | 44.5 | 50.5 | 80.0 | 3.36 |
| twin | 308 | 61.77 | 43.1 | 57.1 | 62.7 | 2.67 |
| apartment | 168 | 53.11 | 52.7 | 58.9 | 73.8 | 4.75 |

### By profile and strength

| Profile | Strength | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|---|
| vastu-common | low | 32 | 86.96 | 12.5 | 75.0 | 53.1 |
| vastu-common | balanced | 887 | 75.6 | 14.5 | 44.6 | 73.6 |
| vastu-common | high | 145 | 76.48 | 10.8 | 57.2 | 62.1 |
| vastu-detailed | balanced | 87 | 78.98 | 5.9 | 59.8 | 66.7 |
| vastu-planwright-priority | balanced | 11561 | 71.58 | 69.0 | 92.5 | 90.9 |

### By plot width and depth (dimension sweep A1 + A2)

| Width band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 1580 | 71.47 | 90.5 | 83.1 | 78.2 |
| 30-39 | 1916 | 75.58 | 81.0 | 94.7 | 93.3 |
| 40-49 | 1976 | 72.97 | 70.0 | 94.0 | 94.8 |
| 50-59 | 1975 | 70.27 | 58.4 | 93.4 | 92.4 |
| 60-69 | 1917 | 68.89 | 57.8 | 93.5 | 91.2 |
| 70-79 | 1876 | 70.66 | 60.8 | 95.2 | 93.7 |
| 80-80 | 194 | 70.83 | 59.4 | 95.9 | 94.3 |

| Depth band (ft) | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % |
|---|---|---|---|---|---|
| 20-29 | 2289 | 69.45 | 62.3 | 90.7 | 87.1 |
| 30-39 | 2900 | 73.39 | 74.9 | 93.9 | 91.8 |
| 40-49 | 2945 | 72.37 | 68.9 | 93.6 | 92.9 |
| 50-59 | 2999 | 70.97 | 68.5 | 92.0 | 91.5 |
| 60-60 | 301 | 70.71 | 68.7 | 92.4 | 90.0 |

### Lift, parking, basement, stilt, multi-floor

| Feature | Plans | Mean score | Entrance exact % | Kitchen exact % | Master exact % | Mean strict breaks |
|---|---|---|---|---|---|---|
| lift on | 603 | 65.33 | 37.9 | 60.7 | 81.3 | 2.33 |
| lift off | 1533 | 58.65 | 50.8 | 63.1 | 63.2 | 2.88 |
| lift auto (null) | 211 | 68.11 | 18.9 | 37.4 | 67.3 | 2.28 |
| parking required | 470 | 63.19 | 45.9 | 62.3 | 81.9 | 2.55 |
| parking optional | 978 | 60.09 | 44.1 | 61.8 | 60.3 | 2.46 |
| no parking | 11266 | 73.41 | 63.9 | 91.8 | 91.9 | 1.08 |
| basement | 96 | 77.19 | 5.2 | 49.0 | 83.3 | 0.99 |
| stilt | 457 | 63.36 | 48.5 | 60.8 | 86.7 | 2.28 |
| multi-floor (≥2 storeys) | 2439 | 60.32 | 44.1 | 60.2 | 69.2 | 2.86 |
| single storey | 10273 | 74.78 | 66.3 | 95.2 | 93.8 | 0.85 |

### Most often missed rules (selected plans; not_met or partly_met)

| Rule | Evaluated | Missed | Missed % |
|---|---|---|---|
| V-BATH | 31770 | 17723 | 55.8 |
| V-ENTRANCE | 15001 | 9672 | 64.5 |
| V-CENTRE | 18375 | 8724 | 47.5 |
| V-DINING | 12983 | 8257 | 63.6 |
| V-LIVING | 13915 | 7420 | 53.3 |
| V-BEDROOM | 18686 | 6593 | 35.3 |
| V-KITCHEN | 13915 | 2172 | 15.6 |
| V-PARKING | 2234 | 1652 | 73.9 |
| V-STAIR | 2476 | 1450 | 58.6 |
| V-MASTER | 13915 | 1270 | 9.1 |
| V-OPENINGS | 71 | 42 | 59.2 |
| V-POOJA | 126 | 21 | 16.7 |
| V-MASS | 107 | 21 | 19.6 |
| V-BRAHMA-OPEN | 152 | 12 | 7.9 |
| V-STUDY | 125 | 10 | 8.0 |

### Where missed anchors actually landed

| Anchor | Status | Actual zone | Plans |
|---|---|---|---|
| main_entrance | compromise | E | 1612 |
| kitchen | compromise | NW | 763 |
| main_entrance | compromise | N | 521 |
| master_bedroom | compromise | W | 475 |
| master_bedroom | not_met | NE | 362 |
| kitchen | not_met | NE | 266 |
| main_entrance | not_met | SE | 240 |
| main_entrance | not_met | NW | 216 |
| master_bedroom | compromise | S | 203 |
| kitchen | not_met | E | 156 |
| master_bedroom | not_met | NW | 139 |
| kitchen | not_met | SW | 97 |
| master_bedroom | not_met | SE | 91 |
| kitchen | not_met | N | 87 |
| master_bedroom | not_met | N | 55 |
| kitchen | not_met | S | 48 |
| kitchen | not_met | W | 38 |
| master_bedroom | not_met | SW | 31 |
| master_bedroom | not_met | E | 30 |
| kitchen | not_met | C | 8 |

### Probe evidence (root-cause classification of sampled anchor misses)

40 single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every two-band / two-column ground-floor arrangement): A?: 14, B: 11, E: 1, H: 14.

---

## Analysis

> Written from the computed tables above (100% of the registry) and the 40 root-cause probes in
> `evidence/vastu_probes.jsonl` (workbook sheet *Vastu Probe Evidence*). Every number below comes from those
> files. Where a statement is an inference rather than a measurement, it says so.

### 1. Executive summary

- **Overall:** 12,712 selected plans were graded with Vastu on. The engine's official score averages **72.0**
  (median 71.2). On the selected plans, **81.6%** of the anchors that *could* be met exactly were met exactly.
  - Kitchen in the south-east: exact on **88.5%** of plans.
  - Master bedroom in the south-west: exact on **89.1%**.
  - North-east entrance: exact on **61.4%** of plans where it was reachable.
- **Road facing matters more than plot size.**
  - North- and east-facing plots average **83–84**; south- and west-facing plots average **58–60**.
  - On south- and west-facing single-road plots the engine marks the north-east entrance **infeasible**
    (99.8% and 100%). The main door must open from the road, and a south or west road does not touch the
    north-east.
  - This is a genuine geometric limit (category A). The engine reports it correctly as *infeasible*, not as an
    ordinary miss.
- **The largest recoverable gap is the entrance on east- and north-facing plots.**
  - East-facing plots reach an exact north-east door on only **45.3%** of plans, north-facing on 77.9%.
  - 1,612 plans put the door in the east zone and 521 in the north zone, each recorded as a *compromise*.
  - The probes show that on several of these plots a valid plan with all three anchors exact **exists, but the
    engine's search never builds it** (category B, section 8).
- **Most often missed non-anchor rules:** V-PARKING 73.9%, V-ENTRANCE 64.5% (mostly the infeasible south and west
  cases), V-DINING 63.6%, V-BATH 55.8%, V-LIVING 53.3%, V-CENTRE (Brahmasthan) 47.5%.
- **House types:**
  - **Best:** independent homes, 74.3 average.
  - **Weakest:** apartments 53.1, duplex 60.4, flats per floor 61.0, twin 61.8, triplex 62.6, stilt 63.4.
  - **Profile effect:** most non-independent cases used the API's default profile, `vastu-common`. It measures the
    anchors but does **not** use them to rank plans. Under `vastu-common` balanced the kitchen is exact on only
    44.6% of plans, against 92.5% under `vastu-planwright-priority`. So much of the multi-floor gap comes from the
    profile, not the search.
- **Lift and parking:** neither shows a systematic Vastu loss of its own. The differences in the table are mostly
  explained by which house types and profiles carried each feature (section 7).
- **Multi-floor planning:** multi-floor plans average **60.3**, single-storey **74.8**. The gap has three causes:
  - the profile effect above;
  - the stair core, which takes a corner bay on every floor;
  - frames per dwelling for twins and flats, which split the corner zones between homes.

### 2. Vastu performance by plot size

- **Narrow plots, 20–29 ft wide:**
  - **Best** entrance rate, 90.5%: on a short frontage the door almost always falls in the north-east third.
  - **Weakest** kitchen (83.1%) and master (78.2%) rates: with two or three rooms across, the stair, the wet core
    and the master compete for the same south and south-west corners.
- **Width bottleneck for the entrance:**
  - The entrance exact rate falls steadily with width: 81.0% at 30–39 ft, 70.0% at 40–49 ft, then **about 58%** at
    50–69 ft.
  - Kitchen and master stay at 92–96% on those widths. So larger plots still miss easy entrance opportunities.
  - Probes on 42×50, 56×49 and 62×44 ft east-facing plots found a valid all-exact plan that the normal search had
    not built (section 8).
- **Depth bottleneck:** only shallow plots, 20–29 ft deep, are clearly weaker: score 69.5, entrance 62.3%, master
  87.1%. Depths of 30 ft and more sit between 71 and 73.
- **Small plots with anchor conflicts:**
  - Every facing's smallest plot with a plan in the A1 sweep is 20×30 ft.
  - Below about 800 sq ft only 63.6% of A1 cases fit a 2BHK at all.
  - On those that fit, the master is often pushed to the north-west or north-east (the master is in the north-east
    on 362 plans overall, the worst possible zone for it).
- The heat-map sheet (*Plot Dimension Heatmap*) shows all 2,501 plots individually. A plot with no executed case
  is shown as NOT RUN, never as 0; in the final run every plot has results.

### 3. Entrance analysis

- **Selected plans:**

  | Status | Plans | Detail |
  |---|---:|---|
  | Exact north-east | 4,121 | |
  | Compromise | 2,133 | door in E 1,612, in N 521 |
  | Not met | 461 | SE 240, NW 216 |
  | Infeasible | 5,997 | |

- **Reachability:** *infeasible* means the road does not touch the north-east target: all south- and west-facing
  single-road plots. These are not counted as misses. On north- and east-facing plots the engine's own reason
  usually says the target is *reachable* ("the north-east target is reachable (east wall, … mm from its south
  end), but the door stands in the east").
- **Pada and zone are kept apart.** A door in a good pada on the east wall is still a *compromise* under the active
  profile, because the pada does not change its zone. The *Critical Anchor Analysis* sheet carries pada and
  good-pada in their own columns.
- **Reachable but not selected – the probe evidence:**
  - Six of the 40 probed misses are entrance misses on north- or east-facing plots: 29×30 N, 30×27 E, 33×24 N,
    42×50 E, 56×49 E and 62×44 E. On each of them the full two-band / two-column arrangement search found a valid
    plan with **all three anchors exact**.
  - None of the engine's own options had that plan:
    - not the 4 shown;
    - not the 30 kept before ranking;
    - not the 4× wider search.
  - So the door position was physically achievable, and the plan was never generated (**category B**). Pruning or
    ranking did not discard it (not D or E).
- **Door placement:** the door is placed on the entry room's road wall. The entry room is set by the topology, not
  by the anchor. When the topology puts the living room in the middle or south of the east front, no door position
  on that room's wall reaches the north-east band.

### 4. Kitchen analysis

- **South-east exact:** 88.5% of selected plans (92.5% under planwright-priority).
- **North-west alternative:** 763 plans land there. The profile accepts it as a *compromise*.
- **Real misses:** 702, landing in NE (266), E (156), SW (97) and N (87). These are concentrated in non-independent
  house types under `vastu-common`, which does not rank by anchors.
- **Probe example:** the 40×60 ft north-facing open-kitchen case under `vastu-common` chose a plan with only the
  master exact. The arrangement search found an all-exact plan on the same plot. The probe records this as B; the
  profile's ranking is the likely contributor (see recommendation 2).
- **Open kitchens:** these are graded on the cooking counter's zone, which the anchor records separately.
- **Placement conflicts:** the kitchen shares the south-east with the stair core on narrow plots and with the
  parking bay on east-facing plots with a drive. This explains the lower kitchen rate on narrow plots (83.1%) and
  on stilt houses (60.8%).

### 5. Master bedroom analysis

- **South-west exact:** 89.1% overall (90.9% under planwright-priority).
- **Compromises:** W (475) and S (203), both adjacent zones.
- **Real misses:** 709. The most frequent is the **north-east (362 plans)**, the zone Vastu most wants to avoid for
  the master. The next are NW (139) and SE (91).
- **Room size:** the master needs a wide, master-class bedroom plus its attached bath. On a 20–29 ft frontage the
  south-west corner often has to host the stair or the kitchen instead (master exact 78.2% at that width).
- **South- and west-facing probes:**
  - **Category B** on four probes (30×33 W, 32×54 W, 60×22 S, and 30×40 S with a second road): an arrangement
    with the master exact existed but was never built.
  - **Category H** on others (for example 21×33 W and 25×32 S): the best arrangement also missed the master.
- **Duplex and triplex:** master exact is low (61.2% and 54.2%). The master often goes upstairs, where the stair
  core takes the same corner on every floor.

### 6. Multi-floor and multi-dwelling analysis

The evaluator's frames, as recorded in the data:

- **Independent, duplex, triplex and stilt houses:**
  - One building frame.
  - Upper-floor rooms are graded on their own floors; each rule row carries its floor.
  - The entrance anchor is the ground-floor main door. On a stilt house this is the stair entrance on the stilt
    floor.
- **Twin houses:**
  - Each home is graded in **its own frame**, with its own entrance and anchors (the overview's `frames` = 2).
  - A twin home is the left or right half of the plot, so one of the two homes never contains the plot's
    south-west or north-east.
  - Kitchen exact is 57.1% and master exact 62.7%.
- **Flats per floor and apartments:**
  - Each flat is graded in its own frame. Apartment flats are drawn once per slot, and the typical floor repeats.
  - Flats per floor: kitchen 50.5%. Apartments: score 53.1 with 4.75 strict breaks per plan.

**Evaluated in the right frame:** yes. Vastu is evaluated against each dwelling's own frame, not the building
footprint, for twins, flats per floor and apartments. The lower scores are mainly a **geometric consequence of
splitting the plot**: directional targets fall outside each dwelling's strip. The `vastu-common` default, which does
not rank by anchors, makes them worse.

### 7. Lift and parking impact

| Feature | Plans | Mean score | Kitchen exact % | Master exact % |
|---|---:|---:|---:|---:|
| Lift on | 603 | 65.3 | 60.7 | 81.3 |
| Lift off | 1,533 | 58.7 | 63.1 | 63.2 |
| Lift auto | 211 | 68.1 | 37.4 | 67.3 |
| Parking required | 470 | 63.2 | 62.3 | 81.9 |
| Parking optional | 978 | 60.1 | 61.8 | 60.3 |
| No parking | 11,266 | 73.4 | 91.8 | 91.9 |
| Basement | 96 | 77.2 | 49.0 | 83.3 |
| Stilt | 457 | 63.4 | 60.8 | 86.7 |

- **The lift does not lower Vastu.** The lift-off group is dominated by flats per floor, twins and apartments under
  `vastu-common`. Within comparable house types the difference is small.
  - The lift core takes one bay beside the stair.
  - No probed miss was caused by the lift.
- **Parking does not make Vastu worse either.** Plans with required parking score higher than plans where parking
  is optional. A fixed bay against the road lets the rest of the floor arrange in zones.
  - The parking rule itself is the most missed rule (V-PARKING 73.9%). The bay goes where the road and the drive
    allow, which is rarely the Vastu-preferred north-west or south-east.
- **Basement:** the entrance is exact on only 5.2% of basement plans. The high overall score is not from the
  entrance:
  - The ground-level variants move the home one storey up.
  - The main door then sits at the stair entrance on the parking floor, which the topology places away from the
    north-east. This is an inference from the anchor rows; no basement case was probed.
- **Stilt:** the master is exact on 86.7% of plans, since bedrooms go upstairs, free of the parking. The kitchen is
  exact on 60.8%, partly because it goes up above the bay, and partly the profile effect.

### 8. Root-cause analysis

**Probe method:** 40 selected plans that missed an anchor were re-searched four ways (`coverage_investigate vastu`):

1. the 4 options shown;
2. the 30 options kept before ranking;
3. a 4× wider search;
4. every two-band / two-column arrangement of the ground floor, solved with the engine's own sizing (`planning/ceiling.py`).

| Category | Probes | Meaning | Evidence |
|---|---:|---|---|
| A | 0 directly; 5,997 entrances by the engine | Physically impossible | south/west road: the NE entrance is `infeasible` on 99.8–100% of S/W plots |
| A? | 14 | Not provable either way | the arrangement search returned no solvable arrangement for these programs (for example 28×24 E: 1,859 structurally valid arrangements, 0 solved). The probe cannot show a better plan exists |
| **B** | **11** | **Possible but not discovered** | the arrangement search found more exact anchors (all three on north- and east-facing plots: 29×30 N, 30×27 E, 33×24 N, 42×50 E, 56×49 E, 62×44 E). The shown, kept and 4× wider pools never contained it |
| C | 0 | Discovered but rejected by the solver | none observed |
| D | 0 | Discarded during pre-ranking | the kept pool of 30 never beat the shown 4 |
| **E** | **1** | **Retained but not selected** | 30×60 S, `vastu-detailed`: a shown option had 2 exact anchors, the selected one had 0 |
| F | – | Rule interpretation or measurement | the `vastu-common` default does not rank by anchors (profile choice, sections 1 and 4) |
| G | 0 | False infeasibility | every `infeasible` entrance was on a road side that does not touch the NE |
| **H** | **14** | **Genuine conflict** | the best arrangement matched the selected plan (for example 23×38 S, 21×33 W, 20×58 E) |

**Conclusion:** missed anchors come from **what the topology enumeration generates** (B), not from retention,
search budget or ranking. The kept pool and the 4× wider search never improved on the four options shown. The
single ranking case (E) is under `vastu-detailed`.

Other patterns:

| Pattern | Evidence | Category |
|---|---|---|
| Twin, flat and apartment kitchen/master off-target | per-dwelling frames; a dwelling's strip excludes the corner zone | **H** plus profile choice (F) |
| Multi-floor kitchen anchor about 60% | `vastu-common` does not rank by anchors (`selection.anchor_tier`) | **F** (profile) |
| Narrow plots: master or kitchen off-corner | stair and wet core compete for the S/SW corners at 20–29 ft; several narrow probes are H | **H** |

### 9. Improvement recommendations

1. **Anchor-aware topology enumeration** (`planning/topology.py`, `planning/zone_assign.py`).
   - **Now:** the entry room and the corner rooms come from enumerated topologies ranked by area fit. The
     north-east door depends on the entry room happening to touch the north-east band.
   - **Change:** when the north-east band is on the road side, seed at least one topology family per anchor
     combination: entry room touching the NE band, kitchen in the SE corner, master in the SW corner. Keep these
     families through the early stop.
   - **Risk:** more topologies per floor; possible runtime growth on multi-floor plans.
   - **Tests:** the 11 category-B probe plots must reach the arrangement search's exact count, and the existing
     scenario matrix must not regress.
   - **Benefit:** the entrance exact rate on east-facing plots from 45% towards the north-facing 78%, and on 50–69 ft
     widths from about 58% towards 70% or more.
2. **One default Vastu profile** (`services/requirements.py`).
   - **Now:** API briefs default to `vastu-common`, which does not rank by anchors. The web form defaults to
     planwright-priority.
   - **Change:** use the same default in both, or make `vastu-common` use the anchor tier as a tie-breaker.
   - **Risk:** changes the ranking for existing API users.
   - **Tests:** the B-tier multi-floor rows under both profiles.
   - **Benefit:** the kitchen anchor on multi-floor plans from about 60% towards 90%.
3. **Door placement inside the entry room's road wall** (`planning/openings.py`, `rules/anchors.py`).
   - **Change:** when the entry room's road wall intersects the NE band, slide the door into it before falling back
     to the best pada.
   - **Risk:** clashes with the stair landing or furniture; keep the clearance checks.
   - **Benefit:** converts some E/N compromises to exact without new topologies. It cannot help the B cases, where
     the entry room does not touch the band.
4. **Ranking under `vastu-detailed`** (`planning/selection.py`).
   - **Change:** apply the anchor tier before the weighted score in this profile too. This is the probe's single
     category-E case, where a shown option with 2 exact anchors lost to one with 0.
   - **Tests:** 30×60 S detailed.
5. **Per-dwelling infeasible zones** (`rules/anchors.py`).
   - **Change:** for twins and flats, mark a corner target that lies outside the dwelling's own frame as
     *infeasible* (as the entrance already is), so the score reflects what each dwelling can achieve.
   - **Tests:** twin rule rows show `infeasible` instead of `not_met` for out-of-frame corners.
6. **Diagnostics** (`planning/generator.py` stats).
   - **Change:** record whether an exact-anchor topology was enumerated, pruned, sized or ranked out. The campaign
     had to rebuild this with a separate arrangement search.

Do **not** simply raise timeouts or candidate limits. The 4× wider search and the kept pool of 30 never found a
better anchor result in any probe.

### 10. Prioritised action plan

| Priority | Item | Acceptance criterion |
|---|---|---|
| Critical | F-001 twin job INTERNAL_ERROR | **done** (`1dd6f15`): a twin of different homes completes as a job; regression test |
| High | Anchor-aware topology seeding (rec. 1) | the 11 B probes reach the arrangement search's exact count; east-facing A1 entrance exact ≥ 70%; P95 runtime +≤ 15% |
| High | One default profile (rec. 2) | B-tier multi-floor kitchen exact ≥ 85% under the default |
| Medium | NE door slide within the entry wall (rec. 3) | the E/N compromise count drops with no new door clearance failures |
| Medium | Anchor tier in `vastu-detailed` (rec. 4) | the 30×60 S probe selects a 2-exact option |
| Medium | Per-dwelling infeasible zones (rec. 5) | twin and flat rule rows show `infeasible` for corners outside the frame |
| Low | Anchor diagnostics (rec. 6) | each anchor miss records enumerated / pruned / ranked-out evidence |

