# Vastu by road facing – before and after the upgrade

**Data:** the 160 single-storey plots of the frozen benchmark cohort, 40 per facing, drawn from the 2,501-plot sweep.
- **Before:** commit `9252bae`, file `evidence/benchmark_before.jsonl`.
- **After:** the upgrade branch, file `evidence/benchmark_after.jsonl`.
- **Same for both runs:** the same inputs, the same machine and one worker per case.
- **How the numbers were computed:** by `evidence/compare_benchmark.py` and the per-facing counts below, from the
  JSONL files. None were typed by hand.

## 1. Summary

| Facing | Mean Vastu before → after | Exact anchors per plan | NE entrance exact | SE kitchen exact | SW master exact |
|---|---|---|---|---|---|
| North | 86.7 → 88.0 | 2.77 → 2.85 | 85 % → 90 % | 98 % → 98 % | 95 % → 98 % |
| East | 88.8 → **94.9** | 2.55 → **2.98** | **57 % → 100 %** | 98 % → 98 % | 100 % → 100 % |
| South | 63.3 → 63.5 | 1.90 → 1.90 | 0 % → 0 % (unreachable) | 95 % → 95 % | 95 % → 95 % |
| West | 62.0 → 61.8 | 1.93 → 1.98 | 0 % → 0 % (unreachable) | 98 % → 98 % | 95 % → 100 % |

Every plan before and after passed the independent validator. No case lost an exact anchor, and 27 gained one or more.

## 2. North- and east-facing plots (NE reachable)

The north-east corner touches the road, so a road door in the NE zone is physically possible.

**East-facing was the biggest gap.** Before the upgrade, 17 of 40 doors landed in the east zone, beside the NE corner
but not in it. The cause: the usual slicing trees put the living room along the east road, but not in its northern
third. The anchor-aware family (`planning/anchor_family.py`) builds arrangements with the entrance room in the NE corner
from the start, and the default profile ranks by the anchors. All 40 east-facing plots now get an exact NE door.

**North-facing:** exact NE doors rose from 34 to 36 of 40. The 4 that remain are in the north zone with a good pada.
They are graded "compromise".

| Facing | Door zones before | Door zones after |
|---|---|---|
| North | NE 34, N 6 | NE 36, N 4 |
| East | NE 23, E 17 | NE 40 |

## 3. South- and west-facing plots (NE unreachable)

With one road on the south or west, no road door can be in the north-east. The engine never reports one as exact,
before or after: all 80 entrances are `infeasible`.

What changed is how the best available door is graded and explained (Phase 2):
- **Frontage fallback.** An unreachable entrance is graded by its pada on the road side:
  - `frontage_preferred`: a good pada, in a zone the profile does not avoid;
  - `frontage_acceptable`: neither good nor avoided;
  - `frontage_poor`: an avoided zone.
- **Deviation cost.** This grade is added to the entrance's anchor deviation cost (0, 0.25 or 0.5). Ranking therefore
  prefers a better road-side door without pretending it is a NE door.
- **Internal threshold.** When the door opens into a foyer, lobby or passage, the room it leads to is reported as an
  internal threshold, with that room's zone. The report states that it is "never counted as the main entrance".

| Facing | Doors on a good pada before → after | Door zones before → after |
|---|---|---|
| South | 40 → 40 of 40 | S 40 → S 40 |
| West | 28 → **34** of 40 | W 31, NW 9 → W 36, NW 4 |

South-facing plots already had a good-pada door every time. On west-facing plots, six more doors now sit on a good pada
instead of the north-west corner.

**What this does not change:** on south and west plots the entrance anchor stays infeasible. The mean Vastu score stays
about 25 points below north and east. That gap is a property of the plot, not a search failure. Raising it would mean
counting an impossible NE door as met, which this upgrade does not do.

## 4. Kitchen and master bedroom

Both were already exact on 95–100 % of single-storey plots, and stayed there:
- the SW master bedroom improved on north- and west-facing plots (95 → 98 % and 95 → 100 %);
- the SE kitchen did not change on any facing.

## 5. Multi-unit homes

**Twins.** Each home's door is now graded in that home's own frame (F-007). On a 50×40 ft plot:
- **East road:** the old single building entrance was a compromise; both homes' own doors are exact NE.
- **North road:** 6 of 6 anchors are met.
- **South road:** 1 of 6 (F-012, open). The anchor-aware family does not yet plan each half in its own frame.

**Flats off a common lobby.** A flat's door is reported as `infeasible` (not a road entrance) and is not counted.

## 6. Limits of this analysis

- The cohort is 160 single-storey plots, not the full 2,501-plot sweep. The full sweep was not rerun on the upgrade
  branch; see `BENCHMARK_REPORT.md`.
- Multi-storey plans were not changed by the anchor family (F-013 narrowed it to one storey). Their facing pattern is
  the campaign's.
- These are concept layouts. Vastu is a configurable preference, not a guarantee, and every plan still needs
  professional review.
