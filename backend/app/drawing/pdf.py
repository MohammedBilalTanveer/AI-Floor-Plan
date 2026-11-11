"""PDF renderer: one scaled sheet per floor (standard architectural scale chosen to
fit the page) with title block, legend, room schedule and disclaimer, plus an
optional validation / Vastu report. Consumes the shared drawing primitives."""
from __future__ import annotations

import io
import math
from datetime import datetime, timezone

from reportlab.lib.colors import HexColor
from reportlab.lib.pagesizes import A2, A3, A4, landscape
from reportlab.lib.units import mm
from reportlab.lib.utils import simpleSplit
from reportlab.pdfgen import canvas

from app.domain.findings import Candidate
from app.domain.house_types import HOUSE_TYPES
from app.domain.units import format_area, format_length_with_unit
from app.drawing.primitives import (
    ArcP,
    DimP,
    DrawOptions,
    LineP,
    PolygonP,
    PolylineP,
    TextP,
    build_drawing,
    dim_geometry,
)
from app.drawing.svg import ROOM_FILL
from app.rules.vastu import vastu_gaps

PAGES = {"A4": A4, "A3": A3, "A2": A2}
SCALES = [20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500, 750, 1000]
DISCLAIMER = ("CONCEPT PLAN ONLY. Not construction-ready, not structurally designed and not checked against local "
              "building regulations. A qualified architect/engineer must review before construction or submission.")

# style -> (stroke, fill, paper line width mm, dash)
STYLES: dict[str, tuple[str | None, str | None, float, tuple | None]] = {
    "plot": ("#5B6470", None, 0.35, (6, 2, 1, 2)),
    "setback": ("#9AA4AD", None, 0.25, (3, 2)),
    "open_parking": ("#8B949C", "#ECEFEA", 0.2, (2, 1.5)),
    "open_terrace": ("#5B9BC4", "#E6F2FA", 0.2, (1, 1.2)),
    "car": ("#6B7280", None, 0.3, None),
    "car_entry": (None, "#6B7280", 0.1, None),
    "entrance_arrow": ("#FFFFFF", "#C2410C", 0.15, None),
    "wall_ext": ("#1B1E21", "#2B2F33", 0.1, None),
    "wall_int": ("#2B2F33", "#4A5056", 0.08, None),
    "door": ("#30363C", None, 0.25, None),
    "door_main": ("#C2410C", None, 0.5, None),
    "swing": ("#6B7280", None, 0.15, (1, 0.8)),
    "jamb": ("#30363C", None, 0.18, None),
    "window_frame": ("#2A7FA8", "#FFFFFF", 0.18, None),
    "window_glass": ("#2A7FA8", None, 0.18, None),
    "stair_outline": ("#59616A", None, 0.2, None),
    "stair_line": ("#59616A", None, 0.2, None),
    "tread": ("#8B949C", None, 0.13, None),
    "stair_arrow": ("#0F766E", None, 0.25, None),
    "stair_head": (None, "#0F766E", 0.1, None),
    "stair_break": ("#59616A", None, 0.18, None),
    "furn": ("#7C858E", "#FFFFFF", 0.12, None),
    "furn_line": ("#7C858E", None, 0.1, None),
    "furn_dash": ("#9AA4AD", None, 0.1, (0.8, 0.7)),
    "road": ("#8B949C", None, 0.35, (8, 3)),
    "north_ring": ("#374151", None, 0.25, None),
    "north_arrow": (None, "#B91C1C", 0.1, None),
    "north_south": ("#374151", "#FFFFFF", 0.2, None),
    "north_tick": ("#374151", None, 0.2, None),
    "zone": ("#C08A2B", None, 0.2, (1.5, 1.5)),
    "dim": ("#6B7280", None, 0.15, None),
    "dim_setback": ("#9AA4AD", None, 0.15, (1.2, 1)),
}
TEXT_COLORS = {"label": ("#1F2328", True), "label_sub": ("#4B535C", False), "stair_text": ("#0F766E", True),
               "stair_note": ("#0F766E", False), "label_note": ("#2F6F95", False),
               "entrance_text": ("#C2410C", True), "zone_text": ("#D9A75A", True),
               "road_text": ("#6B7280", True), "north_text": ("#B91C1C", True), "compass_text": ("#374151", True), "dim": ("#374151", False),
               "dim_setback": ("#374151", False)}


