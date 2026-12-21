"""Independent per-candidate checks for the full-coverage campaign.

Every check reads the finished BuildingPlan (and the normalized requirements it was planned from); none reuses the
generator's own bookkeeping, so a plan that the generator believes is fine but is not shows up here. Checks return
(name, ok, detail). ``HARD`` checks make a plan a FAIL; the rest are recorded (and some downgrade PASS to PARTIAL).
"""
from __future__ import annotations

import re
from collections import defaultdict, deque

from app.domain.footprint import COMMON, unit_of
from app.validation.validator import porch_side, validate_plan

BAY = (2400.0, 4800.0)  # a car bay's clear width x length (mm)
NO_ACCESS_NEEDED = {"void", "shaft", "lift", "parking", "terrace"}

HARD = {
    "validator", "floor_count", "floor_levels", "floor_names", "room_ids_unique", "required_rooms", "master_present",
    "attached_baths", "stair_alignment", "lift_requested", "lift_absent", "lift_alignment", "parking_required",
    "parking_bay", "main_door", "main_door_road_side", "openings_refs", "geometry_overlap", "geometry_in_footprint",
    "access_graph", "basement_level", "car_lift_alignment", "twin_units", "party_wall", "unit_identity",
    "json_roundtrip", "no_unwanted_parking",
}


def _rooms(plan):
    return [(f, r) for f in plan.floors for r in f.rooms]


