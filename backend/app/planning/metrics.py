"""Layout analytics: usable-area accounting, circulation justification, room usability, entrance and staircase
quality. Pure functions of the canonical plan (see ``app.domain.metrics`` for the vocabulary).

Nothing here changes a plan. The scoring (``app.planning.scoring``) turns these measurements into the
explainable candidate score, and the benchmark (``scripts/scenario_matrix.py``) records them so engine
changes can be compared on the same scenarios.
"""
from __future__ import annotations

from collections import deque

from app.domain.catalog import ACCESS_FROM

from app.domain.metrics import (
    CirculationMetrics,
    Deficiency,
    EntranceMetrics,
    FloorAreas,
    LayoutMetrics,
    PassageInfo,
    RoomQuality,
    StairMetrics,
)
from app.domain.plan import BuildingPlan, FloorPlan, RoomGeometry, StairGeometry
from app.planning.furniture import furniture_fits

HABITABLE = frozenset({"living", "dining", "bedroom", "study", "family_lounge"})
CIRCULATION = frozenset({"passage", "lobby"})
CORE = frozenset({"staircase", "lift", "shaft"})

# Width a room needs to be used comfortably for what it is for (mm, clear): the seating group of a living room,
# a bed with a walkway, a kitchen with work counters on one side and room to pass. At the catalogue minimum a
# room is usable (comfort 0.5); at this width it is comfortable (1.0).
PREFERRED_SHORT_MM = {
    "living": 3300.0, "dining": 2700.0, "family_lounge": 3000.0, "bedroom": 3000.0, "study": 2600.0,
    "kitchen": 2100.0, "bathroom": 1500.0, "utility": 1500.0, "store": 1500.0, "pooja": 1200.0,
}

# How much of a circulation space's area its function justifies (the rest counts as unjustified circulation):
# a passage that opens the way to several rooms earns its space; one that leads to a single room, or nowhere,
# does not. Not a blanket penalty: three bedrooms on one short passage is efficient circulation.
JUSTIFIED = {"entrance": 0.7, "stair landing": 0.7, "shared access": 1.0, "private zone": 0.8, "single destination": 0.25, "dead end": 0.0}

# What a circulation space may take before the rest counts as unjustified (see allowed_area_m2)
PASSAGE_USEFUL_WIDTH_MM = 1200.0
PASSAGE_BASE_LEN_M = 1.2
PASSAGE_LEN_PER_ROOM_M = 1.6
LOBBY_BASE_M2 = 3.0
LOBBY_PER_ROOM_M2 = 1.0

# Deficiency thresholds (a "major" one keeps a layout behind every plan without it when the options are ranked)
CIRC_RATIO_MINOR = 0.16
CIRC_RATIO_MAJOR = 0.22
DEAD_END_MAJOR_M2 = 2.0
PROPORTION_MINOR = 0.20
PROPORTION_MAJOR = 0.08
EFFICIENCY_MINOR = 0.60
EFFICIENCY_MAJOR = 0.48
STRIDE_OK_MM = (560.0, 680.0)
POOR_PROPORTION_BELOW = 0.30  # a room this awkward counts as residual area
NO_FIT_COMFORT = 0.5  # a room whose furniture cannot stand clear of its doors counts at half its comfort
FURNITURE_WORDS = {"bedroom": "bed", "living": "sofa set", "family_lounge": "sofa set", "dining": "dining table",
                   "kitchen": "2.4 m counter", "study": "desk", "bathroom": "WC, basin and shower"}
WALK_TO_STAIR_OK_M = 6.0  # a walk this short from the main door to the stairs is fine
WALK_PENALTY_PER_M = 3.0  # entrance score lost per metre beyond it
WALK_PENALTY_CAP = 30.0
STILT_OPEN_SHARE = 0.25  # a floor this much open (parking) is a stilt floor: circulation against its small net area misleads


def _clamp(v: float, lo: float = 0.0, hi: float = 1.0) -> float:
    return max(lo, min(hi, v))


