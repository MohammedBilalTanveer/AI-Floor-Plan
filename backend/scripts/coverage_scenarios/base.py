"""Case construction and the a-priori expectation model of the full-coverage campaign.

A case is a plain dict: identity and factor columns (what the register shows), the exact ``RequirementsInput`` payload
sent to the engine (``input``), and an expected outcome fixed *before* the run:

* the documented domain rules (house_types.py, services/requirements.py) give EXPECTED_INVALID /
  NEEDS_CLARIFICATION for briefs the engine must reject or question;
* otherwise a coarse area-capacity estimate, independent of the solver, gives PASS (comfortably fits),
  EXPECTED_INFEASIBLE (cannot fit) or BORDERLINE (either is acceptable). Narrow footprints are always BORDERLINE.

``accept`` lists every actual status that counts as "as expected" for the case.
"""
from __future__ import annotations

import copy
import hashlib
import json

from app.domain.catalog import CATALOG

from .house_programs import counts, program

FT_MM = 304.8
STOREY_LABEL = {1: "G", 2: "G+1", 3: "G+2", 4: "G+3", 5: "G+4", 6: "G+5", 7: "G+6"}
HT_CODE = {"independent": "IND", "duplex": "DUP", "triplex": "TRI", "stilt": "STL", "flats_per_floor": "FPF",
           "twin": "TWN", "apartment": "APT"}
HT_LABEL = {"independent": "Independent house", "duplex": "Duplex", "triplex": "Triplex",
            "stilt": "Stilt parking + home above", "flats_per_floor": "Separate flat on each floor",
            "twin": "Twin / semi-detached houses", "apartment": "Apartment building"}

# Vastu configurations: id -> (enabled, profile, strength, focus, guidance)
VASTU = {
    "V0": (False, "vastu-common", "balanced", [], []),
    "VB": (True, "vastu-common", "balanced", [], []),
    "VH": (True, "vastu-common", "high", [], []),
    "VL": (True, "vastu-common", "low", [], []),
    "VDB": (True, "vastu-detailed", "balanced", [], []),
    "VPP": (True, "vastu-planwright-priority", "balanced", [], []),
    "VF": (True, "vastu-common", "balanced", ["main_entrance", "kitchen", "master_bedroom"], []),
    # an accepted AI-guided strategy as the engine receives it (zones only; strength high, as services/vastu_recommendations)
    "VG": (True, "vastu-common", "high", [], [{"room_type": "staircase", "zones": ["SW", "S", "W"]},
                                              {"room_type": "bedroom", "zones": ["SW", "W", "S"]},
                                              {"room_type": "pooja", "zones": ["NE"]}]),
}

SETBACKS = {  # ft: front, rear, left, right
    "SB-UNK": None, "SB-0": (0, 0, 0, 0), "SB-TYP": (5, 3, 3, 3), "SB-LRG": (10, 6, 5, 5), "SB-FR": (8, 2, 3, 3),
    "SB-LR": (3, 3, 1, 6), "SB-UNCONF": (5, 3, 3, 3),
}

ALL_STATUSES = ("PASS", "PARTIAL", "FAIL", "EXPECTED_INFEASIBLE", "EXPECTED_INVALID", "NEEDS_CLARIFICATION", "TIMEOUT",
                "ERROR", "NOT_APPLICABLE", "NOT_RUN")
OK_PLAN = ("PASS", "PARTIAL")
ACCEPT = {
    "PASS": OK_PLAN,
    "EXPECTED_INFEASIBLE": ("EXPECTED_INFEASIBLE",) + OK_PLAN,  # planning more than estimated is never a defect
    "BORDERLINE": ("EXPECTED_INFEASIBLE",) + OK_PLAN,
    # an apartment's plate fit is checked while reading the brief (FOOTPRINT_TOO_SMALL), so "does not fit" is invalid there
    "BORDERLINE_APT": ("EXPECTED_INFEASIBLE", "EXPECTED_INVALID") + OK_PLAN,
    "EXPECTED_INVALID": ("EXPECTED_INVALID",),
    "NEEDS_CLARIFICATION": ("NEEDS_CLARIFICATION",),
    "INVALID_OR_CLARIFY": ("EXPECTED_INVALID", "NEEDS_CLARIFICATION"),
    "INVALID_OR_INFEASIBLE": ("EXPECTED_INVALID", "EXPECTED_INFEASIBLE"),
    "EITHER": ("EXPECTED_INFEASIBLE", "EXPECTED_INVALID", "NEEDS_CLARIFICATION") + OK_PLAN,
    "NOT_APPLICABLE": ("NOT_APPLICABLE",),
}


