"""Room swaps after sizing (BUG_REGISTER F-037).

A sized plan's kitchen or master bedroom can miss its Vastu zone although a room of about its size stands in that zone
on the same floor: the arrangements the search tried put the two the other way round, and the one that would have
swapped them was never sized. Here the two rooms trade places (with the baths attached to them, which trade too),
the floor is rebuilt, validated and scored again, and the swap is kept only where the plan stays valid, no Vastu rule,
anchor, layout flaw or score gets worse, and it meets more of its anchors exactly (or the same ones with a better
Vastu grade). The rooms' own minimum sizes and proportions must hold in the places they move to.
"""
from __future__ import annotations

import math

from app.domain.findings import Candidate
from app.planning.stretched import (STRETCH_DOOR_MM, Cell, Preferences, _anchors_exact, _cells, _edge, _fits,
                                    _instances, _no_worse, _with_floor)

# rooms that may trade places with a kitchen or master bedroom (halls, bedrooms, the study, small service rooms)
SWAP_TYPES = frozenset({"kitchen", "bedroom", "living", "dining", "family_lounge", "study", "pooja", "store",
                        "utility"})
ENTRY_KINDS = ("main_door", "side_door")  # the room such a door opens into is where the home is entered: it stays
SWAP_ROUNDS = 3  # swaps are tried again on the swapped plan, up to this many times
VASTU_GAIN = 0.5  # with the same anchors met, a swap must raise the Vastu grade by at least this much
# rooms that work together: where two of these types shared a wall a door wide before a swap, they still do after it
# (a kitchen moved into its zone must not end up across the house from the dining room)
KEPT_TOGETHER = (("kitchen", "dining"), ("dining", "living"), ("kitchen", "utility"), ("kitchen", "store"))


def _attached(rooms, rid: str) -> list[str]:
    return [r.id for r in rooms if r.attached_to == rid]


def _better(new: Candidate, old: Candidate) -> bool:
    if not _no_worse(new, old):
        return False
    gained = len(_anchors_exact(new)) - len(_anchors_exact(old))
    return gained > 0 or (gained == 0 and (new.vastu.score or 0.0) >= (old.vastu.score or 0.0) + VASTU_GAIN)


def _pairs(rooms, cells: dict[str, Cell], door: int) -> set[tuple[str, str]]:
    """The pairs of rooms of ``KEPT_TOGETHER`` types (same home) that share a wall a door wide."""
    out = set()
    for a in rooms:
        for b in rooms:
            if a.id < b.id and a.unit == b.unit and a.id in cells and b.id in cells and \
                    ((a.type, b.type) in KEPT_TOGETHER or (b.type, a.type) in KEPT_TOGETHER) and \
                    _edge(cells[a.id], cells[b.id]) >= door:
                out.add((a.id, b.id))
    return out


def _swaps(rooms, cells: dict[str, Cell], rid: str, grid: float, fixed: frozenset[str] = frozenset()):
    """(partner id, new cells) for every room ``rid`` can trade places with. ``fixed``: rooms that stay where they are
    (the room a home is entered through: its front door stays in the room it opens into)."""
    if rid in fixed:
        return
    by_id = {r.id: r for r in rooms}
    me = by_id[rid]
    door = math.ceil(STRETCH_DOOR_MM / grid - 1e-9)
    together = _pairs(rooms, cells, door)
    mine = _attached(rooms, rid)
    for x in rooms:
        if x.id == rid or x.id in fixed or x.type not in SWAP_TYPES or x.unit != me.unit or x.attached_to is not None:
            continue
        theirs = _attached(rooms, x.id)
        if len(theirs) != len(mine):
            continue  # a room with its own bath trades only with another that has one
        (ax, ay, aw, ah), (bx, by, bw, bh) = cells[rid], cells[x.id]
        if not (_fits(me.spec, bw, bh, grid) and _fits(x.spec, aw, ah, grid)):
            continue
        new = dict(cells)
        new[rid], new[x.id] = cells[x.id], cells[rid]
        ok = True
        for a, b in zip(mine, theirs):
            if not (_fits(by_id[a].spec, cells[b][2], cells[b][3], grid)
                    and _fits(by_id[b].spec, cells[a][2], cells[a][3], grid)):
                ok = False
                break
            new[a], new[b] = cells[b], cells[a]
        if ok and together <= _pairs(rooms, new, door):
            yield x.id, new


def _targets(c: Candidate) -> list[tuple[int, str]]:
    """(level, room id) of the rooms worth moving: a kitchen or master bedroom off its exact zone first, then the rooms
    of any Vastu rule not fully met (a pooja room out of the north-east, say)."""
    out = [(ra.level, ra.room_id) for ra in c.vastu.anchors.rooms if ra.status != "exact"]
    for o in c.vastu.outcomes:
        if o.outcome in ("not_met", "partly_met") and o.level is not None:
            out += [(o.level, rid) for rid in o.room_ids]
    return list(dict.fromkeys(out))


def swap_candidate(c: Candidate, grids: tuple[float, ...]) -> Candidate:
    """``c`` with a room that misses its Vastu zone (a kitchen or master bedroom first) swapped with a room standing
    there, where that is better and no worse in every other way (else ``c``)."""
    if c.vastu is None or c.vastu.anchors is None:
        return c
    prefs = Preferences.model_validate(c.plan.preferences or {})
    if not prefs.vastu_enabled:
        return c
    fp = c.plan.plot.footprint
    best = c
    for _ in range(SWAP_ROUNDS):
        found: list[Candidate] = []
        for level, rid in _targets(best):
            fl = best.plan.floor(level)
            if fl is None or not any(r.id == rid for r in fl.rooms):
                continue
            grid, cells = next(((g, q) for g in grids if (q := _cells(fl, fp, g))), (0.0, {}))
            if not cells:
                continue
            rooms = _instances(best.plan, level)
            entered = frozenset(x for o in fl.openings if o.kind in ENTRY_KINDS for x in o.rooms)
            for _pid, new_cells in _swaps(rooms, cells, rid, grid, entered):
                cand = _with_floor(best, level, rooms, new_cells, grid, prefs)
                if cand is not None and _better(cand, best):
                    found.append(cand)
        if not found:
            break
        best = max(found, key=lambda x: (len(_anchors_exact(x)), -len(x.vastu.violations), x.vastu.score or 0.0,
                                         x.score.total))
    return best