def bucket(r: RoomGeometry) -> str:
    """habitable | service | circulation | core | open"""
    if r.is_open or r.type == "void":
        return "open"
    if r.type in CIRCULATION:
        return "circulation"
    if r.type in CORE:
        return "core"
    return "habitable" if r.type in HABITABLE else "service"


# ---------------------------------------------------------------------------- graph
def _graph(fl: FloorPlan) -> dict[str, set[str]]:
    g: dict[str, set[str]] = {r.id: set() for r in fl.rooms}
    for e in fl.access:
        if e.a in g and e.b in g and e.a != e.b:
            g[e.a].add(e.b)
            g[e.b].add(e.a)
    return g


HUBS = frozenset({"living", "dining", "family_lounge", "lobby", "passage"})


def _roots(fl: FloorPlan, g: dict[str, set[str]]) -> list[str]:
    """Where people come in: the entrance room on the ground floor, the staircase upstairs. A floor with several
    dwellings (twin homes) is entered at each of them: a group of rooms the first door does not reach, that has a hall
    of its own, starts there. Rooms with no hall at all, joined to nothing, stay unreachable."""
    ids = {r.id for r in fl.rooms}
    if fl.entrance_room_id in ids:
        roots = [fl.entrance_room_id]  # type: ignore[list-item]
    else:
        roots = [s.room_id for s in ([fl.stair] if fl.stair else []) + list(fl.extra_stairs) if s.room_id in ids]
    kind = {r.id: r.type for r in fl.rooms}
    if not roots:
        hub = next((r.id for r in fl.rooms if r.type in HUBS), None)
        roots = [hub] if hub else []
    seen, _ = _bfs(g, roots)
    for r in sorted(ids):
        if r in seen:
            continue
        comp, _ = _bfs(g, [r])
        hub = next((x for x in sorted(comp) if kind[x] in HUBS), None)
        if hub is not None:
            roots.append(hub)
            seen.update(_bfs(g, [hub])[0])
    return roots


def _bfs(g: dict[str, set[str]], roots: list[str]) -> tuple[dict[str, int], dict[str, str | None]]:
    depth = {r: 0 for r in roots}
    parent: dict[str, str | None] = {r: None for r in roots}
    dq = deque(roots)
    while dq:
        c = dq.popleft()
        for n in sorted(g.get(c, ())):  # sorted: the same plan always gives the same tree
            if n not in depth:
                depth[n] = depth[c] + 1
                parent[n] = c
                dq.append(n)
    return depth, parent


# rooms nobody else's route should pass through
PRIVATE_TRANSIT = frozenset({"bedroom", "bathroom"})


def _through_private(fl: FloorPlan, g: dict[str, set[str]], roots: list[str], reached: dict[str, int]) -> list[RoomGeometry]:
    """Rooms that can be reached, but only by passing through a bedroom or bathroom. A room attached to one, or one
    that is normally entered from one (a bedroom's terrace), is fine."""
    kind = {r.id: r.type for r in fl.rooms}
    seen = set(roots)
    dq = deque(roots)
    while dq:
        c = dq.popleft()
        if c not in roots and kind.get(c) in PRIVATE_TRANSIT:
            continue  # one may go in, not through
        for n in sorted(g.get(c, ())):
            if n not in seen:
                seen.add(n)
                dq.append(n)
    return [r for r in fl.rooms if r.id in reached and r.id not in seen and not r.attached_to
            and r.type != "terrace" and not set(ACCESS_FROM.get(r.type, ())) & PRIVATE_TRANSIT]


