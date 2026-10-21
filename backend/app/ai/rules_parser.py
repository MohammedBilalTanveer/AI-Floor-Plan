"""Deterministic rule-based requirement parser (offline fallback, no LLM).

Handles the common phrasings of residential briefs: "30x40 ft", "1200 sq ft",
"east facing", "road on the north", "G+1", "2BHK", "two bathrooms", per-floor
sections ("ground floor should have ..."), parking "if feasible", Vastu and
setbacks. Anything it cannot read is left missing so the clarification flow
asks for it; it never invents a measurement.
"""
from __future__ import annotations

import re

from app.ai.base import ParseResult

WORDS = {"one": 1, "single": 1, "a": 1, "an": 1, "two": 2, "double": 2, "three": 3, "four": 4, "five": 5, "six": 6}
UNIT_FT = r"(?:ft|feet|foot|')"
UNIT_M = r"(?:m|mtr|mtrs|meters?|metres?)"
DIR = r"(north|south|east|west)"
NUM = r"(\d+|one|two|three|four|five|six|single|double)"

FLOOR_MARKERS = [
    (r"\bground floor\b|\bground level\b|\bgf\b", 0),
    (r"\bfirst floor\b|\b1st floor\b|\bupper floor\b|\bupstairs\b", 1),
    (r"\bsecond floor\b|\b2nd floor\b|\btop floor\b", 2),
]

ROOM_PATTERNS = [
    ("living", r"\b(living(?:\s*room)?|hall|drawing\s*room|lounge\s*cum\s*hall)\b"),
    ("kitchen", r"\bkitchen\b"),
    ("dining", r"\bdining\b"),
    ("pooja", r"\b(pooja|puja|prayer\s*room|mandir)\b"),
    ("study", r"\b(study|home\s*office|office\s*room|work\s*room)\b"),
    ("utility", r"\b(utility|wash\s*area)\b"),
    ("store", r"\b(store\s*room|storage\s*room|store)\b"),
    ("family_lounge", r"\b(family\s*(?:lounge|room|area|hall)|lounge)\b"),
    ("staircase", r"\b(stair\s*case|staircase|stairs?)\b"),
]


def _n(tok: str) -> int:
    return int(tok) if tok.isdigit() else WORDS.get(tok, 1)


def _segments(text: str) -> list[tuple[int | None, str]]:
    marks = []
    for pat, lvl in FLOOR_MARKERS:
        for m in re.finditer(pat, text):
            marks.append((m.start(), lvl))
    marks.sort()
    if not marks:
        return [(None, text)]
    segs = [(None, text[: marks[0][0]])]
    for i, (pos, lvl) in enumerate(marks):
        end = marks[i + 1][0] if i + 1 < len(marks) else len(text)
        segs.append((lvl, text[pos:end]))
    return segs


def _rooms_in(seg: str, notes: list[str]) -> list[dict]:
    rooms: list[dict] = []
    beds = 0
    bhk = re.search(r"(\d)\s*-?\s*bhk", seg)
    if bhk:
        beds = int(bhk.group(1))
        rooms.append({"type": "living", "count": 1})
        rooms.append({"type": "kitchen", "count": 1})
        notes.append(f"'{bhk.group(0).upper()}' read as {beds} bedroom(s) + living room + kitchen "
                     "(bathroom count and sizes are not implied).")
    m = re.search(NUM + r"\s+(?:bed\s*rooms?|bedrooms?|beds)\b", seg)
    if m:
        beds = max(beds, _n(m.group(1)))
    elif not beds and re.search(r"\bbed\s*room\b|\bbedroom\b", seg):
        beds = 1
    master = bool(re.search(r"\bmaster\b", seg))
    attached = bool(re.search(r"attached\s*(?:bath|toilet|washroom)|en[\s-]?suite", seg))
    if beds:
        if master and beds >= 1:
            rooms.append({"type": "bedroom", "count": 1, "is_master": True, "attached_bathroom": attached})
            if beds > 1:
                rooms.append({"type": "bedroom", "count": beds - 1})
        else:
            rooms.append({"type": "bedroom", "count": beds, "attached_bathroom": False} if not attached else
                         {"type": "bedroom", "count": beds, "attached_bathroom": True})
    mb = re.search(NUM + r"\s+(?:common\s+)?(?:bath\s*rooms?|bathrooms?|toilets?|washrooms?|baths|wc)\b", seg)
    baths = _n(mb.group(1)) if mb else (1 if re.search(r"\b(bathroom|toilet|washroom)\b", seg) and not attached else 0)
    if attached and beds:
        # attached baths already created; remaining are common
        baths = max(0, baths - (beds if not master else 1))
    if baths:
        rooms.append({"type": "bathroom", "count": baths})
    have = {r["type"] for r in rooms}
    for rtype, pat in ROOM_PATTERNS:
        if rtype in have:
            continue
        if re.search(pat, seg):
            if rtype == "staircase" and re.search(r"no\s+stair", seg):
                continue
            rooms.append({"type": rtype, "count": 1})
    return rooms


