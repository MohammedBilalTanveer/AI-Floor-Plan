"""Drawings non-architects can read: parking vs terrace, a marked main entrance, stair destinations,
labelled Vastu zones over the house, and a legend in the PDF."""
import io
import xml.etree.ElementTree as ET

import pytest
from ezdxf import recover

from app.drawing.dxf import render_dxf
from app.drawing.pdf import render_pdf
from app.drawing.primitives import DrawOptions, TextP, build_drawing
from app.drawing.svg import render_floor_svg

from .conftest import generate, make_input

NS = "{http://www.w3.org/2000/svg}"


@pytest.fixture(scope="module")
def parking_and_terrace():
    """G+1 with required parking below and a single bedroom upstairs, so the upper floor gets an open terrace."""
    out = generate(make_input(
        building={"floors": 2, "parking": True, "parking_required": True},
        floors=[{"level": 0, "rooms": [{"type": "living"}, {"type": "kitchen"}, {"type": "bedroom", "count": 2},
                                       {"type": "bathroom"}]},
                {"level": 1, "rooms": [{"type": "bedroom", "attached_bathroom": True}]}],
    ))
    plan = next(c.plan for c in out.candidates if any(r.type == "terrace" for r in c.plan.floors[1].rooms))
    return plan


def _classes(svg: str) -> set[str]:
    root = ET.fromstring(svg)
    return {el.get("class") for el in root.iter() if el.get("class")}


def test_parking_and_terrace_look_different(parking_and_terrace):
    plan = parking_and_terrace
    ground, upper = render_floor_svg(plan, 0), render_floor_svg(plan, 1)
    assert "open_parking" in _classes(ground) and "car" in _classes(ground) and "car_entry" in _classes(ground)
    assert "open_terrace" not in _classes(ground)
    assert "open_terrace" in _classes(upper) and "open_parking" not in _classes(upper)
    assert "open to sky" in upper


def test_main_entrance_is_marked_on_the_ground_floor_only(parking_and_terrace):
    plan = parking_and_terrace
    ground = build_drawing(plan, plan.floors[0])
    texts = [p.text for p in ground.prims if isinstance(p, TextP)]
    assert "MAIN ENTRANCE" in texts
    assert any(p.style == "entrance_arrow" for p in ground.prims)
    upper = build_drawing(plan, plan.floors[1])
    assert "MAIN ENTRANCE" not in [p.text for p in upper.prims if isinstance(p, TextP)]


def test_stairs_say_where_they_go(parking_and_terrace):
    plan = parking_and_terrace
    g = [p.text for p in build_drawing(plan, plan.floors[0]).prims if isinstance(p, TextP)]
    u = [p.text for p in build_drawing(plan, plan.floors[1]).prims if isinstance(p, TextP)]
    assert "to First Floor" in g and "to Ground Floor" in u


def test_vastu_zones_are_labelled_over_the_house(parking_and_terrace):
    plan = parking_and_terrace
    d = build_drawing(plan, plan.floors[0], DrawOptions(zone_grid=True))
    zones = [p for p in d.prims if isinstance(p, TextP) and p.style == "zone_text"]
    assert sorted(z.text for z in zones) == sorted(["NW", "N", "NE", "W", "C", "E", "SW", "S", "SE"])
    fp = plan.plot.footprint
    assert all(fp.x <= z.pos[0] <= fp.x1 and fp.y <= z.pos[1] <= fp.y1 for z in zones)


def test_svg_room_ids_unchanged_and_new_layers_present(parking_and_terrace):
    plan = parking_and_terrace
    for f in plan.floors:
        root = ET.fromstring(render_floor_svg(plan, f.level))
        ids = {el.get("data-room-id") for el in root.iter(f"{NS}path") if el.get("data-room-id")}
        assert ids == {r.id for r in f.rooms}
    layers = {g.get("data-layer") for g in ET.fromstring(render_floor_svg(plan, 0)).iter(f"{NS}g") if g.get("data-layer")}
    assert {"OPEN_PARKING", "ENTRANCE"} <= layers


def test_pdf_legend_and_dxf_layers(parking_and_terrace):
    plan = parking_and_terrace
    pdf = render_pdf(plan)
    assert pdf.startswith(b"%PDF")
    doc, auditor = recover.read(io.BytesIO(render_dxf(plan)))
    assert not auditor.has_errors
    names = {layer.dxf.name for layer in doc.layers}
    assert {"OPEN_PARKING", "OPEN_TERRACE", "ENTRANCE"} <= names
    hatches = {h.dxf.layer for h in doc.modelspace().query("HATCH")}
    assert {"OPEN_PARKING", "OPEN_TERRACE"} <= hatches
