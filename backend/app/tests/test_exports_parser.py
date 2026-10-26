import io
import xml.etree.ElementTree as ET

import pytest
from ezdxf import recover

from app.ai.ollama import guard_numbers
from app.ai.rules_parser import parse_rules
from app.drawing.dxf import render_dxf
from app.drawing.pdf import render_pdf
from app.drawing.svg import render_building_svg, render_floor_svg
from app.schemas.requirements import RequirementsInput
from app.services.parsing import merge

README_PROMPT = ("I have a 30 ft × 40 ft rectangular plot. The road is on the east side and the plot is east-facing. "
                 "I want a two-floor residential house. The ground floor should have a 2BHK, living room, kitchen, two "
                 "bathrooms, staircase, and parking if feasible. Consider my selected Vastu preferences and show room "
                 "dimensions.")
NS = "{http://www.w3.org/2000/svg}"


def test_svg_well_formed_and_matches_model(two_floor_outcome):
    c = two_floor_outcome.candidates[0]
    for f in c.plan.floors:
        svg = render_floor_svg(c.plan, f.level)
        root = ET.fromstring(svg)
        ids = {el.get("data-room-id") for el in root.iter(f"{NS}path") if el.get("data-room-id")}
        assert ids == {r.id for r in f.rooms}
        layers = {g.get("data-layer") for g in root.iter(f"{NS}g") if g.get("data-layer")}
        assert {"WALL_EXT", "ROOMS", "DIMENSION", "ROOM_LABEL", "DOOR"} <= layers
    ET.fromstring(render_building_svg(c.plan))


def test_svg_escapes_labels(single_floor_outcome):
    plan = single_floor_outcome.candidates[0].plan.model_copy(deep=True)
    plan.floors[0].rooms[0].name = '<script>alert("x")</script>&'
    svg = render_floor_svg(plan, 0)
    assert "<script>" not in svg
    ET.fromstring(svg)


def test_pdf_and_dxf(two_floor_outcome):
    c = two_floor_outcome.candidates[0]
    pdf = render_pdf(c.plan, candidate=c)
    assert pdf.startswith(b"%PDF") and len(pdf) > 5000
    dxf = render_dxf(c.plan)
    doc, auditor = recover.read(io.BytesIO(dxf))
    assert not auditor.has_errors
    assert doc.header["$INSUNITS"] == 4
    names = {l.dxf.name for l in doc.layers}
    assert {"PLOT", "WALL_EXT", "WALL_INT", "DOOR", "WINDOW", "ROOM_LABEL", "DIMENSION", "ANNOTATION"} <= names
    labels = {e.dxf.text for e in doc.modelspace().query("TEXT") if e.dxf.layer == "ROOM_LABEL"}
    for f in c.plan.floors:
        for r in f.rooms:
            assert r.name.upper() in labels


def test_rules_parser_readme_prompt():
    r = parse_rules(README_PROMPT)
    d = r.data
    assert d["plot"] == {"width": 30.0, "length": 40.0, "unit": "ft", "facing": "east", "road_sides": ["east"]}
    assert d["building"]["floors"] == 2 and d["building"]["parking"] is True and d["building"]["parking_required"] is False
    rooms = {x["type"]: x["count"] for x in d["floors"][0]["rooms"]}
    assert rooms["bedroom"] == 2 and rooms["bathroom"] == 2 and rooms["staircase"] == 1 and rooms["living"] == 1
    assert d["preferences"]["vastu_enabled"] is True
    assert all(f["level"] == 0 for f in d["floors"])  # first-floor rooms left missing -> clarification


@pytest.mark.parametrize("text,unit", [("plot 9 x 12 m", "m"), ("a 40x60 site of 2400 sqft", "ft"), ("40x60 site", None)])
def test_rules_parser_units(text, unit):
    assert parse_rules(text).data.get("plot", {}).get("unit") == unit


def test_llm_number_guard_drops_invented_values():
    notes: list[str] = []
    data = guard_numbers({"plot": {"width": 30, "length": 45, "unit": "ft"}}, "a 30 by 40 feet plot", notes)
    assert data["plot"].get("width") == 30 and "length" not in data["plot"]
    assert notes


@pytest.mark.parametrize("prompt,kept", [("30x40ft plot", True), ("a 12m by 15m site", True),
                                         ("30 x 40 plot facing east", False), ("big room near the farm", False)])
def test_llm_unit_guard(prompt, kept):
    data = guard_numbers({"plot": {"unit": "ft"}}, prompt, [])
    assert ("unit" in data["plot"]) is kept


def test_llm_guard_rejects_area_as_side_length():
    notes: list[str] = []
    data = guard_numbers({"plot": {"width": 1200, "length": 1200, "stated_area": 1200}},
                         "a 1200 sq ft east facing plot", notes)
    assert data["plot"] == {"stated_area": 1200}
    assert any("is an area" in n for n in notes)
    # a number used both as a side and elsewhere as an area-free value is kept
    data = guard_numbers({"plot": {"width": 40, "length": 60}}, "40 x 60 site, 2400 sqft", [])
    assert data["plot"] == {"width": 40, "length": 60}


def test_llm_guard_drops_unstated_zero_setbacks():
    data = guard_numbers({"plot": {"setbacks": {"front": 0, "rear": 0, "left": 0, "right": 0}}}, "30x40 ft plot", [])
    assert "setbacks" not in data["plot"] and "setbacks_known" not in data["plot"]
    data = guard_numbers({"plot": {"setbacks": {"front": 3, "rear": 0}}}, "front setback 3 m, rear 0", [])
    assert data["plot"]["setbacks"] == {"front": 3, "rear": 0} and data["plot"]["setbacks_known"]


def test_merge_reports_conflicts_without_overwriting():
    form = RequirementsInput.model_validate({"plot": {"width": 30, "length": 50, "unit": "ft"},
                                             "provenance": {"plot.width": "user_form", "plot.length": "user_form"}})
    merged, conflicts, _ = merge(form, {"plot": {"width": 30, "length": 40, "facing": "east"}})
    assert merged.plot.length == 50 and merged.plot.facing == "east"
    assert [c.field for c in conflicts] == ["plot.length"]


def test_merge_default_values_do_not_conflict():
    form = RequirementsInput.model_validate({"building": {"floors": 1}, "provenance": {"building.floors": "default"}})
    merged, conflicts, _ = merge(form, {"building": {"floors": 2}})
    assert merged.building.floors == 2 and not conflicts
    assert merged.provenance["building.floors"] == "parsed_prompt"


def test_rules_parser_reads_floor_names_written_after_the_rooms():
    r = parse_rules("30x40 ft east facing G+1, 3BHK on ground, 2 bedrooms with attached bath on first floor, parking if possible")
    floors = {f["level"]: f["rooms"] for f in r.data["floors"]}
    assert sum(x["count"] for x in floors[0] if x["type"] == "bedroom") == 3
    assert floors[1] == [{"type": "bedroom", "count": 2, "attached_bathroom": True}]
    r = parse_rules("30x40 east, 2bhk on the ground floor; 2 bedrooms and a lounge upstairs")
    assert {f["level"] for f in r.data["floors"]} == {0, 1} and r.data["building"]["floors"] == 2
