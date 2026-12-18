"""Room programs used by the campaign. Each program is a list of RoomRequirement dicts (the API's input form)."""
from __future__ import annotations

import copy


def R(t: str, **kw) -> dict:
    return {"type": t, **kw}


PROGRAMS: dict[str, list[dict]] = {
    "1BHK": [R("living"), R("kitchen"), R("bedroom"), R("bathroom")],
    "2BHK": [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"),
             R("bathroom")],
    "3BHK": [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True),
             R("bedroom", count=2), R("bathroom")],
    "2BHK+PU": [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"),
                R("bathroom"), R("pooja"), R("utility")],
    "3BHK+PSS": [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True),
                 R("bedroom", count=2), R("bathroom"), R("pooja"), R("study"), R("store")],
    "3BHK-ATT": [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True),
                 R("bedroom", count=2, attached_bathroom=True), R("bathroom", required=False)],
    "2BHK-OPENK": [R("living"), R("dining"), R("kitchen", open_kitchen=True), R("bedroom", is_master=True,
                   attached_bathroom=True), R("bedroom"), R("bathroom")],
    "2BHK-OPT": [R("living"), R("dining", required=False, priority="low"), R("kitchen"),
                 R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom"),
                 R("study", required=False, priority="low"), R("store", required=False, priority="low")],
    "2BHK-SIZED": [R("living", target_area=220, min_width=12, priority="high"), R("dining"), R("kitchen", target_area=100),
                   R("bedroom", is_master=True, attached_bathroom=True, target_area=160, min_width=11), R("bedroom"),
                   R("bathroom")],
    "2BHK-LOUNGE": [R("living"), R("kitchen"), R("family_lounge"), R("bedroom", is_master=True, attached_bathroom=True),
                    R("bedroom"), R("bathroom")],
    "2BHK-DH": [R("living", double_height=True), R("dining"), R("kitchen"),
                R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")],
    # upper floors of a family home
    "U-LOUNGE2": [R("family_lounge"), R("bedroom", count=2, attached_bathroom=True)],
    "U-1BED": [R("family_lounge"), R("bedroom", attached_bathroom=True)],
    "U-STUDY": [R("family_lounge"), R("study"), R("bedroom", attached_bathroom=True)],
    # stilt-floor contents
    "STILT-EMPTY": [],
    "STILT-STORE": [R("store")],
    "STILT-STORE-BATH": [R("store"), R("bathroom")],
    "STILT-BAD-BED": [R("bedroom")],
    # basement contents
    "BSMT-THEATRE": [R("family_lounge", label="Home Theatre"), R("store")],
    "BSMT-STORE2": [R("store", count=2)],
    "BSMT-BED": [R("bedroom"), R("bathroom")],
}

# bedroom / bathroom / ... counts a program asks for (the register's room-count columns)
COUNT_TYPES = ("bedroom", "kitchen", "bathroom", "pooja", "study", "utility", "store", "living", "dining", "family_lounge",
               "parking", "staircase")


def program(pid: str) -> list[dict]:
    return copy.deepcopy(PROGRAMS[pid])


def counts(rooms: list[dict]) -> dict[str, int]:
    out = {t: 0 for t in COUNT_TYPES}
    out.update(masters=0, attached=0, rooms=0)
    for r in rooms:
        n = int(r.get("count", 1))
        out[r["type"]] = out.get(r["type"], 0) + n
        out["rooms"] += n
        if r.get("attached_bathroom"):
            out["attached"] += n
            out["bathroom"] += n
            out["rooms"] += n
        if r.get("is_master"):
            out["masters"] += 1
    return out