def parse_rules(prompt: str) -> ParseResult:
    text = prompt.lower().replace("×", "x").replace("’", "'").replace("‘", "'")
    text = re.sub(r"\s+", " ", text)
    data: dict = {"plot": {}, "building": {}, "floors": [], "preferences": {}}
    fields: list[str] = []
    notes: list[str] = []

    # ---------------------------------------------------------------- plot size
    dim = re.search(r"(\d+(?:\.\d+)?)\s*(" + UNIT_FT + "|" + UNIT_M + r")?\s*(?:x|by|\*)\s*(\d+(?:\.\d+)?)\s*("
                    + UNIT_FT + "|" + UNIT_M + r")?(?![\w])", text)
    unit = None
    if dim:
        a, b = float(dim.group(1)), float(dim.group(3))
        u = dim.group(2) or dim.group(4)
        if u:
            unit = "ft" if re.fullmatch(UNIT_FT, u) else "m"
        data["plot"]["width"], data["plot"]["length"] = a, b
        fields += ["plot.width", "plot.length"]
        notes.append(f"First plot dimension ({a:g}) is taken as the frontage along the road, second ({b:g}) as depth.")
    area = re.search(r"(\d[\d,]*(?:\.\d+)?)\s*(sq\.?\s*ft|sqft|square\s*feet|sq\.?\s*m\b|sqm|square\s*met(?:er|re)s?)", text)
    if area:
        data["plot"]["stated_area"] = float(area.group(1).replace(",", ""))
        fields.append("plot.stated_area")
        area_unit = "ft" if "ft" in area.group(2) or "feet" in area.group(2) else "m"
        unit = unit or area_unit
    if unit is None and dim:
        if re.search(r"\b(feet|ft)\b", text):
            unit = "ft"
        elif re.search(r"\b(meters?|metres?)\b", text):
            unit = "m"
    if unit:
        data["plot"]["unit"] = unit
        fields.append("plot.unit")

    # ---------------------------------------------------------------- orientation
    f = re.search(DIR + r"[\s-]*facing", text)
    if f:
        data["plot"]["facing"] = f.group(1)
        fields.append("plot.facing")
    roads = re.findall(r"road\s+(?:is\s+)?(?:on\s+|towards\s+|to\s+)?(?:the\s+)?" + DIR, text)
    roads += re.findall(DIR + r"(?:\s+side)?\s+road", text)
    if roads:
        data["plot"]["road_sides"] = list(dict.fromkeys(roads))
        fields.append("plot.road_sides")
    if "corner plot" in text:
        notes.append("Corner plot mentioned: please list every road side.")

    # ---------------------------------------------------------------- setbacks
    sb: dict[str, float] = {}
    for side, val in re.findall(r"(front|rear|back|left|right|side)\s+setback\s*(?:of|is|=|:)?\s*(\d+(?:\.\d+)?)", text):
        sb[side] = float(val)
    for val, side in re.findall(r"(\d+(?:\.\d+)?)\s*(?:ft|feet|m)?\s+(front|rear|back|left|right|side)\s+setbacks?", text):
        sb[side] = float(val)
    if sb:
        out = {"front": sb.get("front", 0.0), "rear": sb.get("rear", sb.get("back", 0.0)),
               "left": sb.get("left", sb.get("side", 0.0)), "right": sb.get("right", sb.get("side", 0.0))}
        data["plot"]["setbacks"] = out
        data["plot"]["setbacks_known"] = True
        fields.append("plot.setbacks")

    # ---------------------------------------------------------------- floors
    floors = None
    g = re.search(r"\bg\s*\+\s*(\d)\b", text)
    if g:
        floors = int(g.group(1)) + 1
    m = re.search(NUM + r"[\s-]*(?:floors?|stor(?:e)?y|stories|storeys|storied|level)\b", text)
    if m and floors is None:
        floors = _n(m.group(1))
    if floors is None and "duplex" in text:
        floors = 2
    segs = _segments(text)
    levels = {lvl for lvl, _ in segs if lvl is not None}
    if floors is None and levels:
        floors = max(levels) + 1
    if floors is None and re.search(r"single[\s-]*stor|one[\s-]*stor|ground floor only", text):
        floors = 1
    if floors:
        data["building"]["floors"] = floors
        fields.append("building.floors")

    # ---------------------------------------------------------------- rooms
    by_level: dict[int, list[dict]] = {}
    for lvl, seg in segs:
        rooms = _rooms_in(seg, notes)
        if not rooms:
            continue
        target = lvl if lvl is not None else 0
        if lvl is None and floors and floors > 1 and levels:
            # text before the first floor heading usually describes the plot / whole house
            if not re.search(r"bhk|bed", seg):
                continue
        merged = by_level.setdefault(target, [])
        for r in rooms:
            ex = next((x for x in merged if x["type"] == r["type"]), None)
            if ex is None:
                merged.append(r)
    for lvl in sorted(by_level):
        data["floors"].append({"level": lvl, "rooms": by_level[lvl]})
        fields.append(f"floors.{lvl}.rooms")

    # ---------------------------------------------------------------- parking
    if re.search(r"\b(parking|car\s*porch|garage|car\s*park)\b", text):
        if re.search(r"no\s+(?:car\s+)?parking|without\s+parking", text):
            data["building"]["parking"] = False
        else:
            data["building"]["parking"] = True
            optional = bool(re.search(r"(parking|garage|porch)[^.]{0,30}\b(if\s+(?:feasible|possible)|optional|if\s+space)", text))
            data["building"]["parking_required"] = not optional
        fields.append("building.parking")

    # ---------------------------------------------------------------- vastu
    if "vastu" in text or "vaastu" in text:
        neg = re.search(r"(no|without|ignore|don'?t|do not|not)\s+(?:need\s+|want\s+|follow\s+)?vaa?stu", text)
        data["preferences"]["vastu_enabled"] = not bool(neg)
        if re.search(r"strict(?:ly)?\s+vaa?stu|vaa?stu\s+(?:is\s+)?(?:very\s+)?important|fully\s+vaa?stu", text):
            data["preferences"]["vastu_strength"] = "high"
        fields.append("preferences.vastu_enabled")
    if re.search(r"(good|cross|maximum|more)\s+(ventilation|light)", text):
        data["preferences"]["ventilation_priority"] = "high"
        fields.append("preferences.ventilation_priority")

    for k in ("plot", "building", "preferences"):
        if not data[k]:
            data.pop(k)
    if not data.get("floors"):
        data.pop("floors", None)
    return ParseResult(data=data, fields=fields, notes=notes, provider="rules", prompt_version="rules-1.0")


class RulesRequirementParser:
    name = "rules"

    async def parse_requirements(self, prompt: str, context: dict) -> ParseResult:
        return parse_rules(prompt)


class MockRequirementParser:
    """Fixed payload for tests."""

    name = "mock"

    def __init__(self, payload: dict | None = None) -> None:
        self.payload = payload or {
            "plot": {"width": 30, "length": 40, "unit": "ft", "facing": "east", "road_sides": ["east"]},
            "building": {"floors": 1},
            "floors": [{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"},
                                              {"type": "bedroom", "count": 2}, {"type": "bathroom", "count": 1}]}],
        }

    async def parse_requirements(self, prompt: str, context: dict) -> ParseResult:
        return ParseResult(data=self.payload, fields=["plot.width", "plot.length"], provider="mock")
