"""Builds AI_Floor_Plan_Vastu_Upgrade_Results.xlsx from the JSONL evidence in this folder (no typed numbers).

Run from this folder:  python3 build_workbook.py
"""
import json
import re
import statistics as st
from collections import Counter, defaultdict
from pathlib import Path

from openpyxl import Workbook
from openpyxl.formatting.rule import CellIsRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "AI_Floor_Plan_Vastu_Upgrade_Results.xlsx"
TOKEN = re.compile(r"eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}")
SECRET = re.compile(r"(mongodb(\+srv)?://|postgres(ql)?://|sk-[A-Za-z0-9]{16,}|Bearer\s+\S{20,})", re.I)


def load(name: str) -> dict:
    d = {}
    for line in (HERE / name).read_text().splitlines():
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            r = json.loads(line)
        except json.JSONDecodeError:
            continue
        d[r["case_id"]] = r
    return d


def group(cid: str) -> str:
    if cid.startswith("A1"):
        return {"N": "North, 1 storey", "E": "East, 1 storey", "S": "South, 1 storey", "W": "West, 1 storey"}[cid.split("-")[4]]
    return "Twin" if "TWN" in cid else "Multi-floor"


def sel(r: dict) -> dict:
    return r.get("selected") or {}


def pct(xs: list, p: float):
    if not xs:
        return None
    xs = sorted(xs)
    return xs[min(len(xs) - 1, int(round(p / 100 * (len(xs) - 1))))]


def rate(rows: list, key: str):
    vals = [sel(r)[key] == "exact" for r in rows if r.get("candidates", 0) > 0 and key in sel(r)]
    return round(100 * sum(vals) / len(vals), 1) if vals else None


def mean(xs: list):
    return round(st.mean(xs), 2) if xs else None


def summary(rows: list) -> list:
    planned = [r for r in rows if r.get("candidates", 0) > 0]
    return [len(rows), len(planned), sum(bool(r.get("valid")) for r in planned),
            mean([r["score"] for r in planned if r.get("score") is not None]),
            mean([sel(r)["exact"] for r in planned if "exact" in sel(r)]),
            rate(rows, "main_entrance"), rate(rows, "kitchen"), rate(rows, "master_bedroom"),
            round(pct([r["seconds"] for r in rows], 50), 2), round(pct([r["seconds"] for r in rows], 95), 2)]


def sheet(wb, title, header, rows, widths=None):
    ws = wb.create_sheet(title)
    ws.append(header)
    for c in ws[1]:
        c.font = Font(bold=True, color="FFFFFF")
        c.fill = PatternFill("solid", fgColor="1F4E78")
        c.alignment = Alignment(wrap_text=True, vertical="top")
    for r in rows:
        ws.append(["" if v is None else v for v in r])
    ws.freeze_panes = "A2"
    if rows:
        ws.auto_filter.ref = ws.dimensions
    for i, h in enumerate(header, 1):
        w = (widths or {}).get(h) or min(60, max(10, len(str(h)) + 2))
        ws.column_dimensions[get_column_letter(i)].width = w
    return ws


