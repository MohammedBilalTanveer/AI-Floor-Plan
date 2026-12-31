"""Facing-aware entrance rule (vastu-planwright-priority 1.2.0, entrance_rule "nine-pada-facing"): a main door is graded by
the pada it stands in on its own road side, each side split into nine and counted from its own corner, never by whether
it reaches the north-east. Room zones stay geographic whichever way the plot faces."""
import pytest

from app.domain.geometry import Rect
from app.domain.orientation import pada_from_corner
from app.drawing.dxf import render_dxf
from app.drawing.pdf import render_pdf
from app.drawing.svg import render_floor_svg
from app.planning.generator import LayoutGenerator
from app.rules.vastu import entrance_point, entrance_rule, load_profile, pada_class
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements

from .conftest import settings

PROFILE = "vastu-planwright-priority"
F = Rect(x=1000, y=2000, w=9000, h=18000)  # x west to east, y south to north (north is y1)


def _prof():
    return load_profile(PROFILE)


def _rule(prof):
    return next(r for r in prof["rules"] if r["applies_to"] == "main_entrance")


def _at(side: str, pada: int) -> tuple[float, float]:
    """The centre of pada ``pada`` of ``side`` under the profile's own count (from that side's corner)."""
    t = (pada - 0.5) / 9
    start = entrance_rule(_prof())["sides"][side]["count_from"]
    if side in ("north", "south"):
        x = F.x1 - t * F.w if "E" in start else F.x + t * F.w
        return x, (F.y1 if side == "north" else F.y)
    y = F.y1 - t * F.h if start.startswith("N") else F.y + t * F.h
    return (F.x1 if side == "east" else F.x), y


def test_each_side_counts_from_its_own_corner():
    cfg = entrance_rule(_prof())
    assert cfg["count"] == 9
    assert {s: cfg["sides"][s]["count_from"] for s in cfg["sides"]} == {
        "north": "NE", "east": "NE", "south": "SE", "west": "NW"}
    # pada 1 of the south side is at its south-east end, pada 9 at its south-west end
    assert pada_from_corner(F, F.x1 - 10, F.y, "south", "SE") == 1
    assert pada_from_corner(F, F.x + 10, F.y, "south", "SE") == 9
    # pada 1 of the west side is at its north-west end, pada 9 at its south-west end
    assert pada_from_corner(F, F.x, F.y1 - 10, "west", "NW") == 1
    assert pada_from_corner(F, F.x, F.y + 10, "west", "NW") == 9
    # north and east from the north-east corner
    assert pada_from_corner(F, F.x1 - 10, F.y1, "north", "NE") == 1
    assert pada_from_corner(F, F.x1, F.y1 - 10, "east", "NE") == 1
    for side in cfg["sides"]:
        for p in range(1, 10):
            assert pada_from_corner(F, *_at(side, p), side, cfg["sides"][side]["count_from"]) == p


@pytest.mark.parametrize("side,preferred,conditional,avoid", [
    ("south", [4], [1, 2, 3], [6, 7, 8, 9]),
    ("west", [3, 4, 5, 6], [1, 2], [7, 8, 9]),
    ("north", [3, 4, 5], [1, 2], [6, 7, 8, 9]),
    ("east", [3, 4, 5], [1, 2, 6, 7], [8, 9]),
])
def test_side_tables_and_grades(side, preferred, conditional, avoid):
    prof = _prof()
    cfg, rule = entrance_rule(prof), _rule(prof)
    assert sorted(cfg["sides"][side]["preferred"]) == preferred
    assert sorted(cfg["sides"][side]["conditional"]) == conditional
    assert sorted(cfg["sides"][side]["avoid"]) == avoid
    for p in range(1, 10):
        res, _, pada, good, credit = entrance_point(prof, rule, F, *_at(side, p), side)
        assert pada == p
        cls = pada_class(cfg, side, p)
        assert good == (p in preferred)
        assert res == {"preferred": "met", "conditional": "partly_met"}.get(cls, "not_met")
        assert credit == (-1.0 if p in avoid else {"met": 1.0, "partly_met": 0.5, "not_met": 0.0}[res])


