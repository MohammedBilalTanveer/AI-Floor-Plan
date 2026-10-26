"""End-to-end scenario matrix: many realistic briefs, each with an expected outcome.

    python -m scripts.scenario_matrix [--only SUBSTRING] [--procs 3] [--json OUT.json] [--compare BASE.json]
    (run from backend/; scripts/scenarios/baseline.json holds the results of the engine before the
    quality work — compare against it to spot regressions)

Expected outcomes
  works    : must produce >= 1 valid option (every option is re-validated and exported)
  fails    : must end in NO_FEASIBLE_LAYOUT with a report (program clearly too big)
  either   : borderline; any clean outcome is acceptable, a crash is not
  clarify  : requirement check must stop with questions (missing / conflicting input)
  invalid  : requirement check must reject the input

Every "works" result is checked independently: validator verdict, stair alignment across floors,
road-side main door, required rooms present, SVG + PDF + DXF exports rendering without error, plus the
scenario's named ``checks`` (see CHECKS). A failed check makes the outcome BROKEN.

Metrics recorded per scenario (for --json / --compare): best score, area fit, a *fixed* Vastu yardstick
(independent of the engine's own Vastu grading, so it stays comparable across engine versions), the
largest lobby/passage, and where the stair / kitchen / master bedroom ended up.
Scenarios live in scripts/scenarios/ (one module per topic). Writes docs/scenario-matrix.md.
"""
from __future__ import annotations

import argparse
import sys
import io
import json
import multiprocessing as mp
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "scenario-matrix.md"

# Fixed yardstick: preferred / acceptable zones for the placements that matter most (common Vastu practice).
YARDSTICK = {
    "staircase": (["S", "W", "SW"], ["SE", "NW"]),
    "kitchen": (["SE"], ["NW"]),
    "master": (["SW"], ["S", "W"]),
    "pooja": (["NE"], ["N", "E"]),
}
ZONE_GRID = (("SW", "S", "SE"), ("W", "C", "E"), ("NW", "N", "NE"))  # rows south -> north, cols west -> east


def scenarios() -> list[dict]:
    from scripts.scenarios import all_scenarios

    return all_scenarios()


# ---------------------------------------------------------------- metrics
def _zone_cells(fp):
    cw, ch = fp.w / 3, fp.h / 3
    return {ZONE_GRID[r][c]: (fp.x + c * cw, fp.y + r * ch, cw, ch) for r in range(3) for c in range(3)}


def _shares(rect, fp) -> dict[str, float]:
    out = {}
    area = rect.w * rect.h or 1.0
    for z, (x, y, w, h) in _zone_cells(fp).items():
        ix = max(0.0, min(rect.x + rect.w, x + w) - max(rect.x, x))
        iy = max(0.0, min(rect.y + rect.h, y + h) - max(rect.y, y))
        out[z] = ix * iy / area
    return out


def _main_zone(rect, fp) -> str:
    sh = _shares(rect, fp)
    return max(sh, key=sh.get)


def yardstick(plan) -> dict:
    """Credit 0..1 per key placement (share in preferred zones + half the share in acceptable zones)."""
    fp = plan.plot.footprint
    items: dict[str, float] = {}
    g = plan.floor(0)
    for fl in plan.floors:
        for r in fl.rooms:
            key = "master" if (r.type == "bedroom" and r.is_master) else r.type
            if key not in YARDSTICK or (key == "staircase" and fl.level > 0):
                continue
            pref, acc = YARDSTICK[key]
            sh = _shares(r.rect, fp)
            credit = min(1.0, sum(sh[z] for z in pref) + 0.5 * sum(sh[z] for z in acc))
            items[f"{key}@{fl.level}"] = round(credit, 2)
    door = next((o for o in g.openings if o.kind == "main_door"), None) if g else None
    if door is not None:
        from types import SimpleNamespace

        pt = SimpleNamespace(x=door.center[0] - 1, y=door.center[1] - 1, w=2, h=2)
        z = _main_zone(pt, fp)
        items["entrance"] = 1.0 if z in ("N", "E", "NE") else 0.5 if z in ("NW", "SE") else 0.0
    return {"score": round(100 * sum(items.values()) / len(items), 1) if items else None, "items": items}


def plan_metrics(cand) -> dict:
    plan = cand.plan
    fp = plan.plot.footprint
    fp_m2 = fp.w * fp.h / 1e6
    circ = [(r.type, r.clear_area_m2) for f in plan.floors for r in f.rooms if r.type in ("lobby", "passage")]
    comps = {c.key: c.score for c in cand.score.components}
    where = {}
    for f in plan.floors:
        for r in f.rooms:
            key = "master" if (r.type == "bedroom" and r.is_master) else r.type
            if key in ("staircase", "kitchen", "master") and f"{key}" not in where:
                where[key] = _main_zone(r.rect, fp)
    return {
        "score": cand.score.total,
        "area_fit": comps.get("area_fit"),
        "vastu_engine": cand.vastu.score if cand.vastu.enabled else None,
        # a whole-footprint yardstick means nothing for a building of many flats (each is graded on its own)
        "vastu_yardstick": None if plan.house_type == "apartment" else yardstick(plan)["score"],
        "max_circulation_m2": round(max((a for _, a in circ), default=0.0), 1),
        "circulation_share": round(sum(a for _, a in circ) / (fp_m2 * len(plan.floors)), 3),
        "footprint_m2": round(fp_m2, 1),
        "zones": where,
    }


