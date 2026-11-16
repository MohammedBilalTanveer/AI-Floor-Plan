"""SVG renderer (primary viewer + export format).

Produces standalone SVG with one <g> per layer, stable ``data-room-id`` /
``data-object-id`` attributes for interactive selection, embedded CSS and
escaped text. Units: 1 SVG user unit = 1 mm.
"""
from __future__ import annotations

import math
from xml.sax.saxutils import escape, quoteattr

from app.domain.plan import BuildingPlan
from app.drawing.primitives import (
    LAYERS,
    ArcP,
    DimP,
    DrawOptions,
    Drawing,
    LineP,
    PolygonP,
    PolylineP,
    TextP,
    all_floor_drawings,
    build_drawing,
    dim_geometry,
)

ROOM_FILL = {
    "living": "#F6F1E7", "dining": "#F6F1E7", "family_lounge": "#F6F1E7",
    "bedroom": "#F1EEF6", "study": "#F1EEF6",
    "kitchen": "#F7EEDF", "utility": "#F3EFE6", "store": "#F3EFE6", "pooja": "#FBF3DC",
    "bathroom": "#E6F0F4",
    "staircase": "#EFEFEC", "passage": "#F4F4F1", "lobby": "#F4F4F1",
    "parking": "#EEF1EC", "terrace": "#EAF2E6",
}

CSS = """
.plot{fill:none;stroke:#5B6470;stroke-width:28;stroke-dasharray:420 120 60 120}
.setback{fill:none;stroke:#9AA4AD;stroke-width:16;stroke-dasharray:160 110}
.room{stroke:none}
.open_parking{fill:url(#hatch);stroke:#8B949C;stroke-width:14;stroke-dasharray:120 90}
.car{fill:none;stroke:#6B7280;stroke-width:22;stroke-linejoin:round}
.car_entry{fill:#6B7280;stroke:none}
.open_terrace{fill:url(#dots);stroke:#5B9BC4;stroke-width:14;stroke-dasharray:60 70}
.wall_ext{fill:#2B2F33;stroke:#1B1E21;stroke-width:6}
.wall_int{fill:#4A5056;stroke:#2B2F33;stroke-width:5}
.door{stroke:#30363C;stroke-width:16;fill:none}
.door_main{stroke:#C2410C;stroke-width:28;fill:none}
.entrance_arrow{fill:#C2410C;stroke:#FFFFFF;stroke-width:14}
.entrance_text{fill:#C2410C;font-weight:800;letter-spacing:.08em}
.swing{stroke:#6B7280;stroke-width:9;fill:none;stroke-dasharray:50 40}
.jamb{stroke:#30363C;stroke-width:10}
.window_frame{fill:#FFFFFF;stroke:#2A7FA8;stroke-width:10}
.window_glass{stroke:#2A7FA8;stroke-width:10}
.stair_outline{fill:none;stroke:#59616A;stroke-width:12}
.stair_line{stroke:#59616A;stroke-width:12}
.tread{stroke:#8B949C;stroke-width:8}
.stair_arrow{fill:none;stroke:#0F766E;stroke-width:14}
.stair_head{fill:#0F766E;stroke:none}
.stair_break{fill:none;stroke:#59616A;stroke-width:10}
.furn{fill:#FFFFFF;fill-opacity:.55;stroke:#7C858E;stroke-width:8}
.column{fill:#4B535C;stroke:#1F2328;stroke-width:6}
.column_added{fill:#FFFFFF;stroke:#4B535C;stroke-width:8}
.furn_line{fill:none;stroke:#7C858E;stroke-width:7}
.furn_dash{fill:none;stroke:#9AA4AD;stroke-width:7;stroke-dasharray:40 35}
.label{fill:#1F2328;font-weight:600;letter-spacing:.02em}
.label_sub{fill:#4B535C;font-weight:400}
.stair_text{fill:#0F766E;font-weight:700}
.stair_note{fill:#0F766E;font-weight:500}
.label_note{fill:#2F6F95;font-weight:500;font-style:italic}
.road{stroke:#8B949C;stroke-width:22;stroke-dasharray:500 200}
.road_text{fill:#6B7280;font-weight:600;letter-spacing:.12em}
.dim line,.dim_setback line{stroke:#6B7280;stroke-width:8}
.dim text,.dim_setback text{fill:#374151}
.dim_setback line{stroke:#9AA4AD;stroke-dasharray:60 50}
.north_ring{fill:none;stroke:#374151;stroke-width:12}
.north_arrow{fill:#B91C1C}
.north_south{fill:#FFFFFF;stroke:#374151;stroke-width:10}
.north_tick{stroke:#374151;stroke-width:10}
.north_text{fill:#B91C1C;font-weight:800}
.compass_text{fill:#374151;font-weight:700}
.zone{stroke:#C08A2B;stroke-width:10;stroke-dasharray:80 80}
.zone_text{fill:#B7791F;fill-opacity:.55;font-weight:800}
text{font-family:Inter,'Segoe UI',Arial,sans-serif;text-anchor:middle;dominant-baseline:central}
""".strip()


