"""Requirement validation + normalization.

Detects missing, ambiguous and contradictory input, records assumptions with
provenance, and expands the room program into concrete room instances with
their design-default specs. Never invents critical measurements: missing plot
dimensions, unit, orientation or per-floor rooms always produce a question.
"""
from __future__ import annotations

from collections import Counter
from contextvars import ContextVar

from app.core.errors import ErrorCode
from app.domain.catalog import BASEMENT_PARKING_ID, CAR_LIFT_MM, CATALOG
from app.domain.findings import Finding
from app.domain.footprint import COMMON
from app.domain.house_types import (
    FEATURES_COMING,
    HOUSE_TYPES,
    MAX_APARTMENT_STOREYS,
    MAX_FLATS_PER_FLOOR,
    apartment_core,
    separate_entry,
)
from app.domain.geometry import Rect
from app.domain.plan import RoomSpecSnapshot, WallSpec
from app.domain.plot_shape import fit_plot, outline_polygon
from app.domain.units import area_to_m2, from_mm, m2_to_area, to_mm
from app.schemas.requirements import (
    ApartmentSpec,
    Assumption,
    ClarificationQuestion,
    FloorRequirements,
    NormalizedFloor,
    NormalizedRequirements,
    NormalizedUnit,
    RequirementsInput,
    RequirementsValidation,
    RoomInstance,
    RoomRequirement,
)

MAX_FLOORS_SUPPORTED = 6  # G+5
# planned as one rectangle on an irregular plot: twin halves are mirrored, an apartment plate is a template
SINGLE_RECT_TYPES = ("twin", "apartment")
MAX_ROOMS_PER_FLOOR = 14
MIN_FOOTPRINT_SIDE_MM = 4000
ENTRANCE_HUBS = ("living", "dining", "family_lounge")
SHORT = {
    "living": "liv", "dining": "din", "kitchen": "kit", "bedroom": "bed", "bathroom": "bath",
    "staircase": "stair", "parking": "park", "pooja": "pooja", "utility": "util", "study": "study",
    "store": "store", "family_lounge": "lounge", "lobby": "lobby", "passage": "pass", "terrace": "terr",
    "lift": "lift",
}
MASTER_TARGET_M2 = 13.5
MASTER_MIN_M2 = 10.5
SECONDARY_BED_MIN_M2 = 7.5      # 2.7 x 2.8 m
SECONDARY_BED_MIN_LONG_MM = 2800
FLOOR_NAMES = {-1: "Basement", 0: "Ground Floor", 1: "First Floor", 2: "Second Floor", 3: "Third Floor",
               4: "Fourth Floor", 5: "Fifth Floor"}
# corner plot without a stated facing: with Vastu on, the main entrance goes to the first of these roads
VASTU_ENTRANCE_ORDER = ("east", "north", "west", "south")
LIFT_SUGGESTED_FROM = 4  # floors (G+3) from which a lift is worth suggesting when the user did not decide
# the lobby of a house's common stair core: wide enough to wait in front of a lift and to open three doors
CORE_LOBBY_MIN_MM = 1500.0
CORE_LOBBY_MIN_M2 = 3.0
STILT_ROOMS = ("store", "bathroom")  # besides the parking, lobby and staircase, a stilt floor may hold these
DOUBLE_HEIGHT_TYPES = ("living", "family_lounge", "dining")  # halls that can open to the floor above
MIN_TWIN_HOME_WIDTH_MM = 5000  # each twin home's share of the footprint
BASEMENT_DAYLIT = ("bedroom", "study", "living", "dining", "family_lounge", "kitchen")  # need light and air
# parking targets on a stilt floor (beside / behind the core) add up to more than the floor, so every spare
# square metre goes to parking rather than to the entrance lobby
STILT_PARKING_SHARE = 0.75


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
        requested_min_width_mm=min_short if req and req.min_width is not None else None,
        min_short_mm=min_short, min_long_mm=min_long, min_area_m2=min_area, target_area_m2=max(target, min_area),
        max_aspect=cat.max_aspect, exterior=cat.exterior, required=required, priority=priority,
    )


def basement_at_ground(inp: RequirementsInput) -> RequirementsInput:
    """A basement at ground level is the ground floor given to parking (or storage), with the home on the floors
    above: planned as a stilt house. Every floor moves up one storey and the basement's rooms (stores) go to the new
    ground floor. Anything else is returned as it is."""
    b = inp.building
    if not b.basement or b.basement_level != "ground" or b.house_type not in ("independent", "duplex", "triplex"):
        return inp
    below = next((f for f in inp.floors if f.level < 0), None)
    floors = [f.model_copy(update={"level": f.level + 1}) for f in inp.floors if f.level >= 0]
    ground = FloorRequirements(level=0, use="parking",
                               rooms=[r for r in (below.rooms if below else []) if r.type in STILT_ROOMS])
    storeys = (b.floors or max([f.level for f in floors], default=0)) + 1
    parking = b.basement_use == "parking"
    building = b.model_copy(update={"house_type": "stilt", "basement": False, "floors": storeys,
                                    "parking": parking, "parking_required": parking})  # (basement_level/use kept)
    return inp.model_copy(update={"building": building, "floors": [ground, *floors]})


def basement_parking_below(inp: RequirementsInput) -> RequirementsInput:
    """Parking below ground: the cars go down by a car lift standing in the ground-floor parking, so that parking is
    needed. Anything else is returned as it is."""
    b = inp.building
    if not (b.basement and b.basement_level == "below" and b.basement_use == "parking"):
        return inp
    return inp.model_copy(update={"building": b.model_copy(update={"parking": True, "parking_required": True})})


RAMP_SLOPE = 8.0  # 1 in 8: the steepest car ramp commonly allowed
RAMP_EXTRA_MM = 450.0  # the plinth: a ramp starts at the road, below the ground floor


def _stair_spec(unit: str, findings: list[Finding], level: int) -> RoomSpecSnapshot:
    """The staircase reserved before slicing: at least as long as the floor height needs (see stair_min_long_mm)."""
    from app.planning.assemble import stair_min_long_mm

    spec = _spec_for(None, "staircase", unit, findings, level)
    return spec.model_copy(update={"min_long_mm": max(spec.min_long_mm, stair_min_long_mm(WallSpec().floor_to_floor_mm))})


def _program_text(floors: list[NormalizedFloor]) -> str:
    """A home's rooms in a few words: "2 bedrooms, 2 bathrooms, kitchen, living"."""
    n = Counter(r.type for f in floors for r in f.rooms if not r.id.startswith("void"))
    parts = []
    for t in ("bedroom", "bathroom", "kitchen", "living", "dining"):
        if n[t]:
            label = t.replace("_", " ")
            parts.append(f"{n[t]} {label}s" if n[t] > 1 else label if t in ("kitchen", "living", "dining") else f"1 {label}")
    return ", ".join(parts) or "no rooms"


