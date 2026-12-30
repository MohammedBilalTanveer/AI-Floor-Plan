# Facing-aware entrance rule (F-028)

Profile `vastu-planwright-priority` 1.2.0, key `entrance_rule` (id `nine-pada-facing`, version 1.0.0). The other profiles
(`vastu-common`, `vastu-detailed`) are unchanged and keep their own 32-pada table (8 padas a side, counted clockwise
from the north-east), so saved plans graded on them read as before. The two numberings are never mixed.

## What it grades

The main door is graded by the pada it stands in **on its own side**, not by whether it reaches the north-east.

- **Measured on:** the house footprint's side the door stands on (the building frontage), split into nine equal padas.
  A plot gate (open stilt floor) is measured on the footprint's road edge; a door behind a car porch where the porch
  meets the road (as before).
- **Point:** the door's centre decides the pada. The door's width is recorded (`door_width_mm`), with the padas it spans
  (`door_padas`) and whether the whole width stays inside approved padas (`door_within_approved`). Where a pada is
  narrower than the door (about 30 ft plots), the centre still decides.
- **Directions:** geographic. The footprint's top edge is north (`y1`), as everywhere in the engine; the plot's road side
  only says which side faces the road. Room zones (kitchen SE, master bedroom SW ...) are not rotated with the facing.

| Side | Counted from → to | Approved (met, anchor exact) | Conditional (partly met, compromise) | Avoid (not met, avoid penalty) | Unlisted (not met) |
|---|---|---|---|---|---|
| North | NE → NW | 3, 4, 5 | 1, 2 | 6, 7, 8, 9 | – |
| East | NE → SE | 3, 4, 5 | 1, 2, 6, 7 | 8, 9 | – |
| South | SE → SW | 4 | 1, 2, 3 | 6, 7, 8, 9 | 5 |
| West | NW → SW | 3, 4, 5, 6 | 1, 2 | 7, 8, 9 | – |

## Sources and choices

Published sources disagree, so this table is a documented, configurable design preference, not an authority. It lives
in the profile JSON and can be changed there without code changes.

- **South:** the 4th pada from the south-east is the commonly cited best; the first three are conditional; the
  south-west half is avoided (your brief). Pada 5, the middle, is left unlisted.
- **West:** padas 3–6 from the north-west are commonly cited, 1–2 a weaker fallback, the last three toward the
  south-west avoided (your brief; e.g. the scanned *Vaastu Shastra* notes on Scribd).
- **North:** most sources count from the north-east and name the 5th pada best, with the 3rd and 4th also good; several
  warn against the 6th and the north-west end. One source also lists the 8th as good; this table does not.
- **East:** the 5th pada from the north-east is the most cited; sources disagree on the 1st–2nd and 6th–9th. This table
  approves 3–5, treats 1–2 and 6–7 as conditional and avoids 8–9 (toward the south-east).

Sources consulted: housing.com (main-door and east-facing guides), squareyards.com, godigit.com, nobroker.in,
ganeshaspeaks.com, sobha.com, a scanned *Vaastu Shastra* text on scribd.com.

## How it is used

- **Grade** (`rules/vastu.py` `entrance_point`, `rules/anchors.py` `_facing_entrance`): approved → V-ENTRANCE met and the
  entrance anchor exact; conditional → partly met, compromise; unlisted → not met; avoided → not met with the avoid
  penalty. The north-east zone is reported beside it (`in_ne_zone`), never as the grade.
  - **Infeasible** only when no road-accessible side can hold an approved pada (an irregular house whose approved
    stretch is cut away).
  - **Flat doors:** a flat's door off a common lobby has no outside pada and keeps the zone grade.
- **Door placement** (`door_spot`): the best class first. Ties go first to a position whose whole width stays in that
  class, then to one in the north-east zone (on north and east sides, pada 3 lies in it). The last legal centre on a
  short wall is tried too.
- **Layout search:** the anchor-family pre-count (`AnchorCounter`) and the pre-ranking estimate use the same grade, so the
  search aims the entrance hall at the approved padas.
- **Corner plots** (`generator._with_other_road`): with more than one road side, the house is also planned with its main
  door on each other road (the same plot turned to that frontage, setbacks kept on their world sides), in the time
  the main road's plans left. Both sets are ranked together. A door at the south-west end, where two roads meet, is on
  avoided padas of both sides and never ranks above an approved one. Not for twins, apartments, irregular or
  free-placed plots.
- **External and internal:** the external door's side, pada, class, centre and width are separate fields from the
  internal threshold (`internal_threshold_*`, the foyer's opening into the home). An inner opening toward the north-east
  is never graded as the entrance.
- **Option cards:** the anchor strip shows "South side, pada 4 of 9 from South-east → pada 4 (approved pada)".
