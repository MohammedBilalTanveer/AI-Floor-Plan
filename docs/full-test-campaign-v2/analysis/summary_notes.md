## Compared with the previous campaign

The previous campaign, `FTC-2026-12-18`, ran on engine `de8359a`. Its results are in `docs/full-test-campaign/`. This
campaign used the same registry of 14,319 cases, the same harness and the same local setup (rules provider, in-memory
auth, no database, no network). It ran on engine `30d3682` (branch `product-fixes-2`). Every case ran in both
campaigns. The full case-by-case comparison is in `COMPARISON_WITH_PREVIOUS_CAMPAIGN.md`.

| Measure (all 14,319 cases) | Before | After |
|---|---:|---:|
| Valid plans (PASS + PARTIAL) | 12,817 | 13,012 (+195; none lost) |
| PASS (every target met) | 3,138 | 4,825 |
| Unexpected outcomes (FAIL + ERROR + TIMEOUT) | 56 | 9 |
| Mean official Vastu score | 72.0 | 74.1 |
| North-east main door, exact where reachable | 61.4% | 82.5% |
| P50 / P95 time per valid plan | 4.4 s / 34.3 s | 6.0 s / 28.6 s |
| Total CPU time | 40.1 h | 36.6 h |

## Harness corrections made during this campaign

Seven cases failed because of mistakes in the test harness, not in the engine. Each was proved wrong against the
engine's own documented rule, corrected, and its case re-run:

| Cases | Harness mistake | Correction |
|---|---|---|
| 3 × `B-LP-P-50x40-N-TWN-G+1-L1-…` | `lift_alignment` grouped lifts by the floor-prefixed id. A twin's two homes, each with its own lift (`a_f0_lift1`, `b_f0_lift1`), were compared with each other | Lifts are grouped per home across floors (`coverage_metrics.py`). All three now PARTIAL |
| 2 × `B-TWINU-…-share60` | The expected outcome assumed an even split. Home B has 40% of the frontage, so 14 or 16 ft, below `MIN_TWIN_HOME_WIDTH_MM` (16.4 ft) | The expectation uses each home's own share. Now EXPECTED_INVALID with the engine's message |
| `B-SETBK-…-leaves-narrow` | The expected outcome read the named setback preset (5 ft sides), not the patched brief (9 ft sides). That brief leaves a 12 ft footprint, below `MIN_FOOTPRINT_SIDE_MM` (13.1 ft) | The expectation reads the brief's setbacks. Now EXPECTED_INVALID |
| `B-INTER-…-master+att` | The brief asked for two storeys but listed rooms only for the ground floor, so the engine rightly asked "Which rooms do you want on the First Floor?" | The brief now lists the first floor. Now PARTIAL |

The harness also accepts a main door on a recorded side walkway (`Entrance.via == "side_path"`, F-016). No registry
case asks for the walkway, so no campaign result changed. Only the side-walkway sample uses it.

## Open engine gaps (9 cases, all failing in the previous campaign too)

| Cases | What happens | Category |
|---|---|---|
| `B-PARK-P-80x25-N-STL-G+1-L1-PK10/PK11-…` (2) | Stilt G+1 with a lift on an 80 × 25 ft plot: no first-floor arrangement fits the kitchen with the lift core | Wide, shallow plot with a lift (F-004 family) |
| `A2-DIMX-…-STL-G+2-L1-PK11-…` at 62×23, 69×23, 76×23 (3) and 73×28 (TIMEOUT) | Stilt G+2 with a lift on a plot 23–28 ft deep: the first floor finds no arrangement, or the search reaches the 300 s deadline | Same family |
| `A2-DIMX-P-80x24-N-TRI-G+2-…` | Triplex on an 80 × 24 ft plot: no ground-floor arrangement holds the master bedroom with the staircase | Same family |
| `B-TWINU-P-60x50-W-TWN-G+1-…-g1-diff` | Twin with different two-storey homes on a west road: home A's 30 ft share finds no ground floor | Twin of different homes, multi-storey |
| `B-BSMT-P-30x50-N-IND-G-L0-PK10-BBP-…` | Parking basement under a single-storey house: the fixed basement parking does not fit with the ramp and stair | Basement parking |

Every one returns an explained "no plan" (the reason is in the table). None crashes, and none returns an invalid plan.