def validate_requirements(inp: RequirementsInput) -> RequirementsValidation:
    """The brief checked and normalized. A twin house may give each of its two homes its own rooms (``units``): each
    home is then checked as its own program, and the twin as a whole (plot, road, party wall) as before."""
    if not inp.units:
        return _validate_one(inp)
    if inp.building.house_type != "twin":
        v = _validate_one(inp.model_copy(update={"units": []}))
        v.findings.append(Finding(code="INVALID_INPUT", severity="warning", category="program",
                                  message="Separate rooms for two homes apply to twin houses only; they were ignored."))
        return v
    by_id = {u.id: u for u in inp.units}
    bad = []
    if len(inp.units) != 2 or set(by_id) != {"a", "b"}:
        bad.append("A twin house has two homes, A and B: give the rooms of each once.")
    a_share, b_share = (by_id.get(i).share_pct if by_id.get(i) else None for i in ("a", "b"))
    if a_share is not None and b_share is not None and abs(a_share + b_share - 100) > 0.5:
        bad.append(f"The two homes' shares of the frontage add up to {a_share + b_share:g}%, not 100%.")
    if bad:
        return RequirementsValidation(status="invalid", findings=[
            Finding(code="INVALID_INPUT", severity="fail", category="program", message=m,
                    suggestion="Give Home A and Home B their rooms, and at most one share (the other gets the rest).")
            for m in bad])
    a, b = by_id["a"], by_id["b"]
    main = _validate_one(inp.model_copy(update={"units": [], "floors": a.floors}))
    same = ([f.model_dump() for f in a.floors] == [f.model_dump() for f in b.floors]
            and a.share_pct in (None, 50) and b.share_pct in (None, 50))
    if same:  # both homes alike: the legacy twin (mirrored or repeated) is exactly this house
        main.assumptions.append(Assumption(id="twin_same_rooms", message="Both homes have the same rooms: planned as "
                                           "mirrored or repeated twins.", field="units"))
        return main

    homes: dict[str, RequirementsValidation] = {}
    findings, questions = list(main.findings), list(main.questions)
    if main.normalized is not None and (a.share_pct is not None or b.share_pct is not None):
        n = main.normalized
        sb = n.setbacks_mm or {"left": 0.0, "right": 0.0}
        fw = n.frontage_mm - sb["left"] - sb["right"]
        share_a = a.share_pct if a.share_pct is not None else 100 - (b.share_pct or 50)
        for u, pct in ((a, share_a), (b, 100 - share_a)):
            if fw * pct / 100 < MIN_TWIN_HOME_WIDTH_MM:
                findings.append(Finding(
                    code="FOOTPRINT_TOO_SMALL", severity="fail", category="site",
                    message=(f"Home {u.id.upper()} would be only {from_mm(fw * pct / 100, n.unit):.1f} {n.unit} wide with "
                             f"{pct:g}% of the frontage (at least {from_mm(MIN_TWIN_HOME_WIDTH_MM, n.unit):.1f} {n.unit})."),
                    suggestion="Give that home a larger share, or leave the split to the planner."))
    asked = {q.id for q in questions}
    for idx, u in enumerate((a, b)):
        label = f"Home {u.id.upper()}"
        sub = inp.model_copy(update={"units": [], "floors": u.floors,
                                     "building": inp.building.model_copy(update={"house_type": "independent"})})
        token = _TWIN_HOME.set(True)
        try:
            v = homes[u.id] = _validate_one(sub)
        finally:
            _TWIN_HOME.reset(token)
        for f in v.findings:
            if f.category == "program":  # the plot, road and site are the twin's own, checked once above
                findings.append(f.model_copy(update={"message": f"{label}: {f.message}"}))
        for q in v.questions:
            if q.field.startswith("floors"):
                questions.append(q.model_copy(update={"id": f"units.{idx}.{q.id}", "field": f"units.{idx}.{q.field}",
                                                      "question": f"{label}: {q.question}"}))
            elif q.id not in asked:
                questions.append(q)
                asked.add(q.id)
    order = {"ok": 0, "needs_clarification": 1, "invalid": 2}
    status = max([main.status] + [v.status for v in homes.values()], key=order.__getitem__)
    if any(f.severity == "fail" for f in findings):
        status = "invalid"
    assumptions = [x for x in main.assumptions if x.id != "twin"]
    normalized = None
    if status == "ok" and main.normalized is not None and all(v.normalized for v in homes.values()):
        units = [NormalizedUnit(id=u.id, label=u.label or f"Home {u.id.upper()}",
                                floors=homes[u.id].normalized.floors, share_pct=u.share_pct)  # type: ignore[union-attr]
                 for u in (a, b)]
        twin = next((x for x in main.assumptions if x.id == "twin"), None)
        assumptions.insert(0, Assumption(
            id="twin", field="units",
            message=("Twin houses: two homes side by side sharing one party wall, each with its own entrance from the "
                     f"road. {units[0].label}: {_program_text(units[0].floors)}; {units[1].label}: "
                     f"{_program_text(units[1].floors)}. The frontage is shared "
                     + (f"{a.share_pct or 100 - (b.share_pct or 50):g}% / {b.share_pct or 100 - (a.share_pct or 50):g}%."
                        if a.share_pct is not None or b.share_pct is not None
                        else "evenly or in proportion to each home's rooms, whichever plans better."))
            if twin else "Twin houses with different homes."))
        normalized = main.normalized.model_copy(update={"units": units, "assumptions": assumptions})
    return RequirementsValidation(status=status, normalized=normalized, findings=findings, questions=questions,
                                  assumptions=assumptions)


