"""Quick check: a handful of briefs covering the usual cases (narrow stilt, separate homes on each floor, single floor
on each road, duplexes, a larger plot). For each: options, first option's score and Vastu, strict breaks, validity,
rooms that appear without being asked for, wide halls, seconds.

    python -m scripts.quick_check [--profile vastu-detailed] [--json out.json]

With ``--profile`` the briefs ask for that Vastu profile; each row then also has the first option's score on the rules
of vastu-common alone (``common``) and every rule's outcomes (``rules``).
"""
from __future__ import annotations

import argparse
import json
import logging
import time

from app.planning.generator import LayoutGenerator
from app.schemas.requirements import RequirementsInput
from app.services.requirements import validate_requirements
from app.tests.conftest import settings
from scripts.scenarios.common import R, plot, req

P2 = [R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")]
P3 = [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom", count=2),
      R("bathroom"), R("pooja")]
ONE = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]
UP = [R("family_lounge"), R("bedroom", attached_bathroom=True), R("bedroom", attached_bathroom=True)]
CIRCULATION_OR_AUTO = {"passage", "lobby", "staircase", "terrace", "parking", "lift"}


def brief(name, w, l, facing, floors, house="independent", parking=False):
    s = req(name, "?", plot(w, l, facing=facing), floors, parking=parking, vastu=True, strength="high")
    s["data"]["building"]["house_type"] = house
    return name, s["data"]


BRIEFS = [
    brief("15x30 N stilt 1BHK x3", 15, 30, "north", [[], ONE, ONE, ONE], "stilt"),
    brief("30x35 N G+2 2BHK each", 30, 35, "north", [P2, P2, P2]),
    brief("30x40 E G 2BHK", 30, 40, "east", [P2]),
    brief("30x40 W G 2BHK", 30, 40, "west", [P2]),
    brief("30x40 N duplex", 30, 40, "north", [P2, UP], "duplex"),
    brief("40x50 E G 3BHK+pooja", 40, 50, "east", [P3]),
    brief("40x50 S duplex + parking", 40, 50, "south", [P3, UP], "duplex", parking=True),
]


def run(profile: str = "") -> list[dict]:
    rows = []
    for name, data in BRIEFS:
        if profile:
            data = {**data, "preferences": {**data.get("preferences", {}), "vastu_profile": profile}}
        asked = {r["type"] for f in data["floors"] for r in f["rooms"]}
        t = time.time()
        v = validate_requirements(RequirementsInput.model_validate(data))
        out = LayoutGenerator(v.normalized, settings()).run() if v.status == "ok" else None
        secs = round(time.time() - t, 1)
        if not out or not out.candidates:
            rows.append({"name": name, "options": 0, "seconds": secs})
            print(f"{name:30s} NO PLAN {secs}s")
            continue
        c = out.candidates[0]
        unasked = sorted({r.type for fl in c.plan.floors for r in fl.rooms} - asked - CIRCULATION_OR_AUTO)
        halls = sorted({r.name for fl in c.plan.floors for r in fl.rooms if r.type == "passage" and r.name != "Passage"})
        row = {"name": name, "options": len(out.candidates), "score": round(c.score.total, 1), "vastu": c.vastu.score,
               "breaks": len(c.vastu.violations), "valid": c.validation.valid, "unasked": unasked, "seconds": secs,
               "plumbing": next((x.score for x in c.score.components if x.key == "plumbing"), None),
               "low_glazing": sum(1 for f in c.validation.findings if f.code == "LOW_GLAZING"),
               "analyses": {k: next((x.score for x in c.score.components if x.key == k), None)
                            for k in ("sun", "egress", "structure")}}
        if profile:
            from app.rules.vastu import evaluate_vastu
            from scripts.vastu_bench import rule_outcomes
            row["common"] = evaluate_vastu(c.plan, True, "vastu-common", "high").score
            row["rules"] = rule_outcomes(c.vastu.outcomes)
        rows.append(row)
        print(f"{name:30s} {row['options']} opts  score {row['score']:5.1f}  vastu {row['vastu']:5.1f}  "
              f"breaks {row['breaks']}  plumb {row['plumbing']}  lowglaze {row['low_glazing']}  an {row['analyses']}  valid {row['valid']}  unasked {unasked or '-'}  halls {halls or '-'}  {secs}s"
              + (f"  common {row['common']}" if profile else ""))
    return rows


def main() -> None:
    logging.disable(logging.CRITICAL)
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="", help="Vastu profile id, e.g. vastu-detailed")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    rows = run(a.profile)
    if a.json:
        json.dump(rows, open(a.json, "w"), indent=1)


if __name__ == "__main__":
    main()