def _passages(fl: FloorPlan, g: dict[str, set[str]], parent: dict[str, str | None]) -> list[PassageInfo]:
    rooms = {r.id: r for r in fl.rooms}
    dest = {r.id for r in fl.rooms if bucket(r) in ("habitable", "service")}
    memo: dict[str, int] = {}

    def served(pid: str) -> int:
        if pid in memo:
            return memo[pid]
        memo[pid] = 0  # guards against cycles in odd plans
        total = 0
        for n in g.get(pid, ()):
            if n == parent.get(pid):
                continue  # the room it is entered from is not a room it serves
            if n in dest:
                total += 1
            elif bucket(rooms[n]) == "circulation" and parent.get(n) == pid:
                total += served(n)
        memo[pid] = total
        return total

    out: list[PassageInfo] = []
    for r in fl.rooms:
        if bucket(r) != "circulation":
            continue
        conns = len(g.get(r.id, ()))
        n = served(r.id)
        if r.id == fl.entrance_room_id:
            purpose = "entrance"
        elif r.type == "lobby" and any(rooms[x].type in ("staircase", "lift") for x in g.get(r.id, ())):
            purpose = "stair landing"  # where the stairs / lift arrive: it earns its space by that alone
        elif conns <= 1 and n == 0:
            purpose = "dead end"
        elif n >= 3:
            purpose = "shared access"
        elif n == 2:
            purpose = "private zone"
        else:
            purpose = "single destination"
        j = JUSTIFIED[purpose]
        area = r.clear_area_m2
        allowed = allowed_area_m2(r, n)
        excess = max(0.0, area - allowed)
        out.append(PassageInfo(
            room_id=r.id, name=r.name, level=fl.level, kind="lobby" if r.type == "lobby" else "passage",
            length_m=round(r.clear.long_side / 1000, 2), width_m=round(r.clear.short_side / 1000, 2),
            area_m2=round(area, 2), connections=conns, rooms_served=n, purpose=purpose,  # type: ignore[arg-type]
            justified=j, allowed_m2=round(allowed, 2), unjustified_m2=round((1 - j) * area + j * excess, 2)))
    return out


def allowed_area_m2(r: RoomGeometry, rooms_served: int) -> float:
    """The area a circulation space serving ``rooms_served`` rooms can reasonably take: a passage may run about
    1.2 m + 1.6 m per room it opens to (at a useful width of up to 1.2 m); a lobby 3 m² + 1 m² per room."""
    n = max(1, rooms_served)
    if r.type == "lobby":
        return max(r.spec.target_area_m2, LOBBY_BASE_M2 + LOBBY_PER_ROOM_M2 * n)
    return min(r.clear.short_side, PASSAGE_USEFUL_WIDTH_MM) / 1000 * (PASSAGE_BASE_LEN_M + PASSAGE_LEN_PER_ROOM_M * n)


# ---------------------------------------------------------------------------- rooms
def _quality(fl: FloorPlan) -> list[RoomQuality]:
    out: list[RoomQuality] = []
    for r in fl.rooms:
        if bucket(r) not in ("habitable", "service"):
            continue
        short, long_ = r.clear.short_side, r.clear.long_side
        if short <= 0:
            continue
        ar = long_ / short
        proportion = _clamp(1 - (ar - 1) / max(0.1, r.spec.max_aspect - 1) * 0.6)
        pref = PREFERRED_SHORT_MM.get(r.type, r.spec.min_short_mm)
        lo = r.spec.min_short_mm
        comfort = 1.0 if pref <= lo else _clamp(0.5 + 0.5 * (short - lo) / (pref - lo))
        flags: list[str] = []
        if comfort < 0.75 and r.type in ("living", "bedroom", "kitchen", "dining", "family_lounge"):
            flags.append(f"{r.name} is {short / 1000:.1f} m wide (comfortable from {pref / 1000:.1f} m)")
        if proportion < POOR_PROPORTION_BELOW:
            flags.append(f"{r.name} is long and narrow ({long_ / 1000:.1f} × {short / 1000:.1f} m)")
        fits = furniture_fits(r, fl)
        if fits is False:
            flags.append(f"{r.name}: its furniture does not fit clear of the doors")
        out.append(RoomQuality(room_id=r.id, name=r.name, level=fl.level, type=r.type, short_m=round(short / 1000, 2),
                               long_m=round(long_ / 1000, 2), proportion=round(proportion, 3), comfort=round(comfort, 3),
                               furniture_fits=fits, flags=flags))
    return out


