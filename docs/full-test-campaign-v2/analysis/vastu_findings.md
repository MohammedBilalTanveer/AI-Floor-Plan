## Analysis

> Written from the computed tables above, the case-by-case comparison with the previous campaign
> (`COMPARISON_WITH_PREVIOUS_CAMPAIGN.md`) and the side-walkway sample (`evidence/side_path_probe.jsonl`). Where a
> statement is an inference rather than a measurement, it says so.

### 1. What changed since the previous campaign

- **Main entrance.** The north-east door is now exact on **82.5%** of plans where it is reachable, up from 61.4%. The
  gain is almost entirely on east- and north-facing single-storey houses: independent houses went from 64.7% to
  **91.1%**. This comes from the anchor-aware search and the default Planwright priority profile.
- **Same case, before and after.** 12,713 cases had a Vastu-scored plan in both campaigns. The mean went from
  72.0 to **74.5**: 4,168 scored higher, 718 lower and 7,827 the same. Only 67 dropped by 5 points or more; the
  largest drops are listed in the comparison report, and their cause has not been investigated yet.
- **Twin houses** gained the most per case: +9.1 points on average. The kitchen in the south-east went from 66% to
  78% exact, and the master bedroom in the south-west from 71% to 81%, because each home is now planned and judged in
  its own Vastu frame (F-012).
- **Apartments, duplexes, triplexes, stilt houses and flats per floor** are essentially unchanged per case (within
  ±0.2 points). Their group averages moved only because 195 more cases now get a plan. For example, 49 more apartment
  buildings now plan, mostly on tight plates where scores are lower.

### 2. South- and west-facing plots

- In the campaign registry the walkway option stays at its default (off). With a south or west road, the north-east
  is not on the road, so the engine correctly marks the north-east door **infeasible** (99.8% and 100%). These plots
  average 58–60, against 85–90 for north- and east-facing plots.
- **The side walkway (F-016) closes most of this gap when the user turns it on.** The test sample took 132
  south- and west-facing single-storey plots from the dimension sweep and ran them again with the walkway on:
  - The north-east door went from infeasible on all 120 plans to **exact on 102**.
  - The mean official score went from **61.2 to 87.5**. 102 plans improved and none got worse.
  - 99 plans moved from PARTIAL to PASS, and 3 plots that had no plan now get one.
  - The cost is time: the median goes from 5.7 s to 12.5 s per plan, because the walkway layout is searched as well.
  - The 18 plans without an exact door are all on 20 ft frontages or 20 ft depths. There, the walkway would leave the
    house too narrow, so the engine keeps the road door.
- **Recommendation (not made):** offer the walkway in the results when a south or west plot misses the north-east
  door, instead of only in the preferences step. Switching it on by default is not recommended: it narrows the house
  by the walkway's width, which is the owner's choice.

### 3. Where Vastu is still weak

- **Kitchen in the south-east on multi-storey buildings.** The rate is unchanged: about 57–61% exact on G+1 and G+2,
  against 96% on single-storey houses. The cause is still the one measured for F-017: the layouts found for the upper
  and pinned floors have no south-east kitchen option at all. Planning the kitchen first on those floors remains the
  recommended fix.
- **Flats per floor and apartments.** The kitchen is exact on about 43–53% of plans. Each flat is judged in its own
  frame, and a flat's kitchen competes with the shared core for the same corner.
- **Lift and parking.** Plans with a lift or with parking average 61–65, against 75–76 without. Both take ground-floor
  space toward the road, which on east and north plots is where the north-east door and the south-east kitchen sit.
  Compared case by case, plans with a lift gained only +0.2 points and plans with parking +0.4 points between the
  two campaigns, against +2.6 without them, although the search improved for all of them. This points to a geometric
  conflict (category H) rather than a search miss (inferred, not proved per case).
