# Campaign v5: investigation notes

Engine `a52ab05` (PR #19, facing-aware entrance rule F-028, on top of PRs #15–#18) against campaign v4 (engine
`5d14728`). All 14,319 cases ran; the comparison is `COMPARISON_WITH_PREVIOUS_CAMPAIGN.md`.

## How much of the gain is regrading

- **South and west roads:** mean Vastu 62.5 -> 78.3 (south) and 59.5 -> 76.6 (west); the main door exact on 89.5% and
  94.3% of plans, against 0% before (only the north-east counted, and these roads cannot reach it). This is
  almost entirely the new grade: the doors were already where the new table approves (the planner aimed at the old
  table's good padas).
- **North and east roads:** 86.2 -> 88.8 and 90.8 -> 91.0. Small, because these doors could already be exact.
- 5,648 selected plans' main doors went from not exact to exact; 268 went the other way (below).

## Main doors exact before and not now (268)

The new north and east tables approve padas 3–5; the corner padas 1–2 (in the north-east zone) are now a fallback. Most
of the 268 are such corner doors, the same position graded lower:

| Building | Road | Door now | Cases |
|---|---|---|---:|
| Flats per floor | east | pada 2, NE | 58 |
| Stilt | east | pada 2, NE | 44 |
| Stilt | north | pada 2, NE | 37 |
| Independent | east | pada 7, SE | 36 |
| Flats per floor | north | pada 2, NE | 22 |
| Twin | north | pada 2, NE | 13 |
| Others | | | 58 |

- The shared-staircase buildings (flats per floor, stilt) put the common entrance at the corner, so they drop most:
  main door exact 54% -> 24% (flats per floor) and 45% -> 23% (stilt).
- The 36 east-road houses with the door now at pada 7 (39 with the other cases) are a different trade: the old corner
  door (pada 1) and pada 7 are both a fallback now, and the plans chosen keep the kitchen and the master bedroom
  exact instead (exact anchors 2 -> 2 in 30 of 39). Mean Vastu 78.7 -> 78.3.

## Vastu drops of 5 points or more (464)

- 395 of 464 are on north or east roads. By building: independent 150, stilt 137, flats per floor 93, twin 38.
- **Door grade:** in 153 the door's V-ENTRANCE outcome got stricter (met -> partly met or not met), mostly the
  corner doors above. Mean drop 12.8 points.
- **Layout:** the other 311 come from different layouts. This comparison cannot split them between PRs #15–#18 and
  F-028 (v4 measured code from before all of them).

## The 6 cases that lost their plan

Each was run alone on the PR #18 code (`113c4ec`, just before F-028): `lost6_on_pr18_code.jsonl`.

| Case | PR #18 code | This code | Cause |
|---|---|---|---|
| 52x20 N duplex | no plan | no plan | before F-028 |
| 67x20 W triplex | no plan | no plan | before F-028 |
| 66x24 S triplex | timeout | timeout (the run's only one) | before F-028 |
| 75x22 E two-storey house | timeout | no plan | before F-028 |
| 65x21 N single-storey 2BHK | plan, 86.9 | no plan | F-028 (F-030) |
| 42x23 E flats on each floor | plan, 64.1 | no plan | F-028 (F-030) |

On the 65 x 21 ft house none of the 660 layouts the search reaches fits (592 rejected by the solver): the new grade
changes the pre-ranking's order, and the layout the old order reached is no longer among them (the same mechanism as
F-029).

## Runtime

Typical plan 7.6 -> 9.5 s, slowest 5% 48.2 -> 54.6 s, total CPU 52.2 -> 61.7 h. Corner plots plan both roads, and
PRs #15–#18 added searches on wide plots.
