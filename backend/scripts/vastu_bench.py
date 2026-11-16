"""Vastu benchmark: typical briefs on each road facing, Vastu at "high". For every run, the first option's score, its
strict breaks and every placement not (or only partly) met, so a change to the search can be judged on what the user
sees first.

    python -m scripts.vastu_bench [--procs 3] [--only NAME] [--profile vastu-detailed] [--json out.json]

With ``--profile`` the briefs ask for that Vastu profile (``preferences.vastu_profile``); the results then also carry
the first option's score on the rules of vastu-common alone (``common``) and every rule's outcomes (``rules``), so a
detailed-profile run can be compared with the common one on the same rules.
"""
from __future__ import annotations

import argparse
import json
import time
from concurrent.futures import ProcessPoolExecutor

R = lambda t, **k: {"type": t, "count": 1, **k}  # noqa: E731
TWO_BHK = [R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")]
BRIEFS = {
    "30x40 G 2BHK": dict(w=30, l=40, floors=[TWO_BHK], parking=False),
    "30x45 G 2BHK+dining+park": dict(w=30, l=45, floors=[TWO_BHK + [R("dining")]], parking=True),
    "30x50 G+1 duplex+park": dict(w=30, l=50, parking=True, floors=[
        [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bathroom")],
        [R("family_lounge"), R("bedroom", attached_bathroom=True), R("bedroom", attached_bathroom=True)]]),
    "40x60 G 3BHK+pooja+park": dict(w=40, l=60, parking=True, floors=[
        [R("living"), R("dining"), R("kitchen"), R("pooja"), R("bedroom", is_master=True, attached_bathroom=True),
         R("bedroom", attached_bathroom=True), R("bedroom"), R("bathroom")]]),
}
FACINGS = ("north", "east", "south", "west")


def request(name: str, facing: str, profile: str = "") -> dict:
    b = BRIEFS[name]
    return {"project_name": f"{name} {facing}",
            "plot": {"width": b["w"], "length": b["l"], "unit": "ft", "facing": facing, "road_sides": [facing],
                     "setbacks": {"front": 5, "rear": 3, "left": 3, "right": 3}, "setbacks_known": True},
            "building": {"floors": len(b["floors"]), "parking": b["parking"], "house_type":
                         "duplex" if len(b["floors"]) > 1 else "independent"},
            "floors": [{"level": i, "rooms": rooms} for i, rooms in enumerate(b["floors"])],
            "preferences": {"vastu_enabled": True, "vastu_strength": "high", **({"vastu_profile": profile} if profile else {})}}


def rule_outcomes(outcomes) -> dict[str, list[str]]:
    """Outcome of every graded placement, by rule id: {"V-BRAHMA-OPEN": ["met", ...]}."""
    out: dict[str, list[str]] = {}
    for o in outcomes:
        out.setdefault(o.rule_id, []).append(o.outcome)
    return out


def run_one(key: tuple[str, str, str]) -> dict:
    from app.planning.generator import LayoutGenerator
    from app.rules.vastu import grouped
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements
    from app.tests.conftest import settings  # (never the developer's .env)

    name, facing, profile = key
    t0 = time.perf_counter()
    v = validate_requirements(RequirementsInput.model_validate(request(name, facing, profile)))
    if v.status != "ok":
        return {"name": name, "facing": facing, "error": [q.question for q in v.questions]}
    out = LayoutGenerator(v.normalized, settings(generation_workers=2)).run()
    res = {"name": name, "facing": facing, "seconds": round(time.perf_counter() - t0, 1), "options": len(out.candidates)}
    if not out.candidates:
        return {**res, "error": "no plan"}
    c = out.candidates[0]
    rep = c.vastu
    misses = [f"{o.outcome[:4]}: {o.title} in {o.actual_zone}" for o in grouped(rep.outcomes)
              if o.outcome in ("not_met", "partly_met")]
    extra = {}
    if profile:
        from app.rules.vastu import evaluate_vastu
        extra = {"common": evaluate_vastu(c.plan, True, "vastu-common", "high").score, "rules": rule_outcomes(rep.outcomes)}
    return {**res, "score": rep.score, "breaks": len(rep.violations), "misses": misses,
            "total": round(c.score.total, 1), "plumbing": next((x.score for x in c.score.components if x.key == "plumbing"), None),
            "low_glazing": sum(1 for f in c.validation.findings if f.code == "LOW_GLAZING"),
            "analyses": {k: next((x.score for x in c.score.components if x.key == k), None)
                         for k in ("sun", "egress", "structure")},
            "best_breaks": min(len(x.vastu.violations) for x in out.candidates),
            "best_score": max(x.vastu.score or 0 for x in out.candidates), **extra}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--only", default="")
    ap.add_argument("--profile", default="", help="Vastu profile id, e.g. vastu-detailed (default: the brief's default)")
    ap.add_argument("--json", default="")
    a = ap.parse_args()
    keys = [(n, f, a.profile) for n in BRIEFS for f in FACINGS if a.only in n]
    with ProcessPoolExecutor(a.procs) as pool:
        results = list(pool.map(run_one, keys))
    for r in results:
        if "error" in r:
            print(f"{r['name']:28s} {r['facing']:5s} ERROR {r['error']}")
            continue
        print(f"{r['name']:28s} {r['facing']:5s} score {r['score']:5.1f} breaks {r['breaks']} "
              f"(best {r['best_breaks']}, {r['best_score']:.1f})  {r['seconds']:5.1f}s  options {r['options']}")
        if "common" in r:
            print(f"       common-rules score {r['common']}")
        for m in r["misses"]:
            print("      ", m)
    ok = [r for r in results if "error" not in r]
    if ok:
        print(f"MEAN score {sum(r['score'] for r in ok) / len(ok):.1f}  breaks {sum(r['breaks'] for r in ok)}  "
              f"misses {sum(len(r['misses']) for r in ok)}  over {len(ok)} runs")
    if ok and a.profile:
        print(f"MEAN common-rules score {sum(r['common'] for r in ok) / len(ok):.1f}")
        tally: dict[str, dict[str, int]] = {}
        for r in ok:
            for rid, res in r["rules"].items():
                t = tally.setdefault(rid, {"met": 0, "partly_met": 0, "not_met": 0, "not_evaluated": 0})
                for x in res:
                    t[x] += 1
        for rid, t in sorted(tally.items()):
            n = sum(t.values())
            print(f"  {rid:14s} met {t['met']}/{n}  partly {t['partly_met']}  not {t['not_met']}")
    if a.json:
        with open(a.json, "w", encoding="utf-8") as fh:
            json.dump(results, fh, indent=1)


if __name__ == "__main__":
    main()
