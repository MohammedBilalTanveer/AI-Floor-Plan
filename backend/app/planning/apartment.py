"""Apartment buildings, as a concept: several flats on every floor around one common core.

One storey plan, the typical floor, stands for every floor above the stilt ground floor::

    road
    +-------------+-------------+
    | Flat 1      | Flat 2      |   front row: flats across the frontage
    +-------------+-------------+
    | corridor (common)         |   full width; every flat's front door opens off it
    +--------+---------+--------+
    | Flat 3 |  core   | Flat 4 |   rear row: flats, with the stairs, lifts and ducts between them
    +--------+---------+--------+

Every flat keeps an outside wall for its windows, and every core room touches the corridor (directly or
through a lift lobby). Each distinct flat (front or rear row, end or middle) is planned once by the house
planner, as a single-storey home on its own rectangle whose corridor side has the front door but no
windows; the copies are placed beside it (mirrored at the other end of a row). The ground floor keeps the
same core, with an entrance lobby from the road to it and stilt parking around.

Concept only: no structural grid, fire approval, FAR / height rules or podium parking are checked.
"""
from __future__ import annotations

import math
import uuid
from dataclasses import dataclass, field

from app.domain.findings import Candidate
from app.domain.footprint import COMMON, Entrance, FootprintSpec
from app.domain.plan import ApartmentFlat, ApartmentSummary, BuildingPlan, FloorPlan, GeneratorInfo, Rect
from app.domain.units import format_area, format_length_with_unit
from app.planning.assemble import build_floor
from app.planning.selection import assemble_candidate, select_final
from app.planning.scoring import LINEAR_SIZES
from app.planning.topology import snapshot
from app.planning.openings import MAIN_DOOR_CORNER_GAP_MM
from app.rules.vastu import door_spot, entrance_grade, evaluate_vastu, load_profile
from app.schemas.requirements import NormalizedFloor, RoomInstance
from app.validation.validator import validate_plan

CORRIDOR_MM = 2000  # common corridor across the floor (also the lift lobby where there is none)
STAIR_W_MM = 2700  # common dog-leg stair: two 1.2 m flights
STAIR_LEN_MM = 5000
LIFT_MM = 2000  # passenger lift shaft
LOBBY_W_MM = 1800  # the lift lobby, from the corridor between the core's columns
DUCT_MIN_MM = 600  # less than this at the end of a core column joins the room before it
SERVICES_MIN_MM = 1200  # from this, the end of a core column is a services room off the lobby (else a duct)
MIN_FLAT_W_MM = 4500
MIN_ROW_MM = 4500
SUB_CANDIDATES = 3  # layouts kept for each distinct flat (the options mix them)
SUB_SHARE = 0.8  # share of the time left that the flats' own searches may use


@dataclass
class Slot:
    """Where one flat goes on the typical floor (building grid units, road frame) and what is beyond its sides."""
    unit: str
    row: str  # "front" / "rear"
    cell: tuple[int, int, int, int]
    left: str  # "open" (outside wall) or "party" (a neighbour, or the core)
    right: str

    @property
    def kinds(self) -> tuple[str, str]:
        return (self.left, self.right)


@dataclass
class Plate:
    slots: list[Slot]
    common: list[tuple[str, str, str, tuple[int, int, int, int]]]  # (id, type, name, cell) on the typical floor
    core_x: tuple[int, int]  # the core block's frontage span
    front_depth: int  # front row + corridor: the ground floor's entrance lobby depth
    core_at: int  # rear-row flats to the left of the core
    notes: list[str] = field(default_factory=list)


