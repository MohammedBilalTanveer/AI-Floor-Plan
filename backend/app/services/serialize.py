"""Candidate (de)serialization and lightweight summaries for API responses."""
from __future__ import annotations

from app.domain.findings import Candidate
from app.domain.units import format_area, format_length
from app.drawing.primitives import DrawOptions
from app.drawing.svg import render_floor_svg
from app.rules.vastu import outcome_counts, vastu_gaps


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
        # a placement repeated on every floor counts once, as the list below shows it
        "vastu": {"enabled": c.vastu.enabled, "score": c.vastu.score, **outcome_counts(c.vastu.outcomes),
                  # each placement not met or only partly met, in words: stated openly next to the score
                  "gaps": vastu_gaps(c.vastu) if c.vastu.enabled else [],
                  # the three critical anchors (main entrance NE, kitchen SE, master bedroom SW), when the profile has them
                  "anchors": _anchors(c) if c.vastu.enabled and c.vastu.anchors is not None else None},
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


def _pada_fields(e) -> dict:
    """A facing-aware entrance's pada grade, for the option card: its side, pada and class, the side's approved padas."""
    if getattr(e, "entrance_rule", "ne_zone") != "facing_padas":
        return {}
    return {"entrance_rule": "facing_padas", "side": e.boundary_side, "pada": e.pada, "pada_count": e.pada_count,
            "pada_counted_from": e.pada_counted_from, "pada_class": e.pada_class, "approved_padas": e.approved_padas,
            "door_padas": e.door_padas, "door_within_approved": e.door_within_approved, "in_ne_zone": e.in_ne_zone}


def _anchors(c: Candidate) -> dict:
    a = c.vastu.anchors
    items = []
    if a.entrance is not None and a.entrance.status != "not_evaluated":  # type: ignore[union-attr]
        e = a.entrance  # type: ignore[union-attr]
        items.append({"anchor": "main_entrance", "label": "Main entrance", "target": e.target_zone,
                      "actual": e.actual_zone, "status": e.status, "reason": e.reason,
                      **({"frontage_fallback": e.frontage_fallback} if e.frontage_fallback else {}), **_pada_fields(e),
                      **({"internal_threshold_zone": e.internal_threshold_zone,
                          "internal_threshold_into": e.internal_threshold_into} if e.internal_threshold_zone else {})})
    for e in a.unit_entrances:  # type: ignore[union-attr]
        if e.status != "not_evaluated":
            items.append({"anchor": "main_entrance", "label": f"Home {(e.unit or '').upper()} entrance",
                          "target": e.target_zone, "actual": e.actual_zone, "status": e.status, "reason": e.reason,
                          "level": e.level, "unit": e.unit, **_pada_fields(e),
                          **({"frontage_fallback": e.frontage_fallback} if e.frontage_fallback else {})})
    for r in a.rooms:  # type: ignore[union-attr]
        items.append({"anchor": r.anchor, "label": r.room_name, "target": r.target_zone, "actual": r.dominant_zone,
                      "share_pct": round(r.target_share_pct), "status": r.status, "reason": r.reason, "level": r.level,
                      **({"inferred": True} if r.master_source == "inferred" else {})})
    return {"label": a.label, "met": a.met, "total": a.total, "feasible": a.feasible,  # type: ignore[union-attr]
            "ranking_active": a.ranking_active, "items": items, "conflicts": a.conflicts}  # type: ignore[union-attr]