# ---------------------------------------------------------------------------- areas
def _required_ids(plan: BuildingPlan, fl: FloorPlan) -> set[str]:
    ids = plan.required_rooms.get(fl.level)
    if ids is not None:
        return set(ids)
    return {r.id for r in fl.rooms if r.spec.required}


def _floor_areas(plan: BuildingPlan, fl: FloorPlan, passages: list[PassageInfo], quality: list[RoomQuality]) -> FloorAreas:
    gross = plan.plot.built_area_mm2 / 1e6
    b = {"habitable": 0.0, "service": 0.0, "circulation": 0.0, "core": 0.0, "open": 0.0}
    walls = 0.0
    required = 0.0
    req = _required_ids(plan, fl)
    for r in fl.rooms:
        k = bucket(r)
        if r.type == "void":
            b["open"] += r.clear_area_m2
            continue
        b[k] += r.clear_area_m2
        walls += max(0.0, r.rect.area / 1e6 - r.clear_area_m2)
        if k in ("habitable", "service") and r.id in req:
            required += r.clear_area_m2
    net = b["habitable"] + b["service"] + b["circulation"] + b["core"]
    awkward_ids = {q.room_id for q in quality if q.proportion < POOR_PROPORTION_BELOW}
    awkward = sum(r.clear_area_m2 for r in fl.rooms if r.id in awkward_ids)
    residual = sum(p.unjustified_m2 for p in passages) + awkward
    return FloorAreas(
        level=fl.level, name=fl.name, gross_m2=round(gross, 2), net_m2=round(net, 2), open_m2=round(b["open"], 2),
        walls_m2=round(walls, 2), habitable_m2=round(b["habitable"], 2), service_m2=round(b["service"], 2),
        circulation_m2=round(b["circulation"], 2), core_m2=round(b["core"], 2), required_m2=round(required, 2),
        residual_m2=round(min(residual, net), 2), required_efficiency=round(required / net, 4) if net else 0.0,
        circulation_ratio=round(b["circulation"] / net, 4) if net else 0.0)


def _total(floors: list[FloorAreas]) -> FloorAreas:
    def s(attr: str) -> float:
        return round(sum(getattr(f, attr) for f in floors), 2)

    net = s("net_m2")
    return FloorAreas(
        level=-99, name="All floors", gross_m2=s("gross_m2"), net_m2=net, open_m2=s("open_m2"), walls_m2=s("walls_m2"),
        habitable_m2=s("habitable_m2"), service_m2=s("service_m2"), circulation_m2=s("circulation_m2"),
        core_m2=s("core_m2"), required_m2=s("required_m2"), residual_m2=s("residual_m2"),
        required_efficiency=round(s("required_m2") / net, 4) if net else 0.0,
        circulation_ratio=round(s("circulation_m2") / net, 4) if net else 0.0)


# ---------------------------------------------------------------------------- entrance and stairs
def _entrance(plan: BuildingPlan, door_warnings: int) -> EntranceMetrics | None:
    fl = next((f for f in sorted(plan.floors, key=lambda f: f.level) if f.entrance_room_id), None)
    if fl is None:
        return None
    room = fl.room(fl.entrance_room_id or "")
    if room is None:
        return None
    g = _graph(fl)
    depth, _ = _bfs(g, [room.id])
    stair_ids = [s.room_id for s in ([fl.stair] if fl.stair else []) + list(fl.extra_stairs)]
    to_stair = min((depth[s] for s in stair_ids if s in depth), default=None)
    lobby_area = room.clear_area_m2 if room.type == "lobby" else 0.0
    base = {"living": 100.0, "dining": 92.0, "family_lounge": 92.0, "lobby": 90.0, "passage": 55.0}.get(room.type, 45.0)
    gross = plan.plot.built_area_mm2 / 1e6
    cap = max(8.0, 0.06 * gross)
    if lobby_area > cap:
        base -= min(25.0, 4.0 * (lobby_area - cap))
    walk = _walk_to_stair_m(fl)
    if len(plan.floors) > 1:
        if to_stair is None:
            base -= 30.0
        elif to_stair > 2:
            base -= 8.0 * (to_stair - 2)
        if walk is not None and walk > WALK_TO_STAIR_OK_M:
            # the stairs are used many times a day: a long walk from the door to them costs, beyond a few steps
            base -= min(WALK_PENALTY_CAP, WALK_PENALTY_PER_M * (walk - WALK_TO_STAIR_OK_M))
    base -= 8.0 * door_warnings
    return EntranceMetrics(room_type=room.type, via_lobby=room.type == "lobby", lobby_area_m2=round(lobby_area, 2),
                           doors_to_stair=to_stair, walk_to_stair_m=walk, score=round(_clamp(base, 0.0, 100.0), 1))


