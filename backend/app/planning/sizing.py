"""Sizing the house to its rooms.

A big plot with a modest brief: the rooms cannot sensibly fill the whole buildable area (a 2BHK on a 50 x 130 ft
plot left a 390 m² "family area", the leftover corridor). The house is then sized to its rooms, each room able to
grow evenly to about 1.4 times its standard size, and the rest of the plot is left open: garden, lawn or room to
extend, on the north and east when Vastu is followed (the house towards the south-west). The full plot is still
tried when the sized house finds no layout.

A small plot whose rooms do not fit at the standard sizes: the rooms are tried again at compact sizes, the
building-code minimums (a habitable room 9.5 m², others 7.5 m², a bath 1.8 m²), as the last fallback.
"""
from __future__ import annotations

import math

from app.domain.orientation import LocalFrame
from app.domain.units import format_area, format_length
from app.schemas.requirements import Assumption, NormalizedRequirements

# the house: the largest floor's standard room areas x this (walls and passages add ~30 %, rooms grow ~1.4x) ...
SIZED_HOUSE_FACTOR = 1.8
# ... and, when that house finds no layout (a crowded floor), a roomier one before the whole plot
SIZED_HOUSE_FACTORS = (SIZED_HOUSE_FACTOR, 2.2, 2.6)
# ... only when the buildable area is more than this times those areas (an ordinary plot keeps its full footprint)
OVERSIZED_PLOT_FACTOR = 2.3
VASTU_FRONT_OPEN_MM = 6096.0  # 20 ft: the most open space put between the road and the house
SHALLOW_RATIO = 0.75  # a house shallower than this x its width is made narrower instead (no long, thin strip)
SIZED_NOTE_ID = "sized_house"

# compact sizes (min short side mm, min area m², target m²): building-code minimums for a tight plot
COMPACT = {
    "living": (2400, 9.5, 11.0),
    "family_lounge": (2400, 7.5, 9.0),
    "dining": (2100, 5.0, 6.5),
    "bedroom": (2400, 7.5, 9.0),
    "study": (2100, 6.0, 7.0),
    "kitchen": (1500, 4.5, 5.5),
    "bathroom": (1200, 1.8, 2.4),
}
COMPACT_MASTER = (2700, 9.5, 10.5)  # the main bedroom keeps the one larger habitable room
# where the living room is the one larger room, the building code lets the second room be 7.5 m² and 2.1 m wide
CODE_MIN_BEDROOM = (2100, 7.5, 9.0)
COMPACT_NOTE_ID = "compact_rooms"
COMPACT_NOTE = ("The rooms did not fit this plot at their standard sizes, so they are planned at compact sizes "
                "(building-code minimums: about 9.5 m² for the living room or main bedroom, 7.5 m² for other "
                "rooms, 1.8 m² for a bathroom). Fewer rooms, or a larger plot, give roomier spaces.")


def need_m2(req: NormalizedRequirements) -> float:
    """The largest floor's standard room areas (parking floors and basements aside: the home sets the size)."""
    needs = [sum(r.spec.target_area_m2 for r in f.rooms) for f in req.floors if f.level >= 0 and f.use != "parking"]
    return max(needs, default=0.0)