def _validate_one(inp: RequirementsInput) -> RequirementsValidation:
    ground_basement = inp.building.basement and inp.building.basement_level == "ground"
    inp = basement_parking_below(basement_at_ground(inp))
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

    if ground_basement and inp.building.house_type == "stilt":
        assume("basement_ground", "Basement at ground level: the ground floor holds the "
               + ("parking" if inp.building.parking else "stores")
               + " with the entrance lobby and staircase; your floors start on the first floor.", "building.basement_level")

    if inp.preferences.vastu_enabled:
        from app.rules.vastu import load_profile

        try:
            load_profile(inp.preferences.vastu_profile)
        except KeyError:  # (an unknown profile once failed the job with an internal error, after the queue)
            findings.append(Finding(code="INVALID_INPUT", severity="fail", category="program",
                                    message=f"Unknown Vastu profile '{inp.preferences.vastu_profile}'.",
                                    suggestion="Choose one of the Vastu profiles the app lists."))

    plot = inp.plot
    # ---------------------------------------------------------------- plot
    # irregular plots: the corner points give the size (their bounding box); the house is fitted later
    irregular = plot.shape != "rectangle" or plot.outline is not None
    outline_mm: list[tuple[float, float]] | None = None
    if irregular and plot.unit:
        shaped = outline_polygon([(to_mm(x, plot.unit), to_mm(y, plot.unit)) for x, y in plot.outline or []])
        if shaped is not None:
            outline_mm = shaped[1]
            bx, by = max(p[0] for p in outline_mm), max(p[1] for p in outline_mm)
            plot = plot.model_copy(update={"width": round(from_mm(bx, plot.unit), 3),
                                           "length": round(from_mm(by, plot.unit), 3)})
        elif plot.outline:
            findings.append(Finding(code="PLOT_OUTLINE_INVALID", severity="fail", category="site",
                                    message="The corner points do not make a plot outline (the edges cross, or it has no area).",
                                    suggestion="List the corners in order around the plot, starting at the road."))
    if irregular and not plot.outline:
        ask("plot.outline", "plot.outline", "Your plot is not a rectangle: enter its corner points "
            "(Advanced form → Plot), going round the plot from the road side.")
    elif plot.width is None and not irregular:
        ask("plot.width", "plot.width", "What is the plot frontage (width along the road)?")
    if plot.length is None and not irregular:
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
        elif inp.preferences.vastu_enabled:
            facing = next(d for d in VASTU_ENTRANCE_ORDER if d in road_sides)
            prov.setdefault("plot.facing", "inferred")
            assume("facing_from_vastu", f"Corner plot: the main entrance faces the {facing} road, the one Vastu "
                                        "prefers of your roads.", "plot.facing")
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
    # one entrance: a side door on a corner plot's other road only when it is asked for
    side_doors = [d for d in road_sides if d != facing] if facing and inp.building.side_entrance is True else []
    if len(road_sides) > 1:
        others = " and ".join(d for d in road_sides if d != facing)
        findings.append(Finding(
            code="CORNER_PLOT", severity="info", category="site",
            message=(f"Corner plot: the main entrance faces the {facing} road; a side door is planned on the {others} "
                     "road where a room meets it." if side_doors else
                     f"Corner plot: the main entrance faces the {facing} road (one entrance; no side door on the "
                     f"{others} road).")))

    # area mismatch
    stated_m2 = None
    if plot.stated_area and plot.width and plot.length and plot.unit:
        stated_m2 = area_to_m2(plot.stated_area, plot.unit)
        computed = plot.width * plot.length
        if outline_mm is not None:
            computed = round(m2_to_area(outline_polygon(outline_mm)[0].area / 1e6, plot.unit), 1)  # type: ignore[index]
        if abs(computed - plot.stated_area) / plot.stated_area > 0.02:
            findings.append(Finding(
                code=ErrorCode.AREA_DIMENSION_MISMATCH.value, severity="fail", category="site",
                message=(f"Stated plot area {plot.stated_area:g} {plot.unit}² does not match "
                         + (f"the outline's {computed:g} {plot.unit}²." if outline_mm is not None else
                            f"{plot.width:g} × {plot.length:g} = {computed:g} {plot.unit}².")),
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

    cuts_mm: list[tuple[float, float, float, float]] = []
    rect_setbacks_mm: dict[str, float] | None = None
    if outline_mm is not None:
        had_setbacks = bool(setbacks_mm and any(v > 0 for v in setbacks_mm.values()))
        fit = fit_plot(outline_mm, setbacks_mm)
        if fit is None or fit.house is None:
            findings.append(Finding(code="FOOTPRINT_TOO_SMALL", severity="fail", category="site",
                                    message="No room for a house is left inside the plot outline after setbacks.",
                                    suggestion="Check the corner points and setbacks."))
        else:
            # the fitted rectangle expressed as offsets from the outline's bounding box, like setbacks
            def as_setbacks(h: Rect) -> dict[str, float]:
                return {"front": h.y, "rear": fit.depth - h.y1, "left": h.x, "right": fit.width - h.x1}

            shaped = bool(fit.cuts) and inp.building.house_type not in SINGLE_RECT_TYPES
            h = fit.house if shaped else fit.rect
            setbacks_mm = as_setbacks(h)
            if shaped:
                cuts_mm = [(c.x, c.y, c.w, c.h) for c in fit.cuts]
                rect_setbacks_mm = as_setbacks(fit.rect)
                exact = not had_setbacks and abs(fit.house_area_m2 - fit.area_m2) < 0.5
                assume("irregular_plot",
                       f"Irregular plot ({m2_to_area(fit.area_m2, unit):.0f} {unit}²): the house follows its shape, "
                       f"{m2_to_area(fit.house_area_m2, unit):.0f} {unit}² within {from_mm(h.w, unit):.1f} × "
                       f"{from_mm(h.h, unit):.1f} {unit}"
                       + (", covering the whole plot." if exact else "; rooms are rectangles, so any slanted edge leaves "
                          "a strip of open ground beside it."), "plot.outline")
            else:
                assume("irregular_plot",
                       f"Irregular plot ({m2_to_area(fit.area_m2, unit):.0f} {unit}²): the house uses the largest rectangle "
                       f"that fits inside the buildable area, {from_mm(h.w, unit):.1f} × {from_mm(h.h, unit):.1f} {unit}; "
                       "the rest of the plot stays open.", "plot.outline")

    if plot.width and plot.length and plot.unit:
        F, D = to_mm(plot.width, plot.unit), to_mm(plot.length, plot.unit)
        sb = setbacks_mm or {"front": 0, "rear": 0, "left": 0, "right": 0}
        fw, fd = F - sb["left"] - sb["right"], D - sb["front"] - sb["rear"]
        if inp.building.house_type == "twin":
            if fw / 2 < MIN_TWIN_HOME_WIDTH_MM:
                findings.append(Finding(
                    code="FOOTPRINT_TOO_SMALL", severity="fail", category="site",
                    message=(f"Each twin home would be only {from_mm(fw / 2, unit):.1f} {unit} wide (at least "
                             f"{from_mm(MIN_TWIN_HOME_WIDTH_MM, unit):.1f} {unit} is needed): twin homes stand side by "
                             f"side along the road, so they split the plot's width along the road "
                             f"({from_mm(fw, unit):.1f} {unit} buildable). Both homes are needed for a twin house, so "
                             f"none is planned."),
                    suggestion=("If the road runs along the plot's longer side, enter that side as the width. Otherwise "
                                "choose an independent house, or one separate flat on each floor (one home per storey), "
                                "or a wider plot.")
                    if D > F else "Choose an independent house, one separate flat on each floor, or a wider plot."))
            else:
                assume("twin", f"Twin houses: two homes side by side, each about {from_mm(fw / 2, unit):.1f} {unit} wide, "
                               "sharing one party wall; each has its own entrance from the road. The rooms you listed "
                               "are for one home.", "building.house_type")
        if fw < MIN_FOOTPRINT_SIDE_MM or fd < MIN_FOOTPRINT_SIDE_MM:
            findings.append(Finding(
                code="FOOTPRINT_TOO_SMALL", severity="fail", category="site",
                message=(f"Buildable footprint {from_mm(fw, unit):.1f} × {from_mm(fd, unit):.1f} {unit} is too small "
                         f"(minimum {from_mm(MIN_FOOTPRINT_SIDE_MM, unit):.1f} {unit} per side)."),
                suggestion="Check plot dimensions and setbacks."))

    # ---------------------------------------------------------------- house type
    floors = inp.building.floors
    kind = HOUSE_TYPES[inp.building.house_type]
    plannable = kind.available  # room questions only make sense for a house type that can be drawn
    if kind.floors is not None and floors is None:
        floors = kind.floors
        prov.setdefault("building.floors", "inferred")
        assume("floors_from_house_type", f"A {kind.label.lower()} has {kind.floors} floors.", "building.floors")
    elif kind.floors is not None and floors != kind.floors:
        findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                message=f"A {kind.label.lower()} has {kind.floors} floors, but {floors} were entered.",
                                suggestion=f"Choose {kind.floors} floors, or 'Independent house' for {floors} floors."))
        ask("building.house_type", "building.floors",
            f"A {kind.label.lower()} has {kind.floors} floors but you entered {floors}. How many floors should it have?",
            kind="conflict", options=[str(kind.floors), str(floors)])
        plannable = False
    _not_built_yet(inp, findings)
    apartment = inp.building.house_type == "apartment"
    stilt = not apartment and (inp.building.house_type == "stilt" or any(f.level == 0 and f.use == "parking"
                                                                         for f in inp.floors))
    flats = not apartment and (inp.building.house_type == "flats_per_floor" or any(f.use == "flat" for f in inp.floors))
    if flats and floors is not None and floors < 2:
        findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                message="Separate flats on each floor need at least two floors.",
                                suggestion="Choose 2 or more floors, or an independent house."))
    if stilt and floors is not None and floors < 2:
        findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                message="A stilt house needs the parking floor plus at least one floor above it.",
                                suggestion="Choose 2 or more floors."))

    # ---------------------------------------------------------------- floors
    basement = inp.building.basement or any(f.level < 0 and f.rooms for f in inp.floors)
    basement_parking = False
    levels_given = sorted({f.level for f in inp.floors if f.rooms and f.level >= 0})
    if floors is None:
        if levels_given:
            floors = max(levels_given) + 1
            prov.setdefault("building.floors", "inferred")
            assume("floors_inferred", f"Number of floors assumed to be {floors} from the rooms listed.", "building.floors")
        else:
            ask("building.floors", "building.floors", "How many floors should the house have?",
                options=["1", "2", "3"])
    limit = MAX_APARTMENT_STOREYS if apartment else MAX_FLOORS_SUPPORTED
    if floors is not None and floors > limit:
        what = "Apartment buildings" if apartment else "Houses"
        findings.append(Finding(code=ErrorCode.UNSUPPORTED_FEATURE.value, severity="fail", category="program",
                                message=f"{what} up to {limit} floors (G+{limit - 1}) are "
                                        f"planned in this version; G+{floors - 1} is not available yet.",
                                suggestion=f"Reduce the number of floors to {limit} or fewer."))

    floor_reqs = {f.level: f for f in inp.floors}
    for lvl, n in Counter(f.level for f in inp.floors).items():
        given = {f.model_dump_json() for f in inp.floors if f.level == lvl}
        if n > 1 and len(given) > 1:  # (F1: the last entry used to replace the others without a word)
            findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program", level=lvl,
                                    message=f"The {floor_name(lvl)} is given twice, with different rooms.",
                                    suggestion="Keep one entry for each floor."))
    norm_floors: list[NormalizedFloor] = []
    apt_spec: ApartmentSpec | None = None
    if apartment and floors is not None and floors <= limit and plannable:
        fp_dims = None
        if plot.width and plot.length and plot.unit:
            sb = setbacks_mm or {"front": 0, "rear": 0, "left": 0, "right": 0}
            fp_dims = (to_mm(plot.width, plot.unit) - sb["left"] - sb["right"],
                       to_mm(plot.length, plot.unit) - sb["front"] - sb["rear"])
        norm_floors, apt_spec = _apartment(inp, floors, unit, fp_dims, findings, assumptions, assume, ask)
    elif floors is not None and floors <= MAX_FLOORS_SUPPORTED and plannable:
        for lvl in levels_given:
            if lvl >= floors:
                findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                        message=f"Rooms were listed for {floor_name(lvl)} but the house has {floors} floor(s).",
                                        suggestion="Increase the floor count or move the rooms."))
        fp_m2 = None
        if plot.width and plot.length and plot.unit:
            sb = setbacks_mm or {"front": 0, "rear": 0, "left": 0, "right": 0}
            fp_m2 = ((to_mm(plot.width, plot.unit) - sb["left"] - sb["right"])
                     * (to_mm(plot.length, plot.unit) - sb["front"] - sb["rear"]) / 1e6)
        for lvl in range(floors):
            fr = floor_reqs.get(lvl)
            rooms = fr.rooms if fr else []
            if stilt and lvl == 0:
                misplaced = [r for r in rooms if r.type not in STILT_ROOMS + ("parking", "staircase")]
                for r in misplaced:
                    findings.append(Finding(
                        code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program", level=0,
                        message=f"A stilt floor is kept for parking; the {CATALOG[r.type].label.lower()} cannot go there.",
                        suggestion="Move it to an upper floor, or choose an independent house with parking."))
                rooms = [r for r in rooms if r.type in STILT_ROOMS]
                norm_floors.append(_expand_floor(0, rooms, unit, floors, inp, findings, assumptions, assume,
                                                 stilt_fp_m2=fp_m2 or 0.0))
                assume("stilt", "Ground floor: open stilt parking with an entrance lobby and the staircase; the home "
                                "starts on the first floor.", "floors.0.rooms")
                continue
            if fr is not None and not rooms and fr.same_as is not None and fr.same_as != lvl:
                src, seen = floor_reqs.get(fr.same_as), {lvl}
                while src is not None and not src.rooms and src.same_as is not None and src.level not in seen:
                    seen.add(src.level)  # (F2: a chain read the floor it copies before that floor was filled in)
                    src = floor_reqs.get(src.same_as)
                rooms = [r for r in src.rooms if r.type != "parking"] if src else []
                if rooms:
                    assume(f"same_as_f{lvl}", f"{floor_name(lvl)} has the same rooms as the {floor_name(fr.same_as)}; "
                                              "its layout is planned on its own in this version.", f"floors.{lvl}.rooms")
            if not rooms:
                ask(f"floors.{lvl}.rooms", f"floors.{lvl}.rooms", f"Which rooms do you want on the {floor_name(lvl)}?")
                continue
            norm_floors.append(_expand_floor(lvl, rooms, unit, floors, inp, findings, assumptions, assume))

    if basement and not apartment and floors is not None and floors <= MAX_FLOORS_SUPPORTED and plannable:
        below = floor_reqs.get(-1)
        rooms = below.rooms if below else []
        cars = inp.building.basement_use == "parking" or any(r.type == "parking" for r in rooms)
        if not rooms and not cars:
            ask("floors.-1.rooms", "floors.-1.rooms", "Which rooms do you want in the basement (store, home theatre, ...)?")
        elif cars:
            floor = _expand_floor(-1, [r for r in rooms if r.type != "parking"], unit, floors, inp, findings, assumptions, assume)
            spec = _spec_for(None, "parking", unit, findings, -1).model_copy(update={
                "required": True, "priority": "high", "max_aspect": 6.0, "min_short_mm": CAR_LIFT_MM[0],
                "min_long_mm": CAR_LIFT_MM[1], "min_area_m2": CAR_LIFT_MM[0] * CAR_LIFT_MM[1] / 1e6,
                "target_area_m2": max(CATALOG["parking"].target_area_m2, round(0.6 * (fp_m2 or 0.0), 1))})
            floor.rooms.insert(0, RoomInstance(id=BASEMENT_PARKING_ID, type="parking", name="Basement Parking", level=-1,
                                               spec=spec))
            # the parking floor continues on the stair core's other side (or behind it), as on a stilt floor
            rest = spec.model_copy(update={"min_short_mm": 1200.0, "min_long_mm": 1200.0, "min_area_m2": 1.5,
                                           "max_aspect": 20.0, "target_area_m2": round(max(3.0, 0.2 * (fp_m2 or 0.0)), 1)})
            floor.rooms.insert(1, RoomInstance(id=BASEMENT_PARKING_ID[:-1] + "2", type="parking", name="Two-wheelers / Storage",
                                               level=-1, spec=rest))
            norm_floors.insert(0, floor)
            basement_parking = True
            ramp_m = (WallSpec().floor_to_floor_mm + RAMP_EXTRA_MM) * RAMP_SLOPE / 1000
            assume("basement_parking",
                   f"Basement parking: cars go down by a car lift (about {CAR_LIFT_MM[0] / 1000:g} × {CAR_LIFT_MM[1] / 1000:g} m) "
                   f"standing in the ground-floor parking, and park round it below. A ramp would need about {ramp_m:.0f} m "
                   f"of slope at 1 in {RAMP_SLOPE:g}, more than most plots have.", "building.basement_use")
        else:
            dark = sorted({CATALOG[r.type].label.lower() for r in rooms if r.type in BASEMENT_DAYLIT})
            if dark:
                findings.append(Finding(
                    code="BASEMENT_DAYLIGHT", severity="warning", category="daylight", level=-1,
                    message=f"Basement {', '.join(dark)}: no windows below ground; a lightwell or mechanical ventilation "
                            "is needed (not drawn).",
                    suggestion="Keep bedrooms above ground where you can."))
            norm_floors.insert(0, _expand_floor(-1, rooms, unit, floors, inp, findings, assumptions, assume))
            assume("basement", "Basement: retaining walls all round, reached by the same staircase.", "floors.-1.rooms")

    if flats:
        _make_flats(norm_floors, findings, assume)
    elif not apartment and stair_core(inp, floors):
        _make_core(norm_floors, findings, assume, lift=bool(inp.building.lift))
    _add_voids(norm_floors, findings, assume)

    # master bedroom designation (building-wide; per flat for builder floors)
    all_beds = [r for f in norm_floors for r in f.rooms if r.type == "bedroom"] if not (flats or apartment) else []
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

    # lift (an apartment building's lifts follow its height)
    if apartment:
        pass
    elif inp.building.lift and floors == 1:
        findings.append(Finding(code="LIFT_SINGLE_FLOOR", severity="warning", category="program",
                                message="A lift needs at least two floors, so none is planned."))
    elif inp.building.lift is None and floors and floors >= LIFT_SUGGESTED_FROM:
        findings.append(Finding(code="LIFT_SUGGESTED", severity="info", category="program",
                                message=f"A {floors}-floor house usually has a lift.",
                                suggestion="Turn on 'Lift' to place one beside the staircase on every floor."))

    # parking
    if inp.building.parking is None and floors and not apartment:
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
        noun = "house" if inp.building.house_type == "independent" else kind.label.lower()
        normalized = NormalizedRequirements(
            project_name=inp.project_name or f"{plot.width:g}×{plot.length:g} {plot.unit} {facing}-facing {noun}",
            house_type=inp.building.house_type,
            basement_parking=basement_parking,
            unit=plot.unit,
            frontage_mm=to_mm(plot.width, plot.unit),
            depth_mm=to_mm(plot.length, plot.unit),
            road_side=road_side,
            facing=facing,
            road_sides=road_sides,
            side_entrances=side_doors,
            setbacks_mm=setbacks_mm,
            footprint_provisional=provisional,
            plot_outline_mm=outline_mm,
            footprint_cuts_mm=cuts_mm,
            rect_setbacks_mm=rect_setbacks_mm,
            floors=norm_floors,
            preferences=effective_preferences(inp.preferences),
            provenance=prov,
            assumptions=assumptions,
            stated_area_m2=stated_m2,
            apartment=apt_spec,
        )
        # an open kitchen asked for: the kitchen becomes a counter in the floor's living room
        from app.planning.sizing import open_kitchen

        for lvl in sorted({f.level for f in normalized.floors for r in f.rooms if r.type == "kitchen" and r.open_kitchen}):
            if not any(r.type in ("living", "family_lounge", "dining") for f in normalized.floors if f.level == lvl
                       for r in f.rooms):
                findings.append(Finding(
                    code="OPEN_KITCHEN_NO_HALL", severity="warning", category="program", level=lvl,
                    message=f"{floor_name(lvl)}: an open kitchen needs a living room, lounge or dining to open into.",
                    suggestion="Add a living room on that floor; the kitchen is planned as a room of its own."))
        opened = open_kitchen(normalized, chosen_only=True)
        if opened is not None:
            normalized = opened
    return RequirementsValidation(status=status, normalized=normalized, findings=findings, questions=questions,
                                  assumptions=assumptions)


