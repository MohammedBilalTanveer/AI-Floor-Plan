"""Compare two full-coverage campaign runs case by case.

    python -m scripts.coverage_compare OLD_DIR NEW_DIR [--md OUT.md] [--json OUT.json]

Both directories are campaign output folders (holding raw/test_cases.jsonl, raw/results.jsonl,
raw/vastu_overview.jsonl and raw/anchors.jsonl). The last recorded result of each case wins, as in
coverage_report. Only cases present in both runs enter the paired comparisons; every total says
how many cases it covers, and cases missing from the new run are counted, never filled in.
"""
from __future__ import annotations

import argparse
import collections
import json
import statistics
from pathlib import Path

VALID = ("PASS", "PARTIAL")
UNEXPECTED = ("FAIL", "ERROR", "TIMEOUT")
ANCHORS = ("main_entrance", "kitchen", "master_bedroom")


def _rows(p: Path):
    if not p.exists():
        return
    with open(p, encoding="utf-8") as f:
        for line in f:
            try:
                yield json.loads(line)
            except ValueError:
                continue


def load(d: Path) -> dict:
    raw = d / "raw"
    cases = {c["case_id"]: c for c in _rows(raw / "test_cases.jsonl")}
    res = {}
    for r in _rows(raw / "results.jsonl"):
        res[r["case_id"]] = r
    sel = {k: r.get("selected_candidate") for k, r in res.items()}
    vastu = {}
    for v in _rows(raw / "vastu_overview.jsonl"):
        if v.get("candidate_id") and v["candidate_id"] == sel.get(v["case_id"]):
            vastu[v["case_id"]] = v  # later rows (a rerun) replace earlier ones
    anchors = collections.defaultdict(dict)
    for a in _rows(raw / "anchors.jsonl"):
        if a.get("candidate_id") and a["candidate_id"] == sel.get(a["case_id"]):
            anchors[a["case_id"]][(a["anchor"], a.get("unit"), a.get("floor"))] = a
    return {"cases": cases, "res": res, "vastu": vastu, "anchors": anchors}


def pct(a: float, b: float) -> float | None:
    return round(100.0 * a / b, 1) if b else None


def q(xs, p):
    if not xs:
        return None
    xs = sorted(xs)
    return round(xs[min(len(xs) - 1, int(p * (len(xs) - 1) + 0.5))], 2)


def summarize(run: dict, ids) -> dict:
    res, vastu, anchors = run["res"], run["vastu"], run["anchors"]
    st = collections.Counter(res[i]["status"] for i in ids if i in res)
    scores = [vastu[i]["score"] for i in ids if i in vastu and vastu[i].get("enabled") and vastu[i].get("score") is not None]
    an = {}
    for name in ANCHORS:
        rows = [a for i in ids for k, a in anchors.get(i, {}).items() if k[0] == name]
        feas = [a for a in rows if a.get("feasible")]
        an[name] = {"rows": len(rows), "feasible": len(feas), "exact": sum(1 for a in feas if a.get("exact")),
                    "exact_pct_of_feasible": pct(sum(1 for a in feas if a.get("exact")), len(feas))}
    rt = [res[i].get("runtime_s") or 0 for i in ids if i in res and res[i]["status"] in VALID]
    ran = sum(st.values())
    return {"cases": ran, "status": dict(st), "valid": st["PASS"] + st["PARTIAL"],
            "valid_pct": pct(st["PASS"] + st["PARTIAL"], ran), "pass": st["PASS"],
            "unexpected": sum(st[s] for s in UNEXPECTED), "unexpected_pct": pct(sum(st[s] for s in UNEXPECTED), ran),
            "as_expected_pct": pct(sum(1 for i in ids if i in res and res[i].get("as_expected")), ran),
            "vastu_mean": round(statistics.mean(scores), 1) if scores else None, "vastu_n": len(scores),
            "anchors": an, "runtime_p50": q(rt, 0.5), "runtime_p95": q(rt, 0.95),
            "runtime_mean": round(statistics.mean(rt), 2) if rt else None,
            "cpu_hours": round(sum(res[i].get("runtime_s") or 0 for i in ids if i in res) / 3600, 2)}