# ---------------------------------------------------------------- named checks
def _check_circulation_capped(out, cands) -> str | None:
    for c in cands:
        fp_m2 = c.plan.plot.footprint.w * c.plan.plot.footprint.h / 1e6
        cap = max(8.0, 0.06 * fp_m2) * 1.05
        relaxed = any(f.code == "CIRCULATION_OVERSIZED" for f in c.validation.findings)
        for f in c.plan.floors:
            for r in f.rooms:
                if r.type == "lobby" and r.clear_area_m2 > cap and not relaxed:
                    return f"{c.label}: {f.name} lobby {r.clear_area_m2:.1f} m2 > cap {cap:.1f} m2"
    return None


def _check_max_4(out, cands) -> str | None:
    return None if len(cands) <= 4 else f"{len(cands)} options (max 4)"


def _check_stair_not_ne(out, cands) -> str | None:
    best = cands[0]
    st = next((r for r in best.plan.floor(0).rooms if r.type == "staircase"), None)
    if st is not None and _main_zone(st.rect, best.plan.plot.footprint) == "NE":
        return "best option has the staircase in the north-east"
    return None


def _check_one_entrance(out, cands) -> str | None:
    for c in cands:
        doors = [o for f in c.plan.floors for o in f.openings if o.kind in ("main_door", "side_door")]
        if len(doors) != 1 or doors[0].kind != "main_door":
            return f"an option has {len(doors)} entrances ({', '.join(o.kind for o in doors)}), not one main door"
    return None


CHECKS = {"circulation_capped": _check_circulation_capped, "max_4_options": _check_max_4, "stair_not_ne": _check_stair_not_ne,
          "one_entrance": _check_one_entrance}


# ---------------------------------------------------------------- execution
def run_one(sc: dict) -> dict:
    import logging

    logging.disable(logging.CRITICAL)
    from app.core.config import Settings
    from app.drawing.dxf import render_dxf
    from app.drawing.pdf import render_pdf
    from app.drawing.svg import render_floor_svg
    from app.planning.generator import LayoutGenerator
    from app.schemas.requirements import RequirementsInput
    from app.services.requirements import validate_requirements
    from app.validation.validator import validate_plan
    from ezdxf import recover

    t0 = time.perf_counter()
    res = {"name": sc["name"], "expect": sc["expect"], "outcome": "", "options": 0, "seconds": 0.0, "notes": "", "ok": False,
           "metrics": None}
    try:
        inp = RequirementsInput.model_validate(sc["data"])
        v = validate_requirements(inp)
        if v.status != "ok":
            res["outcome"] = "clarify" if v.status == "needs_clarification" else "invalid"
            res["notes"] = "; ".join([q.question for q in v.questions][:2] + [f.code for f in v.findings if f.severity == "fail"][:2])
        else:
            # app defaults, ignoring any local .env so results are reproducible
            s = Settings(_env_file=None, llm_provider="rules", generation_workers=2, auth_store="memory")
            out = LayoutGenerator(v.normalized, s).run()
            res["options"] = len(out.candidates)
            if not out.candidates:
                res["outcome"] = "fails"
                rep = out.infeasibility or {}
                res["notes"] = (rep.get("suggestions") or ["(no suggestions)"])[0][:110]
                timeouts = sum(f["solver"].get("SKIPPED_TIMEOUT", 0) for f in out.stats["floors"].values())
                if timeouts:
                    res["notes"] += f" [timeouts: {timeouts}]"
            else:
                res["outcome"] = "works"
                problems = []
                for c in out.candidates:
                    rep = validate_plan(c.plan, c.plan.required_rooms)
                    if not rep.valid:
                        problems.append("invalid plan returned: " + ",".join(f.code for f in rep.failures))
                    stairs = [next((r.rect for r in f.rooms if r.type == "staircase"), None) for f in c.plan.floors]
                    if len(c.plan.floors) > 1 and (None in stairs or any(x != stairs[0] for x in stairs)):
                        problems.append("stairs not aligned")
                    g = c.plan.floor(0)
                    door = next((o for o in g.openings if o.kind == "main_door"), None)
                    wall = next((w for w in g.walls if door and w.id == door.wall_id), None)
                    if wall is None or wall.exterior_direction != c.plan.plot.road_side:
                        problems.append("main door not on road side")
                    # every plan: no door stands open across a hall
                    if any(f.code == "DOOR_BLOCKS_WAY" for f in rep.findings):
                        problems.append("a door stands open across a hall")
                for name in sc.get("checks", []):
                    msg = CHECKS[name](out, out.candidates)
                    if msg:
                        problems.append(f"{name}: {msg}")
                best = out.candidates[0]
                res["metrics"] = plan_metrics(best)
                res["metrics"]["max_circulation_all_m2"] = max(plan_metrics(c)["max_circulation_m2"] for c in out.candidates)
                for f in best.plan.floors:
                    render_floor_svg(best.plan, f.level)
                assert render_pdf(best.plan, candidate=best).startswith(b"%PDF")
                _doc, aud = recover.read(io.BytesIO(render_dxf(best.plan)))
                if aud.has_errors:
                    problems.append("DXF audit errors")
                bits = []
                if out.dropped_rooms:
                    bits.append("dropped: " + ", ".join(d.split(" (")[0] for d in out.dropped_rooms))
                bits.append(f"best score {best.score.total:.0f}")
                if res["metrics"]["vastu_yardstick"] is not None:
                    bits.append(f"vastu yardstick {res['metrics']['vastu_yardstick']:.0f}")
                res["notes"] = "; ".join(problems or bits)
                if problems:
                    res["outcome"] = "BROKEN"
    except Exception as e:  # noqa: BLE001 - a crash is a finding
        res["outcome"] = "CRASH"
        res["notes"] = f"{type(e).__name__}: {e}"[:160]
    res["seconds"] = round(time.perf_counter() - t0, 1)
    exp, got = res["expect"], res["outcome"]
    res["ok"] = got == exp or (exp == "either" and got in ("works", "fails"))
    return res


