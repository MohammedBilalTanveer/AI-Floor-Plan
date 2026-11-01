"""Candidate (de)serialization and lightweight summaries for API responses."""
from __future__ import annotations

from app.domain.findings import Candidate
from app.domain.units import format_area, format_length
from app.drawing.primitives import DrawOptions
from app.drawing.svg import render_floor_svg
from app.rules.vastu import vastu_gaps


def candidate_summary(c: Candidate, plan_id: str, version: int, with_previews: bool = True) -> dict:
    plan = c.plan
    unit = plan.display_unit
    floors = []
    for f in plan.floors:
        floors.append({
            "level": f.level, "name": f.name,
            "rooms": [{"id": r.id, "name": r.name, "type": r.type, "zone": r.zone,
                       "size": f"{format_length(r.clear.w, unit)} × {format_length(r.clear.h, unit)}",
                       "area": format_area(r.clear_area_m2, unit), "area_m2": r.clear_area_m2,
                       "target_area_m2": r.spec.target_area_m2} for r in f.rooms],
        })
    out = {
        "plan_id": plan_id, "version": version, "label": c.label, "rank": c.rank,
        "score": c.score.model_dump(), "valid": c.validation.valid,
        "validation_counts": c.validation.counts(),
        "vastu": {"enabled": c.vastu.enabled, "score": c.vastu.score,
                  "met": sum(1 for o in c.vastu.outcomes if o.outcome == "met"),
                  "partly_met": sum(1 for o in c.vastu.outcomes if o.outcome == "partly_met"),
                  "not_met": sum(1 for o in c.vastu.outcomes if o.outcome == "not_met"),
                  "total": len(c.vastu.outcomes),
                  # each placement not met or only partly met, in words: stated openly next to the score
                  "gaps": vastu_gaps(c.vastu) if c.vastu.enabled else []},
        "highlights": c.highlights, "compromises": c.compromises, "family": plan.generator.family,
        "floors": floors, "ranking": c.ranking, "group": c.group,
    }
    if c.metrics is not None:  # the figures the compare page sets side by side
        m = c.metrics
        out["layout"] = {"efficiency": m.total.required_efficiency, "circulation_ratio": m.total.circulation_ratio,
                         "passage_length_m": m.circulation.passage_length_m, "unjustified_m2": m.circulation.unjustified_m2,
                         "usability": m.usability, "major": len(m.major)}
    if with_previews:
        opts = DrawOptions(dimensions=False, north_arrow=True)
        out["previews"] = {str(f.level): render_floor_svg(plan, f.level, opts) for f in plan.floors}
    return out