def _add_voids(norm_floors: list[NormalizedFloor], findings: list[Finding], assume) -> None:
    """A double-height hall opens to the floor above: that floor gets a void over it (same outline)."""
    by_level = {f.level: f for f in norm_floors}
    for f in norm_floors:
        for r in [r for r in f.rooms if r.double_height]:
            upper = by_level.get(f.level + 1)
            why = ("there is no floor above it." if upper is None
                   else "only a living room, lounge or dining can open to the floor above." if r.type not in DOUBLE_HEIGHT_TYPES
                   else "the floor above is a different flat." if f.use == "flat" else None)
            if why:
                r.double_height = False
                findings.append(Finding(
                    code="DOUBLE_HEIGHT_NOT_POSSIBLE", severity="warning", category="program", level=f.level,
                    message=f"{r.name} cannot be double height: {why}", suggestion="It is planned at normal height."))
                continue
            upper.rooms.append(RoomInstance(
                id=f"f{upper.level}_void_{r.id}", type="void", name=f"Void over {r.name}", level=upper.level,
                provenance="inferred", unit=r.unit, above=r.id,
                spec=_spec_for(None, "void", "m", findings, upper.level).model_copy(update={
                    "target_area_m2": r.spec.target_area_m2, "min_area_m2": r.spec.min_area_m2,
                    "min_short_mm": r.spec.min_short_mm, "min_long_mm": r.spec.min_long_mm})))
            assume(f"void_{r.id}", f"{r.name} is double height: it is open to the {floor_name(upper.level).lower()}, where "
                                   "the space over it is shown as a void.", f"floors.{f.level}.rooms")


