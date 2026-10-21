"""Requirement validation + normalization.

Detects missing, ambiguous and contradictory input, records assumptions with
provenance, and expands the room program into concrete room instances with
their design-default specs. Never invents critical measurements: missing plot
dimensions, unit, orientation or per-floor rooms always produce a question.
"""
from __future__ import annotations

from collections import Counter

from app.core.errors import ErrorCode
from app.domain.catalog import CATALOG
from app.domain.findings import Finding
from app.domain.plan import RoomSpecSnapshot
from app.domain.units import area_to_m2, from_mm, m2_to_area, to_mm
from app.schemas.requirements import (
    Assumption,
    ClarificationQuestion,
    NormalizedFloor,
    NormalizedRequirements,
    RequirementsInput,
    RequirementsValidation,
    RoomInstance,
    RoomRequirement,
)

MAX_FLOORS_SUPPORTED = 3
MAX_ROOMS_PER_FLOOR = 14
MIN_FOOTPRINT_SIDE_MM = 4000
ENTRANCE_HUBS = ("living", "dining", "family_lounge")
SHORT = {
    "living": "liv", "dining": "din", "kitchen": "kit", "bedroom": "bed", "bathroom": "bath",
    "staircase": "stair", "parking": "park", "pooja": "pooja", "utility": "util", "study": "study",
    "store": "store", "family_lounge": "lounge", "lobby": "lobby", "passage": "pass", "terrace": "terr",
}
MASTER_TARGET_M2 = 13.5
MASTER_MIN_M2 = 10.5
SECONDARY_BED_MIN_M2 = 7.5      # 2.7 x 2.8 m
SECONDARY_BED_MIN_LONG_MM = 2800
FLOOR_NAMES = {0: "Ground Floor", 1: "First Floor", 2: "Second Floor", 3: "Third Floor"}


def floor_name(level: int) -> str:
    return FLOOR_NAMES.get(level, f"Floor {level}")


def _spec_for(req: RoomRequirement | None, room_type: str, unit: str, findings: list[Finding], level: int,
              is_master: bool = False) -> RoomSpecSnapshot:
    cat = CATALOG[room_type]
    min_short = cat.min_short_mm
    min_area = cat.min_area_m2
    target = cat.target_area_m2
    if room_type == "bedroom":
        # one larger (master) room plus smaller secondary bedrooms, as in common building guidance
        if is_master:
            target, min_area = MASTER_TARGET_M2, MASTER_MIN_M2
        else:
            min_area = SECONDARY_BED_MIN_M2
    priority = "medium"
    required = True
    if req is not None:
        priority = req.priority
        required = req.required
        if req.target_area is not None:
            t = area_to_m2(req.target_area, unit)  # type: ignore[arg-type]
            if t < cat.min_area_m2:
                findings.append(Finding(
                    code="TARGET_BELOW_DEFAULT_MIN", severity="warning", category="dimensions", level=level,
                    message=(f"Requested {cat.label.lower()} area ({req.target_area:g} {unit}²) is below the "
                             f"design default minimum ({m2_to_area(cat.min_area_m2, unit):.0f} {unit}²). "
                             "Your value is used."),
                    suggestion="Confirm the smaller room is intentional."))
                min_area = round(t * 0.9, 2)
            target = max(t, min_area)
        if req.min_width is not None:
            mw = to_mm(req.min_width, unit)  # type: ignore[arg-type]
            if mw < cat.min_short_mm:
                findings.append(Finding(
                    code="WIDTH_BELOW_DEFAULT_MIN", severity="warning", category="dimensions", level=level,
                    message=f"Requested {cat.label.lower()} width is below the design default minimum; your value is used."))
            min_short = mw
    min_long = max(SECONDARY_BED_MIN_LONG_MM if (room_type == "bedroom" and not is_master) else cat.min_long_mm, min_short)
    return RoomSpecSnapshot(
        min_short_mm=min_short, min_long_mm=min_long, min_area_m2=min_area, target_area_m2=max(target, min_area),
        max_aspect=cat.max_aspect, exterior=cat.exterior, required=required, priority=priority,
    )