def sized_footprint(req: NormalizedRequirements, own_context: bool = True,
                    factor: float = SIZED_HOUSE_FACTOR) -> NormalizedRequirements | None:
    """The request with the house sized to its rooms on a plot far larger than they need (extra setbacks leave
    the rest open), or None when the plot is not oversized or the house is shaped by something else (twin halves,
    apartment buildings, irregular plots)."""
    if (not own_context or req.apartment is not None or req.footprint_cuts_mm
            or req.plot_outline_mm or any(a.id == SIZED_NOTE_ID for a in req.assumptions)):
        return None
    need = need_m2(req) * (2 if req.house_type == "twin" else 1)  # twin homes: the rooms are each home's
    sb = dict(req.setbacks_mm or {"front": 0.0, "rear": 0.0, "left": 0.0, "right": 0.0})
    W = req.frontage_mm - sb["left"] - sb["right"]
    D = req.depth_mm - sb["front"] - sb["rear"]
    if need <= 0 or W <= 0 or D <= 0 or W * D / 1e6 <= OVERSIZED_PLOT_FACTOR * need:
        return None
    area_mm2 = factor * need * 1e6
    w = W
    d = area_mm2 / w
    if d < SHALLOW_RATIO * w:  # a wide plot: a squarer house, open space beside it as well
        w = min(W, math.sqrt(area_mm2 / SHALLOW_RATIO))
        d = area_mm2 / w
    step = 304.8 if req.unit == "ft" else 100.0
    w = min(W, math.ceil(w / step - 1e-9) * step)
    d = min(D, math.ceil(d / step - 1e-9) * step)
    extra_w, extra_d = W - w, D - d
    if extra_w < step and extra_d < step:
        return None
    frame = LocalFrame(req.road_side, req.frontage_mm, req.depth_mm)
    vastu = req.preferences.vastu_enabled

    def open_side(a: str, b: str) -> str | None:
        """Where the open space goes along one axis: north / east with Vastu (the house to the south-west)."""
        if vastu:
            return a if frame.world_direction(a) in ("north", "east") else b
        return None

    # the house stays near the road (no long drive to the door): with Vastu and the road on the north or east, a
    # front garden of up to VASTU_FRONT_OPEN_MM opens that side, the rest of the open space is behind the house
    if open_side("front", "rear") == "front":
        front = min(extra_d, VASTU_FRONT_OPEN_MM)
        sb["front"] += front
        sb["rear"] += extra_d - front
    else:
        sb["rear"] += extra_d
    lat = open_side("left", "right")
    if lat is None:
        sb["left"] += extra_w / 2
        sb["right"] += extra_w / 2
    else:
        sb[lat] += extra_w
    where = "with more of it on the north and east, as Vastu prefers," if vastu else \
        ("behind it" if extra_w < step else "around it")
    note = (f"The plot is much larger than these rooms need, so the house is sized to them: about "
            f"{format_length(w, req.unit)} × {format_length(d, req.unit)} {'' if req.unit == 'ft' else 'm '}"
            f"({format_area(w * d / 1e6, req.unit)} of the {format_area(W * D / 1e6, req.unit)} buildable), with every "
            f"room a little roomier than standard. The rest of the plot is left open {where} for a garden, lawn or "
            "a later extension. Add rooms to build more of the plot.")
    notes = [*req.assumptions, Assumption(id=SIZED_NOTE_ID, message=note, field="plot")]
    return req.model_copy(update={"setbacks_mm": sb, "assumptions": notes})


OPEN_KITCHEN_NOTE_ID = "open_kitchen"
OPEN_KITCHEN_NOTE = ("Open kitchen, as asked: the kitchen is a cooking counter in the living room instead of a room of "
                     "its own (no wall or door between them), placed in the room's south-east part where it reaches it.")
COUNTER_M2 = 3.0  # what an open kitchen's counter and the space in front of it add to the hall's area (about 2.4 x 1.2 m)
OPEN_HALLS = ("living", "family_lounge", "dining")  # the hall an open kitchen joins, in order of preference


def open_kitchen(req: NormalizedRequirements, chosen_only: bool = False) -> NormalizedRequirements | None:
    """The request with each floor's kitchen as an open kitchen: a counter in the living room (or the floor's other hall),
    the two one room. ``chosen_only``: only where the brief asked for an open kitchen. None when no floor has a kitchen
    and a hall to join, or it is open already. A kitchen with a utility room keeps its room (the utility opens off it)."""
    if any(a.id == OPEN_KITCHEN_NOTE_ID for a in req.assumptions):
        return None
    changed = False
    floors = []
    for f in req.floors:
        kitchen = next((r for r in f.rooms if r.type == "kitchen"), None)
        hall = next((r for t in OPEN_HALLS for r in f.rooms if r.type == t), None)
        if (kitchen is None or hall is None or any(r.type == "utility" for r in f.rooms) or hall.unit != kitchen.unit
                or (chosen_only and not kitchen.open_kitchen)):
            floors.append(f)
            continue
        s = hall.spec
        spec = s.model_copy(update={"min_area_m2": round(s.min_area_m2 + COUNTER_M2, 2),
                                    "target_area_m2": round(s.target_area_m2 + COUNTER_M2 + 1.0, 2),
                                    "min_short_mm": max(s.min_short_mm, 2400.0)})
        merged = hall.model_copy(update={"spec": spec, "open_kitchen": True, "closed_as": [hall, kitchen],
                                         "name": f"{hall.name} & Kitchen" if "Kitchen" not in hall.name else hall.name})
        rooms = [merged if r.id == hall.id else r for r in f.rooms if r.id != kitchen.id]
        floors.append(f.model_copy(update={"rooms": rooms}))
        changed = True
    if not changed:
        return None
    notes = [*req.assumptions, Assumption(id=OPEN_KITCHEN_NOTE_ID, message=OPEN_KITCHEN_NOTE, field="floors")]
    return req.model_copy(update={"floors": floors, "assumptions": notes})


