"""DXF renderer (ezdxf). Units: millimetres ($INSUNITS = 4). Layers: PLOT, SETBACK,
ROOMS, OPEN_PARKING, OPEN_TERRACE, WALL_EXT, WALL_INT, DOOR, WINDOW, STAIR, ROOM_LABEL, DIMENSION,
ENTRANCE (main-entrance arrow and tag), ANNOTATION.
Floors are placed side by side along +X. Consumes the shared drawing primitives."""
from __future__ import annotations

import dataclasses

import io

import ezdxf
from ezdxf.enums import TextEntityAlignment

from app.drawing.primitives import (
    ArcP,
    DimP,
    DrawOptions,
    LineP,
    PolygonP,
    PolylineP,
    TextP,
    all_floor_drawings,
    dim_geometry,
)

LAYER_COLORS = {"PLOT": 8, "SETBACK": 9, "ROOMS": 254, "OPEN_PARKING": 8, "OPEN_TERRACE": 4, "FURNITURE": 8, "WALL_EXT": 7,
                "WALL_INT": 7, "DOOR": 2, "WINDOW": 5, "STAIR": 3, "ROOM_LABEL": 7, "DIMENSION": 1, "ENTRANCE": 30,
                "ANNOTATION": 8, "STRUCTURE": 6}


def render_dxf(plan, levels: list[int] | None = None, opts: DrawOptions | None = None) -> bytes:
    # a copy: the caller's options are never changed (VASTU-12)
    opts = dataclasses.replace(opts or DrawOptions(), room_fills=True)
    doc = ezdxf.new("R2018", setup=True)
    doc.units = ezdxf.units.MM
    doc.header["$INSUNITS"] = 4
    doc.header["$MEASUREMENT"] = 1
    for name, color in LAYER_COLORS.items():
        if name not in doc.layers:
            doc.layers.add(name, color=color)
    msp = doc.modelspace()
    ox = 0.0
    for d in all_floor_drawings(plan, opts):
        if levels is not None and d.level not in levels:
            continue
        minx, miny, maxx, maxy = d.bounds

        def P(p):
            return (p[0] + ox, p[1])

        for pr in d.prims:
            if isinstance(pr, PolygonP):
                if pr.style.startswith("room:"):
                    msp.add_lwpolyline([P(q) for q in pr.rings[0]], close=True, dxfattribs={"layer": "ROOMS"})
                    continue
                for ring in pr.rings:
                    msp.add_lwpolyline([P(q) for q in ring], close=True, dxfattribs={"layer": pr.layer})
                if pr.style in ("open_parking", "open_terrace"):  # parking: diagonal hatch; terrace: dots
                    hatch = msp.add_hatch(color=8 if pr.style == "open_parking" else 4, dxfattribs={"layer": pr.layer})
                    hatch.set_pattern_fill("ANSI31" if pr.style == "open_parking" else "DOTS", scale=60.0)
                    hatch.paths.add_polyline_path([P(q) for q in pr.rings[0]], is_closed=True, flags=1)
                if pr.layer in ("WALL_EXT", "WALL_INT"):
                    hatch = msp.add_hatch(color=8 if pr.layer == "WALL_INT" else 250, dxfattribs={"layer": pr.layer})
                    hatch.paths.add_polyline_path([P(q) for q in pr.rings[0]], is_closed=True, flags=1)
                    for hole in pr.rings[1:]:
                        hatch.paths.add_polyline_path([P(q) for q in hole], is_closed=True, flags=0)
            elif isinstance(pr, LineP):
                msp.add_line(P(pr.a), P(pr.b), dxfattribs={"layer": pr.layer})
            elif isinstance(pr, PolylineP):
                msp.add_lwpolyline([P(q) for q in pr.points], close=pr.closed, dxfattribs={"layer": pr.layer})
            elif isinstance(pr, ArcP):
                msp.add_arc(P(pr.center), pr.radius, pr.start_deg, pr.end_deg, dxfattribs={"layer": pr.layer})
            elif isinstance(pr, TextP):
                t = msp.add_text(pr.text, height=pr.height, rotation=pr.rotation,
                                 dxfattribs={"layer": pr.layer, "style": "OpenSans"})
                t.set_placement(P(pr.pos), align=TextEntityAlignment.MIDDLE_CENTER)
            elif isinstance(pr, DimP):
                g = dim_geometry(pr)
                base = g["line"][0]
                dim = msp.add_aligned_dim(
                    p1=P(pr.a), p2=P(pr.b), distance=pr.offset if abs(pr.offset) > 1 else 1.0,
                    text=pr.text, dimstyle="EZDXF",
                    override={"dimtxt": pr.height, "dimasz": pr.height * 0.6, "dimexe": 120, "dimexo": 80,
                              "dimtsz": 90, "dimgap": pr.height * 0.25},
                    dxfattribs={"layer": "DIMENSION"},
                )
                dim.render()
                del base
        title = msp.add_text(d.title, height=d.text_base * 1.4, dxfattribs={"layer": "ANNOTATION", "style": "OpenSans"})
        title.set_placement((ox + (maxx + minx) / 2, miny - d.text_base * 2), align=TextEntityAlignment.MIDDLE_CENTER)
        note = msp.add_text("CONCEPT PLAN - NOT FOR CONSTRUCTION", height=d.text_base * 0.8,
                            dxfattribs={"layer": "ANNOTATION", "style": "OpenSans"})
        note.set_placement((ox + (maxx + minx) / 2, miny - d.text_base * 4), align=TextEntityAlignment.MIDDLE_CENTER)
        ox += (maxx - minx) + 3000
    stream = io.StringIO()
    doc.write(stream)
    return stream.getvalue().encode("utf-8")