def _f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


class _Mapper:
    def __init__(self, bounds: tuple[float, float, float, float], ox: float = 0.0):
        self.minx, self.miny, self.maxx, self.maxy = bounds
        self.ox = ox

    def __call__(self, p: tuple[float, float]) -> tuple[float, float]:
        return (p[0] - self.minx + self.ox, self.maxy - p[1])


def _render_drawing(d: Drawing, ox: float = 0.0) -> str:
    m = _Mapper(d.bounds, ox)
    groups: dict[str, list[str]] = {k: [] for k in LAYERS}
    for p in d.prims:
        out = groups.setdefault(p.layer, [])
        oid = getattr(p, "obj_id", None)
        attr = f' data-object-id={quoteattr(oid)}' if oid else ""
        if isinstance(p, PolygonP):
            path = " ".join("M" + " L".join(f"{_f(x)},{_f(y)}" for x, y in map(m, ring)) + " Z" for ring in p.rings)
            if p.style.startswith("room:"):
                rtype = p.style.split(":", 1)[1]
                out.append(f'<path class="room room-{rtype}" d="{path}" fill="{ROOM_FILL.get(rtype, "#F5F5F2")}"'
                           f' data-room-id={quoteattr(oid or "")}/>')
            else:
                out.append(f'<path class="{p.style}" d="{path}" fill-rule="evenodd"{attr}/>')
        elif isinstance(p, LineP):
            (x1, y1), (x2, y2) = m(p.a), m(p.b)
            out.append(f'<line class="{p.style}" x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"{attr}/>')
        elif isinstance(p, PolylineP):
            pts = " ".join(f"{_f(x)},{_f(y)}" for x, y in map(m, p.points))
            tag = "polygon" if p.closed else "polyline"
            out.append(f'<{tag} class="{p.style}" points="{pts}"/>')
        elif isinstance(p, ArcP):
            sx = p.center[0] + p.radius * math.cos(math.radians(p.start_deg))
            sy = p.center[1] + p.radius * math.sin(math.radians(p.start_deg))
            ex = p.center[0] + p.radius * math.cos(math.radians(p.end_deg))
            ey = p.center[1] + p.radius * math.sin(math.radians(p.end_deg))
            (a, b), (c, e) = m((sx, sy)), m((ex, ey))
            sweep = (p.end_deg - p.start_deg) % 360
            large = 1 if sweep > 180 else 0
            # y axis is flipped, so a CCW world arc is a clockwise (sweep-flag 0) SVG arc
            out.append(f'<path class="{p.style}" d="M{_f(a)},{_f(b)} A{_f(p.radius)},{_f(p.radius)} 0 {large} 0 '
                       f'{_f(c)},{_f(e)}"{attr}/>')
        elif isinstance(p, TextP):
            x, y = m(p.pos)
            rot = f' transform="rotate({_f(-p.rotation)} {_f(x)} {_f(y)})"' if p.rotation else ""
            out.append(f'<text class="{p.style}" x="{_f(x)}" y="{_f(y)}" font-size="{_f(p.height)}"{rot}{attr}>'
                       f"{escape(p.text)}</text>")
        elif isinstance(p, DimP):
            g = dim_geometry(p)
            parts = []
            for a, b in [g["line"], *g["ext"], *g["ticks"]]:
                (x1, y1), (x2, y2) = m(a), m(b)
                parts.append(f'<line x1="{_f(x1)}" y1="{_f(y1)}" x2="{_f(x2)}" y2="{_f(y2)}"/>')
            tx, ty = m(g["text_pos"])
            parts.append(f'<text x="{_f(tx)}" y="{_f(ty)}" font-size="{_f(p.height)}" '
                         f'transform="rotate({_f(-g["angle"])} {_f(tx)} {_f(ty)})">{escape(p.text)}</text>')
            out.append(f'<g class="{p.style}">' + "".join(parts) + "</g>")
    body = []
    for layer in LAYERS:
        items = groups.get(layer) or []
        if items:
            body.append(f'<g id="layer-{layer}-L{d.level}" class="layer" data-layer="{layer}">' + "".join(items) + "</g>")
    return "".join(body)


