"""When no layout fits: try the changes most likely to make the request fit, and keep the ones that really do.

Each alternative is the user's own request with one change (one kitchen instead of one per floor, no lift, one house
instead of twin homes, parking only if it fits, a bedroom fewer). It is run through the same engine; only the ones that
produce at least one valid plan are offered, each with the exact requirements so the user can generate it with one
click. Nothing is changed for the user without their choice.
"""
from __future__ import annotations

import copy
import time
from collections.abc import Callable
from dataclasses import dataclass

from app.core.config import Settings
from app.core.logging import get_logger
from app.planning.generator import GenerationCancelled, LayoutGenerator, stilt_homes_fit
from app.planning.sizing import has_kitchen
from app.schemas.requirements import RequirementsInput
from app.services.requirements import floor_name, validate_requirements

log = get_logger("alternatives")

MAX_TRIED = 8  # alternatives run at most (a narrow plot's stilt option comes first: the others keep their places)
MAX_KEPT = 2  # stop once this many work
MIN_TRY_S = 20.0  # no point starting a try with less time than this left
FLATS = ("flats_per_floor", "apartment")  # every floor its own home: a kitchen on each is the point


@dataclass
class Alternative:
    key: str
    title: str
    detail: str
    data: dict  # RequirementsInput as JSON


def _rooms(f: dict) -> list[dict]:
    return f.get("rooms") or []


def _stilt_homes(inp: RequirementsInput, base: dict) -> Alternative | None:
    """A narrow plot of separate homes (a home with its own kitchen on each floor, sharing a staircase) that has no room
    for the stair lobby and a home on the ground floor: the cars on an open stilt floor below, every home one storey up.
    The test is the generator's own (``stilt_homes_fit``), so the failure page's hint and this offer agree."""
    b = base.get("building") or {}
    if b.get("house_type") != "independent" or b.get("basement") or b.get("lift"):
        return None  # (the cheap checks first: validation below is only for the plots that could be offered this)
    v = validate_requirements(inp)
    if v.status != "ok" or v.normalized is None or not stilt_homes_fit(v.normalized):
        return None
    homes = [f for f in v.normalized.floors if f.level >= 0 and has_kitchen(f.rooms)]
    d = copy.deepcopy(base)
    d["building"].update({"house_type": "stilt", "floors": max(f.level for f in v.normalized.floors) + 2, "parking": True})
    for f in d["floors"]:
        f["level"] += 1
        if f.get("same_as") is not None:
            f["same_as"] += 1
    d["floors"].insert(0, {"level": 0, "rooms": [], "use": "home", "same_as": None})
    n = len(homes)
    open_kitchen = any(r.get("open_kitchen") for f in base.get("floors", []) for r in _rooms(f))
    return Alternative("stilt_homes", "Open stilt parking below, the homes above",
                       f"The ground floor is an open parking floor with the staircase, and each of your {n} homes moves up "
                       f"one storey ({n + 1} storeys in all); every room stays as you asked. On this narrow plot the stair "
                       "lobby and a home's rooms do not fit side by side on one floor, but they do above an open parking "
                       "floor." + (" An open kitchen that does not fit is planned as a kitchen room." if open_kitchen else ""), d)


