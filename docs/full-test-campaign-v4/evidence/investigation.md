# Campaign v4: investigation notes

Engine `5d14728` (PR #14, branch `product-fixes-13`) against campaign v3 (engine `a85bea7`). Between the two: PRs #9-#13
(wide, shallow plots F-021, hall trims F-023, machine-speed clock F-025, store trims F-022, F-024) and the F-017 change
in PR #14.

## The 12 largest Vastu drops: which change caused them

Each case was run again on `e278842` (main before PR #14) and on `5d14728`, same machine, 2 at a time
(`drops_top12_pre_f017.jsonl`, `drops_top12_now.jsonl`).

| Case | v3 | before PR #14 | PR #14 |
|---|---:|---:|---:|
| A2 73x30 W independent G+1 | 57.9 | 11.4 | 11.4 |
| A2 75x23 S triplex | 53.5 | 22.2 | 22.2 |
| A2 54x27 E stilt G+2 | 82.1 | 51.6 | 51.6 |
| A2 47x31 S flats per floor | 38.5 | 9.0 | 9.0 |
| A2 65x57 S flats per floor | 47.9 | 46.9 | **20.6** |
| A2 43x31 S independent G+1 | 46.6 | 23.8 | 23.8 |
| B 60x40 S independent G | 89.9 | 67.9 | 67.9 |
| B 40x60 N flats per floor G+2 | 87.9 | 68.7 | 68.7 |
| A2 39x41 N triplex | 73.8 | 55.0 | 55.0 |
| A1 22x59 S independent G | 41.8 | 23.8 | 23.8 |
| A2 64x29 E stilt G+2 | 84.2 | 66.4 | 66.4 |
| B 30x50 N independent G | 98.5 | 82.3 | 82.3 |

(v3 scores from the campaign's vastu_overview; the other two columns from the re-runs.)

11 of 12 are the same before and after PR #14: they come from the changes already on `main` (PRs #9-#13). Which of
those changes caused each drop was not investigated here; the room-size rebalancing (F-023) and the hall and store
trims change which plan ranks first, so they are the likely candidates.

**65x57 S flats per floor (PR #14):** both plans have 3 exact anchors. Before, the sized house came back at once
(ground-floor kitchen not met, 46.9); now it is held and ranked beside the whole plot's houses, and the whole plot's
plan wins (ground-floor master bedroom not met, 20.6). The priority profile ranks by anchors missed, then by the
missed anchors' deviation cost, then by Vastu score: the master bedroom's miss is the smaller deviation. That is the
ranking working as designed, at a cost of 26 Vastu points here, and the run takes 120 s instead of 32 s.

## The two timeouts

| Case | v3 | v4 |
|---|---|---|
| A2 68x20 N stilt G+2, lift | EXPECTED_INFEASIBLE in 181 s | TIMEOUT at 300 s |
| B 80x30 S stilt G+3, front setback (20 ft deep floor) | EXPECTED_INFEASIBLE in 234 s | TIMEOUT at 300 s |

Neither produced a plan in either run. The extra wide, shallow search added in PR #9 (F-021) runs before the engine
gives up, so on these 20 ft deep floors the explanation no longer arrives within the 300 s limit.

## Harness bug found and fixed

A campaign worker is recycled after 150 cases to free memory. The runner had already handed it the next case, and
when it replaced the worker that case was dropped silently: 93 cases, one per recycle, never ran. Earlier campaigns
hid this by restarting with `--resume`. Fixed in `scripts/coverage_runner.py` (the case goes back to the front of the
queue); the 93 cases were then run with `--resume` on the same engine commit, so every registered case has a result.