def main() -> None:
    before = load("benchmark_before.jsonl")
    after = load("benchmark_after_final.jsonl")
    probes_b, probes_a = load("probe_baseline.jsonl"), load("probe_final.jsonl")
    f004 = load("f004_final.jsonl")
    f004_ids = [l.strip() for l in (HERE / "f004_cases.txt").read_text().splitlines() if l.strip()]

    wb = Workbook()
    wb.remove(wb.active)

    # 1. Summary by group
    hdr = ["Group", "Run", "Cases", "Plans", "Valid plans", "Mean Vastu score", "Exact anchors per plan",
           "NE entrance exact %", "SE kitchen exact %", "SW master exact %", "P50 runtime s", "P95 runtime s"]
    rows = []
    groups = defaultdict(list)
    for cid in before:
        if cid in after:
            groups[group(cid)].append(cid)
    for g in ["North, 1 storey", "East, 1 storey", "South, 1 storey", "West, 1 storey", "Multi-floor", "Twin"]:
        ids = groups.get(g, [])
        rows.append([g, "Before (9252bae)"] + summary([before[c] for c in ids]))
        rows.append([g, "After (upgrade)"] + summary([after[c] for c in ids]))
    sheet(wb, "Benchmark summary", hdr, rows, {"Group": 18, "Run": 18})

    # 2. Per-case comparison
    hdr = ["Case ID", "Group", "Profile", "Plans before", "Plans after", "Valid after", "Vastu before", "Vastu after",
           "Exact anchors before", "Exact anchors after", "Change", "Entrance before", "Entrance after",
           "Entrance zone before", "Entrance zone after", "Good pada after", "Kitchen after", "Master after",
           "Runtime before s", "Runtime after s"]
    rows = []
    for cid in before:
        if cid not in after:
            continue
        b, a = before[cid], after[cid]
        eb, ea = sel(b).get("exact"), sel(a).get("exact")
        change = None if eb is None or ea is None else ("better" if ea > eb else "worse" if ea < eb else "same")
        rows.append([cid, group(cid), a.get("profile"), b.get("candidates"), a.get("candidates"), a.get("valid"),
                     b.get("score"), a.get("score"), eb, ea, change, sel(b).get("main_entrance"),
                     sel(a).get("main_entrance"), sel(b).get("entrance_zone"), sel(a).get("entrance_zone"),
                     sel(a).get("good_pada"), sel(a).get("kitchen"), sel(a).get("master_bedroom"),
                     b.get("seconds"), a.get("seconds")])
    ws = sheet(wb, "Benchmark cases", hdr, rows, {"Case ID": 70})
    red, green = PatternFill("solid", fgColor="F8CBAD"), PatternFill("solid", fgColor="C6EFCE")
    ws.conditional_formatting.add(f"K2:K{len(rows) + 1}", CellIsRule(operator="equal", formula=['"worse"'], fill=red))
    ws.conditional_formatting.add(f"K2:K{len(rows) + 1}", CellIsRule(operator="equal", formula=['"better"'], fill=green))

    # 3. Facing entrance detail
    hdr = ["Facing", "Run", "Door zones", "Doors on a good pada", "Entrance statuses"]
    rows = []
    for f in "NESW":
        for name, d in (("Before", before), ("After", after)):
            rs = [r for c, r in d.items() if c.startswith("A1") and c.split("-")[4] == f]
            rows.append([f, name, json.dumps(dict(Counter(sel(r).get("entrance_zone") for r in rs))),
                         sum(bool(sel(r).get("good_pada")) for r in rs),
                         json.dumps(dict(Counter(sel(r).get("main_entrance") for r in rs)))])
    sheet(wb, "Entrance by facing", hdr, rows, {"Door zones": 30, "Entrance statuses": 40})

    # 4. Probes
    hdr = ["Probe case ID", "Exact anchors before", "Exact anchors after", "Change", "Valid after", "Vastu before",
           "Vastu after", "Runtime before s", "Runtime after s"]
    rows = []
    for cid, b in probes_b.items():
        a = probes_a.get(cid, {})
        eb, ea = sel(b).get("exact"), sel(a).get("exact")
        change = None if eb is None or ea is None else ("better" if ea > eb else "worse" if ea < eb else "same")
        rows.append([cid, eb, ea, change, a.get("valid"), b.get("score"), a.get("score"), b.get("seconds"),
                     a.get("seconds")])
    ws = sheet(wb, "Vastu probes", hdr, rows, {"Probe case ID": 70})
    ws.conditional_formatting.add(f"D2:D{len(rows) + 1}", CellIsRule(operator="equal", formula=['"worse"'], fill=red))
    ws.conditional_formatting.add(f"D2:D{len(rows) + 1}", CellIsRule(operator="equal", formula=['"better"'], fill=green))

    # 5. F-004
    hdr = ["Case ID", "Kind", "Plans after", "Valid after", "Infeasibility code", "Vastu after", "Exact anchors after",
           "Runtime after s"]
    rows = []
    for cid, r in f004.items():
        rows.append([cid, "F-004 case" if cid in f004_ids else "control (planned before)", r.get("candidates"),
                     r.get("valid"), r.get("infeasible"), r.get("score"), sel(r).get("exact"), r.get("seconds")])
    sheet(wb, "F-004 wide shallow", hdr, rows, {"Case ID": 70, "Kind": 24})

    # 6. Data dictionary
    dd = [
        ["Before", "Commit 9252bae (main, end of the test campaign), run on this machine."],
        ["After", "Branch vastu-generation-upgrade, final code, same inputs and machine."],
        ["Plans", "Number of candidate plans returned; 0 means the engine reported it found none."],
        ["Valid", "The selected plan passed the independent validator (backend/app/validation)."],
        ["Vastu score", "The engine's official Vastu score of the selected plan (0-100); blank when Vastu is off."],
        ["Exact anchors", "Critical anchors (NE entrance, SE kitchen, SW master; per home or flat where graded) "
                          "with status 'exact' in the selected plan."],
        ["Entrance status", "exact / compromise / not_met / infeasible (NE unreachable from the road)."],
        ["Good pada", "The entrance door sits on a pada the profile calls good."],
        ["Runtime", "Wall-clock seconds for validation and generation of one case, one worker, 300 s deadline."],
        ["P50 / P95", "Nearest-rank percentiles of runtime within the group."],
        ["Change", "better / same / worse: exact anchors after compared with before."],
    ]
    sheet(wb, "Data dictionary", ["Term", "Meaning"], dd, {"Term": 18, "Meaning": 110})

    wb.save(OUT)

    # secret scan of everything written
    import zipfile
    with zipfile.ZipFile(OUT) as z:
        text = "".join(z.read(n).decode("utf-8", "ignore") for n in z.namelist())
    hits = TOKEN.findall(text) + [m[0] for m in SECRET.findall(text)]
    assert not hits, f"secret-like text in the workbook: {len(hits)}"
    print(f"wrote {OUT.name}; secret scan clean")


if __name__ == "__main__":
    main()
