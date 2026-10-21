"""End-to-end scenario matrix: many realistic briefs, each with an expected outcome.

    python -m scripts.scenario_matrix [--only SUBSTRING] [--procs 3]      (run from backend/)

Expected outcomes
  works    : must produce >= 1 valid option (every option is re-validated and exported)
  fails    : must end in NO_FEASIBLE_LAYOUT with a report (program clearly too big)
  either   : borderline; any clean outcome is acceptable, a crash is not
  clarify  : requirement check must stop with questions (missing / conflicting input)
  invalid  : requirement check must reject the input

Every "works" result is checked independently: validator verdict, stair alignment across floors,
road-side main door, required rooms present, and SVG + PDF + DXF exports rendering without error.
Writes docs/scenario-matrix.md with one row per scenario.
"""
from __future__ import annotations

import argparse
import io
import multiprocessing as mp
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "scenario-matrix.md"


def R(t, **kw):
    return {"type": t, **kw}


# ---------------------------------------------------------------- room programs
P1 = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]
P2 = [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom"), R("bathroom")]
P3 = [R("living"), R("dining"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom", count=2), R("bathroom")]
P2X = P2 + [R("pooja"), R("utility")]
P3X = P3 + [R("pooja"), R("study"), R("store")]
U_LOUNGE2 = [R("family_lounge"), R("bedroom", count=2, attached_bathroom=True)]
U_1BED = [R("family_lounge"), R("bedroom", attached_bathroom=True)]
U_STUDY = [R("family_lounge"), R("study"), R("bedroom", attached_bathroom=True)]
U_FLAT = [R("living"), R("kitchen"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom", attached_bathroom=True)]
U_FLAT_FULL = U_FLAT + [R("dining"), R("bathroom", required=False)]
G_SMALL = [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]


def plot(w, l, unit="ft", facing="east", setbacks=None, **extra):
    p = {"width": w, "length": l, "unit": unit, "facing": facing, **extra}
    if setbacks:
        p["setbacks"] = dict(zip(("front", "rear", "left", "right"), setbacks))
        p["setbacks_known"] = True
    return p


def req(name, expect, plot_, floors, parking=None, parking_required=False, vastu=False, confirm=True, **extra):
    data = {
        "plot": plot_,
        "building": {"floors": len(floors), "parking": parking, "parking_required": parking_required},
        "floors": [{"level": i, "rooms": rooms} for i, rooms in enumerate(floors)],
        "preferences": {"vastu_enabled": vastu},
        "confirmed_assumptions": ["provisional_footprint"] if confirm else [],
    }
    data.update(extra)
    return {"name": name, "expect": expect, "data": data}


FACINGS = ["north", "east", "south", "west"]


def scenarios() -> list[dict]:
    s: list[dict] = []
    # ---- single floor: plot size x program
    single = [
        # (label, plot, {program: expectation})
        ("20x30 ft", plot(20, 30), {"1BHK": "works", "2BHK": "fails", "3BHK": "fails"}),
        ("25x40 ft", plot(25, 40), {"1BHK": "works", "2BHK": "works", "3BHK": "either", "3BHK+pooja/study/store": "either"}),
        ("30x40 ft", plot(30, 40), {"1BHK": "works", "2BHK": "works", "3BHK": "works", "2BHK+pooja/utility": "works", "3BHK+pooja/study/store": "either"}),
        ("30x50 ft", plot(30, 50), {"2BHK": "works", "3BHK": "works", "3BHK+pooja/study/store": "works"}),
        ("40x60 ft", plot(40, 60), {"2BHK": "works", "3BHK": "works", "3BHK+pooja/study/store": "works"}),
        ("9x12 m", plot(9, 12, "m"), {"1BHK": "works", "2BHK": "works", "3BHK": "works"}),
        ("12x15 m", plot(12, 15, "m"), {"2BHK": "works", "3BHK+pooja/study/store": "works"}),
    ]
    progs = {"1BHK": P1, "2BHK": P2, "3BHK": P3, "2BHK+pooja/utility": P2X, "3BHK+pooja/study/store": P3X}
    k = 0
    for label, pl, combos in single:
        for prog, exp in combos.items():
            f = FACINGS[k % 4]
            k += 1
            s.append(req(f"G | {label} {f} | {prog}", exp, {**pl, "facing": f}, [progs[prog]], vastu=k % 2 == 0))

    # ---- single floor with parking
    s += [
        req("G | 30x40 ft north | 2BHK + parking required", "works", plot(30, 40, facing="north"), [P2], parking=True, parking_required=True),
        req("G | 30x40 ft south | 3BHK + parking if it fits", "works", plot(30, 40, facing="south"), [P3], parking=True),
        req("G | 25x40 ft east | 2BHK + parking required", "either", plot(25, 40), [P2], parking=True, parking_required=True),
        req("G | 20x30 ft west | 1BHK + parking if it fits", "works", plot(20, 30, facing="west"), [P1], parking=True),
        req("G | 20x30 ft west | 2BHK + parking required", "fails", plot(20, 30, facing="west"), [P2], parking=True, parking_required=True),
        req("G | 40x60 ft west | 3BHK+extras + parking required + Vastu", "works", plot(40, 60, facing="west"), [P3X], parking=True, parking_required=True, vastu=True),
    ]
    # ---- setbacks
    s += [
        req("G | 30x40 ft east, setbacks 5/3/3/3 | 2BHK", "works", plot(30, 40, setbacks=(5, 3, 3, 3)), [P2]),
        req("G | 30x40 ft east, setbacks 5/3/3/3 | 3BHK+extras", "fails", plot(30, 40, setbacks=(5, 3, 3, 3)), [P3X]),
        req("G | 12x15 m north, setbacks 2/1.5/1/1 | 2BHK+pooja/utility", "works", plot(12, 15, "m", "north", setbacks=(2, 1.5, 1, 1)), [P2X]),
        req("G | 40x60 ft south, setbacks 10/5/5/5 | 3BHK + parking", "works", plot(40, 60, facing="south", setbacks=(10, 5, 5, 5)), [P3], parking=True),
    ]
    # ---- G+1
    g1 = [
        ("30x40 ft", plot(30, 40), P2, U_LOUNGE2, "works"),
        ("30x40 ft", plot(30, 40), P2, U_FLAT, "works"),
        ("30x40 ft", plot(30, 40), P1, U_STUDY, "works"),
        ("30x40 ft", plot(30, 40), P3, U_LOUNGE2, "either"),
        ("25x40 ft", plot(25, 40), P1, U_LOUNGE2, "works"),
        ("25x40 ft", plot(25, 40), P1, U_FLAT, "either"),
        ("30x50 ft", plot(30, 50), P3, U_FLAT_FULL, "works"),
        # 20 ft frontage: a bedroom + kitchen + common bath + stair side by side need > 5.6 m clear width
        ("20x30 ft", plot(20, 30), G_SMALL, U_1BED, "either"),
        ("9x12 m", plot(9, 12, "m"), P2, U_LOUNGE2, "works"),
        ("40x60 ft", plot(40, 60), P3X, U_FLAT_FULL, "works"),
    ]
    for i, (label, pl, g, u, exp) in enumerate(g1):
        f = FACINGS[i % 4]
        park = i % 3 != 2
        s.append(req(f"G+1 | {label} {f} | ground {len(g)} rooms, upper {len(u)} rooms{' + parking if fits' if park else ''}",
                     exp, {**pl, "facing": f}, [g, u], parking=park, vastu=i % 2 == 1))
    # ---- G+2
    g2 = [
        ("30x40 ft", plot(30, 40), G_SMALL, U_FLAT, U_FLAT, True, True, "works"),  # the user's case
        ("30x40 ft", plot(30, 40), P2, U_LOUNGE2, U_1BED, True, False, "works"),
        ("30x40 ft", plot(30, 40), P2, U_FLAT_FULL, U_FLAT_FULL, True, True, "either"),
        ("25x40 ft", plot(25, 40), P1, U_LOUNGE2, U_1BED, True, False, "works"),
        ("30x50 ft", plot(30, 50), P3, U_FLAT, U_FLAT, True, True, "works"),
        ("9x12 m", plot(9, 12, "m"), P1, U_STUDY, U_1BED, False, False, "works"),
        ("40x60 ft", plot(40, 60), P3, U_FLAT_FULL, U_LOUNGE2, True, True, "works"),
        ("20x30 ft", plot(20, 30), G_SMALL, U_1BED, U_1BED, False, False, "either"),
    ]
    for i, (label, pl, g, u1, u2, park, req_park, exp) in enumerate(g2):
        f = FACINGS[(i + 1) % 4]
        s.append(req(f"G+2 | {label} {f} | {len(g)}/{len(u1)}/{len(u2)} rooms{' + parking' if park else ''}{' (required)' if req_park else ''}",
                     exp, {**pl, "facing": f}, [g, u1, u2], parking=park, parking_required=req_park, vastu=i % 2 == 0))
    # 20 ft frontage: lounge + TWO en-suite bedrooms + stair upstairs needs ~9.8 m depth (9.1 m available)
    s.append(req("G+1 | 20x30 ft south | duplex: living/kitchen/bath below, lounge + 2 en-suites above", "fails",
                 plot(20, 30, facing="south"), [[R("living"), R("kitchen"), R("bathroom")], U_LOUNGE2]))
    # lounge + 10.5 m2 master + bedroom + stair upstairs is right at the limit of a 20 ft frontage
    s.append(req("G+1 | 20x30 ft east | duplex: lounge + 1 en-suite + 1 bedroom above", "either", plot(20, 30),
                 [[R("living"), R("kitchen"), R("bathroom")], [R("family_lounge"), R("bedroom", is_master=True, attached_bathroom=True), R("bedroom")]]))
    s.append(req("G+1 | 20x30 ft north | duplex + parking if it fits", "works", plot(20, 30, facing="north"),
                 [[R("living"), R("kitchen"), R("bathroom")], [R("bedroom", is_master=True, attached_bathroom=True), R("bedroom")]],
                 parking=True))
    s.append(req("G+2 | 20x30 ft east | 3BHK every floor + parking required", "fails", plot(20, 30), [P3, P3, P3],
                 parking=True, parking_required=True))

    # ---- input problems (must be stopped before generation)
    s += [
        req("INPUT | missing unit", "clarify", {"width": 30, "length": 40, "facing": "east"}, [P2]),
        req("INPUT | missing facing / road", "clarify", {"width": 30, "length": 40, "unit": "ft"}, [P2]),
        req("INPUT | missing plot size", "clarify", {"unit": "ft", "facing": "east"}, [P2]),
        req("INPUT | stated area 1500 vs 30x40", "clarify", plot(30, 40, stated_area=1500), [P2]),
        req("INPUT | facing east but road north", "clarify", plot(30, 40, road_sides=["north"]), [P2]),
        req("INPUT | provisional footprint not confirmed", "clarify", plot(30, 40), [P2], confirm=False),
        req("INPUT | G+1 with no upper-floor rooms", "clarify", plot(30, 40), [P2, []]),
        req("INPUT | setbacks leave no space", "invalid", plot(30, 40, setbacks=(20, 15, 3, 3)), [P2]),
        req("INPUT | parking on an upper floor", "invalid", plot(30, 40), [P1, [R("parking"), R("bedroom")]]),
        req("INPUT | 4 floors (max is 3)", "invalid", plot(30, 40), [P1, U_1BED, U_1BED, U_1BED]),
    ]
    return s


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
    res = {"name": sc["name"], "expect": sc["expect"], "outcome": "", "options": 0, "seconds": 0.0, "notes": "", "ok": False}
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
                    g = c.plan.floors[0]
                    door = next((o for o in g.openings if o.kind == "main_door"), None)
                    wall = next((w for w in g.walls if door and w.id == door.wall_id), None)
                    if wall is None or wall.exterior_direction != c.plan.plot.road_side:
                        problems.append("main door not on road side")
                best = out.candidates[0]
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


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default="")
    ap.add_argument("--procs", type=int, default=3)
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
    lines = ["# Scenario matrix", "",
             f"{len(results)} scenarios · {len(results) - len(bad)} as expected · {len(bad)} unexpected · "
             f"{time.perf_counter() - t0:.0f} s total", "",
             "| | Scenario | Expected | Outcome | Options | Time | Notes |", "|---|---|---|---|---|---|---|"]
    for r in results:
        lines.append(f"| {'✅' if r['ok'] else '❌'} | {r['name']} | {r['expect']} | {r['outcome']} | {r['options']} | "
                     f"{r['seconds']} s | {r['notes'].replace('|', '/')} |")
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n{len(results) - len(bad)}/{len(results)} as expected; report: {OUT}")


if __name__ == "__main__":
    main()