CLOSED_KITCHEN_NOTE_ID = "open_kitchen_closed"
CLOSED_KITCHEN_NOTE = ("An open kitchen was asked for, but no layout with the kitchen as a counter in the living room fits "
                       "this plot (on a narrow plot the kitchen is often the room that fits beside the staircase), so the "
                       "kitchen is planned as a room of its own.")


def closed_kitchen(req: NormalizedRequirements) -> NormalizedRequirements | None:
    """The request with every open-kitchen hall split back into the hall and the kitchen as asked (the fallback when
    no open-kitchen layout fits), or None when there is no open kitchen."""
    changed = False
    floors = []
    for f in req.floors:
        rooms = []
        for r in f.rooms:
            if r.open_kitchen and r.closed_as:
                hall, kitchen = r.closed_as
                rooms += [hall, kitchen.model_copy(update={"open_kitchen": False})]
                changed = True
            else:
                rooms.append(r)
        floors.append(f.model_copy(update={"rooms": rooms}))
    if not changed:
        return None
    notes = [a for a in req.assumptions if a.id != OPEN_KITCHEN_NOTE_ID]
    notes.append(Assumption(id=CLOSED_KITCHEN_NOTE_ID, message=CLOSED_KITCHEN_NOTE, field="floors"))
    return req.model_copy(update={"floors": floors, "assumptions": notes})


def has_kitchen(rooms) -> bool:
    """A kitchen on this floor: a room of its own, or an open kitchen in its hall."""
    return any(r.type == "kitchen" or getattr(r, "open_kitchen", False) for r in rooms)


def compact_rooms(req: NormalizedRequirements, code_minimum: bool = False) -> NormalizedRequirements | None:
    """The request with its rooms at compact sizes (never larger than asked), or None when nothing would shrink or
    it is compact already. ``code_minimum``: a home whose living room is the one larger habitable room (9.5 m²) may
    have its bedroom at the 7.5 m² of every other room, as the building code allows (the narrow-plot fallback)."""
    if any(a.id == COMPACT_NOTE_ID for a in req.assumptions):
        return None
    changed = False
    floors = []
    for f in req.floors:
        rooms = []
        has_living = any(x.type == "living" for x in f.rooms)
        for r in f.rooms:
            master = r.type == "bedroom" and r.is_master and not (code_minimum and has_living)
            c = COMPACT_MASTER if master else COMPACT.get(r.type)
            if code_minimum and has_living and r.type == "bedroom":
                c = CODE_MIN_BEDROOM
            if c is None:
                rooms.append(r)
                continue
            short, area, target = c
            if r.open_kitchen:
                area, target = area + COUNTER_M2, target + COUNTER_M2 + 1.0
            s = r.spec
            new = dict(min_short_mm=max(s.requested_min_width_mm or 0, min(s.min_short_mm, short)), min_long_mm=min(s.min_long_mm, max(short, s.min_short_mm)),
                       min_area_m2=min(s.min_area_m2, area), target_area_m2=min(s.target_area_m2, target))
            new["target_area_m2"] = max(new["target_area_m2"], new["min_area_m2"])
            new["min_long_mm"] = max(new["min_long_mm"], new["min_short_mm"])
            if any(abs(getattr(s, k) - v) > 1e-9 for k, v in new.items()):
                changed = True
                r = r.model_copy(update={"spec": s.model_copy(update=new)})
            rooms.append(r)
        floors.append(f.model_copy(update={"rooms": rooms}))
    if not changed:
        return None
    notes = [*req.assumptions, Assumption(id=COMPACT_NOTE_ID, message=COMPACT_NOTE, field="floors")]
    return req.model_copy(update={"floors": floors, "assumptions": notes})