def compare(old: dict, new: dict) -> dict:
    reg = new["cases"] or old["cases"]
    both = sorted(i for i in reg if i in old["res"] and i in new["res"])
    out = {"registered": len(reg), "old_ran": sum(1 for i in reg if i in old["res"]),
           "new_ran": sum(1 for i in reg if i in new["res"]), "paired": len(both),
           "overall": {"old": summarize(old, both), "new": summarize(new, both)}}
    # transitions
    tr = collections.Counter((old["res"][i]["status"], new["res"][i]["status"]) for i in both)
    out["transitions"] = {f"{a} -> {b}": n for (a, b), n in sorted(tr.items(), key=lambda x: -x[1])}
    gained = [i for i in both if old["res"][i]["status"] not in VALID and new["res"][i]["status"] in VALID]
    lost = [i for i in both if old["res"][i]["status"] in VALID and new["res"][i]["status"] not in VALID]
    out["gained_plans"] = gained
    out["lost_plans"] = lost
    newfail = [i for i in both if new["res"][i]["status"] in UNEXPECTED]
    out["new_unexpected"] = [{"case_id": i, "old": old["res"][i]["status"], "new": new["res"][i]["status"],
                              "category": new["res"][i].get("failure_category"),
                              "reason": (new["res"][i].get("failure_reason") or "")[:300]} for i in newfail]
    # paired Vastu on cases valid in both runs
    pv = [(old["vastu"][i]["score"], new["vastu"][i]["score"]) for i in both
          if i in old["vastu"] and i in new["vastu"] and old["vastu"][i].get("enabled") and new["vastu"][i].get("enabled")
          and old["vastu"][i].get("score") is not None and new["vastu"][i].get("score") is not None]
    d = [b - a for a, b in pv]
    out["vastu_paired"] = {"n": len(pv), "old_mean": round(statistics.mean(a for a, _ in pv), 2) if pv else None,
                           "new_mean": round(statistics.mean(b for _, b in pv), 2) if pv else None,
                           "better": sum(1 for x in d if x > 0.05), "worse": sum(1 for x in d if x < -0.05),
                           "same": sum(1 for x in d if abs(x) <= 0.05),
                           "worse_by_5_or_more": sum(1 for x in d if x <= -5),
                           "better_by_5_or_more": sum(1 for x in d if x >= 5)}
    worst = sorted(((b - a, i) for (a, b), i in zip(pv, [i for i in both if i in old["vastu"] and i in new["vastu"]
                    and old["vastu"][i].get("enabled") and new["vastu"][i].get("enabled")
                    and old["vastu"][i].get("score") is not None and new["vastu"][i].get("score") is not None])))
    out["vastu_biggest_drops"] = [{"case_id": i, "delta": round(x, 1)} for x, i in worst[:25] if x < 0]
    out["vastu_biggest_gains"] = [{"case_id": i, "delta": round(x, 1)} for x, i in worst[::-1][:25] if x > 0]
    # paired runtime on cases valid in both runs
    rt = [(old["res"][i].get("runtime_s") or 0, new["res"][i].get("runtime_s") or 0) for i in both
          if old["res"][i]["status"] in VALID and new["res"][i]["status"] in VALID]
    out["runtime_paired"] = {"n": len(rt), "old_total_h": round(sum(a for a, _ in rt) / 3600, 2),
                             "new_total_h": round(sum(b for _, b in rt) / 3600, 2),
                             "old_p50": q([a for a, _ in rt], .5), "new_p50": q([b for _, b in rt], .5),
                             "old_p95": q([a for a, _ in rt], .95), "new_p95": q([b for _, b in rt], .95),
                             "slower_2x_and_10s": sum(1 for a, b in rt if b > 2 * a and b - a > 10),
                             "faster_2x_and_10s": sum(1 for a, b in rt if a > 2 * b and a - b > 10)}
    # groupings
    groups = {"tier": lambda c: c["tier"], "house_type": lambda c: c.get("house_type") or "-",
              "storeys": lambda c: c.get("storey_label") or "-", "facing": lambda c: c.get("facing") or "-",
              "lift": lambda c: "lift" if c.get("lift") else "no lift",
              "parking": lambda c: "parking" if c.get("parking") else "no parking",
              "basement": lambda c: "basement" if c.get("basement") else "no basement"}
    out["groups"] = {}
    for g, f in groups.items():
        by = collections.defaultdict(list)
        for i in both:
            by[str(f(reg[i]))].append(i)
        out["groups"][g] = {k: {"old": summarize(old, v), "new": summarize(new, v)} for k, v in sorted(by.items())}
    return out


def _f(x, suf=""):
    return "–" if x is None else f"{x}{suf}"


def _d(a, b, suf="", nd=1):
    if a is None or b is None:
        return "–"
    x = round(b - a, nd)
    return f"{'+' if x > 0 else ''}{x}{suf}"


