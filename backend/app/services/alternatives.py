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
from app.planning.generator import GenerationCancelled, LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import floor_name, validate_requirements

log = get_logger("alternatives")

MAX_TRIED = 4  # alternatives run at most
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


def proposals(inp: RequirementsInput) -> list[Alternative]:
    """The changes worth trying for this request, least disruptive first."""
    base = inp.model_dump(mode="json")
    b = base.get("building") or {}
    out: list[Alternative] = []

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
    return out


def find_working(inp: RequirementsInput, settings: Settings, cancel: Callable[[], bool] = lambda: False,
                 progress: Callable[[str], None] = lambda title: None) -> list[dict]:
    """Run the proposals through the engine and return those that produce plans. All tries together take at most one
    generation's time limit (each at most half of it), so a failed job never runs on for long."""
    limit = settings.generation_timeout_seconds
    deadline = time.monotonic() + limit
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
