"""Shared building blocks for scenario files: room programs and request builders."""
from __future__ import annotations


def R(t, **kw):
    return {"type": t, **kw}


# ---------------------------------------------------------------- room programs
P1 = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]
P2 = [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")]
P3 = [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom", count=2), R("bathroom")]
P2X = P2 + [R("pooja"), R("utility")]
P3X = P3 + [R("pooja"), R("study"), R("store")]
U_LOUNGE2 = [R("family_lounge"), R("bedroom", count=2, attached_bathroom=True)]
U_1BED = [R("family_lounge"), R("bedroom", attached_bathroom=True)]
U_BED_ONLY = [R("bedroom", attached_bathroom=True)]
U_STUDY = [R("family_lounge"), R("study"), R("bedroom", attached_bathroom=True)]
U_FLAT = [R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom", attached_bathroom=True)]
U_FLAT_FULL = U_FLAT + [R("dining"), R("bathroom", required=False)]
G_SMALL = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]

FACINGS = ["north", "east", "south", "west"]


def plot(w, l, unit="ft", facing="east", setbacks=None, **extra):
    p = {"width": w, "length": l, "unit": unit, "facing": facing, **extra}
    if setbacks:
        p["setbacks"] = dict(zip(("front", "rear", "left", "right"), setbacks))
        p["setbacks_known"] = True
    return p


def req(name, expect, plot_, floors, parking=None, parking_required=False, vastu=False, confirm=True,
        checks=(), strength="balanced", profile=None, **extra):
    """``checks`` names per-candidate assertions from scripts.scenario_matrix.CHECKS (applied to every option)."""
    data = {
        "plot": plot_,
        "building": {"floors": len(floors), "parking": parking, "parking_required": parking_required},
        "floors": [{"level": i, "rooms": rooms} for i, rooms in enumerate(floors)],
        "preferences": {"vastu_enabled": vastu, "vastu_strength": strength, **({"vastu_profile": profile} if profile else {})},
        "confirmed_assumptions": ["provisional_footprint"] if confirm else [],
    }
    data.update(extra)
    return {"name": name, "expect": expect, "data": data, "checks": list(checks)}