def markdown(c: dict, old_label: str, new_label: str) -> str:
    o, n = c["overall"]["old"], c["overall"]["new"]
    L = [f"# Campaign comparison: {old_label} → {new_label}", "",
         f"Registered cases: {c['registered']}. Run in the old campaign: {c['old_ran']}; in the new: {c['new_ran']}; "
         f"compared case by case (present in both): **{c['paired']}**.", "",
         "## Overall (paired cases)", "", "| Measure | Before | After | Change |", "|---|---:|---:|---:|"]
    rows = [("Valid plans (PASS + PARTIAL)", o["valid"], n["valid"], ""),
            ("Valid-plan %", o["valid_pct"], n["valid_pct"], " pts"),
            ("PASS (all targets met)", o["pass"], n["pass"], ""),
            ("Unexpected (FAIL + ERROR + TIMEOUT)", o["unexpected"], n["unexpected"], ""),
            ("Outcome as expected %", o["as_expected_pct"], n["as_expected_pct"], " pts"),
            ("Mean official Vastu score (selected plan)", o["vastu_mean"], n["vastu_mean"], ""),
            ("Runtime P50, valid plans (s)", o["runtime_p50"], n["runtime_p50"], " s"),
            ("Runtime P95, valid plans (s)", o["runtime_p95"], n["runtime_p95"], " s"),
            ("Total CPU time (h)", o["cpu_hours"], n["cpu_hours"], " h")]
    for name in ANCHORS:
        rows.append((f"{name.replace('_', ' ').capitalize()} exact (% of feasible)",
                     o["anchors"][name]["exact_pct_of_feasible"], n["anchors"][name]["exact_pct_of_feasible"], " pts"))
    for name, a, b, suf in rows:
        L.append(f"| {name} | {_f(a)} | {_f(b)} | {_d(a, b, suf)} |")
    L += ["", "## Status counts", "", "| Status | Before | After |", "|---|---:|---:|"]
    for s in sorted(set(o["status"]) | set(n["status"])):
        L.append(f"| {s} | {o['status'].get(s, 0)} | {n['status'].get(s, 0)} |")
    L += ["", f"Cases that **gained** a valid plan: **{len(c['gained_plans'])}**. "
          f"Cases that **lost** one: **{len(c['lost_plans'])}**.", ""]
    L += ["## Status transitions (before -> after)", "", "| Transition | Cases |", "|---|---:|"]
    for k, v in c["transitions"].items():
        L.append(f"| {k} | {v} |")
    vp = c["vastu_paired"]
    L += ["", "## Vastu score, same case before and after", "",
          f"{vp['n']} cases had a Vastu-scored plan in both runs. Mean {vp['old_mean']} → {vp['new_mean']}. "
          f"Better: {vp['better']} (by 5+ points: {vp['better_by_5_or_more']}); worse: {vp['worse']} "
          f"(by 5+ points: {vp['worse_by_5_or_more']}); unchanged: {vp['same']}.", ""]
    rp = c["runtime_paired"]
    L += ["## Runtime, same case before and after (both valid)", "",
          f"{rp['n']} cases. Total {rp['old_total_h']} h → {rp['new_total_h']} h; P50 {rp['old_p50']} s → "
          f"{rp['new_p50']} s; P95 {rp['old_p95']} s → {rp['new_p95']} s. More than 2× and 10 s slower: "
          f"{rp['slower_2x_and_10s']}; more than 2× and 10 s faster: {rp['faster_2x_and_10s']}.", ""]
    for g, by in c["groups"].items():
        L += [f"## By {g.replace('_', ' ')}", "",
              "| Group | Cases | Valid % before | after | Unexpected before | after | Vastu before | after | "
              "Entrance exact % before | after | Kitchen exact % before | after | Master exact % before | after |",
              "|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|"]
        for k, v in by.items():
            a, b = v["old"], v["new"]
            L.append(f"| {k} | {a['cases']} | {_f(a['valid_pct'])} | {_f(b['valid_pct'])} | {a['unexpected']} | "
                     f"{b['unexpected']} | {_f(a['vastu_mean'])} | {_f(b['vastu_mean'])} | " + " | ".join(
                         f"{_f(a['anchors'][x]['exact_pct_of_feasible'])} | {_f(b['anchors'][x]['exact_pct_of_feasible'])}"
                         for x in ANCHORS) + " |")
        L.append("")
    if c["new_unexpected"]:
        L += ["## Unexpected outcomes in the new run", "", "| Case | Before | After | Category | Reason |",
              "|---|---|---|---|---|"]
        for r in c["new_unexpected"]:
            L.append(f"| `{r['case_id']}` | {r['old']} | {r['new']} | {r['category'] or ''} | "
                     f"{r['reason'].replace('|', '/')} |")
        L.append("")
    if c["lost_plans"]:
        L += ["## Cases that lost their valid plan", ""] + [f"- `{i}`" for i in c["lost_plans"]] + [""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("old")
    ap.add_argument("new")
    ap.add_argument("--md")
    ap.add_argument("--json")
    ap.add_argument("--old-label", default="previous campaign")
    ap.add_argument("--new-label", default="new campaign")
    a = ap.parse_args()
    c = compare(load(Path(a.old)), load(Path(a.new)))
    if a.json:
        Path(a.json).write_text(json.dumps(c, indent=1, default=str))
    md = markdown(c, a.old_label, a.new_label)
    if a.md:
        Path(a.md).write_text(md)
    else:
        print(md)


if __name__ == "__main__":
    main()