class _Sheet:
    def __init__(self, c: canvas.Canvas, bounds, scale: int, origin: tuple[float, float]):
        self.c = c
        self.minx, self.miny = bounds[0], bounds[1]
        self.scale = scale
        self.ox, self.oy = origin

    def p(self, pt: tuple[float, float]) -> tuple[float, float]:
        return (self.ox + (pt[0] - self.minx) / self.scale * mm, self.oy + (pt[1] - self.miny) / self.scale * mm)

    def apply(self, style: str) -> tuple[bool, bool]:
        stroke, fill, lw, dash = STYLES.get(style, ("#333333", None, 0.2, None))
        c = self.c
        if stroke:
            c.setStrokeColor(HexColor(stroke))
        if fill:
            c.setFillColor(HexColor(fill))
        c.setLineWidth(lw * mm)
        c.setDash([d * mm for d in dash] if dash else [])
        return bool(stroke), bool(fill)

    def text(self, pos, text: str, height_world: float, style: str, angle: float = 0.0):
        color, bold = TEXT_COLORS.get(style, ("#1F2328", False))
        size_pt = max(4.5, height_world / self.scale * mm)
        x, y = self.p(pos)
        c = self.c
        c.saveState()
        c.setFillColor(HexColor(color))
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size_pt)
        c.translate(x, y)
        if angle:
            c.rotate(angle)
        c.drawCentredString(0, -size_pt * 0.35, text)
        c.restoreState()


def _choose_scale(w_mm: float, h_mm: float, area_w: float, area_h: float) -> int:
    for s in SCALES:
        if w_mm / s <= area_w and h_mm / s <= area_h:
            return s
    return SCALES[-1]


def _draw_prims(sh: _Sheet, prims) -> None:
    c = sh.c
    for pr in prims:
        if isinstance(pr, PolygonP):
            path = c.beginPath()
            for ring in pr.rings:
                pts = [sh.p(q) for q in ring]
                path.moveTo(*pts[0])
                for q in pts[1:]:
                    path.lineTo(*q)
                path.close()
            if pr.style.startswith("room:"):
                c.setFillColor(HexColor(ROOM_FILL.get(pr.style.split(":", 1)[1], "#F5F5F2")))
                c.drawPath(path, stroke=0, fill=1)
                continue
            has_s, has_f = sh.apply(pr.style)
            c.drawPath(path, stroke=1 if has_s else 0, fill=1 if has_f else 0, fillMode=0)
        elif isinstance(pr, LineP):
            sh.apply(pr.style)
            c.line(*sh.p(pr.a), *sh.p(pr.b))
        elif isinstance(pr, PolylineP):
            sh.apply(pr.style)
            path = c.beginPath()
            pts = [sh.p(q) for q in pr.points]
            path.moveTo(*pts[0])
            for q in pts[1:]:
                path.lineTo(*q)
            if pr.closed:
                path.close()
            c.drawPath(path, stroke=1, fill=0)
        elif isinstance(pr, ArcP):
            sh.apply(pr.style)
            cx, cy = sh.p(pr.center)
            r = pr.radius / sh.scale * mm
            extent = (pr.end_deg - pr.start_deg) % 360
            c.arc(cx - r, cy - r, cx + r, cy + r, pr.start_deg, extent)
        elif isinstance(pr, TextP):
            sh.text(pr.pos, pr.text, pr.height, pr.style, pr.rotation)
        elif isinstance(pr, DimP):
            g = dim_geometry(pr)
            sh.apply(pr.style)
            for a, b in [g["line"], *g["ext"], *g["ticks"]]:
                c.line(*sh.p(a), *sh.p(b))
            sh.text(g["text_pos"], pr.text, pr.height, pr.style, g["angle"])