def _make_flats(norm_floors: list[NormalizedFloor], findings: list[Finding], assume) -> None:
    """Builder floors: every floor is its own flat; the staircase (and lift, parking) are common, and each
    floor gets a common lobby beside the stairs, off which the flat's front door opens."""
    for f in norm_floors:
        if f.level < 0:  # a basement is shared by all the flats
            for r in f.rooms:
                r.unit = COMMON
            assume("flats_basement", "The basement is shared by all the flats (common stores, reached by the common "
                                     "staircase).", "building.basement")
            continue
        if f.use == "parking":
            # a stilt parking floor under the flats (F3: it used to be made a flat, with a second lobby): common to
            # every flat, its entrance lobby the common lobby at the stairs
            for r in f.rooms:
                r.unit = COMMON
            own = next((r for r in f.rooms if r.type == "lobby" and r.provenance == "inferred"), None)
            if own is not None:
                own.id, own.name, own.spec = f"f{f.level}_clobby", "Entrance Lobby (common)", _core_lobby_spec(findings, f.level)
            else:
                f.rooms.append(RoomInstance(id=f"f{f.level}_clobby", type="lobby", level=f.level, provenance="inferred",
                                            name="Entrance Lobby (common)", unit=COMMON,
                                            spec=_core_lobby_spec(findings, f.level)))
            continue
        flat = f"{floor_name(f.level)} flat"
        for r in f.rooms:
            r.unit = COMMON if r.type in ("staircase", "lift", "parking") else flat
        f.rooms.append(RoomInstance(id=f"f{f.level}_clobby", type="lobby", level=f.level, provenance="inferred",
                                    name="Common Lobby" if f.level else "Entrance Lobby (common)", unit=COMMON,
                                    spec=_core_lobby_spec(findings, f.level)))
        f.use = "flat"
        if not any(r.type == "kitchen" for r in f.rooms):
            findings.append(Finding(code="FLAT_NO_KITCHEN", severity="warning", category="program", level=f.level,
                                    message=f"The {flat.lower()} has no kitchen.",
                                    suggestion="Add a kitchen so the flat can be lived in on its own."))
        beds = [r for r in f.rooms if r.type == "bedroom"]
        if beds and not any(b.is_master for b in beds):
            master = next((b for b in beds if any(x.attached_to == b.id for x in f.rooms)), beds[0])
            master.is_master, master.name = True, "Master Bedroom"
            _master_suite(master, f.rooms, resize=False)  # (B14: the flat's master bath is named as a house's)
    assume("flats", "Separate flats: each floor is its own flat with its own front door, off a common lobby beside "
                    "the staircase; the building entrance opens into the ground-floor lobby.", "building.house_type")