def compare(results: list[dict], base_path: Path) -> None:
    base = {r["name"]: r for r in json.loads(base_path.read_text(encoding="utf-8"))["results"]}
    print(f"\n---- compared with {base_path.name}")
    regress, vastu_d, circ_d, time_r = [], [], [], []
    for r in results:
        b = base.get(r["name"])
        if not b:
            print(f"NEW      {r['outcome']:<8} {r['name']}")
            continue
        if b["outcome"] == "works" and r["outcome"] != "works":
            regress.append(r["name"])
            print(f"REGRESS  {b['outcome']} -> {r['outcome']}  {r['name']}  | {r['notes']}")
        elif b["outcome"] != r["outcome"]:
            print(f"CHANGED  {b['outcome']} -> {r['outcome']}  {r['name']}")
        m, bm = r.get("metrics"), b.get("metrics")
        if m and bm:
            if m["vastu_yardstick"] is not None and bm["vastu_yardstick"] is not None and "VASTU" in r["name"]:
                vastu_d.append(m["vastu_yardstick"] - bm["vastu_yardstick"])
                print(f"vastu    {bm['vastu_yardstick']:5.1f} -> {m['vastu_yardstick']:5.1f}  zones {m['zones']}  {r['name']}")
            circ_d.append(m["max_circulation_all_m2"] - bm.get("max_circulation_all_m2", bm["max_circulation_m2"]))
        if b["seconds"] > 1:
            time_r.append(r["seconds"] / b["seconds"])
    if vastu_d:
        print(f"Vastu yardstick on VASTU rows: mean {sum(vastu_d) / len(vastu_d):+.1f}, worst {min(vastu_d):+.1f}")
    if circ_d:
        print(f"Largest lobby/passage: mean change {sum(circ_d) / len(circ_d):+.1f} m2, worst {max(circ_d):+.1f} m2")
    if time_r:
        print(f"Time ratio vs baseline: mean x{sum(time_r) / len(time_r):.2f}, worst x{max(time_r):.2f}")
    print(f"Regressions (works -> other): {len(regress)}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # notes can hold any character
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--procs", type=int, default=3)
    ap.add_argument("--json", default="", help="write results + metrics to this JSON file")
    ap.add_argument("--compare", default="", help="baseline JSON to compare against")
    a = ap.parse_args()
    items = [x for x in scenarios() if a.only.lower() in x["name"].lower()]
    print(f"running {len(items)} scenarios with {a.procs} processes", flush=True)
    t0 = time.perf_counter()
    with mp.get_context("spawn").Pool(a.procs) as pool:
        results = []
        for r in pool.imap(run_one, items):
            results.append(r)
            mark = "ok " if r["ok"] else "!! "
            print(f"{mark}{r['outcome']:<8} exp={r['expect']:<8} {r['seconds']:5.1f}s  opts={r['options']}  {r['name']}  | {r['notes']}", flush=True)
    bad = [r for r in results if not r["ok"]]
    total = time.perf_counter() - t0
    lines = ["# Scenario matrix", "",
             f"{len(results)} scenarios · {len(results) - len(bad)} as expected · {len(bad)} unexpected · "
             f"{total:.0f} s total", "",
             "| | Scenario | Expected | Outcome | Options | Time | Notes |", "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {'✅' if r['ok'] else '❌'} | {r['name']} | {r['expect']} | {r['outcome']} | {r['options']} | "
                     f"{r['seconds']} s | {r['notes'].replace('|', '/')} |")
    if not a.only:
        OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    if a.json:
        Path(a.json).write_text(json.dumps({"total_seconds": round(total, 1), "results": results}, indent=1), encoding="utf-8")
    print(f"\n{len(results) - len(bad)}/{len(results)} as expected" + ("" if a.only else f"; report: {OUT}"))
    if a.compare:
        compare(results, Path(a.compare))


if __name__ == "__main__":
    main()
