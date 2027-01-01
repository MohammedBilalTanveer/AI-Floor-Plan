"""Regressions for product-fixes-21 (BUG_REGISTER F-036)."""
from .test_product_fixes_20 import _req, _run


def test_a_window_fits_the_stretch_beside_a_door_to_within_its_margins():
    # F-036: 34 x 31 ft, south road. The living room's only outside wall is 3.1 m of the south front with the main door
    # in its middle; the clear stretches beside the door are 900 and 985 mm, the window needs 900 mm. The gap placement
    # took a jamb's width off both ends, though the end at the door was already kept clear of it, and no window fitted
    out = _run(_req(34, 31, "south"))
    assert out.candidates
    for cand in out.candidates:
        for f in cand.plan.floors:
            for r in f.rooms:
                if r.type in ("living", "bedroom") and r.exterior_sides:
                    assert any(o.kind == "window" and r.id in o.rooms for o in f.openings), (cand.label, r.id)