def _master_suite(master, rooms, resize: bool = True) -> None:
    """A designated master bedroom: its attached bath is the "Master Bath", and (``resize``) it is sized as a master.
    (Flats on a builder floor keep their sizes: the floor's room sizes were planned before.)"""
    for x in rooms:
        if x.attached_to == master.id:
            x.name = "Master Bath"
    if not resize:
        return
    master.spec = master.spec.model_copy(update={
        "target_area_m2": max(master.spec.target_area_m2, MASTER_TARGET_M2),
        "min_area_m2": max(master.spec.min_area_m2, MASTER_MIN_M2),
        "min_long_mm": max(master.spec.min_long_mm, CATALOG["bedroom"].min_long_mm)})


def effective_preferences(prefs):
    """The preferences the engine plans with: the Vastu placements the user marked as most important travel in the
    profile key ("vastu-common+kitchen,master_bedroom"), so every part of the engine that loads the profile weighs them
    double (rules/vastu.load_profile)."""
    from app.rules.vastu import guidance_key

    profile = prefs.vastu_profile
    if prefs.vastu_focus and "+" not in profile and "~" not in profile:
        profile = f"{profile}+{','.join(sorted(set(prefs.vastu_focus)))}"
    if prefs.vastu_guidance and "~" not in profile:
        # an accepted AI-guided strategy travels in the profile key too, so every part of the engine steers by it
        profile += guidance_key([(g.room_type, list(g.zones)) for g in prefs.vastu_guidance])
    return prefs if profile == prefs.vastu_profile else prefs.model_copy(update={"vastu_profile": profile})


# set while one home of a twin house is checked on its own: every floor of it is that one family's home, joined by
# its inside staircase, as in the twin house it belongs to (not a building of separate floors round a stair lobby)
_TWIN_HOME: ContextVar[bool] = ContextVar("twin_home", default=False)


def stair_core(inp, floors: int | None) -> bool:
    """Whether the staircase stands in an entrance lobby of its own (the one main door opens into it, and each floor's
    home is entered from its landing): an independent or stilt house of several floors. Not when a room is double
    height: its void joins the ground floor to the one above, so they are one home, planned as a duplex with its
    staircase inside. Nor for one home of a twin house (one family's house over its floors)."""
    one_home = any(r.double_height for f in inp.floors for r in f.rooms) or _TWIN_HOME.get()
    return separate_entry(inp.building.house_type, floors) and not one_home


def _core_lobby_spec(findings: list[Finding], level: int) -> RoomSpecSnapshot:
    """The lobby of a stair core: room to open its doors and to wait in front of the lift."""
    return _spec_for(None, "lobby", "m", findings, level).model_copy(update={
        "min_short_mm": CORE_LOBBY_MIN_MM, "min_area_m2": CORE_LOBBY_MIN_M2,
        "target_area_m2": max(CORE_LOBBY_MIN_M2 + 1.0, CATALOG["lobby"].target_area_m2)})