def proposals(inp: RequirementsInput) -> list[Alternative]:
    """The changes worth trying for this request, least disruptive first."""
    base = inp.model_dump(mode="json")
    b = base.get("building") or {}
    out: list[Alternative] = []

    if b.get("basement") and b.get("basement_use") == "parking" and b.get("basement_level", "below") == "below":
        # a car lift's bay on the road is what the plot often cannot spare: cars on an open ground floor need none
        d = copy.deepcopy(base)
        d["building"]["basement_level"] = "ground"
        out.append(Alternative("ground_parking", "Parking at ground level instead of a car lift",
                               "An open stilt floor for the cars, with the homes from the first floor up; no car lift is "
                               "needed, and the passenger lift stays.", d))
    stilt = _stilt_homes(inp, base)
    if stilt is not None:
        out.insert(0, stilt)  # a narrow plot's usual answer, keeping every room and kitchen: first
    kitchens = sorted(f["level"] for f in base.get("floors", []) if any(r.get("type") == "kitchen" for r in _rooms(f)))
    dining = [f["level"] for f in base.get("floors", []) if f["level"] >= 0 and any(r.get("type") == "dining" for r in _rooms(f))
              and any(r.get("type") == "living" for r in _rooms(f))]
    if len(kitchens) > 1 and dining:
        # separate homes on each floor share a stair lobby; one living-and-dining hall per home leaves room for it
        d = copy.deepcopy(base)
        for f in d["floors"]:
            if f["level"] in dining:
                f["rooms"] = [r for r in _rooms(f) if r.get("type") != "dining"]
        out.append(Alternative("living_dining", "Living and dining as one hall",
                               "Each home's dining area is part of its living room instead of a separate room; every "
                               "floor stays its own home with the shared staircase at the entrance.", d))
    if len(kitchens) > 1 and b.get("house_type") not in FLATS:
        d = copy.deepcopy(base)
        for f in d["floors"]:
            if f["level"] != kitchens[0]:
                f["rooms"] = [r for r in _rooms(f) if r.get("type") != "kitchen"]
        names = [floor_name(lv) for lv in kitchens[1:]]
        upper = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        out.append(Alternative("one_kitchen", f"One kitchen, on the {floor_name(kitchens[0])}",
                               f"Leaves out the kitchen on the {upper}; everything else stays as you asked.", d))
    if b.get("lift"):
        d = copy.deepcopy(base)
        d["building"]["lift"] = False
        out.append(Alternative("no_lift", "No lift", "The staircase only; everything else stays as you asked.", d))
    if b.get("house_type") == "twin":
        d = copy.deepcopy(base)
        d["building"]["house_type"] = "independent"
        out.append(Alternative("one_house", "One house instead of twin homes",
                               "The whole plot for one home, so each floor has the full width.", d))
        if b.get("lift") and b.get("parking") and b.get("parking_required"):
            # each twin home has half the frontage: often neither change alone is enough, both together are
            d = copy.deepcopy(base)
            d["building"]["lift"] = False
            d["building"]["parking_required"] = False
            out.append(Alternative("twin_light", "Twin homes without the lift, parking only if it fits",
                                   "Keeps the two homes and every room; each home's half of the plot is too narrow for "
                                   "a lift core and a car bay beside its rooms.", d))
    if b.get("parking") and b.get("parking_required"):
        d = copy.deepcopy(base)
        d["building"]["parking_required"] = False
        out.append(Alternative("parking_if_fits", "Parking only if it fits",
                               "The car parking is kept when there is room for it, left out otherwise.", d))
    # a bedroom fewer, on the floor with the most rooms (never the master bedroom)
    crowded = max(base.get("floors", []), key=lambda f: sum(r.get("count", 1) for r in _rooms(f)), default=None)
    if crowded is not None:
        beds = [r for r in _rooms(crowded) if r.get("type") == "bedroom" and not r.get("is_master")]
        if beds and sum(r.get("count", 1) for r in _rooms(crowded) if r.get("type") == "bedroom") > 1:
            d = copy.deepcopy(base)
            floor = next(f for f in d["floors"] if f["level"] == crowded["level"])
            victim = next(r for r in reversed(_rooms(floor)) if r.get("type") == "bedroom" and not r.get("is_master"))
            if victim.get("count", 1) > 1:
                victim["count"] -= 1
            else:
                floor["rooms"].remove(victim)
            out.append(Alternative("one_bedroom_less", f"One bedroom fewer on the {floor_name(crowded['level'])}",
                                   "Frees a room's worth of space on the fullest floor.", d))
    out += _small_plot_homes(base, kitchens)
    return out