def check_candidate(cand, norm, case: dict) -> list[tuple[str, bool, str]]:
    plan = cand.plan
    out: list[tuple[str, bool, str]] = []

    def add(name: str, ok: bool, detail: str = "") -> None:
        out.append((name, bool(ok), detail[:300]))

    rep = validate_plan(plan, plan.required_rooms)
    add("validator", rep.valid, ",".join(sorted({f.code for f in rep.failures})))
    ht = plan.house_type
    want_levels = sorted({f.level for f in norm.floors})
    got_levels = sorted(f.level for f in plan.floors)
    apt = norm.apartment is not None
    add("floor_levels", got_levels == want_levels, f"want {want_levels} got {got_levels}")
    if apt:
        reps = sum(f.repeats for f in plan.floors if f.level >= 0)
        add("floor_count", reps == norm.apartment.storeys, f"storeys {reps} vs {norm.apartment.storeys}")
    else:
        # a basement "at ground level" is the ground floor given to parking / stores with the home one storey up
        # (services/requirements.basement_at_ground): one more above-ground floor than the storeys asked for
        want_st = (case.get("storeys") or 0) + (1 if case.get("basement") and case.get("basement_level") == "ground"
                                             and case.get("house_type") in ("independent", "duplex", "triplex") else 0)
        add("floor_count", sum(1 for f in plan.floors if f.level >= 0) == want_st
            or case.get("storeys") is None, f"{sum(1 for f in plan.floors if f.level >= 0)} above-ground floors")
    names = [f.name for f in plan.floors]
    add("floor_names", all(names) and len(set(names)) == len(names), ";".join(names))
    dup = [f"{f.level}:{r.id}" for f in plan.floors for r in f.rooms
           if sum(1 for x in f.rooms if x.id == r.id) > 1]
    add("room_ids_unique", not dup, ",".join(dup[:5]))

    # required rooms: every required normalized room is in the plan on its floor with its type
    present = {(f.level, r.id): r for f, r in _rooms(plan)}
    by_id = {r.id: (f.level, r) for f, r in _rooms(plan)}
    homes = [(None, norm.floors)] + [(u.id, u.floors) for u in (norm.units or [])]
    missing = []
    # the generator's documented fallbacks for a tight plot take the stair core's lobbies away and say so in the
    # plan's notes (generator.stair_inside / landing_stair): those inferred lobbies are not missing rooms
    from app.planning.generator import LANDING_NOTE, STAIR_INSIDE_NOTE
    core_lobby_dropped = any(a in (STAIR_INSIDE_NOTE, LANDING_NOTE) for a in plan.assumptions)
    for unit, floors in homes:
        for f in floors:
            for r in f.rooms:
                if not r.spec.required or r.type == "void":
                    continue
                if core_lobby_dropped and r.provenance == "inferred" and r.id.endswith("_clobby"):
                    continue
                hit = present.get((f.level, r.id))
                if hit is None and unit is not None:  # twin homes' rooms are renamed per home
                    hit = next((x for (lv, _), x in present.items() if lv == f.level and x.unit == unit
                                and x.id.endswith(r.id.split("_", 1)[-1])), None) or \
                          next((x for (lv, _), x in present.items() if lv == f.level and x.type == r.type), None)
                if hit is None and r.type == "kitchen" and r.open_kitchen:
                    hit = next((x for x in by_id.values() if x[1].open_kitchen or x[1].counter), None)
                if hit is None and r.closed_as:
                    hit = next((x for x in r.closed_as if (f.level, x.id) in present), None)
                if hit is None and apt:  # apartment: one typical flat drawn per slot with its own ids
                    hit = next((x for (lv, _), x in present.items() if lv == f.level and x.type == r.type), None)
                if hit is None and twin_like(plan):
                    hit = next((x for (lv, _), x in present.items() if lv == f.level and x.type == r.type), None)
                if hit is None:
                    missing.append(f"{f.level}:{r.id}({r.type})")
    add("required_rooms", not missing, ",".join(missing[:6]))

    # master bedroom(s)
    want_master = any(r.is_master for f in norm.floors for r in f.rooms)
    has_master = any(r.type == "bedroom" and r.is_master for _, r in _rooms(plan))
    add("master_present", has_master or not want_master, "")

    # attached bathrooms: the bath exists, points at its bedroom, and a door joins them
    bad_att = []
    for f in plan.floors:
        ids = {r.id for r in f.rooms}
        for r in f.rooms:
            if r.type == "bathroom" and r.attached_to:
                if r.attached_to not in ids:
                    bad_att.append(f"{r.id}->{r.attached_to} missing")
                    continue
                if not any(set(o.rooms) == {r.id, r.attached_to} for o in f.openings if o.kind in ("door", "opening")):
                    bad_att.append(f"{r.id} no door to {r.attached_to}")
    add("attached_baths", not bad_att, ";".join(bad_att[:4]))

    # stairs: the same well on every floor (twin: per home)
    if len([f for f in plan.floors if f.repeats >= 1]) > 1 or (apt and plan.floors):
        # per home, each floor's SET of stairwells (G+5 and up have a second staircase) must be the same
        rects: dict = defaultdict(lambda: defaultdict(set))
        for f in plan.floors:
            for r in f.rooms:
                if r.type == "staircase":
                    rects[unit_of(r.unit) if r.unit else "-"][f.level].add(
                        (round(r.rect.x), round(r.rect.y), round(r.rect.w), round(r.rect.h)))
        bad = [u for u, per in rects.items() if len({frozenset(x) for x in per.values()}) > 1]
        nfl = len(plan.floors)
        missing_st = [f.level for f in plan.floors if not any(r.type == "staircase" for r in f.rooms)]
        add("stair_alignment", not bad and (not missing_st or nfl == 1), f"misaligned {bad} missing {missing_st}")
    # lift
    lifts = [(f.level, r) for f in plan.floors for r in f.rooms if r.type == "lift"]
    multi = sum(1 for f in plan.floors) > 1
    if not apt:
        if case.get("lift") is True and multi:
            add("lift_requested", bool(lifts) and all(any(r.type == "lift" for r in f.rooms) for f in plan.floors),
                f"lift on {sorted({lv for lv, _ in lifts})}")
        if case.get("lift") in (False, None):
            add("lift_absent", not lifts, f"lift rooms {len(lifts)}")
    else:
        want = norm.apartment.lifts
        typ = next((f for f in plan.floors if f.level >= 1), None)
        n = sum(1 for r in typ.rooms if r.type == "lift") if typ else 0
        add("lift_requested", n == want, f"apartment lifts {n} vs core rule {want}")
    if lifts:
        pos = defaultdict(set)
        for lv, r in lifts:
            pos[re.sub(r"(^|_)f-?\d+_", r"\1", r.id)].add((round(r.rect.x), round(r.rect.y), round(r.rect.w), round(r.rect.h)))
        add("lift_alignment", all(len(v) == 1 for v in pos.values()), f"{dict((k, len(v)) for k, v in pos.items())}")
        nodoor = [f"{f.level}:{r.id}" for f in plan.floors for r in f.rooms if r.type == "lift"
                  and not any(r.id in o.rooms for o in f.openings if o.kind in ("door", "opening"))]
        add("lift_door", not nodoor, ",".join(nodoor[:4]))
        sz = [min(r.clear.w, r.clear.h) for _, r in lifts]
        add("lift_size", min(sz) >= 1400, f"min clear side {min(sz):.0f} mm")

    # parking
    g = plan.floor(0)
    parks = [r for r in (g.rooms if g else []) if r.type == "parking"]
    bays = [r for r in parks if min(r.clear.w, r.clear.h) >= BAY[0] and max(r.clear.w, r.clear.h) >= BAY[1]]
    stilt_like = bool(g and any(r.unit == COMMON for r in parks)) or ht in ("stilt", "apartment")
    if case.get("parking") and (case.get("parking_required") or norm.basement_parking):
        add("parking_required", bool(parks), f"{len(parks)} parking rooms")
    if parks:
        add("parking_bay", bool(bays), "largest clear " + ", ".join(f"{r.clear.w:.0f}x{r.clear.h:.0f}" for r in parks[:3]))
        road = plan.plot.road_side
        # (parking is an open room type: the plan leaves its exterior_sides empty, so measure them on the footprint)
        from app.planning.walls import exterior_sides as _ext
        sides = [_ext(r.rect, plan.plot.footprint) for r in parks]
        add("parking_road_access", any(road in sd for sd in sides) or bool(g.gate),
            f"road {road}; parking sides {sides[:2]}")
    if not case.get("parking") and not stilt_like and ht not in ("stilt", "apartment") and not norm.basement_parking:
        add("no_unwanted_parking", not parks, f"{len(parks)} parking rooms without a request")
    # basement
    if any(f.level < 0 for f in norm.floors):
        add("basement_level", plan.floor(-1) is not None and plan.floors[0].level == -1, "")
        if norm.basement_parking:
            b, gg = plan.floor(-1), plan.floor(0)
            ok = b is not None and gg is not None and b.car_lift is not None and gg.car_lift is not None \
                and b.car_lift == gg.car_lift
            add("car_lift_alignment", ok, f"{getattr(b, 'car_lift', None)} vs {getattr(gg, 'car_lift', None)}")

    # main door(s): count and road side (or a narrow plot's car porch)
    if g is not None:
        doors = [o for o in g.openings if o.kind == "main_door"]
        need = 2 if twin_like(plan) else 1
        add("main_door", len(doors) >= need, f"{len(doors)} main doors")
        bad_side = []
        # a door reached by a recorded side walkway (preferences.side_path_entrance, F-016) faces that walkway
        walk = [e.direction for e in (plan.plot.context.entrances if plan.plot.context else []) if e.via == "side_path"]
        for d in doors:
            wall = next((w for w in g.walls if w.id == d.wall_id), None)
            ok_side = wall is not None and (wall.exterior_direction in ([plan.plot.road_side] + list(plan.plot.road_sides) + walk)
                                            or porch_side(g, plan, wall) == plan.plot.road_side)
            if not ok_side:
                bad_side.append(f"{d.id}@{getattr(wall, 'exterior_direction', None)}")
        add("main_door_road_side", not bad_side, ",".join(bad_side))
        if g.gate is not None:
            add("gate_road_side", g.gate.side in ([plan.plot.road_side] + list(plan.plot.road_sides)), g.gate.side)

    # openings reference existing walls and rooms
    bad_ref = []
    for f in plan.floors:
        wids, rids = {w.id for w in f.walls}, {r.id for r in f.rooms}
        for o in f.openings:
            if o.wall_id not in wids or any(x not in rids for x in o.rooms):
                bad_ref.append(f"{f.level}:{o.id}")
    add("openings_refs", not bad_ref, ",".join(bad_ref[:5]))
    # windows: every habitable room with an outside wall has a window (recorded, the validator grades it)
    nowin = [f"{f.level}:{r.id}" for f in plan.floors for r in f.rooms if r.type in ("bedroom", "living") and r.exterior_sides
             and not any(r.id in o.rooms for o in f.openings if o.kind == "window")]
    add("windows_habitable", not nowin, ",".join(nowin[:5]))

    # geometry: overlap and footprint containment, measured here
    fp = plan.plot.footprint
    ov, outside = [], []
    for f in plan.floors:
        rs = [r for r in f.rooms if r.type != "void"]
        for i, a in enumerate(rs):
            if a.rect.x < fp.x - 5 or a.rect.y < fp.y - 5 or a.rect.x1 > fp.x1 + 5 or a.rect.y1 > fp.y1 + 5:
                outside.append(f"{f.level}:{a.id}")
            for b in rs[i + 1:]:
                if a.rect.intersection_area(b.rect) > 100.0:
                    ov.append(f"{f.level}:{a.id}/{b.id}")
    add("geometry_overlap", not ov, ",".join(ov[:5]))
    add("geometry_in_footprint", not outside, ",".join(outside[:5]))
    walls_out = [f"{f.level}:{w.id}" for f in plan.floors for w in f.walls
                 if w.rect.x < plan.plot.rect.x - 1 or w.rect.y < plan.plot.rect.y - 1
                 or w.rect.x1 > plan.plot.rect.x1 + 1 or w.rect.y1 > plan.plot.rect.y1 + 1]
    add("walls_in_plot", not walls_out, ",".join(walls_out[:5]))
    thin = [f"{f.level}:{w.id}" for f in plan.floors for w in f.walls if w.thickness < 100]
    add("wall_thickness", not thin, ",".join(thin[:5]))

    # access graph: every room reachable from a way in (ground: rooms with an outside door; upper floors: stairs)
    unreachable = []
    for f in plan.floors:
        adj = defaultdict(set)
        for e in f.access:
            adj[e.a].add(e.b)
            adj[e.b].add(e.a)
        starts = {r for o in f.openings if o.kind in ("main_door", "side_door") for r in o.rooms}
        starts |= {r.id for r in f.rooms if r.type in ("staircase",)}
        if f.entrance_room_id:
            starts.add(f.entrance_room_id)
        seen, q = set(starts), deque(starts)
        while q:
            x = q.popleft()
            for y in adj[x]:
                if y not in seen:
                    seen.add(y)
                    q.append(y)
        for r in f.rooms:
            if r.type not in NO_ACCESS_NEEDED and r.id not in seen and not r.id.startswith("void"):
                unreachable.append(f"{f.level}:{r.id}")
    add("access_graph", not unreachable, ",".join(unreachable[:6]))

    # dwellings
    if twin_like(plan):
        units = {unit_of(r.unit) for _, r in _rooms(plan) if r.unit}
        add("twin_units", {"a", "b"} <= {str(u).lower()[-1:] for u in units} or len(units - {COMMON}) >= 2,
            f"units {sorted(map(str, units))}")
        party = [w for f in plan.floors for w in f.walls if w.kind == "party"]
        add("party_wall", bool(party) and all(abs(w.thickness - plan.wall_spec.party_mm) < 1 for w in party),
            f"{len(party)} party walls, thickness {sorted({round(w.thickness) for w in party})}")
        pdoor = [o.id for f in plan.floors for o in f.openings if o.kind in ("door", "main_door", "side_door", "window")
                 and any(w.id == o.wall_id and w.kind == "party" for w in f.walls)]
        add("party_wall_openings", not pdoor, ",".join(pdoor[:4]))
    if ht == "flats_per_floor":
        bad = []
        for f in plan.floors:
            if f.level < 0 or not any(r.type == "kitchen" for r in f.rooms):
                continue
            us = {unit_of(r.unit) for r in f.rooms if r.type in ("kitchen", "bedroom") and r.unit}
            if len(us) != 1:
                bad.append(f"{f.level}:{sorted(map(str, us))}")
        add("unit_identity", not bad, ";".join(bad))
    if apt and plan.apartment is not None:
        add("apartment_flats", plan.apartment.flats_per_floor == norm.apartment.flats_per_floor
            and len(plan.apartment.flats) == norm.apartment.flats_per_floor,
            f"{len(plan.apartment.flats)} flats drawn, {norm.apartment.flats_per_floor} asked")
    # JSON round trip (the canonical export)
    from app.domain.plan import BuildingPlan

    js = plan.model_dump_json()
    add("json_roundtrip", BuildingPlan.model_validate_json(js).model_dump_json() == js, f"{len(js)} bytes")
    return out


def twin_like(plan) -> bool:
    return plan.house_type == "twin"
