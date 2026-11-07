"""Deterministic rule-based requirement parser (offline fallback, no LLM).

Handles the common phrasings of residential briefs: "30x40 ft", "1200 sq ft",
"east facing", "road on the north", "G+1", "2BHK", "two bathrooms", per-floor
sections ("ground floor should have ..."), parking "if feasible", Vastu,
setbacks, and house types / building features (duplex, stilt "S+2", twin,
flats per floor, apartments, basement, lift, outside stair, double height,
irregular plots). Anything it cannot read is left missing so the clarification flow
asks for it; it never invents a measurement.
"""
from __future__ import annotations

import re

from app.ai.base import ParseResult

WORDS = {"one": 1, "single": 1, "a": 1, "an": 1, "two": 2, "double": 2, "three": 3, "four": 4, "five": 5, "six": 6,
         "seven": 7, "eight": 8}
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


# House types, first match wins. "2BHK flat/apartment" alone is a single flat, not an apartment building.
HOUSE_TYPE_PATTERNS = [
    ("twin", r"\btwin\s+(?:house|houses|bungalows?|villas?|homes?)\b|semi[\s-]?detached"
             r"|two\s+(?:houses|homes|villas|bungalows)\s+(?:side\s+by\s+side|sharing)"),
    ("apartment", r"apartment\s+(?:building|block|complex|tower|project)|residential\s+(?:building|tower|complex)"
                  r"|\btower\b|housing\s+society"),
    ("flats_per_floor", r"(?:separate|independent|different)\s+(?:flats?|portions?|units?|houses?|homes?)\s+"
                        r"(?:on|for|in)\s+(?:each|every)\s+floor"
                        r"|each\s+floor\s+(?:as\s+|is\s+|will\s+be\s+)?(?:a\s+)?(?:separate|independent)\s+"
                        r"(?:flat|unit|portion|house|home)"
                        r"|builder\s+floors?|rental\s+(?:floor|portion|unit|flat)s?|floor[\s-]?wise\s+(?:flats|units)"),
    ("stilt", r"\bstilts?\b|\bs\s*\+\s*\d{1,2}\b"),
    ("triplex", r"\btriplex\b"),
    ("duplex", r"\bduplex\b"),
    ("independent", r"independent\s+(?:house|home|bungalow|villa)|\bbungalow\b|\bvilla\b"),
]
UNITS_PER_FLOOR = re.compile(r"(\d{1,2}|one|two|three|four|five|six|seven|eight)\s*(?:flats?|units?|apartments?|homes?)\s+"
                             r"(?:per|on\s+each|on\s+every|in\s+each|in\s+every)\s+floor")
IRREGULAR_PLOT = re.compile(r"(?:l[\s-]?shaped|irregular|odd[\s-]?shaped|trapezoid(?:al)?|triangular|pentagon(?:al)?"
                            r"|non[\s-]?rectangular)\s+(?:plot|site|land|piece)")
OUTSIDE_STAIR = re.compile(r"(?:external|outside|outdoor|exterior|separate|independent)\s+(?:stair\s*case|staircase|stairs?)"
                           r"|stairs?\s+(?:from|on)\s+(?:the\s+)?outside")


def _wanted(text: str, word: str) -> bool:
    """The word is asked for and not negated ("no lift", "without a basement")."""
    return bool(re.search(rf"\b{word}s?\b", text)) and not re.search(rf"(?:no|without|don'?t\s+need)\s+(?:a\s+|an\s+)?{word}", text)


