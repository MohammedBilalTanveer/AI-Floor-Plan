"""A passage cut across the whole house is one alternative among several, never the default (restructuring Phase 2)."""
from __future__ import annotations

from app.planning.circulation import corridor_alternatives
from app.planning.prerank import passage_surplus
from app.planning.topology import auto_room
from app.planning.tree import Leaf, leaves, signature, split

LIV, KIT, LOUNGE, B1, T1, B2, T2 = (auto_room(0, t, n) for t, n in (
    ("living", "liv"), ("kitchen", "kit"), ("family_lounge", "lounge"), ("bedroom", "b1"), ("bathroom", "t1"),
    ("bedroom", "b2"), ("bathroom", "t2")))
PASS = auto_room(0, "passage", "Passage")
ROOMS = {r.id: r for r in (LIV, KIT, LOUNGE, B1, T1, B2, T2, PASS)}
# the 50 x 40 ft case's shape: front row, a passage across the house, the back row
FULL = split("v", [Leaf(LIV.id), Leaf(PASS.id), split("u", [Leaf(KIT.id), Leaf(LOUNGE.id), Leaf(B2.id), Leaf(T2.id),
                                                            Leaf(T1.id), Leaf(B1.id)])])


def test_a_full_width_passage_gets_a_connector_and_a_shared_space_alternative():
    alts = {kind: tree for tree, kind, _ in corridor_alternatives(FULL, ROOMS)}
    assert set(alts) == {"connector", "shared"}
    # the connector spans only the bedroom wing; kitchen and lounge open off the front row
    assert signature(alts["connector"]) == (f"v({LIV.id},u({KIT.id},{LOUNGE.id},v({PASS.id},u({B2.id},{T2.id},{T1.id},{B1.id}))))")
    assert PASS.id not in leaves(alts["shared"])


def test_a_passage_that_already_serves_only_the_wing_is_left_alone():
    wing_only = split("v", [Leaf(LIV.id), Leaf(PASS.id), split("u", [Leaf(B1.id), Leaf(T1.id)])])
    assert [k for _, k, _ in corridor_alternatives(wing_only, ROOMS)] == ["shared"]


def test_the_estimate_ranks_a_full_width_passage_below_the_connector():
    connector = next(t for t, k, _ in corridor_alternatives(FULL, ROOMS) if k == "connector")
    full, short = passage_surplus(FULL, ROOMS, 15240, 11580), passage_surplus(connector, ROOMS, 15240, 11580)
    assert full > short >= 0.0 and full > 0.02


def test_the_regression_plan_compares_its_corridor_against_shorter_ones():
    """The 50 x 40 ft north-road case: the full-width ground-floor corridor must win on evaluation, not by default.
    The search explores layouts with less passage, and the leading option's trace says what each passage serves."""
    import json
    from pathlib import Path

    from app.schemas.requirements import RequirementsInput
    from app.tests.conftest import generate

    data = json.loads((Path(__file__).parents[2] / "scripts" / "scenarios" / "regression_50x40_north.json").read_text(encoding="utf-8"))
    out = generate(RequirementsInput.model_validate(data))
    assert len(out.candidates) >= 2
    passages = {round(sum(r.clear_area_m2 for r in c.plan.floor(0).rooms if r.type == "passage"), 1) for c in out.candidates}
    assert len(passages) >= 2  # materially different circulation among the options
    lead = out.candidates[0]
    if any(r.type == "passage" for r in lead.plan.floor(0).rooms):
        assert any("serves" in t for t in lead.trace)
    # the whole building, on every option: one stair and lift column, doorways onto the landing, every room reachable,
    # the stairs reached from the door without crossing a bedroom (the independent house's access model)
    from app.planning.assemble import off_landing

    for c in out.candidates:
        m = c.metrics
        assert m.stairs_aligned and m.circulation.unreachable_rooms == [] and m.circulation.through_private == []
        assert not [d for d in m.deficiencies if d.code in ("ENTRANCE_STAIR_ACCESS_DISCONNECTED", "STAIR_NOT_ALIGNED")]
        lifts = {(round(r.rect.x), round(r.rect.y)) for fl in c.plan.floors for r in fl.rooms if r.type == "lift"}
        assert len(lifts) == 1
        assert all(off_landing(fl) == [] for fl in c.plan.floors)