def validate_requirements(inp: RequirementsInput) -> RequirementsValidation:
    findings: list[Finding] = []
    questions: list[ClarificationQuestion] = []
    assumptions: list[Assumption] = []
    confirmed = set(inp.confirmed_assumptions)
    prov = dict(inp.provenance)

    def ask(qid: str, field: str, text: str, kind: str = "missing", options: list[str] | None = None) -> None:
        questions.append(ClarificationQuestion(id=qid, field=field, question=text, kind=kind, options=options))  # type: ignore[arg-type]

    def assume(aid: str, message: str, field: str | None = None, requires_confirmation: bool = False) -> None:
        a = Assumption(id=aid, message=message, field=field, requires_confirmation=requires_confirmation,
                       confirmed=aid in confirmed)
        assumptions.append(a)
        if requires_confirmation and not a.confirmed:
            ask(f"confirm:{aid}", field or aid, message + " Please confirm.", kind="confirm", options=["Confirm"])

    plot = inp.plot
    # ---------------------------------------------------------------- plot
    if plot.width is None:
        ask("plot.width", "plot.width", "What is the plot frontage (width along the road)?")
    if plot.length is None:
        ask("plot.length", "plot.length", "What is the plot depth (length away from the road)?")
    if plot.unit is None:
        findings.append(Finding(code=ErrorCode.UNIT_AMBIGUOUS.value, severity="fail", category="site",
                                message="Plot dimensions have no unit.", suggestion="Choose feet or metres."))
        ask("plot.unit", "plot.unit", "Are the plot dimensions in feet or metres?", options=["ft", "m"])
    unit = plot.unit or "ft"

    if plot.unit and plot.width and plot.length:
        if plot.unit == "m" and max(plot.width, plot.length) > 150:
            findings.append(Finding(code="UNIT_SUSPICIOUS", severity="warning", category="site",
                                    message="Dimensions look unusually large for metres. Were they meant in feet?"))
        if plot.unit == "ft" and min(plot.width, plot.length) < 12:
            findings.append(Finding(code="UNIT_SUSPICIOUS", severity="warning", category="site",
                                    message="Dimensions look unusually small for feet. Were they meant in metres?"))

    # orientation
    road_side = None
    facing = plot.facing
    road_sides = list(plot.road_sides)
    if facing is None and not road_sides:
        ask("plot.facing", "plot.facing", "Which side of the plot is the road on (north/south/east/west)?",
            options=["north", "south", "east", "west"])
    elif facing is None:
        if len(road_sides) == 1:
            facing = road_sides[0]
            prov.setdefault("plot.facing", "inferred")
            assume("facing_from_road", f"Plot facing assumed to be {facing} (same as the road side).", "plot.facing")
        else:
            ask("plot.facing", "plot.facing",
                f"The plot has roads on {', '.join(road_sides)}. Which side should the main entrance face?",
                kind="conflict", options=road_sides)
    elif not road_sides:
        road_sides = [facing]
        prov.setdefault("plot.road_sides", "inferred")
        assume("road_from_facing", f"Road assumed to be on the {facing} side (same as facing).", "plot.road_sides")
    if facing is not None and road_sides and facing not in road_sides:
        findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="site",
                                message=f"Plot is described as {facing}-facing but the road is on {', '.join(road_sides)}.",
                                suggestion="Choose which side the main entrance and frontage should face."))
        ask("plot.facing", "plot.facing", "Facing and road side disagree. Which side is the road / main entrance?",
            kind="conflict", options=road_sides + [facing])
        facing = None
    if facing is not None:
        road_side = facing
    if len(road_sides) > 1:
        findings.append(Finding(code="CORNER_PLOT", severity="info", category="site",
                                message=f"Corner plot: the frontage and entrance are planned on the {facing} side; "
                                        "other road sides are recorded but not used for access in this version."))

    # area mismatch
    stated_m2 = None
    if plot.stated_area and plot.width and plot.length and plot.unit:
        stated_m2 = area_to_m2(plot.stated_area, plot.unit)
        computed = plot.width * plot.length
        if abs(computed - plot.stated_area) / plot.stated_area > 0.02:
            findings.append(Finding(
                code=ErrorCode.AREA_DIMENSION_MISMATCH.value, severity="fail", category="site",
                message=(f"Stated plot area {plot.stated_area:g} {plot.unit}² does not match "
                         f"{plot.width:g} × {plot.length:g} = {computed:g} {plot.unit}²."),
                suggestion="Correct either the dimensions or the stated area."))
            ask("plot.stated_area", "plot.stated_area",
                "Your stated area does not match the dimensions. Which is correct?",
                kind="conflict", options=["Use the dimensions", "I will correct the dimensions"])

    # setbacks / footprint
    setbacks_mm = None
    provisional = True
    if plot.setbacks is not None and plot.setbacks_known:
        setbacks_mm = {k: to_mm(v, unit) for k, v in plot.setbacks.model_dump().items()}
        provisional = False
    elif plot.setbacks is not None:
        setbacks_mm = {k: to_mm(v, unit) for k, v in plot.setbacks.model_dump().items()}
        assume("setbacks_unverified",
               "Setbacks were entered but not confirmed against local bye-laws; the footprint is provisional.",
               "plot.setbacks")
    else:
        assume("provisional_footprint",
               "No setbacks were provided, so the whole plot is used as a PROVISIONAL building footprint. "
               "Local setback rules must be checked before use.", "plot.setbacks", requires_confirmation=True)

    if plot.width and plot.length and plot.unit:
        F, D = to_mm(plot.width, plot.unit), to_mm(plot.length, plot.unit)
        sb = setbacks_mm or {"front": 0, "rear": 0, "left": 0, "right": 0}
        fw, fd = F - sb["left"] - sb["right"], D - sb["front"] - sb["rear"]
        if fw < MIN_FOOTPRINT_SIDE_MM or fd < MIN_FOOTPRINT_SIDE_MM:
            findings.append(Finding(
                code="FOOTPRINT_TOO_SMALL", severity="fail", category="site",
                message=(f"Buildable footprint {from_mm(fw, unit):.1f} × {from_mm(fd, unit):.1f} {unit} is too small "
                         f"(minimum {from_mm(MIN_FOOTPRINT_SIDE_MM, unit):.1f} {unit} per side)."),
                suggestion="Check plot dimensions and setbacks."))

    # ---------------------------------------------------------------- floors
    floors = inp.building.floors
    levels_given = sorted({f.level for f in inp.floors if f.rooms})
    if floors is None:
        if levels_given:
            floors = max(levels_given) + 1
            prov.setdefault("building.floors", "inferred")
            assume("floors_inferred", f"Number of floors assumed to be {floors} from the rooms listed.", "building.floors")
        else:
            ask("building.floors", "building.floors", "How many floors should the house have?",
                options=["1", "2", "3"])
    if floors is not None and floors > MAX_FLOORS_SUPPORTED:
        findings.append(Finding(code=ErrorCode.UNSUPPORTED_FEATURE.value, severity="fail", category="program",
                                message=f"Up to {MAX_FLOORS_SUPPORTED} floors are supported in this version.",
                                suggestion="Reduce the number of floors."))

    floor_reqs = {f.level: f for f in inp.floors}
    norm_floors: list[NormalizedFloor] = []
    if floors is not None and floors <= MAX_FLOORS_SUPPORTED:
        for lvl in levels_given:
            if lvl >= floors:
                findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                        message=f"Rooms were listed for {floor_name(lvl)} but the house has {floors} floor(s).",
                                        suggestion="Increase the floor count or move the rooms."))
        for lvl in range(floors):
            fr = floor_reqs.get(lvl)
            if fr is None or not fr.rooms:
                ask(f"floors.{lvl}.rooms", f"floors.{lvl}.rooms", f"Which rooms do you want on the {floor_name(lvl)}?")
                continue
            norm_floors.append(_expand_floor(lvl, fr.rooms, unit, floors, inp, findings, assumptions, assume))

    # master bedroom designation (building-wide)
    all_beds = [r for f in norm_floors for r in f.rooms if r.type == "bedroom"]
    if all_beds and not any(r.is_master for r in all_beds):
        master = next((r for r in all_beds if any(x.attached_to == r.id for f in norm_floors for x in f.rooms)), all_beds[0])
        master.is_master = True
        master.name = "Master Bedroom"
        for f in norm_floors:
            for x in f.rooms:
                if x.attached_to == master.id:
                    x.name = "Master Bath"
        master.spec = master.spec.model_copy(update={
            "target_area_m2": max(master.spec.target_area_m2, MASTER_TARGET_M2),
            "min_area_m2": max(master.spec.min_area_m2, MASTER_MIN_M2),
            "min_long_mm": max(master.spec.min_long_mm, CATALOG["bedroom"].min_long_mm)})
        assume("master_designated", f"'{master.name}' on {floor_name(master.level)} is treated as the master bedroom "
                                    "(used for naming and Vastu placement).")

    # parking
    if inp.building.parking is None and floors:
        findings.append(Finding(code="PARKING_UNSPECIFIED", severity="info", category="program",
                                message="Parking was not specified; no parking is planned."))

    # rough capacity check
    if plot.width and plot.length and plot.unit and norm_floors:
        sb = setbacks_mm or {"front": 0, "rear": 0, "left": 0, "right": 0}
        fw = to_mm(plot.width, plot.unit) - sb["left"] - sb["right"]
        fd = to_mm(plot.length, plot.unit) - sb["front"] - sb["rear"]
        fp_m2 = fw * fd / 1e6
        for f in norm_floors:
            need = sum(r.spec.min_area_m2 for r in f.rooms)
            if need > 0.86 * fp_m2:
                findings.append(Finding(
                    code="PROGRAM_EXCEEDS_FOOTPRINT", severity="warning", category="program", level=f.level,
                    message=(f"{floor_name(f.level)}: minimum room areas need about {need / 0.86:.0f} m² incl. walls; "
                             f"the footprint is {fp_m2:.0f} m². Optional rooms may be dropped or generation may fail."),
                    suggestion="Remove optional rooms, move rooms to another floor or reduce setbacks."))

    blocking = [q for q in questions]
    hard_fail = [f for f in findings if f.severity == "fail"]
    if hard_fail and not blocking:
        status = "invalid"
    elif blocking or hard_fail:
        status = "needs_clarification"
    else:
        status = "ok"

    normalized = None
    if status == "ok":
        assert plot.width and plot.length and plot.unit and road_side and facing and floors
        normalized = NormalizedRequirements(
            project_name=inp.project_name or f"{plot.width:g}×{plot.length:g} {plot.unit} {facing}-facing house",
            unit=plot.unit,
            frontage_mm=to_mm(plot.width, plot.unit),
            depth_mm=to_mm(plot.length, plot.unit),
            road_side=road_side,
            facing=facing,
            road_sides=road_sides,
            setbacks_mm=setbacks_mm,
            footprint_provisional=provisional,
            floors=norm_floors,
            preferences=inp.preferences,
            provenance=prov,
            assumptions=assumptions,
            stated_area_m2=stated_m2,
        )
    return RequirementsValidation(status=status, normalized=normalized, findings=findings, questions=questions,
                                  assumptions=assumptions)