def _house(text: str, data: dict, fields: list[str], notes: list[str]) -> None:
    """House type and building features. Only what the text says; nothing is inferred beyond the floor count."""
    b, plot = data["building"], data["plot"]
    kind = next((k for k, pat in HOUSE_TYPE_PATTERNS if re.search(pat, text)), None)
    upf = UNITS_PER_FLOOR.search(text)
    if upf:
        b["units_per_floor"] = _n(upf.group(1))
        fields.append("building.units_per_floor")
        if kind in (None, "independent", "flats_per_floor"):
            # several flats on each floor make an apartment building; one per floor is builder floors
            kind = "apartment" if (b["units_per_floor"] or 1) > 1 else "flats_per_floor"
    if kind is None and re.search(r"\b(?:apartment|flat)\b", text):
        notes.append("Read as a single flat: it is planned as a one-floor home. "
                     "For a whole building, say e.g. 'apartment building with 4 flats per floor'.")
    if kind:
        b["house_type"] = kind
        fields.append("building.house_type")
    s = re.search(r"\bs(?:tilts?)?\s*\+\s*(\d{1,2})\b", text)
    if kind == "stilt" and s and "floors" not in b:
        b["floors"] = int(s.group(1)) + 1  # the stilt floor counts as a storey
        fields.append("building.floors")
        notes.append(f"'S+{s.group(1)}' read as a stilt parking floor plus {s.group(1)} floor(s) above.")
    if kind == "triplex" and "floors" not in b:
        b["floors"] = 3
        fields.append("building.floors")
    if _wanted(text, "basement") or _wanted(text, "cellar"):
        b["basement"] = True
        fields.append("building.basement")
    if re.search(r"\b(?:shops?|showrooms?|commercial)\b", text):
        notes.append("Shops are not planned yet: the house is planned as homes only (a basement as parking or "
                     "storage).")
    if _wanted(text, "lift") or _wanted(text, "elevator"):
        b["lift"] = True
        fields.append("building.lift")
    if re.search(r"side\s+(?:door|entrance|entry|gate)", text):
        b["side_entrance"] = not re.search(r"(?:no|without)\s+(?:a\s+)?side\s+(?:door|entrance|entry|gate)", text)
        fields.append("building.side_entrance")
    if OUTSIDE_STAIR.search(text):
        b["stair_type"] = "external"
        fields.append("building.stair_type")
    if IRREGULAR_PLOT.search(text):
        plot["shape"] = "irregular"
        fields.append("plot.shape")
    if re.search(r"double[\s-]?height|mezzanine", text):
        living = next((r for f in data["floors"] for r in f["rooms"] if r["type"] in ("living", "family_lounge")), None)
        if living is not None:
            living["double_height"] = True
            if "mezzanine" in text:
                notes.append("'Mezzanine' read as a double-height living room.")
        else:
            notes.append("A double-height space was mentioned but no living room was found to apply it to.")


def _n(tok: str) -> int:
    return int(tok) if tok.isdigit() else WORDS.get(tok, 1)


# A floor named after its rooms ("3bhk on ground, 2 bedrooms on the first floor", "2 bedrooms upstairs").
TRAILING_FLOORS = [
    (r"ground(?:\s+(?:floor|level))?|downstairs", 0),
    (r"(?:first|1st|upper)\s+floor|upstairs", 1),
    (r"(?:second|2nd|top)\s+floor", 2),
]
FLOOR_NAMES = ["ground floor", "first floor", "second floor"]
ROOM_WORD = re.compile(r"bhk|bed|bath|toilet|kitchen|living|hall|dining|pooja|puja|study|lounge|store|utility")


def _lead_floor_names(text: str) -> str:
    """Move a trailing floor name to the front of its clause, so the rooms that follow belong to it."""
    out = []
    for clause in re.split(r"([.;,\n])", text):
        for pat, lvl in TRAILING_FLOORS:
            m = re.match(rf"^(\s*)(.*?\S)\s+(?:(?:on|in|at|for)\s+(?:the\s+)?)?(?:{pat})\s*$", clause)
            if m and ROOM_WORD.search(m.group(2)) and not any(re.search(fp, m.group(2)) for fp, _ in FLOOR_MARKERS):
                clause = f"{m.group(1)}{FLOOR_NAMES[lvl]} {m.group(2)}"
                break
        out.append(clause)
    return "".join(out)


def _segments(text: str) -> list[tuple[int | None, str]]:
    text = _lead_floor_names(text)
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
    # lists of roads: "roads on east and north", "east and north roads" (corner plots)
    d = r"(?:north|south|east|west)"
    for m in re.finditer(rf"roads?\s+(?:are\s+|is\s+)?(?:on|towards|to|at|along)\s+(?:the\s+|both\s+)?"
                         rf"({d}(?:\s*(?:,|and|&)\s*(?:the\s+)?{d})+)", text):
        roads += re.findall(DIR, m.group(1))
    for m in re.finditer(rf"((?:{d}\s*(?:,|and|&)\s*)+{d})\s+(?:side\s+)?roads?", text):
        roads += re.findall(DIR, m.group(1))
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
    g = re.search(r"\bg\s*\+\s*(\d{1,2})\b", text)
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

    # ---------------------------------------------------------------- house type, building features
    _house(text, data, fields, notes)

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