def _walk_to_stair_m(fl: FloorPlan) -> float | None:
    """How far each home's main door is from its nearest staircase opening (along the plan's axes, as one walks
    around furniture and walls), averaged over the homes on the floor. None without a door or a staircase."""
    doors = [o for o in fl.openings if o.kind == "main_door"]
    stair_ids = {s.room_id for s in ([fl.stair] if fl.stair else []) + list(fl.extra_stairs)}
    stair_ways = [o for o in fl.openings if o.kind in ("opening", "door") and stair_ids & set(o.rooms)]
    if not doors or not stair_ways:
        return None
    dist = [min(abs(d.center[0] - w.center[0]) + abs(d.center[1] - w.center[1]) for w in stair_ways) for d in doors]
    return round(sum(dist) / len(dist) / 1000, 1)


def _stair_score(st: StairGeometry) -> tuple[float, float]:
    stride = 2 * st.riser_mm + st.tread_mm
    riser = 100.0 if 150.0 <= st.riser_mm <= 175.0 else max(0.0, 100.0 - 4.0 * (min(abs(st.riser_mm - 150.0), abs(st.riser_mm - 175.0))))
    tread = 100.0 if st.tread_mm >= 270.0 else max(0.0, 100.0 - 3.0 * (270.0 - st.tread_mm)) if st.treads_per_flight > 0 else 100.0
    comfort = 100.0 if 600.0 <= stride <= 650.0 else max(0.0, 100.0 - 2.0 * min(abs(stride - 600.0), abs(stride - 650.0)))
    width = 100.0 if st.flight_width >= 1000.0 else max(0.0, 100.0 - 0.2 * (1000.0 - st.flight_width))
    landing = 100.0 if st.landing_depth >= st.flight_width - 1.0 else 70.0
    return (riser + tread + comfort + width + landing) / 5.0, stride


def _same_cells(a: list[tuple[float, ...]], b: list[tuple[float, ...]]) -> bool:
    return len(a) == len(b) and all(abs(x - y) <= 1.0 for p, q in zip(sorted(a), sorted(b)) for x, y in zip(p, q))


def _stairs(plan: BuildingPlan) -> tuple[list[StairMetrics], bool]:
    out: list[StairMetrics] = []
    cells: list[list[tuple[float, ...]]] = []
    for fl in sorted(plan.floors, key=lambda f: f.level):
        for st in ([fl.stair] if fl.stair else []) + list(fl.extra_stairs):
            if not st.goes_up:
                continue
            score, stride = _stair_score(st)
            out.append(StairMetrics(level=fl.level, risers=st.risers, riser_mm=st.riser_mm, tread_mm=st.tread_mm,
                                    stride_mm=round(stride, 1), flight_width_mm=st.flight_width, landing_mm=st.landing_depth,
                                    score=round(score, 1)))
        here = [(r.rect.x, r.rect.y, r.rect.w, r.rect.h) for r in fl.rooms if r.type == "staircase"]
        if here:  # a floor without a staircase (an apartment's open ground) has nothing to line up
            cells.append(here)
    return out, all(_same_cells(cells[0], c) for c in cells[1:])