def _defs() -> str:
    return ('<defs><pattern id="hatch" width="220" height="220" patternUnits="userSpaceOnUse" '
            'patternTransform="rotate(45)"><rect width="220" height="220" fill="#F1F3EF"/>'
            '<line x1="0" y1="0" x2="0" y2="220" stroke="#CBD2C8" stroke-width="18"/></pattern>'
            '<pattern id="dots" width="260" height="260" patternUnits="userSpaceOnUse">'
            '<rect width="260" height="260" fill="#EEF6FB"/><circle cx="65" cy="65" r="22" fill="#A9CFE6"/>'
            '<circle cx="195" cy="195" r="22" fill="#A9CFE6"/></pattern></defs>')


def render_floor_svg(plan: BuildingPlan, level: int, opts: DrawOptions | None = None, *, title: bool = False) -> str:
    floor = plan.floor(level)
    if floor is None:
        raise KeyError(level)
    d = build_drawing(plan, floor, opts)
    minx, miny, maxx, maxy = d.bounds
    w, h = maxx - minx, maxy - miny
    extra = ""
    if title:
        th = d.text_base * 1.2
        extra = (f'<text x="{_f(w / 2)}" y="{_f(h + th * 1.6)}" font-size="{_f(th)}" class="label">{escape(d.title)}</text>'
                 f'<text x="{_f(w / 2)}" y="{_f(h + th * 3.0)}" font-size="{_f(th * 0.6)}" class="label_sub">'
                 "Concept plan — not for construction. Review by a qualified architect/engineer required.</text>")
        h += th * 4
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(w)} {_f(h)}" '
            f'data-level="{level}" data-plan-id={quoteattr(plan.id)} preserveAspectRatio="xMidYMid meet">'
            f"<style>{CSS}</style>{_defs()}{_render_drawing(d)}{extra}</svg>")


def render_building_svg(plan: BuildingPlan, opts: DrawOptions | None = None) -> str:
    """All floors side by side (export)."""
    drawings = all_floor_drawings(plan, opts)
    parts = []
    ox = 0.0
    total_h = 0.0
    for d in drawings:
        minx, miny, maxx, maxy = d.bounds
        w, h = maxx - minx, maxy - miny
        th = d.text_base * 1.3
        parts.append(_render_drawing(d, ox))
        parts.append(f'<text x="{_f(ox + w / 2)}" y="{_f(h + th * 1.5)}" font-size="{_f(th)}" class="label">'
                     f"{escape(d.title)}</text>")
        ox += w + 1500
        total_h = max(total_h, h + th * 3)
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {_f(ox - 1500)} {_f(total_h)}">'
            f"<style>{CSS}</style>{_defs()}{''.join(parts)}</svg>")
