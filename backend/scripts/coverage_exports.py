"""Export checks: SVG for every floor, PDF, DXF (audited), canonical JSON. Each returns (ok, detail, seconds)."""
from __future__ import annotations

import io
import time
import xml.etree.ElementTree as ET


def export_checks(cand) -> dict:
    from app.drawing.dxf import render_dxf
    from app.drawing.pdf import render_pdf
    from app.drawing.svg import render_floor_svg
    from ezdxf import recover

    plan = cand.plan
    res = {}
    t0 = time.perf_counter()
    try:
        sizes = []
        for f in plan.floors:
            svg = render_floor_svg(plan, f.level)
            ET.fromstring(svg)  # well-formed
            if f.name and f.name.split()[0] not in svg and str(f.level) not in svg:
                pass
            sizes.append(len(svg))
        res["svg"] = (True, f"{len(sizes)} floors, {sum(sizes)} bytes")
    except Exception as e:  # noqa: BLE001
        res["svg"] = (False, f"{type(e).__name__}: {e}"[:200])
    t1 = time.perf_counter()
    try:
        pdf = render_pdf(plan, candidate=cand)
        ok = pdf.startswith(b"%PDF") and pdf.rstrip().endswith(b"%%EOF")
        pages = pdf.count(b"/Type /Page") - pdf.count(b"/Type /Pages")
        res["pdf"] = (ok and pages >= 1, f"{len(pdf)} bytes, {pages} pages")
    except Exception as e:  # noqa: BLE001
        res["pdf"] = (False, f"{type(e).__name__}: {e}"[:200])
    t2 = time.perf_counter()
    try:
        doc, aud = recover.read(io.BytesIO(render_dxf(plan)))
        layers = len(doc.layers)
        ents = len(doc.modelspace())
        res["dxf"] = (not aud.has_errors and ents > 0, f"{ents} entities, {layers} layers, audit errors {len(aud.errors)}")
    except Exception as e:  # noqa: BLE001
        res["dxf"] = (False, f"{type(e).__name__}: {e}"[:200])
    t3 = time.perf_counter()
    try:
        js = cand.model_dump_json()
        from app.domain.findings import Candidate

        back = Candidate.model_validate_json(js)
        same = back.plan.id == plan.id and [f.level for f in back.plan.floors] == [f.level for f in plan.floors] and \
            sum(len(f.rooms) for f in back.plan.floors) == sum(len(f.rooms) for f in plan.floors)
        res["json"] = (same, f"{len(js)} bytes")
    except Exception as e:  # noqa: BLE001
        res["json"] = (False, f"{type(e).__name__}: {e}"[:200])
    t4 = time.perf_counter()
    res["seconds"] = {"svg": round(t1 - t0, 3), "pdf": round(t2 - t1, 3), "dxf": round(t3 - t2, 3),
                      "json": round(t4 - t3, 3)}
    return res