def test_a_south_door_on_its_fourth_pada_is_met_though_not_north_east():
    prof = _prof()
    res, zone, pada, good, credit = entrance_point(prof, _rule(prof), F, *_at("south", 4), "south")
    assert (res, pada, good, credit) == ("met", 4, True, 1.0)
    assert zone != "NE"


def test_a_door_in_the_north_east_zone_is_not_approved_by_its_zone_alone():
    """North pada 1 lies in the north-east zone but is only a conditional pada (kept off the corner): the zone does not
    make it approved."""
    prof = _prof()
    res, zone, pada, good, _ = entrance_point(prof, _rule(prof), F, *_at("north", 1), "north")
    assert zone == "NE" and pada == 1 and not good and res == "partly_met"


def _req(w, d, facing, roads=None):
    rooms = [{"type": "living"}, {"type": "dining"}, {"type": "kitchen"},
             {"type": "bedroom", "is_master": True, "attached_bathroom": True}, {"type": "bedroom"},
             {"type": "bathroom"}, {"type": "pooja"}]
    v = validate_requirements(RequirementsInput.model_validate({
        "plot": {"width": w, "length": d, "unit": "ft", "facing": facing, "road_sides": roads or [facing]},
        "building": {"floors": 1, "house_type": "independent", "parking": False, "parking_required": False,
                     "lift": False},
        "floors": [{"level": 0, "rooms": rooms}],
        "preferences": {"vastu_enabled": True, "vastu_profile": PROFILE, "vastu_strength": "balanced"},
        "confirmed_assumptions": ["provisional_footprint"]}))
    assert v.status == "ok"
    return v.normalized


@pytest.mark.parametrize("facing", ["north", "south", "east", "west"])
def test_a_30x40_house_gets_its_door_on_an_approved_pada_of_its_road(facing):
    out = LayoutGenerator(_req(30, 40, facing), settings()).run()
    assert out.candidates, out.infeasibility
    c = out.candidates[0]
    assert c.validation.valid
    e = c.vastu.anchors.entrance
    assert e.entrance_rule == "facing_padas"
    assert e.boundary_side == facing and e.accessible_from_road
    assert e.pada in e.approved_padas and e.pada_class == "preferred" and e.status == "exact"
    door = next(o for o in c.plan.floor(0).openings if o.kind == "main_door")
    assert e.opening_id == door.id and e.point_mm == (round(door.center[0], 1), round(door.center[1], 1))
    assert e.door_width_mm == round(door.width, 1)
    # the zones stay geographic: the kitchen still aims at the south-east and the master bedroom at the south-west
    rooms = {a.anchor: a for a in c.vastu.anchors.rooms}
    assert rooms["kitchen"].target_zone == "SE" and rooms["master_bedroom"].target_zone == "SW"
    assert rooms["kitchen"].status == "exact" and rooms["master_bedroom"].status == "exact"
    # an inner threshold, where there is one, is reported on its own and never as the external entrance
    if e.internal_threshold_opening_id is not None:
        assert e.internal_threshold_opening_id != e.opening_id
    if facing in ("south", "west"):
        assert e.in_ne_zone is False  # met by its own side's padas, not by reaching the north-east
    plan = c.plan
    assert "<svg" in render_floor_svg(plan, 0)
    assert render_pdf(plan, candidate=c)[:4] == b"%PDF"
    assert len(render_dxf(plan)) > 1000


def test_a_south_west_corner_plot_compares_its_south_and_west_entrances():
    out = LayoutGenerator(_req(30, 40, "west", ["west", "south"]), settings()).run()
    assert out.candidates, out.infeasibility
    assert out.stats.get("other_road", {}).get("south"), out.stats  # the south-road plans were made and ranked too
    sides = {c.vastu.anchors.entrance.boundary_side for c in out.candidates}
    assert sides <= {"south", "west"}
    classes = []
    for c in out.candidates:
        assert c.validation.valid
        classes.append(c.vastu.anchors.entrance.pada_class)
    best = out.candidates[0].vastu.anchors.entrance
    assert best.status == "exact" and best.pada in best.approved_padas
    # an option whose door ended up at the south-west end, where the two roads meet, is never shown before one on an
    # approved pada
    if "avoid" in classes:
        assert classes.index("avoid") > max(i for i, k in enumerate(classes) if k == "preferred")