# ---------------------------------------------------------------------------- everything
def analyse(plan: BuildingPlan, door_warnings: int = 0) -> LayoutMetrics:
    """Measure ``plan``. ``door_warnings``: how many door-swing / clearance warnings the validator raised
    (they cost the entrance a little)."""
    floors: list[FloorAreas] = []
    rooms: list[RoomQuality] = []
    segments: list[PassageInfo] = []
    depth_sum = depth_n = max_depth = extra = 0
    unreachable: list[str] = []
    through: list[RoomGeometry] = []
    for fl in sorted(plan.floors, key=lambda f: f.level):
        g = _graph(fl)
        roots = _roots(fl, g)
        depth, parent = _bfs(g, roots)
        passages = _passages(fl, g, parent)
        quality = _quality(fl)
        floors.append(_floor_areas(plan, fl, passages, quality))
        rooms += quality
        segments += passages
        depth_sum += sum(depth.values())
        depth_n += len(depth)
        max_depth = max([max_depth, *depth.values()]) if depth else max_depth
        edges = sum(len(v) for k, v in g.items() if k in depth) // 2
        extra += max(0, edges - (len(depth) - len(roots)))
        unreachable += [r.id for r in fl.rooms if r.id not in depth and bucket(r) != "open" and r.type != "shaft"]
        through += _through_private(fl, g, roots, depth)
    total = _total(floors)
    circ_area = sum(s.area_m2 for s in segments)
    unjustified = sum(s.unjustified_m2 for s in segments)
    circ = CirculationMetrics(
        passage_area_m2=round(circ_area, 2), passage_length_m=round(sum(s.length_m for s in segments), 2),
        passage_ratio=round(circ_area / total.net_m2, 4) if total.net_m2 else 0.0, unjustified_m2=round(unjustified, 2),
        unjustified_ratio=round(unjustified / total.net_m2, 4) if total.net_m2 else 0.0,
        redundant_segments=sum(1 for s in segments if s.purpose in ("single destination", "dead end")),
        dead_ends=sum(1 for s in segments if s.purpose == "dead end"),
        average_depth=round(depth_sum / depth_n, 2) if depth_n else 0.0, max_depth=max_depth,
        unreachable_rooms=unreachable, through_private=[r.id for r in through], extra_connections=extra,
        segments=segments)
    area = sum(r.short_m * r.long_m for r in rooms) or 1.0
    proportion = 100 * sum(r.proportion * r.short_m * r.long_m for r in rooms) / area if rooms else 100.0
    # furniture that cannot stand clear of the doors halves a room's comfort
    usability = 100 * sum(r.comfort * (NO_FIT_COMFORT if r.furniture_fits is False else 1.0) * r.short_m * r.long_m
                          for r in rooms) / area if rooms else 100.0
    stairs, aligned = _stairs(plan)
    m = LayoutMetrics(floors=floors, total=total, circulation=circ, rooms=rooms, proportion_quality=round(proportion, 1),
                      usability=round(usability, 1), entrance=_entrance(plan, door_warnings), stairs=stairs,
                      stairs_aligned=aligned, apartment=plan.house_type == "apartment" or plan.apartment is not None)
    m.deficiencies = _deficiencies(m) + _access_deficiencies(plan, m, through)
    return m


def _access_deficiencies(plan: BuildingPlan, m: LayoutMetrics, through: list[RoomGeometry]) -> list[Deficiency]:
    """The entrance must lead to the stairs, and nobody's route may pass through someone's bedroom or bathroom."""
    out: list[Deficiency] = []
    for r in through:
        if r.type == "staircase":
            out.append(Deficiency(code="ENTRANCE_STAIR_ACCESS_DISCONNECTED", severity="major", level=r.level,
                                  message=f"The {r.name.lower()} can only be reached through a bedroom or bathroom."))
        else:
            out.append(Deficiency(code="ROUTE_THROUGH_PRIVATE_ROOM", severity="major", level=r.level,
                                  message=f"{r.name} can only be reached through a bedroom or bathroom."))
    e = m.entrance
    entry = next((f for f in plan.floors if f.entrance_room_id), None)
    if (len(plan.floors) > 1 and e is not None and e.doors_to_stair is None and entry is not None
            and (entry.stair is not None or entry.extra_stairs)):
        out.append(Deficiency(code="ENTRANCE_STAIR_ACCESS_DISCONNECTED", severity="major", level=entry.level,
                              message="The staircase cannot be reached from the main entrance."))
    return out


