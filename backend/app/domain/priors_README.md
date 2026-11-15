# priors.json: room-size and door statistics of real homes

`priors.json` holds **aggregate statistics only** (percentiles and probabilities per band of homes) computed from the
ResPlan dataset. It contains no plan, no polygon, no plan identifier and nothing a plan could be rebuilt from.

## Source and credit

- ResPlan: a dataset of about 17 000 residential unit plans (room polygons, doors, windows, walls) recovered by
  computer vision from public real-estate listing renderings. https://github.com/m-agour/ResPlan
  (code under MIT; data licence below). Please credit the ResPlan authors wherever these numbers are shown.
- The statistics were extracted once, on 2026-11-15, from the dataset's `ResPlan.pkl`.

## Licence note (open question for the owner of this project)

The dataset's two licence statements disagree:

- its `LICENSE` file grants the **data** under **CC BY 4.0** (and says the spatial arrangement of a building is a fact,
  for which no licence is asserted);
- the Kaggle metadata (`croissant.json`) says **CC BY-NC-SA 4.0** (non-commercial, share-alike).

The plans were scraped from real-estate listings and the maintainers run a takedown process (`TAKEDOWN.md`).
This repository therefore commits only derived aggregates (medians, percentiles, probabilities over thousands of
plans) and no plan-level data. Whether aggregates of this kind may be used in a commercial product under the stricter
reading (CC BY-NC-SA 4.0) is a legal question that this note does not settle: **decide before commercial use**. If the answer is no,
remove `priors.json` together with the code that reads it (`domain/priors.py`, the `realism` score, the ranking prior).

## Method

1. The pickle was read without ever calling `pickle.load` on it directly: its opcodes were listed first (only
   `numpy.dtype`, `numpy.core.multiarray.scalar` and `shapely.io.from_wkb` are referenced) and it was then loaded with a
   restricted unpickler that allows only those three globals, in an isolated interpreter with no repository code.
2. Plans listed under `augmented` in `split.json` (rotated copies) were skipped; near-duplicates (same unit area to 2 m2
   and the same rounded room-area vector) were skipped.
3. **Units**: coordinates are pixels (a 256 px canvas), `area` is in m2 and `inner.area` in px2. A per-plan scale
   `sqrt(area / inner.area)` (median 0.055 m per px) converts every length; it puts the wall depth at a median of 0.23 m,
   a normal wall, which confirms it. Plans with a scale outside 0.02 to 0.12 m/px or an area outside 15 to 400 m2 were skipped.
4. Per room polygon (types `living`, `bedroom`, `bathroom`, `kitchen`, `balcony`, `storage`, `stair`; parts under
   0.5 m2 ignored): area, short and long side of the minimum rotated rectangle, rectangle test (area / rectangle area
   >= 0.95). ResPlan's `living` class also holds the dining space and the circulation (and has no dining, lounge,
   study, pooja or utility class).
5. Door graph, re-implemented from the dataset's `plan_to_graph`: a door joins the two rooms it touches (the rooms with
   the longest contact when it sits in a corner); `open` = rooms with a wall-free shared boundary (open kitchen,
   archway); `wall` = rooms sharing at least 0.6 m of wall; `front_door_to` = rooms the front door touches.
6. Homes are grouped by number of bedrooms (1, 2, 3, 4+) and unit area (<50, 50-80, 80-120, >120 m2). Bands with fewer
   than 200 homes are dropped; `<n>bhk|all` bands (every area) and `all` serve as fallbacks.

## Contents (per band)

- `n`: homes in the band.
- `rooms.<type>`: `area` [P10, P50, P90] m2, `short` [P10, P50] m (short side of the minimum rotated rectangle),
  `aspect` [P50, P90], `share` [P50] of all room area, `core_share` [P10, P50, P90] among living, bedroom, bathroom
  and kitchen only, `present` (share of homes with the room), `count_mean`, `rect_frac` (share of rooms that are rectangles).
- `door_prob`, `open_prob`, `wall_prob`: share of homes with a door / an opening / a shared wall between a room of
  each type pair (`"bathroom|bedroom"`, types sorted); pairs under 1 % are left out.
- `front_door_to`: share of homes whose front door touches a room of that type.
- `room_door_prob`: for bathrooms and kitchens, the share of those rooms that have a door or opening to a room of each type.

## Limits (read before using the numbers)

- The homes are mostly larger and more generous than typical Indian plot-based houses (median 2BHK about 100 m2, 3BHK
  about 120 m2); the numbers describe what real listings show, not a design standard.
- ResPlan has no orientation (its augmented split is rotated copies), so nothing about Vastu is learnt from it.
- The files are only a prior: `domain/catalog.py` minimums (building-code style limits) never change because of them.

Uses in the code: `scripts/compare_priors.py` (catalogue against the data), `planning/prerank.py` (`adjacency_prior`,
a tie-breaker in the arrangement ranking, `generator.ADJ_RANK`), `planning/scoring.py` (`realism` component, switched
off by default: `REALISM_WEIGHT = 0.0`, because at 0.05 it changed which plan comes first on some briefs), `domain/priors.py` (loader).