def _need_m2(rooms: list[dict]) -> float:
    n = 0.0
    for r in rooms:
        c = int(r.get("count", 1))
        n += CATALOG[r["type"]].min_area_m2 * c
        if r.get("attached_bathroom"):
            n += CATALOG["bathroom"].min_area_m2 * c
    return n


def expectation(case: dict) -> tuple[str, str]:
    """(expected outcome, why) from the documented rules and a coarse area estimate; never from running the engine."""
    ht, st = case["house_type"], case["storeys"]
    w_mm, d_mm = case["width"] * FT_MM, case["depth"] * FT_MM
    sb = case["setbacks"]
    psb = ((case.get("input") or {}).get("plot") or {}).get("setbacks")
    if isinstance(psb, dict):  # a patched brief: what the engine reads, not the named preset
        sb = (psb.get("front", 0), psb.get("rear", 0), psb.get("left", 0), psb.get("right", 0))
    if sb is not None:
        fw, fd = w_mm - (sb[2] + sb[3]) * FT_MM, d_mm - (sb[0] + sb[1]) * FT_MM
    else:
        fw, fd = w_mm, d_mm
    fl = case["floor_programs"]
    # ---- rule-based rejections (house_types.py / services/requirements.py)
    if case.get("stair_type") == "external":
        return "EXPECTED_INVALID", "outside staircase is not built yet (UNSUPPORTED_FEATURE)"
    if fw < 4000 or fd < 4000:
        return "EXPECTED_INVALID", "buildable footprint side < 4.0 m (FOOTPRINT_TOO_SMALL)"
    if ht == "duplex" and st != 2 or ht == "triplex" and st != 3:
        return "INVALID_OR_CLARIFY", f"a {ht} has {2 if ht == 'duplex' else 3} floors (INPUT_CONFLICT + question)"
    if ht == "apartment":
        if st > 40:
            return "EXPECTED_INVALID", "apartments up to G+39"
        if st < 2:
            return "EXPECTED_INVALID", "apartment needs the stilt floor and a floor of flats"
        if case["units_per_floor"] is None:
            return "NEEDS_CLARIFICATION", "flats per floor not given"
        if case["units_per_floor"] < 2 or case["units_per_floor"] > 8:
            return "EXPECTED_INVALID", "2..8 flats per floor"
        if case["basement"]:
            return "EXPECTED_INVALID", "no basement for an apartment building (UNSUPPORTED_FEATURE)"
    elif st > 6:
        return "EXPECTED_INVALID", "houses up to G+5 (UNSUPPORTED_FEATURE)"
    if ht in ("stilt", "flats_per_floor") and st < 2:
        return "EXPECTED_INVALID", f"{ht} needs at least two floors"
    if ht == "twin":
        # each home's own share of the frontage (services/requirements.py MIN_TWIN_HOME_WIDTH_MM)
        units = (case.get("input") or {}).get("units") or []
        given = [u.get("share_pct") for u in units if u.get("share_pct") is not None]
        if len(given) == 1 and len(units) == 2:
            given.append(100 - given[0])
        narrowest = fw * min(given) / 100 if given else fw / 2
        if narrowest < 5000:
            return "EXPECTED_INVALID", "a twin home would be < 5.0 m wide (TWIN_HOME_TOO_NARROW)"
    g0 = next((rooms for lvl, rooms in fl if lvl == 0), [])
    if ht == "stilt" and any(r["type"] not in ("store", "bathroom", "parking", "staircase") for r in g0):
        return "EXPECTED_INVALID", "habitable room requested on the open stilt floor (INPUT_CONFLICT)"
    if case["setbacks_id"] == "SB-UNK" and not case.get("confirm_provisional", True):
        return "NEEDS_CLARIFICATION", "provisional footprint not confirmed"
    if case["units_per_floor"] and case["units_per_floor"] > 1 and ht != "apartment":
        return "EXPECTED_INVALID", "several flats on one floor make an apartment building"
    if case.get("expected_override"):
        return case["expected_override"]
    # ---- capacity estimate (catalog minimum areas, 14% for walls), per home / flat where the plot is shared
    area = fw * fd / 1e6
    if ht == "twin":
        area /= 2
    worst = 0.0
    if ht == "apartment":
        flat = fl[0][1] if fl else []
        per_flat = area * 0.70 / case["units_per_floor"]
        worst = _need_m2(flat) / 0.86 / per_flat
    else:
        core = st > 1 and ht in ("independent", "stilt", "flats_per_floor")
        for lvl, rooms in fl:
            if lvl < 0:
                continue
            need = _need_m2(rooms)
            if st > 1:
                need += CATALOG["staircase"].min_area_m2 + (3.0 if core else 0.0)
                if case["lift"]:
                    need += CATALOG["lift"].min_area_m2
            if lvl == 0 and (case["parking"] or ht == "stilt"):
                need += CATALOG["parking"].min_area_m2
            worst = max(worst, need / 0.86 / area)
    case["capacity_ratio"] = round(worst, 3)
    if ht == "apartment" and worst > 1.0:
        return "INVALID_OR_INFEASIBLE", f"flats need {worst:.0%} of their share of the plate"
    if worst > 1.0:
        return "EXPECTED_INFEASIBLE", f"minimum room areas need {worst:.0%} of the footprint"
    short = min(fw, fd) if ht != "twin" else min(fw / 2, fd)
    if ht == "apartment" and (short < 12000 or worst > 0.60):
        return "BORDERLINE_APT", f"apartment plate {fw / 1000:.1f} x {fd / 1000:.1f} m; capacity {worst:.0%}"
    if short < 7000:
        return "BORDERLINE", f"narrow footprint ({short / 1000:.1f} m short side); capacity {worst:.0%}"
    if worst <= 0.60:
        return "PASS", f"capacity {worst:.0%} of the footprint"
    return "BORDERLINE", f"capacity {worst:.0%} of the footprint"