def plate(W: int, D: int, grid: float, n: int, lifts: int, stairs: int, core_at: int | None = None) -> Plate | str:
    """The typical floor's layout in grid units, or why the footprint cannot hold it."""
    def u(mm: float) -> int:
        return math.ceil(mm / grid - 1e-9)

    corr, sw, sl, lw = u(CORRIDOR_MM), u(STAIR_W_MM), u(STAIR_LEN_MM), u(LIFT_MM)
    columns = core_columns(lifts, stairs)
    core_d = max(sum(sl if m.startswith("stair") else lw for m in col) for col in columns)
    rest = D - corr
    rear = max(rest - rest // 2, core_d)
    front = rest - rear
    if front < u(MIN_ROW_MM):
        return (f"the footprint is too shallow: the flats on the road side would be only {front * grid / 1000:.1f} m "
                f"deep after the corridor and the {core_d * grid / 1000:.1f} m deep core behind it")
    a = (n + 1) // 2
    b = n - a
    fw = W // a
    if fw < u(MIN_FLAT_W_MM):
        return f"the frontage is too narrow for {a} flats side by side ({fw * grid / 1000:.1f} m each)"
    core_w = (u(LOBBY_W_MM) if lifts else 0) + len(columns) * sw  # without lifts the stair opens off the corridor
    rw = (W - core_w) // b
    if rw < u(MIN_FLAT_W_MM):
        return (f"after the core ({core_w * grid / 1000:.1f} m wide) the rear flats would be only "
                f"{rw * grid / 1000:.1f} m wide")
    core_w = W - rw * b  # the core takes the odd grid units, so flats of a row are all alike
    p = b // 2 if core_at is None else core_at

    # front row: equal flats; odd grid units widen the middle flats (end flats stay alike: they mirror)
    extra = [0] * a
    middle = list(range(1, a - 1)) or [0]
    for k in range(W - a * fw):
        extra[middle[k % len(middle)]] += 1
    slots: list[Slot] = []
    x0 = 0
    for i in range(a):
        slots.append(Slot(f"Flat {i + 1}", "front", (x0, 0, fw + extra[i], front),
                          "open" if i == 0 else "party", "open" if i == a - 1 else "party"))
        x0 += fw + extra[i]
    yr = front + corr
    xc = p * rw
    for j in range(b):
        x0 = j * rw if j < p else xc + core_w + (j - p) * rw
        slots.append(Slot(f"Flat {a + j + 1}", "rear", (x0, yr, rw, rear),
                          "open" if x0 == 0 else "party", "open" if x0 + rw == W else "party"))

    # the core: a lift lobby running back from the corridor, with a column of lifts and a stair on one side (and a
    # second column, with the fire stair, on the other); the stairs end on the outside wall
    common: list[tuple[str, str, str, tuple[int, int, int, int]]] = [("corr", "lobby", "Corridor", (0, front, W, corr))]
    if not lifts:  # the stair on the outside wall, a stair lobby between it and the corridor when there is room
        lobby_d = rear - sl if rear - sl >= u(SERVICES_MIN_MM) else 0
        if lobby_d:
            common.append(("llob", "lobby", "Stair Lobby", (xc, yr, core_w, lobby_d)))
        common.append(("stair1", "staircase", "Staircase", (xc, yr + lobby_d, core_w, rear - lobby_d)))
        return Plate(slots, common, (xc, xc + core_w), yr, p)
    lobby_w = core_w - len(columns) * sw  # the odd grid units widen the lobby
    xs = [xc] if len(columns) == 1 else [xc, xc + sw + lobby_w]
    common.append(("llob", "lobby", "Lift Lobby", (xc + sw, yr, lobby_w, rear)))
    lifts_named = lifts > 1
    for k, (col, x) in enumerate(zip(columns, xs), start=1):
        cells = [(m, sl if m.startswith("stair") else lw) for m in col]
        left = rear - sum(h for _, h in cells)
        if left < u(DUCT_MIN_MM):  # a sliver joins the column's last room
            cells[-1] = (cells[-1][0], cells[-1][1] + left)
        else:  # the rest, between the lifts and the stair: a services room off the lobby (a duct when small),
            # so the stair keeps the outside wall
            at = next((i for i, (m, _) in enumerate(cells) if m.startswith("stair")), len(cells))
            cells.insert(at, (f"svc{k}", left))
        y = yr
        for m, h in cells:
            if m.startswith("svc"):
                big = h >= u(SERVICES_MIN_MM)
                common.append((m, "store" if big else "shaft", "Services" if big else "Duct", (x, y, sw, h)))
            else:
                name = ("Staircase" if m == "stair1" else "Fire Staircase" if m == "stair2"
                        else f"Lift {m[4:]}" if lifts_named else "Lift")
                common.append((m, "staircase" if m.startswith("stair") else "lift", name, (x, y, sw, h)))
            y += h
    return Plate(slots, common, (xc, xc + core_w), yr, p)


def side_plate(W: int, D: int, grid: float, lifts: int, stairs: int) -> Plate | str:
    """Two flats a floor side by side, the core between them (F-011)::

        road
        +--------+-------------+--------+
        |        |    lobby    |        |   the lobby runs back from the road; both front doors open off it
        | Flat 1 +------+------+ Flat 2 |
        |        | lift | stair|        |   the core's columns behind it, the stairs ending on the rear wall
        +--------+------+------+--------+

    Each flat is as deep as the building and keeps its road, side and rear walls for windows. On a wide, shallow
    footprint this gives two well-proportioned flats where a road-side row and a rear row would each be a long strip
    a few metres deep."""
    def u(mm: float) -> int:
        return math.ceil(mm / grid - 1e-9)

    sw, sl, lw = u(STAIR_W_MM), u(STAIR_LEN_MM), u(LIFT_MM)
    columns = core_columns(lifts, stairs)
    core_d = max(sum(sl if m.startswith("stair") else lw for m in col) for col in columns)
    lobby_d = D - core_d
    if lobby_d < u(LOBBY_W_MM):
        return (f"the footprint is too shallow for the core between two flats: {D * grid / 1000:.1f} m deep, the core "
                f"alone {core_d * grid / 1000:.1f} m behind a lobby of at least {LOBBY_W_MM / 1000:.1f} m")
    core_w = len(columns) * sw
    fw = (W - core_w) // 2
    if fw < u(MIN_FLAT_W_MM):
        return (f"beside the core ({core_w * grid / 1000:.1f} m wide) the two flats would be only "
                f"{fw * grid / 1000:.1f} m wide")
    core_w = W - 2 * fw  # the odd grid unit widens the core, so the two flats are alike (mirror images)
    xc = fw
    slots = [Slot("Flat 1", "side", (0, 0, fw, D), "open", "party"),
             Slot("Flat 2", "side", (xc + core_w, 0, fw, D), "party", "open")]
    # the lobby keeps the id "corr" (the corridor's): on the ground floor the entrance lobby stands in for it
    common: list[tuple[str, str, str, tuple[int, int, int, int]]] = [
        ("corr", "lobby", "Lift Lobby" if lifts else "Stair Lobby", (xc, 0, core_w, lobby_d))]
    lifts_named = lifts > 1
    # the columns left to right; the first takes the widened core's odd grid units
    widths = [core_w - sw * (len(columns) - 1)] + [sw] * (len(columns) - 1)
    xs = [xc + sum(widths[:k]) for k in range(len(columns))]
    for k, (col, x, w) in enumerate(zip(columns, xs, widths), start=1):
        cells = [(m, sl if m.startswith("stair") else lw) for m in col]
        left = core_d - sum(h for _, h in cells)
        if left:  # a shorter column: the rest, by the lobby, is a services room or a duct
            if left < u(DUCT_MIN_MM):
                cells[-1] = (cells[-1][0], cells[-1][1] + left)
            else:
                cells.insert(0, (f"svc{k}", left))
        y = lobby_d
        for m, h in cells:
            if m.startswith("svc"):
                big = h >= u(SERVICES_MIN_MM)
                common.append((m, "store" if big else "shaft", "Services" if big else "Duct", (x, y, w, h)))
            else:
                name = ("Staircase" if m == "stair1" else "Fire Staircase" if m == "stair2"
                        else f"Lift {m[4:]}" if lifts_named else "Lift")
                common.append((m, "staircase" if m.startswith("stair") else "lift", name, (x, y, w, h)))
            y += h
    return Plate(slots, common, (xc, xc + core_w), lobby_d, 0)


def core_columns(lifts: int, stairs: int) -> list[list[str]]:
    """The core's columns beside the lift lobby, each listed from the corridor: lifts first (by the lobby's mouth),
    then the stair. One column for a stair and up to two lifts; otherwise two, the fire stair in the second."""
    ids = [f"lift{k}" for k in range(1, lifts + 1)]
    if stairs == 1 and lifts <= 2:
        return [ids + ["stair1"]]
    half = (lifts + 1) // 2
    return [ids[:half] + ["stair1"], ids[half:] + (["stair2"] if stairs == 2 else [])]


def area_statement(plan: BuildingPlan, a: ApartmentSummary) -> ApartmentSummary:
    """The flats' carpet areas, the corridor and core, and the totals, measured on the typical floor (again after
    an edit moves a wall)."""
    typical = plan.floor(1)
    assert typical is not None
    flats = []
    for f in a.flats:
        mine = [r for r in typical.rooms if r.unit == f.unit and not r.is_open]
        flats.append(f.model_copy(update={"carpet_m2": round(sum(r.clear_area_m2 for r in mine), 2),
                                          "bedrooms": sum(1 for r in mine if r.type == "bedroom")}))
    per_floor = sum(f.carpet_m2 for f in flats)
    return a.model_copy(update={
        "flats": flats, "common_m2": round(sum(r.rect.area for r in typical.rooms if r.unit == COMMON) / 1e6, 2),
        "total_carpet_m2": round(per_floor * a.typical_floors, 2),
        "efficiency": round(per_floor / a.plate_m2, 3) if a.plate_m2 else 0.0})


def _canonical(kinds: tuple[str, str]) -> tuple[tuple[str, str], bool]:
    """A flat open on its right is solved as its mirror image (open on the left): one solve for both ends."""
    flipped = (kinds[1], kinds[0])
    if kinds == ("party", "open"):
        return flipped, True
    return kinds, False


@dataclass
class FlatClass:
    row: str
    kinds: tuple[str, str]
    w: int
    h: int
    plans: list[BuildingPlan] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    infeasibility: dict | None = None


class ApartmentPlanner:
    """Runs on a LayoutGenerator (``gen``) whose requirements are an apartment building."""

    def __init__(self, gen) -> None:
        self.gen = gen
        self.req = gen.req
        self.spec = gen.req.apartment
        self.flat_rooms = next(f.rooms for f in gen.req.floors if f.use == "flat")
        self.searched: dict[str, float] = {}  # the flats' own searches, summed (reported as the typical floor's)

    # ------------------------------------------------------------------ flats
    def _solve_class(self, fc: FlatClass, seconds: float) -> None:
        """Plan the flat as a home facing its outside wall, as a house faces its road (the living room gets the
        windows there, the front door is on the corridor behind); when that gives too few layouts, also facing
        the corridor (the living room then needs an open end wall for its windows)."""
        from app.planning.generator import LayoutGenerator  # the house planner plans each distinct flat

        gen, frame = self.gen, self.gen.frame
        g = gen.grid
        wx, wy = (fc.w * g, fc.h * g) if gen.req.road_side in ("south", "north") else (fc.h * g, fc.w * g)
        if fc.row == "side":  # (solved open on its left, the core's lobby on its right: the other flat is its mirror)
            corridor, outside = frame.world_direction("right"), frame.world_direction("front")
            sides = {corridor: "corridor", outside: "open", frame.world_direction("left"): "open",
                     frame.world_direction("rear"): "open"}
        else:
            corridor = frame.world_direction("rear" if fc.row == "front" else "front")
            outside = frame.world_direction("front" if fc.row == "front" else "rear")
            sides = {corridor: "corridor", outside: "open",
                     frame.world_direction("left"): fc.kinds[0], frame.world_direction("right"): fc.kinds[1]}
        ctx = FootprintSpec(sides={d: k for d, k in sides.items() if k != "open"},  # type: ignore[misc]
                            entrances=[Entrance(direction=corridor)])
        end = gen.clock.now() + seconds
        # last resort: the living room on the corridor without a window of its own (the plan says so)
        tries = ((outside, True), (corridor, True), (corridor, False))
        for i, (faces, lit) in enumerate(tries):
            F, Dp = (wx, wy) if faces in ("south", "north") else (wy, wx)
            rooms = [r.model_copy(update={"level": 0, "spec": r.spec.model_copy(update={"exterior": "hard"})})
                     if r.type == "living" and lit else r.model_copy(update={"level": 0}) for r in self.flat_rooms]
            sub = self.req.model_copy(update={
                "house_type": "independent", "apartment": None, "frontage_mm": F, "depth_mm": Dp,
                "road_side": faces, "facing": faces, "road_sides": [faces], "side_entrances": [],
                "setbacks_mm": None, "plot_outline_mm": None, "stated_area_m2": None,
                "floors": [NormalizedFloor(level=0, rooms=rooms)]})
            left = end - gen.clock.now()
            settings = gen.s.model_copy(update={"generation_timeout_seconds": max(5.0, left / (len(tries) - i)),
                                                "max_candidates": SUB_CANDIDATES})
            # (F-026) the flats are ranked on the linear room-size measure: the building they make is scored as a whole
            # after, and the heavier measure here dropped the flat layout of a 69.3-Vastu building (78 x 55 ft: 61.9)
            token = LINEAR_SIZES.set(True)
            try:
                out = LayoutGenerator(sub, settings, gen.cancel, gen.progress, context=ctx).run()
            finally:
                LINEAR_SIZES.reset(token)
            for st in out.stats.get("floors", {}).values():
                for k in ("trees", "valid_floor_layouts", "seconds"):
                    self.searched[k] = self.searched.get(k, 0) + st.get(k, 0)
            fc.plans += [c.plan for c in out.candidates]
            fc.dropped = sorted(set(fc.dropped) | set(out.dropped_rooms))
            fc.infeasibility = fc.infeasibility or out.infeasibility
            if len(fc.plans) >= SUB_CANDIDATES:
                break
        if fc.plans:
            fc.infeasibility = None

    def _place(self, r: Rect, fp: Rect, slot: Rect, mirror: bool) -> Rect:
        """A room of a flat solved on its own footprint ``fp`` moved into its slot: stretched to the slot (a flat
        class is solved at its narrowest slot, and on a grid that may trim a few mm) and mirrored along the
        frontage when the flat is the other end's mirror image."""
        sx, sy = slot.w / fp.w, slot.h / fp.h
        x0, x1, y0, y1 = (r.x - fp.x) * sx, (r.x1 - fp.x) * sx, (r.y - fp.y) * sy, (r.y1 - fp.y) * sy
        if mirror and self.req.road_side in ("south", "north"):
            x0, x1 = slot.w - x1, slot.w - x0
        elif mirror:
            y0, y1 = slot.h - y1, slot.h - y0
        return Rect.from_bounds(slot.x + x0, slot.y + y0, slot.x + x1, slot.y + y1)

    # ------------------------------------------------------------------ floors
    def _typical(self, pl: Plate, choice: dict[tuple, BuildingPlan], classes: dict[tuple, FlatClass],
                 storeys: int, plot) -> tuple[FloorPlan, list[str]]:
        gen = self.gen
        rooms: list[RoomInstance] = []
        cells: dict[str, Rect] = {}
        required: list[str] = []
        for k, s in enumerate(pl.slots, start=1):
            kinds, mirror = _canonical(s.kinds)
            key = (s.row, kinds)
            fc, sp = classes[key], choice[key]
            world = gen._cells_world({"x": s.cell}, False)["x"]
            fl = sp.floors[0]
            for r in fl.rooms:
                rid = f"t{k}_{r.id}"
                rooms.append(RoomInstance(
                    id=rid, type=r.type, name=r.name, level=1, spec=r.spec, unit=s.unit, is_master=r.is_master, open_kitchen=r.open_kitchen,
                    attached_to=f"t{k}_{r.attached_to}" if r.attached_to else None, provenance=r.provenance))
                cells[rid] = self._place(r.rect, sp.plot.footprint, world, mirror)
                if r.id in sp.required_rooms.get(0, []):
                    required.append(rid)
        for cid, t, name, cell in pl.common:
            rid = f"t_{cid}"
            rooms.append(RoomInstance(id=rid, type=t, name=name, level=1, spec=snapshot(t), unit=COMMON,
                                      provenance="inferred"))
            cells[rid] = gen._cells_world({rid: cell}, False)[rid]
            required.append(rid)
        name = "First Floor" if storeys == 2 else f"Typical Floor (floors 1–{storeys - 1})"
        prefs = self.req.preferences
        floor = build_floor(1, name, rooms, cells, plot, gen.wall, floors=storeys, vastu=prefs.vastu_enabled,
                            ventilation=prefs.ventilation_priority, vastu_profile=prefs.vastu_profile)
        floor.repeats = storeys - 1
        return floor, required

    def _door_on_good_pada(self, plot, x0: int, x1: int, front_depth: int) -> bool:
        """Whether the entrance lobby over the frontage span x0..x1 (grid units) has its door on a traditionally good pada."""
        gen, prefs = self.gen, self.req.preferences
        rect = gen._cells_world({"e": (x0, 0, x1 - x0, front_depth)}, False)["e"]
        side = self.req.road_side
        along_x = side in ("north", "south")
        line = {"north": rect.y1, "south": rect.y, "east": rect.x1, "west": rect.x}[side]
        lo, hi = (rect.x, rect.x1) if along_x else (rect.y, rect.y1)
        spot = door_spot(plot.footprint, side, "h" if along_x else "v", line, lo + MAIN_DOOR_CORNER_GAP_MM,
                         hi - MAIN_DOOR_CORNER_GAP_MM, 1000.0, prefs.vastu_profile)
        if spot is None:
            return False
        prof = load_profile(prefs.vastu_profile)
        rule = next(r for r in prof["rules"] if r["applies_to"] == "main_entrance")
        x, y = (spot[1], line) if along_x else (line, spot[1])
        return entrance_grade(prof, rule, plot.footprint, x, y, side)[3]

    def _lobby_span(self, pl: Plate, plot) -> tuple[int, int]:
        """The entrance lobby's span along the frontage: the core's own, and, where that leaves the door off the good padas
        (the core in a corner of the rear row: two flats a floor), reaching toward the middle of the frontage just far
        enough to put the door on one. The stilt floor is open, so the lobby may be wider than the core behind it."""
        gen = self.gen
        x0, x1 = pl.core_x
        if not self.req.preferences.vastu_enabled or self._door_on_good_pada(plot, x0, x1, pl.front_depth):
            return x0, x1
        step = max(1, math.ceil(300.0 / gen.grid))
        keep = math.ceil(2500.0 / gen.grid)  # the car bay beside it
        if x0 == 0:
            tries = [(x0, e) for e in range(x1 + step, gen.W - keep + 1, step)]
        elif x1 == gen.W:
            tries = [(e, x1) for e in range(x0 - step, keep - 1, -step)]
        else:
            return x0, x1
        return next((t for t in tries if self._door_on_good_pada(plot, t[0], t[1], pl.front_depth)), (x0, x1))

    def _ground(self, pl: Plate, storeys: int, plot) -> tuple[FloorPlan, list[str]]:
        gen = self.gen
        x0, x1 = pl.core_x
        e0, e1 = self._lobby_span(pl, plot)
        spec: list[tuple[str, str, str, tuple[int, int, int, int]]] = [
            ("elob", "lobby", "Entrance Lobby", (e0, 0, e1 - e0, pl.front_depth))]
        spec += [c for c in pl.common if c[0] != "corr"]
        fd, rest = pl.front_depth, gen.D - pl.front_depth
        if e0 > 0:  # (a lobby wider than the core leaves the open floor behind it to the parking beside, in two pieces)
            spec.append(("park1", "parking", "Stilt Parking", (0, 0, e0, fd if e0 < x0 else gen.D)))
            if e0 < x0:
                spec.append(("park3", "parking", "Stilt Parking", (0, fd, x0, rest)))
        if e1 < gen.W:
            spec.append(("park2", "parking", "Stilt Parking", (e1, 0, gen.W - e1, fd if e1 > x1 else gen.D)))
            if e1 > x1:
                spec.append(("park4", "parking", "Stilt Parking", (x1, fd, gen.W - x1, rest)))
        rooms, cells = [], {}
        for cid, t, name, cell in spec:
            rid = f"g_{cid}"
            rooms.append(RoomInstance(id=rid, type=t, name=name, level=0, spec=snapshot(t), unit=COMMON,
                                      provenance="inferred"))
            cells[rid] = gen._cells_world({rid: cell}, False)[rid]
        prefs = self.req.preferences
        floor = build_floor(0, "Ground Floor (stilt parking)", rooms, cells, plot, gen.wall, floors=storeys,
                            vastu=prefs.vastu_enabled, ventilation=prefs.ventilation_priority,
                            vastu_profile=prefs.vastu_profile)
        return floor, [r.id for r in rooms]

    # ------------------------------------------------------------------ main
    def run(self):
        from app.planning.generator import GENERATOR_VERSION, GenerationOutcome

        gen, spec = self.gen, self.spec
        storeys, n = spec.storeys, spec.flats_per_floor
        b = n - (n + 1) // 2
        positions = sorted({b // 2, b - b // 2})  # core in the middle of the rear row, or its mirror image
        plates = [plate(gen.W, gen.D, gen.grid, n, spec.lifts, spec.stairs, p) for p in positions]
        if n == 2:  # two flats: side by side around the core as well as one behind the other (F-011)
            plates.append(side_plate(gen.W, gen.D, gen.grid, spec.lifts, spec.stairs))
        good = [p for p in plates if isinstance(p, Plate)]
        if not good:
            return GenerationOutcome([], self._infeasible(str(plates[0]), {}), self._stats(0, 0, 0), [])

        classes: dict[tuple, FlatClass] = {}
        for pl in good:
            for s in pl.slots:
                kinds, _ = _canonical(s.kinds)
                key = (s.row, kinds)
                if key not in classes:
                    classes[key] = FlatClass(s.row, kinds, s.cell[2], s.cell[3])
                else:
                    classes[key].w = min(classes[key].w, s.cell[2])
        def keys(pl: Plate) -> set[tuple]:
            return {(s.row, _canonical(s.kinds)[0]) for s in pl.slots}

        failed: dict[str, FlatClass] = {}
        for i, (key, fc) in enumerate(classes.items()):
            gen._check()
            if not any(key in keys(pl) for pl in good):  # every layout using this flat has already failed
                continue
            gen.progress("generating_candidates", {"flat": i + 1, "flats": len(classes)})
            left = max(0.0, gen.deadline - gen.clock.now())
            self._solve_class(fc, SUB_SHARE * left / (len(classes) - i))
            if not fc.plans:
                # only the layouts that need this flat fail; another (two flats side by side) may still work
                failed.setdefault(fc.row, fc)
                good = [pl for pl in good if key not in keys(pl)]
        if not good:
            fc = next(iter(failed.values()))
            return GenerationOutcome([], self._infeasible(None, failed), self._stats(len(classes), 0, 0), fc.dropped)
        classes = {k: fc for k, fc in classes.items() if fc.plans}

        plot = gen.plot.model_copy(update={"context": FootprintSpec(entrances=[Entrance(direction=gen.req.road_side,
                                                                                         unit=COMMON)])})
        prefs = self.req.preferences
        dropped = sorted({d for fc in classes.values() for d in fc.dropped})
        assumptions = [a.message for a in self.req.assumptions] + dropped
        depth = max(len(fc.plans) for fc in classes.values())
        out: list[Candidate] = []
        for pl in good:
            for i in range(depth):
                gen._check()
                choice = {k: fc.plans[min(i, len(fc.plans) - 1)] for k, fc in classes.items() if k in keys(pl)}
                ground, req_g = self._ground(pl, storeys, plot)
                typical, req_t = self._typical(pl, choice, classes, storeys, plot)
                fam = "apartment-side" if pl.slots[0].row == "side" else f"apartment-core{pl.core_at}"
                info = GeneratorInfo(version=GENERATOR_VERSION, family=fam,
                                     tree_signatures={0: fam,
                                                      1: "|".join(f"{k[0]}-{'-'.join(k[1])}:{p.generator.tree_signatures.get(0, '')}"
                                                                  for k, p in sorted(choice.items()))},
                                     solver={0: {"status": "TEMPLATE"}, 1: {"status": "FLATS", "flats_solved": len(classes)}})
                plan = BuildingPlan(id=uuid.uuid4().hex, title=self.req.project_name, house_type="apartment", plot=plot,
                                    wall_spec=gen.wall, floors=[ground, typical], display_unit=gen.unit, generator=info,
                                    requirements_fingerprint=self.req.fingerprint(), assumptions=assumptions,
                                    rule_versions={"validator": "1.0.0", "generator": GENERATOR_VERSION})
                plan.preferences = prefs.model_dump()
                plan.required_rooms = {0: req_g, 1: req_t}
                plan.apartment = self.summary(plan, pl)
                report = validate_plan(plan, plan.required_rooms)
                if not report.valid:
                    continue
                vastu = evaluate_vastu(plan, prefs.vastu_enabled, prefs.vastu_profile, prefs.vastu_strength)
                a = plan.apartment
                note = (f"{a.flats_per_floor} flats per floor × {a.typical_floors} floor{'s' if a.typical_floors > 1 else ''}"
                        f" = {a.total_flats} flats")
                out.append(assemble_candidate(plan, report, vastu, prefs, dropped, [note]))
        stats = self._stats(len(classes), len(good), len(out))
        if not out:
            return GenerationOutcome([], self._infeasible("the flats could not be joined to the corridor and core "
                                                          "on this footprint", {}), stats, dropped)
        return GenerationOutcome(select_final(out, gen.s.max_candidates), None, stats, dropped)

    def _stats(self, flats: int, positions: int, valid: int) -> dict:
        """Shaped like a house's statistics (per floor), plus the apartment's own counts."""
        s = self.searched
        return {"floors": {1: {"trees": int(s.get("trees", 0)), "pruned": {}, "solver": {}, "invalid": {},
                               "valid_floor_layouts": int(s.get("valid_floor_layouts", 0)),
                               "seconds": round(s.get("seconds", 0.0), 2)}},
                "grid_mm": self.gen.grid,
                "apartment": {"distinct_flats": flats, "core_positions": positions, "valid": valid}}

    def summary(self, plan: BuildingPlan, pl: Plate) -> ApartmentSummary:
        spec, floors = self.spec, self.spec.storeys - 1
        return area_statement(plan, ApartmentSummary(
            storeys=spec.storeys, typical_floors=floors, flats_per_floor=spec.flats_per_floor,
            total_flats=spec.flats_per_floor * floors, lifts=spec.lifts, stairs=spec.stairs,
            plate_m2=round(plan.plot.footprint.area / 1e6, 2), common_m2=0.0, total_carpet_m2=0.0, efficiency=0.0,
            flats=[ApartmentFlat(unit=s.unit, row=s.row, carpet_m2=0.0, bedrooms=0) for s in pl.slots]))  # type: ignore[arg-type]

    def _infeasible(self, reason: str | None, failed: dict[str, FlatClass]) -> dict:
        gen = self.gen
        fp_m2 = gen.wfp * gen.dfp / 1e6
        need = sum(r.spec.min_area_m2 for r in self.flat_rooms)
        suggestions: list[str] = []
        pruned: dict = {}
        if reason:
            message = f"The building does not fit: {reason}."
            suggestions += ["Choose fewer flats per floor.", "If local rules allow, reduce the setbacks."]
        else:
            fc = next(iter(failed.values()))
            walls = 1 + fc.kinds.count("open")
            where = "end" if "open" in fc.kinds else "middle"
            row = {"front": "the road-side row", "rear": "the rear row", "side": "the side-by-side pair"}[fc.row]
            message = (f"The {where} flats of {row} are "
                       f"{format_length_with_unit(fc.w * gen.grid, gen.unit)} wide and "
                       f"{format_length_with_unit(fc.h * gen.grid, gen.unit)} deep, with {walls} outside "
                       f"wall{'s' if walls > 1 else ''} for windows: the rooms asked for "
                       f"({format_area(need, gen.unit)} at least) cannot all be placed with windows and doors.")
            if where == "middle":
                suggestions.append("Middle flats have windows on one wall only: fewer flats per floor make them wider "
                                   "(a 2BHK needs about 8 m / 26 ft of outside wall for its bedrooms).")
            suggestions += ["Choose fewer flats per floor, so each flat is larger.",
                            "Choose a smaller flat (for example 2BHK instead of 3BHK, or without a separate dining)."]
            pruned = (fc.infeasibility or {}).get("per_floor", [{}])[0].get("pruned", {})
        return {
            "code": "NO_FEASIBLE_LAYOUT", "message": message,
            "footprint": {"width_mm": round(gen.wfp), "depth_mm": round(gen.dfp), "area_m2": round(fp_m2, 1)},
            "per_floor": [{"level": 1, "name": "Each flat", "rooms": len(self.flat_rooms),
                           "min_room_area_m2": round(need, 1), "footprint_m2": round(fp_m2, 1),
                           "topologies_tried": int(self.searched.get("trees", 0)),
                           "pruned": pruned, "solver": {}, "rejected_by_validation": {}}],
            "suggestions": list(dict.fromkeys(suggestions)),
        }