def _deficiencies(m: LayoutMetrics) -> list[Deficiency]:
    out: list[Deficiency] = []
    for f in m.floors:
        if m.apartment or f.open_m2 >= STILT_OPEN_SHARE * f.gross_m2:
            continue
        if f.circulation_ratio > CIRC_RATIO_MAJOR:
            out.append(Deficiency(code="CIRCULATION_EXCESS", severity="major", level=f.level,
                                  message=f"{f.name}: passages and lobbies take {f.circulation_ratio * 100:.0f}% of the usable area."))
        elif f.circulation_ratio > CIRC_RATIO_MINOR:
            out.append(Deficiency(code="CIRCULATION_HIGH", severity="minor", level=f.level,
                                  message=f"{f.name}: passages and lobbies take {f.circulation_ratio * 100:.0f}% of the usable area."))
    for s in m.circulation.segments:
        if s.purpose == "dead end":
            out.append(Deficiency(code="DEAD_END_PASSAGE", severity="major" if s.area_m2 >= DEAD_END_MAJOR_M2 else "minor",
                                  level=s.level, message=f"{s.name} ({s.area_m2:.1f} m²) leads nowhere."))
        elif s.purpose == "single destination" and s.area_m2 >= 2.5:
            out.append(Deficiency(code="PASSAGE_SERVES_ONE_ROOM", severity="minor", level=s.level,
                                  message=f"{s.name} ({s.area_m2:.1f} m²) serves a single room."))
    for r in m.rooms:
        if r.type in HABITABLE:
            if r.proportion < PROPORTION_MAJOR:
                out.append(Deficiency(code="POOR_PROPORTION", severity="major", level=r.level,
                                      message=f"{r.name} is very long and narrow ({r.long_m:.1f} × {r.short_m:.1f} m)."))
            elif r.proportion < PROPORTION_MINOR:
                out.append(Deficiency(code="POOR_PROPORTION", severity="minor", level=r.level,
                                      message=f"{r.name} is long and narrow ({r.long_m:.1f} × {r.short_m:.1f} m)."))
    for r in m.rooms:
        if r.furniture_fits is False:
            out.append(Deficiency(code="FURNITURE_DOES_NOT_FIT", severity="minor", level=r.level,
                                  message=f"{r.name}: its {FURNITURE_WORDS.get(r.type, 'furniture')} cannot stand clear of the doors."))
    eff = m.total.required_efficiency
    if m.total.net_m2 and eff < EFFICIENCY_MAJOR:
        out.append(Deficiency(code="LOW_ROOM_EFFICIENCY", severity="major",
                              message=f"Only {eff * 100:.0f}% of the usable area is in the rooms asked for."))
    elif m.total.net_m2 and eff < EFFICIENCY_MINOR:
        out.append(Deficiency(code="LOW_ROOM_EFFICIENCY", severity="minor",
                              message=f"Only {eff * 100:.0f}% of the usable area is in the rooms asked for."))
    if m.circulation.unreachable_rooms:
        out.append(Deficiency(code="ROOM_NOT_REACHABLE", severity="major",
                              message=f"{len(m.circulation.unreachable_rooms)} room(s) cannot be reached from the entrance."))
    for s in m.stairs:
        if not STRIDE_OK_MM[0] <= s.stride_mm <= STRIDE_OK_MM[1]:
            out.append(Deficiency(code="STAIR_STRIDE", severity="minor", level=s.level,
                                  message=f"Staircase step (2 × riser + tread) is {s.stride_mm:.0f} mm; 600–650 mm is comfortable."))
    if not m.stairs_aligned:
        out.append(Deficiency(code="STAIR_NOT_ALIGNED", severity="major", message="The staircase is not in the same place on every floor."))
    return out