def _small_plot_homes(base: dict, kitchens: list[int]) -> list[Alternative]:
    """A separate home on every floor of a small plot: the shared staircase and its landing leave too little beside
    them for a bedroom as well. Two ways that fit: a studio (one room, kitchen, bath) on each floor, or one family
    over all the floors (living room and kitchen on the first, a bedroom with its bath on each floor above)."""
    homes = [f for f in base.get("floors", []) if f["level"] in kitchens]
    if len(homes) < 2 or not any(r.get("type") == "bedroom" for f in homes for r in _rooms(f)):
        return []
    out: list[Alternative] = []
    beds = [sum(r.get("count", 1) for r in _rooms(f) if r.get("type") == "bedroom") for f in homes]
    if max(beds) > 1:
        # one bedroom fewer on every floor at once: each home a 1BHK
        d = copy.deepcopy(base)
        for f in d["floors"]:
            if f["level"] in kitchens:
                f["rooms"] = [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom"}, {"type": "bathroom"}]
        out.append(Alternative("one_bhk_per_floor", "A 1BHK on each floor",
                               "Every floor stays a home of its own with a living room, kitchen, one bedroom and a "
                               "bathroom; on this plot a second bedroom does not fit beside the shared staircase.", d))
    studio = [{"type": "living"}, {"type": "kitchen"}, {"type": "bathroom"}]
    d = copy.deepcopy(base)
    for f in d["floors"]:
        if f["level"] in kitchens:
            f["rooms"] = copy.deepcopy(studio)
    out.append(Alternative("studio_per_floor", "A studio (1RK) on each floor",
                           "Every floor stays a home of its own: one room to live and sleep in, a kitchen and a bathroom. "
                           "The shared staircase and its landing leave too little room beside them for a bedroom too.", d))
    if base.get("building", {}).get("house_type") not in FLATS:
        first = kitchens[0]
        upper = [f for f in base.get("floors", []) if f["level"] > first]
        if upper:
            d = copy.deepcopy(base)
            beds = sum(r.get("count", 1) for f in homes for r in _rooms(f) if r.get("type") == "bedroom")
            for f in d["floors"]:
                if f["level"] == first:
                    f["rooms"] = copy.deepcopy(studio)
                elif f["level"] > first:
                    f["rooms"] = [{"type": "bedroom", "attached_bathroom": True}]
            n = len(upper)
            out.append(Alternative(
                "one_home_spread", "One family over all the floors",
                f"One home with one staircase: the living room, kitchen and a bathroom on the {floor_name(first)}, and a "
                f"bedroom with its own bathroom on each floor above ({n} bedroom{'s' if n > 1 else ''}"
                f"{f' instead of {beds}' if beds != n else ''}).", d))
    return out


def vastu_proposals(inp: RequirementsInput) -> list[Alternative]:
    """Changes worth trying when the plans work but Vastu comes out poorly, least disruptive first: one home with an
    inside staircase (no separate stair lobby taking a front corner), parking only if it fits or none (a parking bay
    must stand on the road side), and one living-and-dining hall (more freedom for the key rooms)."""
    base = inp.model_dump(mode="json")
    b = base.get("building") or {}
    floors = [f for f in base.get("floors", []) if f["level"] >= 0]
    out: list[Alternative] = []
    upper_kitchen = any(r.get("type") == "kitchen" for f in floors if f["level"] > 0 for r in _rooms(f))
    if b.get("house_type", "independent") == "independent" and len(floors) in (2, 3) and not upper_kitchen:
        d = copy.deepcopy(base)
        d["building"]["house_type"] = "duplex" if len(floors) == 2 else "triplex"
        name = "duplex" if len(floors) == 2 else "triplex"
        out.append(Alternative("inside_stair", f"One home with an inside staircase ({name})",
                               "The staircase stands inside the home instead of in a stair lobby at the entrance, so "
                               "the front corners stay free for the rooms Vastu wants there.", d))
    if b.get("parking") and b.get("parking_required"):
        d = copy.deepcopy(base)
        d["building"]["parking_required"] = False
        out.append(Alternative("parking_if_fits", "Parking only if it fits",
                               "The car parking is kept where it does not cost a key Vastu placement.", d))
    if b.get("parking"):
        d = copy.deepcopy(base)
        d["building"]["parking"] = False
        d["building"]["parking_required"] = False
        out.append(Alternative("no_parking", "Without car parking",
                               "The road side is free for the entrance and the rooms Vastu wants there.", d))
    with_dining = [f["level"] for f in floors if any(r.get("type") == "dining" for r in _rooms(f))
                   and any(r.get("type") == "living" for r in _rooms(f))]
    if with_dining:
        d = copy.deepcopy(base)
        for f in d["floors"]:
            if f["level"] in with_dining:
                f["rooms"] = [r for r in _rooms(f) if r.get("type") != "dining"]
        out.append(Alternative("living_dining_vastu", "Living and dining as one hall",
                               "One hall instead of two rooms leaves more freedom to place the kitchen, bedrooms and "
                               "entrance where Vastu prefers them.", d))
    return out


VASTU_ALT_BELOW = 70.0  # a first option's Vastu score below this (or two strict breaks) is worth trying changes for
VASTU_ALT_GAIN = 8.0  # a change is offered when its best plan's Vastu score is at least this much higher ...
VASTU_ALT_TRIES = 3


def find_better_vastu(inp: RequirementsInput, settings: Settings, base_score: float, base_breaks: int,
                      cancel: Callable[[], bool] = lambda: False) -> list[dict]:
    """Run the Vastu proposals through the engine; keep those whose first plan meets Vastu clearly better (a higher
    score by VASTU_ALT_GAIN, or fewer strict breaks). All tries together take at most one generation's time limit."""
    limit = settings.generation_timeout_seconds
    deadline = min(time.monotonic() + limit, settings.job_deadline_at or float("inf"))  # (never past the job's end)
    found: list[dict] = []
    for alt in vastu_proposals(inp)[:VASTU_ALT_TRIES]:
        left = deadline - time.monotonic()
        if cancel() or len(found) >= MAX_KEPT or left < MIN_TRY_S:
            break
        s = settings.model_copy(update={"generation_timeout_seconds": min(left, max(30.0, limit / 2))})
        try:
            v = validate_requirements(RequirementsInput.model_validate(alt.data))
            if v.status != "ok" or v.normalized is None:
                continue
            out = LayoutGenerator(v.normalized, s, cancel=cancel).run()
        except GenerationCancelled:
            raise
        except Exception:  # noqa: BLE001 - a failed alternative is simply not offered
            log.warning("vastu alternative %s failed to run", alt.key)
            continue
        if not out.candidates:
            continue
        best = out.candidates[0]
        score, breaks = best.vastu.score or 0.0, len(best.vastu.violations)
        log.info("vastu alternative %s: vastu %.1f (was %.1f), breaks %d (was %d)", alt.key, score, base_score, breaks,
                 base_breaks)
        if score >= base_score + VASTU_ALT_GAIN or breaks < base_breaks:
            found.append({"key": alt.key, "title": alt.title, "detail": alt.detail, "options": len(out.candidates),
                          "dropped_rooms": out.dropped_rooms, "requirements": alt.data,
                          "vastu_score": round(score, 1), "breaks": breaks})
    return found


def find_working(inp: RequirementsInput, settings: Settings, cancel: Callable[[], bool] = lambda: False,
                 progress: Callable[[str], None] = lambda title: None) -> list[dict]:
    """Run the proposals through the engine and return those that produce plans. All tries together take at most one
    generation's time limit (each at most half of it), so a failed job never runs on for long."""
    limit = settings.generation_timeout_seconds
    deadline = min(time.monotonic() + limit, settings.job_deadline_at or float("inf"))  # (never past the job's end)
    found: list[dict] = []
    for alt in proposals(inp)[:MAX_TRIED]:
        left = deadline - time.monotonic()
        if cancel() or len(found) >= MAX_KEPT or left < MIN_TRY_S:
            break
        s = settings.model_copy(update={"generation_timeout_seconds": min(left, max(30.0, limit / 2))})
        try:
            alt_inp = RequirementsInput.model_validate(alt.data)
            v = validate_requirements(alt_inp)
            if v.status != "ok" or v.normalized is None:
                continue
            progress(alt.title)
            t0 = time.perf_counter()
            out = LayoutGenerator(v.normalized, s, cancel=cancel).run()
        except GenerationCancelled:
            raise
        except Exception:  # noqa: BLE001 - a failed alternative is simply not offered
            log.warning("alternative %s failed to run", alt.key)
            continue
        log.info("alternative %s: %d options in %.1fs", alt.key, len(out.candidates), time.perf_counter() - t0)
        if out.candidates:
            found.append({"key": alt.key, "title": alt.title, "detail": alt.detail, "options": len(out.candidates),
                          "dropped_rooms": out.dropped_rooms, "requirements": alt.data})
    return found
