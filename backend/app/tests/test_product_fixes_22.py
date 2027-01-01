"""Regressions for product-fixes-22 (BUG_REGISTER F-037 room swaps, F-038 courts from service rooms)."""
from app.domain.catalog import CATALOG

from .test_product_fixes_20 import TWO_BHK, _req, _run

UPPER = [{"type": "family_lounge"}, {"type": "bedroom", "count": 2, "attached_bathroom": True}]


def _shares_wall(a, b, tol: float = 5.0) -> bool:
    ra, rb = a.rect, b.rect
    touch_x = abs(ra.x + ra.w - rb.x) < tol or abs(rb.x + rb.w - ra.x) < tol
    touch_y = abs(ra.y + ra.h - rb.y) < tol or abs(rb.y + rb.h - ra.y) < tol
    over_y = min(ra.y + ra.h, rb.y + rb.h) - max(ra.y, rb.y)
    over_x = min(ra.x + ra.w, rb.x + rb.w) - max(ra.x, rb.x)
    return (touch_x and over_y >= 900) or (touch_y and over_x >= 900)


def test_a_kitchen_out_of_its_zone_trades_places_with_a_room_standing_there():
    # F-037: 45 x 30 ft west, G+1. The ground-floor kitchen stood in the north-east (Vastu 23.6) while a bedroom of
    # about its size stood in the south-east; the arrangement with the two the other way round was never sized
    out = _run(_req(45, 30, "west", floors=[{"level": 0, "rooms": TWO_BHK}, {"level": 1, "rooms": UPPER}],
                    parking=True))
    lead = out.candidates[0]
    assert lead.validation.valid
    kitchen = next(a for a in lead.vastu.anchors.rooms if a.anchor == "kitchen")
    assert kitchen.status == "exact"
    ground = lead.plan.floor(0)
    kit = next(r for r in ground.rooms if r.type == "kitchen")
    din = next(r for r in ground.rooms if r.type == "dining")
    assert _shares_wall(kit, din)  # a swap keeps the kitchen next to the dining room


def test_the_room_a_home_is_entered_through_is_never_swapped():
    # F-037: 34 x 28 ft west. Trading the living room (the front door opens into it) for the dining room raised the
    # Vastu grade, but the house was then entered through its dining room, the bedrooms off it
    out = _run(_req(34, 28, "west"))
    for cand in out.candidates:
        fl = cand.plan.floor(0)
        entered = {x for o in fl.openings if o.kind == "main_door" for x in o.rooms}
        assert {fl.room(x).type for x in entered} & {"living", "lobby"}, cand.label


def test_a_stretched_kitchen_becomes_a_court_where_nothing_is_built_over_it():
    # F-038: 36 x 36 ft south, single storey. Two options kept a 3.3 x 7 m kitchen (about 23 m2): its spare piece was
    # too big for a store, and no room beside it could take it
    out = _run(_req(36, 36, "south"))
    assert out.candidates
    stretched = [(c.label, r.id) for c in out.candidates[:4] for f in c.plan.floors
                 for r in f.rooms if r.type == "kitchen" and r.rect.w * r.rect.h / 1e6 > 2.5 * CATALOG["kitchen"].target_area_m2]
    assert not stretched
