"""Does the furniture a room is for actually fit, once its doors can open?

A room can be wide enough on paper and still be unusable: a door swinging into the only spot long enough for the
bed, a doorway landing where the dining table must go. For each room type with a defining piece of furniture, a
block (the furniture plus the space to use it) must fit inside the room's clear rectangle, and the furniture itself
(centred in that block) must not stand in any door's swing or the space in front of a doorway. The space to use it
may overlap a door swing, as it does in real homes (one walks past the foot of a bed where the door opens).
Either way round.

Sizes are common Indian residential practice (mm):     furniture           with the space to use it
  master bedroom  queen bed, 600 both sides + foot     1500 x 2000         2700 x 2600
  bedroom         double bed, 600 / 450 at the sides   1350 x 1900         2400 x 2400
  living          3-seat sofa + coffee table           2100 x 1500         2400 x 2100
  family area     the same seating                     2100 x 1500         2400 x 2100
  dining          4-seat table, chairs tucked in       1500 x 1800         2100 x 2400
  kitchen         a 2.4 m counter run, 600 deep        600 x 2400          1500 x 2400 (900 to work in front)
  study           desk and chair                       1200 x 1200         1500 x 1800
  bathroom        WC, basin and shower in a line        900 x 1500          1200 x 1800
"""
from __future__ import annotations

from app.domain.geometry import Rect
from app.domain.plan import FloorPlan, RoomGeometry

# (furniture w, d), (block w, d): the block is the furniture with the space to use it, same orientation
FURNITURE_MM: dict[str, tuple[tuple[float, float], tuple[float, float]]] = {
    "master": ((1500.0, 2000.0), (2700.0, 2600.0)),
    "bedroom": ((1350.0, 1900.0), (2400.0, 2400.0)),
    "living": ((2100.0, 1500.0), (2400.0, 2100.0)),
    "family_lounge": ((2100.0, 1500.0), (2400.0, 2100.0)),
    "dining": ((1500.0, 1800.0), (2100.0, 2400.0)),
    "kitchen": ((600.0, 2400.0), (1500.0, 2400.0)),
    "study": ((1200.0, 1200.0), (1500.0, 1800.0)),
    "bathroom": ((900.0, 1500.0), (1200.0, 1800.0)),
}
APPROACH_MM = 600.0  # kept clear in front of a doorway on the side its leaf does not swing into
STEP_MM = 100.0
TOL_MM = 5.0


def block_for(r: RoomGeometry) -> tuple[tuple[float, float], tuple[float, float]] | None:
    return FURNITURE_MM["master"] if r.type == "bedroom" and r.is_master else FURNITURE_MM.get(r.type)


def keep_clear(r: RoomGeometry, fl: FloorPlan) -> list[Rect]:
    """The parts of ``r`` its doorways need: a door's swing (a square as deep as the leaf is wide) where it opens
    into this room, else the approach in front of it."""
    c = r.clear
    out: list[Rect] = []
    for o in fl.openings:
        if r.id not in o.rooms or o.kind in ("window", "ventilator"):
            continue
        depth = o.width if o.kind != "opening" and o.swing_room == r.id else APPROACH_MM
        x, y = o.center
        if o.orientation == "h":  # on a horizontal wall: into the room up or down from it
            y0, y1 = (c.y, c.y + depth) if c.center[1] > y else (c.y1 - depth, c.y1)
            out.append(Rect.from_bounds(x - o.width / 2, y0, x + o.width / 2, y1))
        else:
            x0, x1 = (c.x, c.x + depth) if c.center[0] > x else (c.x1 - depth, c.x1)
            out.append(Rect.from_bounds(x0, y - o.width / 2, x1, y + o.width / 2))
    return out


def _free(b: Rect, blocked: list[Rect]) -> bool:
    return all(b.intersection_area(k) <= TOL_MM * max(b.w, b.h) for k in blocked)


def furniture_fits(r: RoomGeometry, fl: FloorPlan) -> bool | None:
    """True when the room's furniture block fits clear of its doorways; None for rooms without one."""
    sizes = block_for(r)
    if sizes is None:
        return None
    (fw, fd), (bw, bd) = sizes
    c = r.clear
    blocked = keep_clear(r, fl)
    for (w, d), (cw, cd) in (((bw, bd), (fw, fd)), ((bd, bw), (fd, fw))):  # the block and its furniture, either way round
        if w > c.w + TOL_MM or d > c.h + TOL_MM:
            continue
        xs = [c.x + i * STEP_MM for i in range(int((c.w - w) // STEP_MM) + 1)] + [c.x1 - w]
        ys = [c.y + i * STEP_MM for i in range(int((c.h - d) // STEP_MM) + 1)] + [c.y1 - d]
        for x in xs:
            for y in ys:
                # the furniture somewhere inside its block, against a side where it can be (try the centre and each end)
                for fx in (x + (w - cw) / 2, x, x + w - cw):
                    for fy in (y + (d - cd) / 2, y, y + d - cd):
                        if _free(Rect(x=fx, y=fy, w=cw, h=cd), blocked):
                            return True
    return False