def _make_core(norm_floors: list[NormalizedFloor], findings: list[Finding], assume, lift: bool) -> None:
    """An independent or stilt house of several floors: the staircase (and lift) stand outside every floor's home,
    in a common core with a lobby on each floor. The building entrance opens into the ground-floor lobby, and
    each floor's home is entered through its own door off its lobby, so no one climbs through another floor's
    home. (A duplex or triplex is one home over several floors and keeps its staircase inside.)"""
    for f in norm_floors:
        shared = f.level < 0 or f.use == "parking"
        # a basement, and a stilt floor (parking, its entrance lobby and the core), are common to every floor
        for r in f.rooms:
            if shared or r.type in ("staircase", "lift", "parking"):
                r.unit = COMMON
        if not any(r.type == "staircase" for r in f.rooms):
            continue
        # every floor's core has the same lobby in front of the staircase, so the core is the same shape, and
        # stands in the same place, on every floor
        spec = _core_lobby_spec(findings, f.level)
        name = "Entrance Lobby" if f.use == "parking" else "Stair Lobby"
        own = next((r for r in f.rooms if r.type == "lobby" and r.provenance == "inferred" and f.use == "parking"), None)
        if own is not None:  # the stilt floor's entrance lobby becomes the core's lobby
            own.id, own.name, own.unit, own.spec = f"f{f.level}_clobby", name, COMMON, spec
            continue
        f.rooms.append(RoomInstance(id=f"f{f.level}_clobby", type="lobby", level=f.level, provenance="inferred",
                                    name=name, unit=COMMON, spec=spec))
    assume("separate_entry",
           f"One main entrance: the front door opens into an entrance lobby with the staircase"
           f"{' and the lift' if lift else ''}, and each floor's home (the ground floor's too) is entered through its "
           "own door off its lobby, so nobody goes through a home to reach the stairs. For one home over several "
           "floors with an inside staircase, choose a duplex or triplex.", "building.house_type")


def _apartment(inp: RequirementsInput, floors: int, unit: str, fp_dims: tuple[float, float] | None,
               findings: list[Finding], assumptions, assume, ask) -> tuple[list[NormalizedFloor], ApartmentSpec | None]:
    """An apartment building: the stilt floor, and the rooms of one flat (every flat on every floor is planned from
    them). The core (stairs, lifts) follows the building's height; the flats per floor must fit the footprint."""
    b = inp.building
    n = b.units_per_floor

    def fail(code: str, message: str, suggestion: str, category: str = "program") -> None:
        findings.append(Finding(code=code, severity="fail", category=category, message=message, suggestion=suggestion))

    if floors < 2:
        fail(ErrorCode.INPUT_CONFLICT.value, "An apartment building needs the stilt parking floor and at least one "
                                             "floor of flats.", "Choose G + 1 or more.")
        return [], None
    if n is None:
        ask("building.units_per_floor", "building.units_per_floor", "How many flats should each floor have?",
            options=["2", "4", "6", "8"])
        return [], None
    if n < 2:
        fail(ErrorCode.INPUT_CONFLICT.value, "An apartment building has at least 2 flats on each floor.",
             "For one flat on each floor, choose 'Separate flat on each floor'.")
        return [], None
    if n > MAX_FLATS_PER_FLOOR:
        fail(ErrorCode.UNSUPPORTED_FEATURE.value, f"Up to {MAX_FLATS_PER_FLOOR} flats on each floor are planned in "
                                                  f"this version; {n} is not available yet.",
             f"Choose {MAX_FLATS_PER_FLOOR} or fewer flats per floor.")
        return [], None
    if b.basement or any(f.level < 0 and f.rooms for f in inp.floors):
        fail(ErrorCode.UNSUPPORTED_FEATURE.value, "A basement (or podium parking) for an apartment building is not "
                                                  "planned in this concept.",
             "Turn off the basement: the cars park on the stilt floor.")
    given = {f.level: f for f in inp.floors if f.rooms and f.level >= 0}
    src = given.get(1) or given.get(0) or next((given[lvl] for lvl in sorted(given)), None)
    rooms = [r for r in (src.rooms if src else []) if r.type not in ("staircase", "lift", "parking")]
    if not rooms:
        ask("floors.1.rooms", "floors.1.rooms", "Which rooms should each flat have (for example 2BHK)?")
        return [], None
    one = inp.model_copy(update={"building": b.model_copy(update={"lift": None, "basement": False, "parking": False}),
                                 "floors": [f for f in inp.floors if f.level >= 0]})
    flat = _expand_floor(1, rooms, unit, 1, one, findings, assumptions, assume)
    flat.use = "flat"
    halls = [r for r in flat.rooms if r.type in ("living", "dining")]
    if [r.type for r in halls] == ["living", "dining"] or [r.type for r in halls] == ["dining", "living"]:
        # one living-and-dining hall, as in most flats: a flat has fewer outside walls than a house to give rooms
        living, dining = sorted(halls, key=lambda r: r.type != "living")
        living.name = "Living & Dining"
        living.spec = living.spec.model_copy(update={
            "target_area_m2": round(living.spec.target_area_m2 + dining.spec.target_area_m2 * 0.7, 1),
            "min_area_m2": round(living.spec.min_area_m2 + dining.spec.min_area_m2 * 0.6, 1),
            "max_aspect": max(living.spec.max_aspect, 2.4)})
        flat.rooms = [r for r in flat.rooms if r is not dining]
        assume("apartment_hall", "Each flat has one Living & Dining hall (the living room and dining together), as in "
                                 "most flats.", "floors.1.rooms")
    if not any(r.type == "kitchen" for r in flat.rooms):
        findings.append(Finding(code="FLAT_NO_KITCHEN", severity="warning", category="program", level=1,
                                message="The flats have no kitchen.",
                                suggestion="Add a kitchen so each flat can be lived in on its own."))
    beds = [r for r in flat.rooms if r.type == "bedroom"]
    if beds and not any(r.is_master for r in beds):
        master = next((r for r in beds if any(x.attached_to == r.id for x in flat.rooms)), beds[0])
        master.is_master, master.name = True, "Master Bedroom"
        _master_suite(master, flat.rooms)
    lifts, stairs, notes = apartment_core(floors, n, b.lift)
    for i, note in enumerate(notes):
        assume(f"apartment_core_{i}", note, "building.lift")
    assume("apartment", f"Apartment building: {n} flats on each of the {floors - 1} floor(s) above the stilt parking, "
                        "all planned from the rooms you chose for one flat. The flats open off a common corridor with "
                        f"the staircase{'s' if stairs > 1 else ''}{' and lifts' if lifts > 1 else ' and lift' if lifts else ''}; "
                        "one typical floor plan stands for every floor.", "building.house_type")
    assume("apartment_concept", "Concept only: the structural grid, fire approval, FAR / height rules and the number "
                                "of parking spaces are not checked.", "building.house_type")
    if fp_dims is not None:
        from app.planning.apartment import plate  # the same floor layout the planner uses, on a 10 mm grid

        pl = plate(round(fp_dims[0] / 10), round(fp_dims[1] / 10), 10.0, n, lifts, stairs)
        if isinstance(pl, str):
            fail("FOOTPRINT_TOO_SMALL", f"{n} flats on each floor do not fit: {pl}.",
                 "Choose fewer flats per floor, or reduce the setbacks if local rules allow.", "site")
        else:
            sizes = [s.cell[2] * s.cell[3] * 100 / 1e6 for s in pl.slots]
            need = sum(r.spec.min_area_m2 for r in flat.rooms) / 0.86
            wanted = sum(r.spec.target_area_m2 for r in flat.rooms) / 0.86
            if need > min(sizes):
                findings.append(Finding(
                    code="PROGRAM_EXCEEDS_FOOTPRINT", severity="warning", category="program", level=1,
                    message=(f"The smallest flat gets about {min(sizes):.0f} m²; its rooms need about {need:.0f} m² "
                             "including walls, so some flats may not fit."),
                    suggestion="Choose fewer flats per floor, or a smaller flat (for example 2BHK)."))
            elif min(sizes) > 1.6 * wanted:
                findings.append(Finding(
                    code="FLATS_LARGER_THAN_ROOMS", severity="info", category="program", level=1,
                    message=(f"Each flat gets about {min(sizes):.0f}–{max(sizes):.0f} m², much more than these rooms "
                             f"need (about {wanted:.0f} m²), so the rooms come out large."),
                    suggestion="Choose more flats per floor, or a bigger flat (for example 3BHK)."))
    return [NormalizedFloor(level=0, rooms=[], use="parking"), flat], ApartmentSpec(
        storeys=floors, flats_per_floor=n, lifts=lifts, stairs=stairs)