def make_case(tier: str, suite: str, width: int, depth: int, house_type: str = "independent",
              floors: list | None = None, facing: str | None = "east", road_sides: list[str] | None = None,
              setbacks: str = "SB-UNK", lift: bool | None = False, parking: bool | None = False,
              parking_required: bool = False, basement: dict | None = None, units_per_floor: int | None = None,
              vastu: str = "VB", twin_units: list[dict] | None = None, floor_extra: dict | None = None,
              storeys: int | None = None, side_entrance: bool | None = None, tag: str = "",
              patch: dict | None = None, expected: tuple[str, str] | None = None, stair_type: str = "internal",
              confirm_provisional: bool = True, unit: str = "ft", notes: str = "") -> dict:
    """``floors``: program ids by storey, level 0 first ("" = no rooms listed); ``basement``: {"level": "below"|"ground",
    "use": "storage"|"parking", "program": id}; ``floor_extra``: {level: {"same_as": n, "use": ...}}."""
    floors = floors if floors is not None else ["2BHK"]
    storeys = storeys if storeys is not None else len(floors)
    fprogs = [(i, program(p) if p else []) for i, p in enumerate(floors)]
    if basement and basement.get("program"):
        fprogs = [(-1, program(basement["program"]))] + fprogs
    v_on, v_prof, v_str, v_focus, v_guid = VASTU[vastu]
    sb = SETBACKS[setbacks]
    plot = {"width": width, "length": depth, "unit": unit, "facing": facing,
            "road_sides": road_sides if road_sides is not None else ([facing] if facing else [])}
    if sb is not None:
        plot["setbacks"] = dict(zip(("front", "rear", "left", "right"), sb))
        plot["setbacks_known"] = setbacks != "SB-UNCONF"
    building = {"floors": storeys, "house_type": house_type, "parking": parking, "parking_required": parking_required,
                "lift": lift, "stair_type": stair_type}
    if units_per_floor is not None:
        building["units_per_floor"] = units_per_floor
    if side_entrance is not None:
        building["side_entrance"] = side_entrance
    if basement:
        building.update(basement=True, basement_level=basement.get("level", "below"),
                        basement_use=basement.get("use", "storage"))
    data = {
        "project_name": None,
        "plot": plot,
        "building": building,
        "floors": [{"level": lvl, "rooms": rooms} for lvl, rooms in fprogs],
        "preferences": {"vastu_enabled": v_on, "vastu_profile": v_prof, "vastu_strength": v_str, "vastu_focus": v_focus,
                        "vastu_guidance": v_guid},
        "confirmed_assumptions": ["provisional_footprint"] if (sb is None and confirm_provisional) else [],
    }
    for lvl, extra in (floor_extra or {}).items():
        fl = next((f for f in data["floors"] if f["level"] == lvl), None)
        if fl is None:
            fl = {"level": lvl, "rooms": []}
            data["floors"].append(fl)
        fl.update(extra)
    if twin_units:
        data["units"] = twin_units
    if patch:
        _deep_update(data, patch)
    # ---- identity
    ftag = (facing or "X")[0].upper() + ("" if not road_sides or road_sides == [facing] else
                                         "+" + "".join(s[0].upper() for s in road_sides)) + ("" if side_entrance is None else f"(side{int(side_entrance)})")
    pcode = "_".join(p or "0" for p in floors) or "none"
    bcode = "B0" if not basement else (f"B{basement.get('level', 'below')[0].upper()}{basement.get('use', 'storage')[0].upper()}"
                                         + (f"[{basement['program']}]" if basement.get("program") else ""))
    lcode = {True: "L1", False: "L0", None: "LA"}[lift]
    pk = "PKA" if parking is None else f"PK{int(bool(parking))}{int(parking_required)}"
    upf = f"-U{units_per_floor}" if units_per_floor else ""
    cid = (f"{tier}-{suite}-P-{width}x{depth}-{ftag}-{HT_CODE[house_type]}-{STOREY_LABEL.get(storeys, f'G+{storeys - 1}')}"
           f"{upf}-{lcode}-{pk}-{bcode}-{setbacks}-{vastu}-{pcode}" + (f"-{tag}" if tag else ""))
    upper = [p for lvl, p in fprogs if lvl >= 0]
    allrooms = [r for _, rooms in fprogs for r in rooms] + [r for u in (twin_units or []) for f in u.get("floors", [])
                                                           for r in f.get("rooms", [])]
    c = counts(allrooms)
    case = {
        "case_id": cid, "tier": tier, "suite": suite, "plot_id": f"P-{width}x{depth}", "width": width, "depth": depth,
        "plot_area": width * depth, "unit": unit, "house_type": house_type, "house_type_label": HT_LABEL[house_type],
        "storeys": storeys, "storey_label": STOREY_LABEL.get(storeys, f"G+{storeys - 1}"),
        "floor_config": " / ".join(p or "-" for p in floors), "units_per_floor": units_per_floor,
        "units": 2 if house_type == "twin" else (units_per_floor or 1),
        "house_a": twin_units[0].get("_prog") if twin_units else None,
        "house_b": twin_units[1].get("_prog") if twin_units and len(twin_units) > 1 else None,
        "lift": lift, "parking": parking, "parking_required": parking_required, "basement": bool(basement),
        "basement_level": (basement or {}).get("level"), "basement_use": (basement or {}).get("use"),
        "stair_type": stair_type, "facing": facing, "road_sides": plot["road_sides"], "setbacks_id": setbacks,
        "setbacks": sb, "setbacks_known": bool(sb is not None and setbacks != "SB-UNCONF"),
        "vastu_id": vastu, "vastu_enabled": v_on, "vastu_profile": v_prof if v_on else None,
        "vastu_strength": v_str if v_on else None, "vastu_focus": v_focus, "room_program": pcode,
        "room_counts": c, "floor_programs": [(lvl, rooms) for lvl, rooms in fprogs], "side_entrance": side_entrance,
        "confirm_provisional": confirm_provisional, "notes": notes, "capacity_ratio": None,
    }
    if expected:
        case["expected_override"] = expected
    for u in data.get("units", []):
        u.pop("_prog", None)
    case["input"] = data
    exp, why = expectation(case)
    case["expected"], case["expected_reason"] = exp, why
    case["accept"] = list(ACCEPT[exp])
    case.pop("floor_programs")
    case.pop("expected_override", None)
    del upper
    return case


def na_case(tier: str, suite: str, name: str, reason: str, **cols) -> dict:
    """A registered combination the current model cannot express: never executed, kept with its reason."""
    case = {"case_id": f"{tier}-{suite}-{name}", "tier": tier, "suite": suite, "plot_id": cols.get("plot_id"),
            "width": cols.get("width"), "depth": cols.get("depth"), "house_type": cols.get("house_type", "independent"),
            "house_type_label": HT_LABEL[cols.get("house_type", "independent")], "storeys": cols.get("storeys"),
            "expected": "NOT_APPLICABLE", "expected_reason": reason, "accept": ["NOT_APPLICABLE"], "input": None,
            "not_applicable": True, "notes": reason}
    return case


def _deep_update(a: dict, b: dict) -> None:
    for k, v in b.items():
        if isinstance(v, dict) and isinstance(a.get(k), dict):
            _deep_update(a[k], v)
        elif v is _DELETE:
            a.pop(k, None)
        else:
            a[k] = copy.deepcopy(v)


class _Delete:
    pass


_DELETE = _Delete()
DELETE = _DELETE


def input_hash(case: dict) -> str:
    return hashlib.sha256(json.dumps(case.get("input"), sort_keys=True, default=str).encode()).hexdigest()[:12]
