"""Canonical open-kitchen worktop geometry in world millimetres."""
from app.domain.geometry import Rect

COUNTER_DEPTH_MM = 600.0
COUNTER_LEN_MM = 2400.0


def place_counter(r, footprint: Rect) -> tuple[Rect, str] | None:
    """Where an open kitchen's counter stands in its room, and the room side it backs onto."""
    from app.rules.vastu import counter_zone, zone_rects_in

    c = r.clear
    z, _ = counter_zone(r, footprint, ["SE"])
    if z is None:
        z, _ = counter_zone(r, footprint, ["NW"])
    zr = zone_rects_in(footprint)[z or "SE"]
    tx, ty = zr.x + zr.w / 2, zr.y + zr.h / 2  # the corner of the room to start from: nearest that zone
    edges = {"left": abs(tx - c.x), "right": abs(tx - c.x1), "bottom": abs(ty - c.y), "top": abs(ty - c.y1)}
    side = min(edges, key=lambda k: edges[k])
    d = min(COUNTER_DEPTH_MM, (c.w if side in ("left", "right") else c.h) / 3)
    if side in ("left", "right"):
        length = min(COUNTER_LEN_MM, c.h - 300)
        y0 = c.y if abs(ty - c.y) < abs(ty - c.y1) else c.y1 - length
        x0 = c.x if side == "left" else c.x1 - d
        box = Rect(x=x0, y=y0, w=d, h=length)
    else:
        length = min(COUNTER_LEN_MM, c.w - 300)
        x0 = c.x if abs(tx - c.x) < abs(tx - c.x1) else c.x1 - length
        y0 = c.y if side == "bottom" else c.y1 - d
        box = Rect(x=x0, y=y0, w=length, h=d)
    if length <= 600:
        return None
    return box, side