def _not_built_yet(inp: RequirementsInput, findings: list[Finding]) -> None:
    """Describable but not drawn yet: say so plainly, with what to do today. Never plan something else silently."""
    b, plot = inp.building, inp.plot

    def coming(message: str, instead: str) -> None:
        findings.append(Finding(code=ErrorCode.UNSUPPORTED_FEATURE.value, severity="fail", category="program",
                                message=message, suggestion=instead))

    kind = HOUSE_TYPES[b.house_type]
    if not kind.available:
        coming(f"{kind.label} is not available yet. This version plans independent houses, duplexes and triplexes.",
               kind.instead)
    else:
        if b.units_per_floor and b.units_per_floor > 1 and b.house_type != "apartment":
            findings.append(Finding(code=ErrorCode.INPUT_CONFLICT.value, severity="fail", category="program",
                                    message=f"{b.units_per_floor} flats on each floor make an apartment building.",
                                    suggestion="Choose 'Apartment building' as the type, or one flat on each floor."))
        uses = {f.use for f in inp.floors}
        if any(f.use == "parking" and f.level != 0 for f in inp.floors):
            coming("Only the ground floor can be a stilt parking floor.", "Use the ground floor for parking.")
        del uses
    if b.stair_type == "external":
        coming("An outside staircase is not available yet.", FEATURES_COMING["external_stair"][1])


def _expand_floor(level, rooms, unit, floors, inp, findings, assumptions, assume,
                  stilt_fp_m2: float | None = None) -> NormalizedFloor:
    """``stilt_fp_m2``: this is a stilt floor of that footprint area (parking fills what the core leaves)."""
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
                                        spec=_spec_for(req, req.type, unit, findings, level),
                                        double_height=req.double_height,
                                        open_kitchen=req.open_kitchen and req.type == "kitchen"))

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
    if level == 0 and stilt_fp_m2 is not None:
        spec = _spec_for(None, "parking", unit, findings, level).model_copy(update={
            "required": True, "priority": "high", "max_aspect": 6.0,
            "target_area_m2": max(CATALOG["parking"].target_area_m2, round(stilt_fp_m2 * STILT_PARKING_SHARE, 1))})
        # a basement at ground level kept for storage: the same open floor, as storage instead of parking
        store = inp.building.basement_level == "ground" and inp.building.basement_use == "storage"
        kind, names = ("store", ("Open Storage", "Storage (behind core)")) if store else ("parking", ("Stilt Parking", "Parking (behind core)"))
        out.insert(0, RoomInstance(id="f0_park1", type=kind, name=names[0], level=0, spec=spec))
        # the open floor continues behind the entrance core (the two open areas are drawn as one parking floor)
        rear = spec.model_copy(update={"min_short_mm": 1200.0, "min_long_mm": 1200.0, "min_area_m2": 1.5,
                                       "max_aspect": 20.0, "target_area_m2": round(max(3.0, stilt_fp_m2 * 0.25), 1)})
        out.insert(1, RoomInstance(id="f0_park2", type=kind, name=names[1], level=0, spec=rear))
    elif level == 0 and (inp.building.parking or types_present.get("parking")):
        req = next((r for r in rooms if r.type == "parking"), None)
        required = inp.building.parking_required if inp.building.parking else (req.required if req else True)
        spec = _spec_for(req, "parking", unit, findings, level).model_copy(update={"required": required, "priority": "low" if not required else "medium"})
        if inp.building.basement and inp.building.basement_level == "below" and inp.building.basement_use == "parking":
            # it holds the car lift down to the basement parking
            spec = spec.model_copy(update={"min_short_mm": max(spec.min_short_mm, CAR_LIFT_MM[0]),
                                           "min_long_mm": max(spec.min_long_mm, CAR_LIFT_MM[1])})
        out.insert(0, RoomInstance(id="f0_park1", type="parking", name="Car Parking", level=0, spec=spec))

    # staircase on every floor of a multi-storey house (a basement counts as a floor)
    basement = inp.building.basement or any(f.level < 0 and f.rooms for f in inp.floors)
    if level < 0:  # no windows below ground: rooms there are not asked to have them
        out = [r.model_copy(update={"spec": r.spec.model_copy(update={"exterior": "none"})}) for r in out]
    if (floors > 1 or basement) and not any(r.type == "staircase" for r in out):
        out.append(RoomInstance(id=new_id("staircase"), type="staircase", name="Staircase", level=level,
                                provenance="inferred", spec=_stair_spec(unit, findings, level)))
        where = ("in the entrance lobby, outside the home" if stair_core(inp, floors)
                 else "inside the home")
        assume(f"stair_f{level}", f"{floor_name(level)}: a dog-leg staircase is added {where} "
                                  "(same position on every floor).", f"floors.{level}.rooms")
    if (floors > 1 or basement) and inp.building.lift:
        out.append(RoomInstance(id=new_id("lift"), type="lift", name="Lift", level=level, provenance="inferred",
                                spec=_spec_for(None, "lift", unit, findings, level)))
        if level == 0:
            assume("lift", "A lift (about 1.5 × 1.5 m inside) is placed beside the staircase on every floor.",
                   "building.lift")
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
        if stilt_fp_m2 is None:
            assume(f"lobby_f{level}", f"{floor_name(level)}: a lobby is added so every room can be reached.",
                   f"floors.{level}.rooms")

    if len(out) > MAX_ROOMS_PER_FLOOR:
        findings.append(Finding(code=ErrorCode.UNSUPPORTED_FEATURE.value, severity="fail", category="program", level=level,
                                message=f"{floor_name(level)} has {len(out)} rooms; at most {MAX_ROOMS_PER_FLOOR} are supported.",
                                suggestion="Reduce the room count or add a floor."))
    use = "parking" if stilt_fp_m2 is not None else "basement" if level < 0 else "home"
    return NormalizedFloor(level=level, rooms=out, use=use)
