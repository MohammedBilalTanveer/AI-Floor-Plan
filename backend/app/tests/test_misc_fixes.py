"""I-1 (the room a "Try without" hint names) and VASTU-12 (render_dxf never changes the caller's options)."""
from types import SimpleNamespace

from app.drawing.dxf import render_dxf
from app.drawing.primitives import DrawOptions
from app.planning.generator import removal_hint


def room(rid, rtype, priority="medium", required=True, area=10.0):
    return SimpleNamespace(id=rid, type=rtype, name=rid, spec=SimpleNamespace(priority=priority, required=required,
                                                                              target_area_m2=area))


def test_the_hint_names_the_lowest_priority_optional_room_not_the_alphabetically_first():
    rooms = [room("bed-high", "bedroom", "high", required=False, area=14),
             room("study-low", "study", "low", required=False, area=8),
             room("pooja-med", "pooja", "medium", required=False, area=4)]
    assert [r.id for r in removal_hint(rooms)] == ["study-low"]  # ("high" < "low" alphabetically)


def test_an_optional_room_is_named_before_a_required_one_and_living_rooms_never():
    rooms = [room("bed-req", "bedroom", "low", required=True), room("store-opt", "store", "high", required=False),
             room("living", "living", "low", required=False)]
    assert [r.id for r in removal_hint(rooms)] == ["store-opt"]
    assert removal_hint([room("living", "living")]) == []


def test_render_dxf_leaves_the_callers_options_alone(single_floor_outcome):
    opts = DrawOptions(dimensions=False)
    opts.room_fills = False
    render_dxf(single_floor_outcome.candidates[0].plan, None, opts)
    assert opts.room_fills is False and opts.dimensions is False