def _expand_floor(level, rooms, unit, floors, inp, findings, assumptions, assume) -> NormalizedFloor:
    out: list[RoomInstance] = []
    counters: Counter[str] = Counter()

    def new_id(t: str) -> str:
        counters[t] += 1
        return f"f{level}_{SHORT[t]}{counters[t]}"

    types_present = Counter()
    for req in rooms:
        types_present[req.type] += req.count
    if types_present.get("parking") and level > 0:
        findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program", level=level,
                                message="Parking can only be placed on the ground floor.",
                                suggestion="Remove parking from the upper floor."))

    bed_n = 0
    common_bath_reqs: list[RoomRequirement] = []
    for req in rooms:
        if req.type == "parking":
            continue
        if req.type == "bathroom":
            common_bath_reqs.append(req)
            continue
        for i in range(req.count):
            rid = new_id(req.type)
            label = req.label or CATALOG[req.type].label
            if req.type == "bedroom":
                bed_n += 1
                is_master = req.is_master and i == 0
                name = "Master Bedroom" if is_master else (req.label or f"Bedroom {bed_n}")
                inst = RoomInstance(id=rid, type="bedroom", name=name, level=level, is_master=is_master,
                                    spec=_spec_for(req, "bedroom", unit, findings, level, is_master))
                out.append(inst)
                if req.attached_bathroom:
                    bid = new_id("bathroom")
                    out.append(RoomInstance(id=bid, type="bathroom", name="Master Bath" if is_master else f"Bath ({name})",
                                            level=level,
                                            attached_to=rid, spec=_spec_for(None, "bathroom", unit, findings, level)))
            else:
                if req.count > 1:
                    label = f"{label} {i + 1}"
                out.append(RoomInstance(id=rid, type=req.type, name=label, level=level,
                                        spec=_spec_for(req, req.type, unit, findings, level)))

    # common bathrooms; infer an attached bath for the master when 2+ baths and none attached
    n_common = sum(r.count for r in common_bath_reqs)
    has_attached = any(r.attached_to for r in out)
    beds = [r for r in out if r.type == "bedroom"]
    if n_common >= 2 and not has_attached and beds:
        target_bed = next((b for b in beds if b.is_master), beds[0])
        bid = new_id("bathroom")
        out.append(RoomInstance(id=bid, type="bathroom",
                                name="Master Bath" if target_bed.is_master else f"Bath ({target_bed.name})", level=level,
                                attached_to=target_bed.id, provenance="inferred",
                                spec=_spec_for(common_bath_reqs[0], "bathroom", unit, findings, level)))
        n_common -= 1
        # the bedroom with this bath becomes the master if none is flagged (see master designation)
        who = target_bed.name if any(b.is_master for b in beds) else "the master bedroom"
        assume(f"attached_bath_f{level}",
               f"{floor_name(level)}: one of the bathrooms is assumed to be attached to {who}; "
               "the other(s) are common.", f"floors.{level}.rooms")
    idx = 0
    for req in common_bath_reqs:
        for _ in range(req.count):
            if idx >= n_common:
                break
            idx += 1
            bid = new_id("bathroom")
            out.append(RoomInstance(id=bid, type="bathroom", name="Common Bath" if n_common == 1 else f"Common Bath {idx}",
                                    level=level, spec=_spec_for(req, "bathroom", unit, findings, level)))

    if beds and not any(r.type == "bathroom" for r in out):
        findings.append(Finding(code="NO_BATHROOM", severity="warning", category="program", level=level,
                                message=f"{floor_name(level)} has bedrooms but no bathroom.",
                                suggestion="Add a common or attached bathroom."))

    # parking (ground only)
    if level == 0 and (inp.building.parking or types_present.get("parking")):
        req = next((r for r in rooms if r.type == "parking"), None)
        required = inp.building.parking_required if inp.building.parking else (req.required if req else True)
        spec = _spec_for(req, "parking", unit, findings, level).model_copy(update={"required": required, "priority": "low" if not required else "medium"})
        out.insert(0, RoomInstance(id="f0_park1", type="parking", name="Car Parking", level=0, spec=spec))

    # staircase on every floor of a multi-storey house
    if floors > 1 and not any(r.type == "staircase" for r in out):
        out.append(RoomInstance(id=new_id("staircase"), type="staircase", name="Staircase", level=level,
                                provenance="inferred", spec=_spec_for(None, "staircase", unit, findings, level)))
        assume(f"stair_f{level}", f"{floor_name(level)}: an internal dog-leg staircase is added "
                                  "(same position on every floor).", f"floors.{level}.rooms")
    stairs = [r for r in out if r.type == "staircase"]
    for extra in stairs[1:]:
        out.remove(extra)
        findings.append(Finding(code="DUPLICATE_STAIR", severity="info", category="program", level=level,
                                message="Only one staircase per floor is supported; extras were ignored."))

    # entrance / circulation hub
    hubs = [r for r in out if r.type in ENTRANCE_HUBS]
    if not hubs:
        hub_type = "lobby"
        out.append(RoomInstance(id=new_id(hub_type), type=hub_type,
                                name="Entrance Lobby" if level == 0 else "Lobby", level=level, provenance="inferred",
                                spec=_spec_for(None, hub_type, unit, findings, level)))
        assume(f"lobby_f{level}", f"{floor_name(level)}: a lobby is added so every room can be reached.",
               f"floors.{level}.rooms")

    if len(out) > MAX_ROOMS_PER_FLOOR:
        findings.append(Finding(code=ErrorCode.UNSUPPORTED_FEATURE.value, severity="fail", category="program", level=level,
                                message=f"{floor_name(level)} has {len(out)} rooms; at most {MAX_ROOMS_PER_FLOOR} are supported.",
                                suggestion="Reduce the room count or add a floor."))
    return NormalizedFloor(level=level, rooms=out)