def _title_block(c: canvas.Canvas, cand: Candidate | None, plan, floor, scale: int, page_name: str,
                 x: float, y: float, w: float, h: float, version: int | None) -> None:
    unit = plan.display_unit
    c.setDash([])
    c.setStrokeColor(HexColor("#C9CDD2"))
    c.setLineWidth(0.3 * mm)
    c.rect(x, y, w, h)
    cy = y + h - 9 * mm
    pad = x + 4 * mm

    def line(txt, size=8, bold=False, color="#1F2328", gap=4.6):
        nonlocal cy
        c.setFillColor(HexColor(color))
        c.setFont("Helvetica-Bold" if bold else "Helvetica", size)
        for part in simpleSplit(txt, "Helvetica-Bold" if bold else "Helvetica", size, w - 8 * mm):
            c.drawString(pad, cy, part)
            cy -= gap * mm * size / 8

    line("AI FLOOR PLAN GENERATOR", 7, True, "#0F766E")
    line("CONCEPT PLAN", 7, False, "#6B7280")
    cy -= 2 * mm
    line(plan.title, 11, True)
    kind = HOUSE_TYPES.get(getattr(plan, "house_type", "independent"))
    if kind is not None and plan.house_type != "independent":
        line(f"{kind.label}: {kind.summary}", 7.5, color="#6B7280")
    line(floor.name, 10, False)
    cy -= 1 * mm
    plot = plan.plot
    line(f"Scale 1:{scale} @ {page_name}   •   Units: {'feet-inches' if unit == 'ft' else 'metres'}", 7.5)
    if plot.outline_mm:
        shaped = "following the plot's shape " if plot.footprint_cuts else ""
        line(f"Irregular plot, road on {plot.road_side}; house {shaped}within {format_length_with_unit(plot.footprint.w, unit)} × "
             f"{format_length_with_unit(plot.footprint.h, unit)} (dashed)", 7.5)
    else:
        line(f"Plot {format_length_with_unit(plot.frontage_mm, unit)} frontage × {format_length_with_unit(plot.depth_mm, unit)} "
             f"deep, road on {plot.road_side}", 7.5)
    if cand is not None:
        line(f"{cand.label} • preference score {cand.score.total:.0f}/100", 7.5)
    line(f"Plan {plan.id[:8]}{f' v{version}' if version else ''} • {datetime.now(timezone.utc):%Y-%m-%d}", 7.5,
         color="#6B7280")
    cy -= 2 * mm
    apt = getattr(plan, "apartment", None)
    if apt is not None:  # an apartment building: the area statement instead of a long room list
        line("AREA STATEMENT (concept, clear internal)", 7, True, "#0F766E")
        line(f"{apt.flats_per_floor} flats per floor × {apt.typical_floors} floor{'s' if apt.typical_floors > 1 else ''}"
             f" = {apt.total_flats} flats", 7.2)
        for f in apt.flats:
            line(f"{f.unit} ({f.row}, {f.bedrooms} bed): {format_area(f.carpet_m2, unit)}", 6.8)
        line(f"Corridor and core: {format_area(apt.common_m2, unit)} per floor", 6.8)
        line(f"Floor plate {format_area(apt.plate_m2, unit)}; flats use {apt.efficiency * 100:.0f}%", 6.8)
        line(f"Lifts {apt.lifts} · staircases {apt.stairs} · all flats {format_area(apt.total_carpet_m2, unit)}", 6.8)
    else:
        line("ROOM SCHEDULE (clear internal)", 7, True, "#0F766E")
    for r in sorted(floor.rooms, key=lambda r: r.name) if apt is None else []:
        c.setFont("Helvetica", 6.8)
        c.setFillColor(HexColor("#1F2328"))
        c.drawString(pad, cy, r.name[:24])
        c.drawRightString(x + w - 4 * mm, cy, f"{format_length_with_unit(r.clear.w, unit)} × "
                                                f"{format_length_with_unit(r.clear.h, unit)}  {format_area(r.clear_area_m2, unit)}")
        cy -= 3.6 * mm
        if cy < y + 50 * mm:
            break
    # legend: every symbol on the drawing, in plain words, two columns
    ly = y + 44 * mm
    c.setFont("Helvetica-Bold", 7)
    c.setFillColor(HexColor("#0F766E"))
    c.drawString(pad, ly, "LEGEND — HOW TO READ THIS PLAN")
    items = [("#C2410C", "Main entrance (arrow)", "arrow"), ("#30363C", "Door (arc = swing)", "door"),
             ("#30363C", "Open passage, no door", "jamb"), ("#2A7FA8", "Window / ventilator", "window"),
             ("#2B2F33", "Outer wall (230 mm)", "fill"), ("#4A5056", "Inner wall (115 mm)", "fill"),
             ("#0F766E", "Stairs (arrow = way up)", "line"), ("#8B949C", "Car parking (open)", "hatch"),
             ("#5B9BC4", "Open terrace (no roof)", "terrace"), ("#9AA4AD", "Setback line", "dash")]
    col_w = (w - 8 * mm) / 2
    for i, (col, label, kind) in enumerate(items):
        cx0 = pad + (i % 2) * col_w
        yy = ly - (5.0 + (i // 2) * 4.3) * mm
        c.setDash([])
        c.setFillColor(HexColor(col))
        c.setStrokeColor(HexColor(col))
        c.setLineWidth(0.45 * mm)
        if kind == "fill":
            c.rect(cx0, yy - 1 * mm, 7 * mm, 2.4 * mm, stroke=0, fill=1)
        elif kind == "arrow":
            p = c.beginPath()
            p.moveTo(cx0 + 7 * mm, yy)
            p.lineTo(cx0 + 4 * mm, yy + 1.4 * mm)
            p.lineTo(cx0 + 4 * mm, yy + 0.4 * mm)
            p.lineTo(cx0, yy + 0.4 * mm)
            p.lineTo(cx0, yy - 0.4 * mm)
            p.lineTo(cx0 + 4 * mm, yy - 0.4 * mm)
            p.lineTo(cx0 + 4 * mm, yy - 1.4 * mm)
            p.close()
            c.drawPath(p, stroke=0, fill=1)
        elif kind == "door":
            c.line(cx0, yy - 1.2 * mm, cx0, yy + 1.4 * mm)
            c.setLineWidth(0.2 * mm)
            c.setDash([0.8 * mm, 0.6 * mm])
            c.arc(cx0 - 2.6 * mm, yy - 3.8 * mm, cx0 + 2.6 * mm, yy + 1.4 * mm, 0, 90)
        elif kind == "jamb":
            c.line(cx0 + 1.5 * mm, yy - 1.2 * mm, cx0 + 1.5 * mm, yy + 1.2 * mm)
            c.line(cx0 + 5.5 * mm, yy - 1.2 * mm, cx0 + 5.5 * mm, yy + 1.2 * mm)
        elif kind == "window":
            c.line(cx0, yy - 0.5 * mm, cx0 + 7 * mm, yy - 0.5 * mm)
            c.line(cx0, yy + 0.5 * mm, cx0 + 7 * mm, yy + 0.5 * mm)
        elif kind == "hatch":
            c.setFillColor(HexColor("#ECEFEA"))
            c.rect(cx0, yy - 1.2 * mm, 7 * mm, 2.6 * mm, stroke=0, fill=1)
            c.setLineWidth(0.2 * mm)
            for k in range(4):
                c.line(cx0 + k * 2 * mm, yy - 1.2 * mm, cx0 + k * 2 * mm + 1.4 * mm, yy + 1.4 * mm)
        elif kind == "terrace":
            c.setFillColor(HexColor("#E6F2FA"))
            c.rect(cx0, yy - 1.2 * mm, 7 * mm, 2.6 * mm, stroke=0, fill=1)
            c.setFillColor(HexColor(col))
            for k in range(3):
                c.circle(cx0 + (1.2 + k * 2.3) * mm, yy, 0.45 * mm, stroke=0, fill=1)
        elif kind == "dash":
            c.setDash([1.2 * mm, 0.8 * mm])
            c.line(cx0, yy, cx0 + 7 * mm, yy)
        else:
            c.line(cx0, yy, cx0 + 7 * mm, yy)
        c.setDash([])
        c.setFillColor(HexColor("#1F2328"))
        c.setFont("Helvetica", 6.4)
        c.drawString(cx0 + 9 * mm, yy - 0.8 * mm, label)
    c.setFillColor(HexColor("#B42318"))
    c.setFont("Helvetica-Bold", 6.2)
    dy = y + 13 * mm
    for part in simpleSplit(DISCLAIMER, "Helvetica-Bold", 6.2, w - 8 * mm):
        c.drawString(pad, dy, part)
        dy -= 2.8 * mm


def _report_pages(c: canvas.Canvas, cand: Candidate, page_w: float, page_h: float) -> None:
    plan = cand.plan
    unit = plan.display_unit
    m = 16 * mm
    y = page_h - m

    def newpage():
        nonlocal y
        c.showPage()
        y = page_h - m

    def write(txt: str, size=9, bold=False, color="#1F2328", indent=0.0, gap=1.45):
        nonlocal y
        font = "Helvetica-Bold" if bold else "Helvetica"
        for part in simpleSplit(txt, font, size, page_w - 2 * m - indent):
            if y < m + 10:
                newpage()
            c.setFont(font, size)
            c.setFillColor(HexColor(color))
            c.drawString(m + indent, y, part)
            y -= size * gap

    c.showPage()
    write("Validation & preference report", 16, True)
    write(f"{plan.title} — {cand.label} — plan {plan.id[:8]}", 10, color="#6B7280")
    y -= 6
    sev_color = {"fail": "#B42318", "warning": "#B54708", "pass": "#067647", "unverified": "#6941C6", "info": "#475467"}
    write(f"Hard constraints: {'ALL PASSED' if cand.validation.valid else 'FAILED'}", 11, True,
          "#067647" if cand.validation.valid else "#B42318")
    write(f"Preference score {cand.score.total:.0f}/100 (explainable components below; it never overrides hard checks).", 9)
    y -= 4
    for comp in cand.score.components:
        write(f"• {comp.label}: {comp.score:.0f}/100 (weight {comp.weight:.2f}) — {comp.explanation}", 8.5, indent=6)
    for sev, title in (("fail", "Failed checks"), ("warning", "Warnings"), ("unverified", "Not verified"),
                       ("info", "Notes"), ("pass", "Passed checks")):
        items = [f for f in cand.validation.findings if f.severity == sev]
        if not items:
            continue
        y -= 6
        write(title, 11, True, sev_color[sev])
        for f in items:
            write(f"• {f.message}" + (f"  → {f.suggestion}" if f.suggestion else ""), 8.5, indent=6)
    if cand.vastu.enabled:
        y -= 6
        write(f"Vastu preferences ({cand.vastu.profile_id} v{cand.vastu.profile_version}, strength {cand.vastu.strength})",
              11, True, "#0F766E")
        gaps = vastu_gaps(cand.vastu)
        missed = [g["text"] for g in gaps if g["outcome"] == "not_met"]
        partly = [g["text"] for g in gaps if g["outcome"] == "partly_met"]
        if not gaps:
            write("Every Vastu placement checked is met.", 9, True, "#0F766E", indent=6)
        if missed:
            write(f"Not met ({len(missed)}): " + "; ".join(missed) + ".", 9, True, "#B42318", indent=6)
        if partly:
            write(f"Partly met ({len(partly)}): " + "; ".join(partly) + ".", 9, True, "#B54708", indent=6)
        label = {"met": "MET", "partly_met": "PARTLY MET", "not_met": "NOT MET", "not_evaluated": "NOT EVALUATED"}
        for o in cand.vastu.outcomes:
            write(f"• [{label[o.outcome]}] {o.title}: {o.explanation}", 8.5, indent=6)
        write(cand.vastu.disclaimer, 8, color="#6B7280", indent=6)
    if plan.assumptions:
        y -= 6
        write("Assumptions", 11, True)
        for a in plan.assumptions:
            write(f"• {a}", 8.5, indent=6)
    y -= 6
    write("Dimension convention", 11, True)
    write(plan.dimension_convention, 8.5, indent=6)
    write(DISCLAIMER, 8.5, True, "#B42318")
    del unit


def render_pdf(plan, levels: list[int] | None = None, *, page: str = "A3", opts: DrawOptions | None = None,
               candidate: Candidate | None = None, include_report: bool = True, version: int | None = None) -> bytes:
    size = landscape(PAGES.get(page, A3))
    pw, ph = size
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    c.setTitle(f"{plan.title} - concept plan")
    c.setAuthor("AI Floor Plan Generator")
    margin = 10 * mm
    tb_w = 78 * mm
    area_w = (pw - 2 * margin - tb_w - 6 * mm) / mm
    area_h = (ph - 2 * margin) / mm
    floors = [f for f in sorted(plan.floors, key=lambda f: f.level) if levels is None or f.level in levels]
    for i, fl in enumerate(floors):
        if i:
            c.showPage()
        d = build_drawing(plan, fl, opts)
        minx, miny, maxx, maxy = d.bounds
        scale = _choose_scale(maxx - minx, maxy - miny, area_w, area_h)
        dw, dh = (maxx - minx) / scale * mm, (maxy - miny) / scale * mm
        ox = margin + (area_w * mm - dw) / 2
        oy = margin + (area_h * mm - dh) / 2
        sh = _Sheet(c, d.bounds, scale, (ox, oy))
        _draw_prims(sh, d.prims)
        # scale bar (5 m)
        sb_len = 5000 / scale * mm
        c.setDash([])
        c.setStrokeColor(HexColor("#374151"))
        c.setLineWidth(0.3 * mm)
        bx, by = margin + 4 * mm, margin + 4 * mm
        c.line(bx, by, bx + sb_len, by)
        for k in range(6):
            c.line(bx + sb_len * k / 5, by, bx + sb_len * k / 5, by + (2 if k % 5 == 0 else 1) * mm)
        c.setFont("Helvetica", 6.5)
        c.setFillColor(HexColor("#374151"))
        c.drawString(bx, by + 3 * mm, f"0        5 m   (1:{scale})")
        _title_block(c, candidate, plan, fl, scale, page, pw - margin - tb_w, margin, tb_w, ph - 2 * margin, version)
    if include_report and candidate is not None:
        _report_pages(c, candidate, pw, ph)
    c.save()
    return buf.getvalue()


__all__ = ["render_pdf", "math"]
