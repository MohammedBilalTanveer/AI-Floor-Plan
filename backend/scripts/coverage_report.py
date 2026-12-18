"""Builds the campaign's reports from its raw registry and results (nothing here is typed by hand: every total is
counted from docs/full-test-campaign/raw/*.jsonl).

    python -m scripts.coverage_report [--output-dir DIR]

Writes
  AI_Floor_Plan_Complete_Test_Report.xlsx (+ _partN.xlsx companions when a detail sheet passes Excel's row limit)
  AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md  (computed sections + analysis/vastu_findings.md)
  CAMPAIGN_SUMMARY.md
  raw/vastu_results.jsonl (the selected plans' Vastu overview + anchors, one line per case)
A case re-run (--rerun-stale, --case-id) is reported by its LAST run: its detail rows are those with that run's
"attempt" id.
"""
from __future__ import annotations

import argparse
import collections
import datetime as dt
import json
import math
import statistics
from pathlib import Path

from openpyxl import Workbook
from openpyxl.chart import BarChart, PieChart, Reference
from openpyxl.chart.label import DataLabelList
from openpyxl.formatting.rule import CellIsRule, ColorScaleRule, FormulaRule
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

ROOT = Path(__file__).resolve().parents[2]
CAMP = ROOT / "docs" / "full-test-campaign"
XLSX = "AI_Floor_Plan_Complete_Test_Report.xlsx"
VASTU_MD = "AI_Floor_Plan_Vastu_Analysis_and_Improvement_Report.md"
ROW_LIMIT = 1_000_000  # rows of data per sheet (Excel's own limit is 1,048,576)

STATUSES = ["PASS", "PARTIAL", "FAIL", "EXPECTED_INFEASIBLE", "EXPECTED_INVALID", "NEEDS_CLARIFICATION", "TIMEOUT",
            "ERROR", "NOT_APPLICABLE", "NOT_RUN"]
GENERATED = ("PASS", "PARTIAL")
UNEXPECTED = ("FAIL", "ERROR", "TIMEOUT")
HT_ORDER = ["independent", "duplex", "triplex", "stilt", "flats_per_floor", "twin", "apartment"]
FILL = {"PASS": "C6EFCE", "PARTIAL": "E2EFDA", "FAIL": "FFC7CE", "ERROR": "FF9999", "TIMEOUT": "FFD966",
        "EXPECTED_INFEASIBLE": "DDEBF7", "EXPECTED_INVALID": "D9D9F3", "NEEDS_CLARIFICATION": "FCE4D6",
        "NOT_APPLICABLE": "EDEDED", "NOT_RUN": "BFBFBF"}
HEAD_FILL = PatternFill("solid", fgColor="1F3864")
HEAD_FONT = Font(color="FFFFFF", bold=True)


# ------------------------------------------------------------------------------------------------------------ data
def jl(path: Path):
    if not path.exists():
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except json.JSONDecodeError:  # a line cut by an interruption
                continue


def pct(a, b, nd=1):
    return round(100.0 * a / b, nd) if b else None


def quant(xs, q):
    xs = sorted(x for x in xs if x is not None)
    if not xs:
        return None
    k = (len(xs) - 1) * q
    lo, hi = math.floor(k), math.ceil(k)
    return round(xs[lo] + (xs[hi] - xs[lo]) * (k - lo), 3)


def mean(xs):
    xs = [x for x in xs if x is not None]
    return round(statistics.fmean(xs), 2) if xs else None


class Data:
    def __init__(self, out: Path):
        self.out = out
        raw = out / "raw"
        self.reg = {}
        for c in jl(raw / "test_cases.jsonl"):
            c.pop("input", None)
            self.reg[c["case_id"]] = c
        keys = {k for c in self.reg.values() for k in c}
        for c in self.reg.values():  # N/A rows carry fewer fields: every row reads every column
            for k in keys:
                c.setdefault(k, None)
        self.res: dict[str, dict] = {}
        for r in jl(raw / "results.jsonl"):
            self.res[r["case_id"]] = r  # the last run of a case
        self.att = {k: r.get("attempt") for k, r in self.res.items()}
        self.runs = collections.Counter()
        for r in jl(raw / "results.jsonl"):
            self.runs[r["case_id"]] += 1

        def detail(name):
            out_ = collections.defaultdict(list)
            for x in jl(raw / f"{name}.jsonl"):
                cid = x.get("case_id")
                if cid in self.res and x.get("attempt") == self.att[cid]:
                    out_[cid].append(x)
            return out_
        self.cands = detail("candidates")
        self.vov = detail("vastu_overview")
        self.rules_path = raw / "vastu_rules.jsonl"
        self.anchors = detail("anchors")
        self.features = detail("features")
        self.checks = detail("checks")
        self.perf = {}
        for x in jl(raw / "performance.jsonl"):
            cid = x.get("case_id")
            if cid in self.res and x.get("attempt") == self.att[cid]:
                self.perf[cid] = x
        ev = out / "evidence"
        self.inv = {x["case_id"]: x for x in jl(ev / "investigation.jsonl")}
        self.probes = [x for x in jl(ev / "vastu_probes.jsonl") if "error" not in x]
        self.api = list(jl(raw / "api_results.jsonl"))
        self.e2e = json.loads((ev / "e2e_results.json").read_text()) if (ev / "e2e_results.json").exists() else None
        self.baseline = json.loads((ev / "baseline.json").read_text()) if (ev / "baseline.json").exists() else {}
        self.runlog = list(jl(out / "checkpoints" / "runs.jsonl"))

    def status(self, cid):
        r = self.res.get(cid)
        return r["status"] if r else "NOT_RUN"

    def selected(self, cid):
        """The selected (rank 1) candidate's Vastu overview row."""
        r = self.res.get(cid)
        if not r or not r.get("selected_candidate"):
            return None
        return next((v for v in self.vov.get(cid, []) if v["candidate_id"] == r["selected_candidate"]), None)

    def sel_anchors(self, cid):
        r = self.res.get(cid)
        if not r or not r.get("selected_candidate"):
            return []
        return [a for a in self.anchors.get(cid, []) if a["candidate_id"] == r["selected_candidate"]]

    def sel_rules(self):
        """Yields (case, rule row) for every rule row of the cases' last runs (streamed: the largest file)."""
        for x in jl(self.rules_path):
            cid = x.get("case_id")
            if cid in self.res and x.get("attempt") == self.att[cid]:
                yield x


# ------------------------------------------------------------------------------------------------------- workbook
class Book:
    """A write-only workbook that moves a sheet's rows past ROW_LIMIT into companion workbooks (never truncates)."""

    def __init__(self, path: Path):
        self.path = path
        self.wb = Workbook(write_only=True)
        self.parts: list[Workbook] = []
        self.tables = 0
        self.partitions: list[tuple[str, int, str]] = []

    def _part(self, i: int) -> Workbook:
        while len(self.parts) < i:
            self.parts.append(Workbook(write_only=True))
        return self.parts[i - 1]

    def _new(self, wb, name, headers, widths, notes):
        ws = wb.create_sheet(name[:31])
        ws.freeze_panes = "A3" if notes else "A2"
        for i, h in enumerate(headers, 1):
            ws.column_dimensions[get_column_letter(i)].width = (widths or {}).get(h, max(10, min(40, len(h) + 3)))
        if notes:
            ws.append([notes])
        hdr = []
        from openpyxl.cell import WriteOnlyCell
        for h in headers:
            c = WriteOnlyCell(ws, value=h)
            c.fill, c.font, c.alignment = HEAD_FILL, HEAD_FONT, Alignment(wrap_text=True, vertical="top")
            hdr.append(c)
        ws.append(hdr)
        return ws

    def sheet(self, name, headers, rows, widths=None, notes="", status_col=None, scales=(), pcts=(), table=False):
        """rows: an iterable of lists. status_col: header whose values get the status colours. scales: headers that
        get a red-to-green colour scale. pcts: headers holding percentages (0-100)."""
        wb, part, ws, n, first = self.wb, 0, None, 0, 2 + (1 if notes else 0)
        ws = self._new(wb, name, headers, widths, notes)
        sheets = [(ws, name)]
        counts = [0]
        for row in rows:
            if counts[-1] >= ROW_LIMIT:
                part += 1
                pname = f"{name[:24]} p{part + 1}"
                ws = self._new(self._part(part), pname, headers, widths,
                               f"{name} rows {sum(counts) + 1:,} onward (continued from {self.path.name})")
                sheets.append((ws, pname))
                counts.append(0)
                self.partitions.append((name, part, pname))
            ws.append([None if (isinstance(v, float) and math.isnan(v)) else v for v in row])
            counts[-1] += 1
            n += 1
        for (ws, _), cnt in zip(sheets, counts):
            f = 2 + (1 if ws is not sheets[0][0] or notes else 0)
            last = f + max(cnt, 1) - 1
            lastcol = get_column_letter(len(headers))
            ref = f"A{f - 1}:{lastcol}{last}"
            if table and cnt and len(sheets) == 1:
                self.tables += 1
                t = Table(displayName=f"T{self.tables}_{''.join(ch for ch in name if ch.isalnum())[:20]}", ref=ref)
                t.tableStyleInfo = TableStyleInfo(name="TableStyleLight9", showRowStripes=True)
                t._initialise_columns()
                for col, h in zip(t.tableColumns, headers):
                    col.name = str(h)
                ws.add_table(t)
            else:
                ws.auto_filter.ref = ref
            if status_col and status_col in headers:
                L = get_column_letter(headers.index(status_col) + 1)
                for s, colr in FILL.items():
                    ws.conditional_formatting.add(f"{L}{f}:{L}{last}", CellIsRule(operator="equal", formula=[f'"{s}"'],
                                                                                    fill=PatternFill("solid", fgColor=colr)))
            for h in scales:
                if h in headers:
                    L = get_column_letter(headers.index(h) + 1)
                    ws.conditional_formatting.add(f"{L}{f}:{L}{last}", ColorScaleRule(
                        start_type="num", start_value=0, start_color="F8696B", mid_type="num",
                        mid_value=50 if h in pcts or "score" in h.lower() or "%" in h else 0.5,
                        mid_color="FFEB84", end_type="num",
                        end_value=100 if h in pcts or "score" in h.lower() or "%" in h else 1, end_color="63BE7B"))
            for h in ("Hard OK", "Validation result", "Generation success", "Hard validation", "Result", "OK", "Exact"):
                if h in headers:
                    L = get_column_letter(headers.index(h) + 1)
                    for val, colr in (("PASS", "C6EFCE"), ("FAIL", "FFC7CE"), ("TRUE", "C6EFCE"), ("FALSE", "FFC7CE"),
                                      ("yes", "C6EFCE"), ("no", "FFC7CE")):
                        ws.conditional_formatting.add(f"{L}{f}:{L}{last}", CellIsRule(
                            operator="equal", formula=[f'"{val}"'], fill=PatternFill("solid", fgColor=colr)))
        return n

    def save(self):
        self.wb.save(self.path)
        paths = [self.path]
        for i, p in enumerate(self.parts, 1):
            pp = self.path.with_name(self.path.stem + f"_part{i + 1}.xlsx")
            p.save(pp)
            paths.append(pp)
        return paths


def yn(v):
    return None if v is None else ("yes" if v else "no")


def j(v):
    if v is None:
        return None
    if isinstance(v, (list, tuple)):
        return ", ".join(str(x) for x in v) if v else ""
    if isinstance(v, dict):
        return json.dumps(v, default=str)[:2000]
    return v


# ------------------------------------------------------------------------------------------------------ aggregates
def aggregates(d: Data) -> dict:
    A: dict = {}
    reg = d.reg
    st = collections.Counter(d.status(c) for c in reg)
    A["status"] = {s: st.get(s, 0) for s in STATUSES}
    A["registered"] = len(reg)
    A["executed"] = len(reg) - st.get("NOT_RUN", 0) - st.get("NOT_APPLICABLE", 0)
    A["accounted"] = len(reg) - st.get("NOT_RUN", 0)
    A["completion_pct"] = pct(A["accounted"], len(reg), 2)
    A["as_expected"] = sum(1 for c, r in d.res.items() if c in reg and r.get("as_expected"))
    A["tiers"] = collections.Counter(c["tier"] for c in reg.values())
    A["tiers_done"] = collections.Counter(c["tier"] for k, c in reg.items() if k in d.res)
    plots = {c["plot_id"] for c in reg.values() if c["tier"] == "A1"}
    A["plots_registered"] = len(plots)
    A["plots_done"] = len({reg[k]["plot_id"] for k in d.res if k in reg and reg[k]["tier"] == "A1"})
    A["plots_all4"] = sum(1 for p in plots if all(k in d.res for k, c in reg.items() if c["plot_id"] == p and c["tier"] == "A1")) \
        if len(plots) < 5000 else None
    gen_t, tot_t = [], []
    for k, p in d.perf.items():
        if d.status(k) in GENERATED and p.get("generation_s") is not None:
            gen_t.append(p["generation_s"])
        if p.get("total_s") is not None:
            tot_t.append(p["total_s"])
    A["gen_mean"], A["gen_median"], A["gen_p95"] = mean(gen_t), quant(gen_t, .5), quant(gen_t, .95)
    A["cpu_seconds"] = round(sum(tot_t), 1)
    A["peak_mb"] = max((p.get("rss_peak_mb") or 0 for p in d.perf.values()), default=None)
    sel = {k: d.selected(k) for k in d.res if d.status(k) in GENERATED}
    vs = [v["score"] for v in sel.values() if v and v.get("enabled") and v.get("score") is not None]
    A["vastu_mean"], A["vastu_median"] = mean(vs), quant(vs, .5)
    A["vastu_hist"] = collections.Counter(min(int(s // 10) * 10, 90) for s in vs)
    A["band"] = collections.Counter(v.get("band") for v in sel.values() if v and v.get("enabled"))
    ex = fe = 0
    for v in sel.values():
        if v and v.get("enabled"):
            ex += v.get("exact_anchors") or 0
            fe += v.get("anchor_feasible") or 0
    A["anchor_sat"] = pct(ex, fe)
    hard = [c.get("hard_ok") for cs in d.cands.values() for c in cs]
    A["cand_total"], A["cand_hard_ok"] = len(hard), sum(1 for h in hard if h)
    A["hard_rate"] = pct(A["cand_hard_ok"], len(hard), 2)
    ex_ok = ex_n = 0
    for k, r in d.res.items():
        e = r.get("exports")
        if e:
            ex_n += 1
            ex_ok += all(v[0] for v in e.values())
    A["export_rate"], A["export_n"] = pct(ex_ok, ex_n, 2), ex_n
    # anchors on the selected plans
    an = collections.defaultdict(collections.Counter)
    for k in sel:
        for a in d.sel_anchors(k):
            an[a["anchor"]][a["status"]] += 1
    A["anchors"] = an
    # wall-clock
    starts = [dt.datetime.fromisoformat(r["started"]) for r in d.runlog if r.get("started")]
    mt = (d.out / "raw" / "results.jsonl").stat().st_mtime if (d.out / "raw" / "results.jsonl").exists() else None
    A["first_start"] = min(starts).isoformat(sep=" ") if starts else None
    A["last_write"] = dt.datetime.utcfromtimestamp(mt).isoformat(sep=" ", timespec="seconds") if mt else None
    A["unexpected"] = sum(st.get(s, 0) for s in UNEXPECTED)
    return A


def group_stats(d: Data, key) -> list[dict]:
    """Per group: counts and rates. key(case) -> group value (None: left out)."""
    g = collections.defaultdict(list)
    for cid, c in d.reg.items():
        k = key(c)
        if k is not None:
            g[k].append(cid)
    out = []
    for k in sorted(g, key=lambda x: (HT_ORDER.index(x) if x in HT_ORDER else 99, str(x))):
        ids = g[k]
        st = collections.Counter(d.status(i) for i in ids)
        ran = [i for i in ids if i in d.res]
        gen = [i for i in ids if d.status(i) in GENERATED]
        sel = [d.selected(i) for i in gen]
        vs = [v["score"] for v in sel if v and v.get("enabled") and v.get("score") is not None]
        ex = sum((v.get("exact_anchors") or 0) for v in sel if v and v.get("enabled"))
        fe = sum((v.get("anchor_feasible") or 0) for v in sel if v and v.get("enabled"))
        cands = [c for i in gen for c in d.cands.get(i, [])]
        exp = [d.res[i]["exports"] for i in ran if d.res[i].get("exports")]
        lift = [f for i in ran for f in d.features.get(i, []) if f["feature"] == "Lift"]
        park = [f for i in ran for f in d.features.get(i, []) if f["feature"] == "Parking"]
        rt = [d.perf[i]["total_s"] for i in ran if i in d.perf and d.perf[i].get("total_s") is not None]
        out.append({
            "group": k, "registered": len(ids), "completed": len([i for i in ran if d.status(i) != "NOT_APPLICABLE"]),
            "valid": len(gen), "pass": st["PASS"], "partial": st["PARTIAL"], "infeasible": st["EXPECTED_INFEASIBLE"],
            "invalid": st["EXPECTED_INVALID"], "clarify": st["NEEDS_CLARIFICATION"], "fail": st["FAIL"],
            "error": st["ERROR"], "timeout": st["TIMEOUT"], "na": st["NOT_APPLICABLE"], "not_run": st["NOT_RUN"],
            "valid_rate": pct(len(gen), len([i for i in ran if d.status(i) not in ("NOT_APPLICABLE",)])),
            "hard_rate": pct(sum(1 for c in cands if c.get("hard_ok")), len(cands)),
            "vastu": mean(vs), "anchor_rate": pct(ex, fe),
            "lift_rate": pct(sum(1 for f in lift if f["result"] == "PASS"), len(lift)),
            "park_rate": pct(sum(1 for f in park if f["result"] == "PASS"), len(park)),
            "export_rate": pct(sum(1 for e in exp if all(v[0] for v in e.values())), len(exp)),
            "runtime": mean(rt), "p95": quant(rt, .95),
        })
    return out


# ---------------------------------------------------------------------------------------------------------- sheets
def build_workbook(d: Data, A: dict, meta: dict) -> tuple[list[Path], dict]:
    B = Book(d.out / XLSX)
    counts = {}

    # 1 Executive Overview (written first; charts reference its own tables)
    ws = B.wb.create_sheet("Executive Overview")
    ws.column_dimensions["A"].width = 44
    ws.column_dimensions["B"].width = 34
    for L in "CDEFGHIJKLMNOP":
        ws.column_dimensions[L].width = 14
    rows: list[list] = []

    def put(*xs):
        rows.append(list(xs))
        ws.append(list(xs))
    put("AI Floor Plan (Planwright) – complete end-to-end generation campaign")
    put("Every figure on this sheet is counted from raw/*.jsonl by scripts/coverage_report.py.")
    put()
    st = A["status"]
    info = [
        ("Campaign ID", meta["campaign_id"]), ("Repository", meta["repo"]), ("Branch", meta["branch"]),
        ("Commit SHA (engine under test)", meta["sha"]), ("Report generated (UTC)", meta["generated"]),
        ("Campaign started (UTC)", A["first_start"]), ("Last result written (UTC)", A["last_write"]),
        ("Environment", meta["env"]), ("Python version", meta["python"]), ("OS", meta["os"]),
        ("CPU", meta["cpu"]), ("Available RAM (GB, at start)", meta["ram"]),
        ("Generation settings", "LLM_PROVIDER=rules, AUTH_STORE=memory, SQLite in memory, no production service, "
                                "CP-SAT 1 worker fixed seed, 300 s job deadline"),
        ("Total registered cases", A["registered"]), ("Total executed (not N/A, not NOT_RUN)", A["executed"]),
        ("Successful generations (PASS + PARTIAL)", st["PASS"] + st["PARTIAL"]), ("  of which PASS", st["PASS"]),
        ("  of which PARTIAL", st["PARTIAL"]), ("Expected infeasible", st["EXPECTED_INFEASIBLE"]),
        ("Invalid inputs (EXPECTED_INVALID)", st["EXPECTED_INVALID"]), ("Clarification cases", st["NEEDS_CLARIFICATION"]),
        ("Failed cases (FAIL)", st["FAIL"]), ("Timeouts", st["TIMEOUT"]), ("Errors", st["ERROR"]),
        ("Not applicable", st["NOT_APPLICABLE"]), ("Not run", st["NOT_RUN"]),
        ("Completion % (accounted / registered)", A["completion_pct"]),
        ("Outcome matched the expectation", A["as_expected"]),
        ("Dimension registry: plots registered / with ≥1 A1 result", f"{A['plots_registered']} / {A['plots_done']}"),
        ("Worker time, sum of case runtimes (s)", A["cpu_seconds"]),
        ("Average generation time (s, generated cases)", A["gen_mean"]), ("Median generation time (s)", A["gen_median"]),
        ("P95 generation time (s)", A["gen_p95"]), ("Peak worker memory (MB RSS)", A["peak_mb"]),
        ("Mean official Vastu score (selected plan, Vastu on)", A["vastu_mean"]),
        ("Mean anchor satisfaction (exact / feasible anchors, selected plans) %", A["anchor_sat"]),
        ("Candidates checked / passing every hard check", f"{A['cand_total']} / {A['cand_hard_ok']}"),
        ("Hard validation pass rate (candidates) %", A["hard_rate"]),
        ("Export success rate (cases with exports checked) %", A["export_rate"]),
        ("Campaign state", "COMPLETE" if st["NOT_RUN"] == 0 else f"PARTIAL – {st['NOT_RUN']} cases NOT_RUN"),
    ]
    for k, v in info:
        put(k, v)
    put()
    # chart tables
    base = len(rows) + 1
    put("Generation outcome", "Cases")
    t0 = len(rows) + 1
    for s in STATUSES:
        put(s, st[s])
    t1 = len(rows)
    ch = PieChart()
    ch.title = "Generation outcome distribution"
    ch.add_data(Reference(ws, min_col=2, min_row=t0 - 1, max_row=t1), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=t0, max_row=t1))
    ch.height, ch.width = 9, 16
    ch.dataLabels = DataLabelList()
    ch.dataLabels.showPercent = True
    ws.add_chart(ch, "D3")
    put()
    put("Vastu outcome (selected plans)", "Rules met", "Partly met", "Not met", "Not evaluated")
    rc = meta["rule_outcomes"]
    put("All rule outcomes", rc.get("met", 0), rc.get("partly_met", 0), rc.get("not_met", 0), rc.get("not_evaluated", 0))
    vr = len(rows)
    ch = BarChart()
    ch.type, ch.grouping, ch.title = "col", "clustered", "Vastu rule outcomes (selected plans)"
    ch.add_data(Reference(ws, min_col=2, max_col=5, min_row=vr - 1, max_row=vr), titles_from_data=True)
    ch.height, ch.width = 7.5, 16
    ws.add_chart(ch, "D22")
    put()
    put("House type", "Registered", "Valid plans", "Expected infeasible", "Unexpected failures", "Valid-plan rate %",
        "Mean Vastu")
    h0 = len(rows) + 1
    for g in group_stats(d, lambda c: c["house_type"]):
        put(g["group"], g["registered"], g["valid"], g["infeasible"], g["fail"] + g["error"] + g["timeout"],
            g["valid_rate"], g["vastu"])
    h1 = len(rows)
    ch = BarChart()
    ch.type, ch.title = "col", "House types: valid plans / infeasible / unexpected"
    ch.add_data(Reference(ws, min_col=3, max_col=5, min_row=h0 - 1, max_row=h1), titles_from_data=True)
    ch.set_categories(Reference(ws, min_col=1, min_row=h0, max_row=h1))
    ch.height, ch.width = 8, 16
    ws.add_chart(ch, "D38")
    put()
    for title, key, anchor_cell in (
            ("Lift requested", lambda c: {True: "lift on", False: "lift off", None: "lift auto"}[c.get("lift")]
             if c["house_type"] != "apartment" else None, "D55"),
            ("Parking", lambda c: ("parking required" if c.get("parking_required") else "parking optional")
             if c.get("parking") else "no parking", "D72"),
            ("Storeys", lambda c: c.get("storey_label") if c["house_type"] != "apartment" else None, "D89")):
        put(title, "Registered", "Valid plans", "Valid-plan rate %", "Mean Vastu", "Anchor exact %")
        a0 = len(rows) + 1
        for g in group_stats(d, key):
            put(g["group"], g["registered"], g["valid"], g["valid_rate"], g["vastu"], g["anchor_rate"])
        a1 = len(rows)
        ch = BarChart()
        ch.type, ch.title = "col", f"{title}: valid-plan rate, mean Vastu, anchor exact %"
        ch.add_data(Reference(ws, min_col=4, max_col=6, min_row=a0 - 1, max_row=a1), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=a0, max_row=a1))
        ch.height, ch.width = 8, 16
        ws.add_chart(ch, anchor_cell)
        put()
    put("Failure root cause (unexpected failures)", "Cases")
    f0 = len(rows) + 1
    cats = collections.Counter((d.inv.get(k) or {}).get("root_cause") or r.get("failure_category") or "unclassified"
                               for k, r in d.res.items() if r["status"] in UNEXPECTED)
    for k, v in cats.most_common():
        put(k, v)
    f1 = len(rows)
    if f1 >= f0:
        ch = BarChart()
        ch.type, ch.title = "bar", "Failure root-cause distribution"
        ch.add_data(Reference(ws, min_col=2, min_row=f0 - 1, max_row=f1), titles_from_data=True)
        ch.set_categories(Reference(ws, min_col=1, min_row=f0, max_row=f1))
        ch.height, ch.width = 8, 16
        ws.add_chart(ch, "D106")
    put()
    put("Plot-size success heatmap (valid-plan rate %, A1 + A2 cases)", *[f"D {lo}-{lo + 9}" for lo in range(20, 61, 10)])
    p0 = len(rows) + 1
    for wlo in range(20, 81, 10):
        vals = []
        for dlo in range(20, 61, 10):
            ids = [k for k, c in d.reg.items() if c["tier"] in ("A1", "A2") and wlo <= c["width"] < wlo + 10
                   and dlo <= c["depth"] < dlo + 10]
            ran = [k for k in ids if k in d.res]
            vals.append(pct(sum(1 for k in ran if d.status(k) in GENERATED), len(ran)) if ran else "NOT RUN")
        put(f"W {wlo}-{wlo + 9}", *vals)
    p1 = len(rows)
    ws.conditional_formatting.add(f"B{p0}:F{p1}", ColorScaleRule(start_type="num", start_value=0, start_color="F8696B",
                                                                  mid_type="num", mid_value=50, mid_color="FFEB84",
                                                                  end_type="num", end_value=100, end_color="63BE7B"))
    ws.conditional_formatting.add(f"B{p0}:F{p1}", CellIsRule(operator="equal", formula=['"NOT RUN"'],
                                                              fill=PatternFill("solid", fgColor="BFBFBF")))
    counts["Executive Overview"] = len(rows)

    # 2 Complete Test Case Register
    H2 = ["Test case ID", "Tier", "Suite", "Plot ID", "Plot width (ft)", "Plot depth (ft)", "Plot area (sq ft)", "Unit",
          "House type", "House type display name", "Storey count", "Storey label", "Floor configuration",
          "Number of flats (per floor)", "Number of units", "House A configuration", "House B configuration",
          "Lift requested", "Lift actually generated (lift rooms)", "Parking enabled", "Parking required",
          "Parking actually generated (rooms)", "Basement enabled", "Basement level", "Basement use", "Stair type",
          "Road facing", "Road sides", "Side entrance", "Setbacks known", "Setback ID", "Front setback (ft)",
          "Rear setback (ft)", "Left setback (ft)", "Right setback (ft)", "Vastu enabled", "Vastu profile",
          "Vastu strength", "Vastu focus", "Room program", "Room count", "Bedrooms", "Master bedrooms", "Kitchens",
          "Bathrooms", "Attached bathrooms", "Pooja rooms", "Studies", "Utility rooms", "Stores", "Required features",
          "Capacity ratio (min areas / footprint)", "Expected outcome", "Expected because", "Accepted outcomes",
          "Actual outcome", "Matched expectation", "Generation success", "Candidate count", "Selected candidate ID",
          "Runtime (s)", "Solver status", "Validation status", "Export status", "Failure category", "Failure reason",
          "Partial reasons", "Floors generated", "Units generated", "Runs of this case", "Reproduction reference", "Notes"]

    def reg_rows():
        for cid in sorted(d.reg, key=lambda k: (d.reg[k]["tier"], k)):
            c = d.reg[cid]
            r = d.res.get(cid, {})
            rc = c.get("room_counts") or {}
            sb = dict(zip(("front", "rear", "left", "right"), c.get("setbacks") or ()))
            feats = [x for x, on in (("lift", c.get("lift")), ("parking", c.get("parking")),
                                      ("parking required", c.get("parking_required")), ("basement", c.get("basement")),
                                      ("vastu", c.get("vastu_enabled")), ("side entrance", c.get("side_entrance")))
                     if on]
            ex = r.get("exports")
            exs = None if not ex else ("PASS" if all(v[0] for v in ex.values()) else
                                       "FAIL: " + ",".join(k for k, v in ex.items() if not v[0]))
            yield [cid, c["tier"], c["suite"], c["plot_id"], c["width"], c["depth"], c["plot_area"], c["unit"],
                   c["house_type"], c["house_type_label"], c.get("storeys"), c.get("storey_label"), c.get("floor_config"),
                   c.get("units_per_floor"), c.get("units"), j(c.get("house_a")), j(c.get("house_b")),
                   j(c.get("lift")), r.get("lift_generated"), yn(c.get("parking")), yn(c.get("parking_required")),
                   r.get("parking_generated"), yn(c.get("basement")), c.get("basement_level"), c.get("basement_use"),
                   c.get("stair_type"), c.get("facing"), j(c.get("road_sides")), j(c.get("side_entrance")),
                   yn(c.get("setbacks_known")), c.get("setbacks_id"), sb.get("front"), sb.get("rear"), sb.get("left"),
                   sb.get("right"), yn(c.get("vastu_enabled")), c.get("vastu_profile"), c.get("vastu_strength"),
                   j(c.get("vastu_focus")), c.get("room_program"), rc.get("rooms"), rc.get("bedroom"), rc.get("masters"),
                   rc.get("kitchen"), rc.get("bathroom"), rc.get("attached"), rc.get("pooja"), rc.get("study"),
                   rc.get("utility"), rc.get("store"), ", ".join(feats), c.get("capacity_ratio"), c["expected"],
                   c.get("expected_reason"), j(c.get("accept")), d.status(cid),
                   None if not r else yn(r.get("as_expected")),
                   None if not r else yn(r["status"] in GENERATED), r.get("candidates"), r.get("selected_candidate"),
                   r.get("runtime_s"), (r.get("solver") or {}).get("solver_status"), r.get("validation_status"), exs,
                   r.get("failure_category"), (r.get("failure_reason") or "")[:500] or None,
                   j(r.get("partial_reasons")), j(r.get("floors_generated")), j(r.get("units_generated")),
                   d.runs.get(cid, 0), f"python -m scripts.full_coverage_matrix --case-id {cid}", c.get("notes") or None]
    counts["Test Case Register"] = B.sheet("Test Case Register", H2, reg_rows(), status_col="Actual outcome",
                                           widths={"Test case ID": 60, "Failure reason": 60, "Expected because": 40,
                                                   "Reproduction reference": 50})

    # 3 Generation Results (one row per candidate)
    H3 = ["Test case ID", "House type", "Plot ID", "Candidate ID", "Candidate rank", "Candidate family", "Candidate label",
          "Group", "Mirrored", "Total score", "Area fit", "Functional score", "Preference score", "Vastu component",
          "Circulation quality", "Privacy quality", "Daylight", "Penalty", "Validation result",
          "Validation findings (counts)", "Validator fail codes", "Room count", "Floor count", "Room identities",
          "Required rooms preserved", "Geometry valid", "Hard validation", "Official Vastu score", "Strict Vastu breaks",
          "Anchor violations", "Generation duration (s)", "Selection status"]

    def cand_rows():
        for cid in sorted(d.cands):
            c = d.reg.get(cid, {})
            gs = (d.perf.get(cid) or {}).get("generation_s")
            for x in sorted(d.cands[cid], key=lambda x: x.get("rank") or 99):
                yield [cid, c.get("house_type"), c.get("plot_id"), x["candidate_id"], x.get("rank"), x.get("family"),
                       x.get("label"), x.get("group"), yn(x.get("mirrored")), x.get("total"), x.get("area_fit"),
                       x.get("functional"), x.get("preference"), x.get("vastu_component"), x.get("circulation"),
                       x.get("privacy"), x.get("daylight"), x.get("penalty"),
                       "PASS" if x.get("validation_valid") else "FAIL", j(x.get("findings")), j(x.get("fail_codes")),
                       x.get("rooms"), x.get("floors"), (x.get("room_ids") or "")[:1500], yn(x.get("required_ok")),
                       yn(x.get("geometry_ok")), "PASS" if x.get("hard_ok") else "FAIL", x.get("vastu_score"),
                       x.get("strict_violations"), x.get("anchor_violations"), gs,
                       "selected" if x.get("selected") else "alternative"]
    counts["Generation Results"] = B.sheet("Generation Results", H3, cand_rows(), scales=("Total score",),
                                           widths={"Test case ID": 60, "Room identities": 60})

    # 4 Vastu Overview
    H4 = ["Test case ID", "House type", "Plot ID", "Facing", "Candidate ID", "Rank", "Selected", "Unit", "Floor",
          "Vastu profile", "Profile version", "Vastu strength", "Official Vastu score", "Score recomputed",
          "Score consistent", "Diagnostic grade (A≥85 B≥70 C≥55 D)", "Total rules", "Met", "Partially met", "Not met",
          "Not evaluated", "Exact anchors", "Compromised anchors", "Missed anchors", "Infeasible anchors",
          "Feasible anchors", "Total anchor violations", "Anchor deviation cost", "Anchor label",
          "Strict placements broken", "Rules touching avoid zones", "Conflicts", "Vastu frames", "Overall Vastu status"]

    def vov_rows():
        for cid in sorted(d.vov):
            c = d.reg.get(cid, {})
            sel = d.res[cid].get("selected_candidate")
            for v in sorted(d.vov[cid], key=lambda x: x.get("rank") or 99):
                if not v.get("enabled"):
                    continue
                yield [cid, c.get("house_type"), c.get("plot_id"), c.get("facing"), v["candidate_id"], v.get("rank"),
                       yn(v["candidate_id"] == sel), "all homes (per-home frames)" if (v.get("frames") or 1) > 1 else "building",
                       "all", v.get("profile"), v.get("profile_version"), v.get("strength"), v.get("score"),
                       v.get("score_recomputed"), yn(v.get("score_consistent")), v.get("band"), v.get("rules"),
                       v.get("met"), v.get("partly_met"), v.get("not_met"), v.get("not_evaluated"),
                       v.get("exact_anchors"), v.get("compromise_anchors"), v.get("missed_anchors"),
                       v.get("infeasible_anchors"), v.get("anchor_feasible"), v.get("anchor_violations"),
                       v.get("deviation_cost"), v.get("anchor_label"), v.get("strict_violations"), v.get("avoid_rules"),
                       v.get("conflicts"), v.get("frames"), v.get("status")]
    counts["Vastu Overview"] = B.sheet("Vastu Overview", H4, vov_rows(), scales=("Official Vastu score",),
                                       widths={"Test case ID": 60})

    # 5 Vastu Rule Details
    H5 = ["Test case ID", "Candidate ID", "Rank", "Rule ID", "Rule title", "Room name", "Room ID", "Room type", "Floor",
          "Dwelling", "Expected preferred zones", "Acceptable zones", "Avoid zones", "Actual zone", "Outcome", "Credit",
          "Weight", "Share % (preferred)", "Acceptable overlap %", "Avoid overlap %", "Avoid zones touched", "Conflict",
          "Explanation", "Why not met", "Recommended correction"]
    rule_out = collections.Counter()

    def rule_rows():
        for x in d.sel_rules():
            if x["candidate_id"] == d.res[x["case_id"]].get("selected_candidate"):
                rule_out[x.get("outcome")] += 1
            rid = x.get("rule_id") or ""
            yield [x["case_id"], x["candidate_id"], x.get("rank"), rid, x.get("title"), x.get("room_name"),
                   x.get("room_ids"), x.get("room_type") or rid.replace("V-", "").lower(), x.get("floor"),
                   x.get("dwelling"), x.get("preferred"), x.get("acceptable"), x.get("avoid"), x.get("actual_zone"),
                   x.get("outcome"), x.get("credit"), x.get("weight"), x.get("share_pct"), x.get("acceptable_pct"),
                   x.get("avoid_pct"), x.get("avoid_hit"), j(x.get("conflict")), (x.get("explanation") or "")[:1000],
                   x.get("why_not"), x.get("correction")]
    counts["Vastu Rule Details"] = B.sheet("Vastu Rule Details", H5, rule_rows(), widths={"Test case ID": 60,
                                                                                            "Explanation": 80})
    meta["rule_outcomes"] = dict(rule_out)

    # 6 Critical Anchor Analysis
    H6 = ["Test case ID", "House type", "Plot ID", "Facing", "Candidate ID", "Selected", "Anchor", "Unit", "Floor",
          "Target zone", "Actual zone", "Target share %", "Secondary share %", "Avoid share %", "Exact status", "Exact",
          "Feasibility", "Reason", "Road accessibility", "Pada", "Good pada", "Boundary side", "Scope",
          "Required share %", "Capacity share %", "General rule status"]

    def anchor_rows():
        for cid in sorted(d.anchors):
            c = d.reg.get(cid, {})
            sel = d.res[cid].get("selected_candidate")
            for a in d.anchors[cid]:
                yield [cid, c.get("house_type"), c.get("plot_id"), c.get("facing"), a["candidate_id"],
                       yn(a["candidate_id"] == sel), a.get("anchor"), a.get("unit"), a.get("floor"), a.get("target_zone"),
                       a.get("actual_zone"), a.get("target_share_pct"), a.get("secondary_share_pct"),
                       a.get("avoid_share_pct"), a.get("status"), yn(a.get("exact")),
                       "feasible" if a.get("feasible") else "infeasible", (a.get("reason") or "")[:800],
                       yn(a.get("road_accessible")), a.get("pada"), yn(a.get("good_pada")), a.get("boundary_side"),
                       a.get("scope"), a.get("required_share_pct"), a.get("capacity_share_pct"),
                       a.get("general_rule_status")]
    counts["Critical Anchor Analysis"] = B.sheet("Critical Anchor Analysis", H6, anchor_rows(), status_col=None,
                                                 widths={"Test case ID": 60, "Reason": 80})

    # 7 Building Features
    H7 = ["Test case ID", "House type", "Storeys", "Feature", "Requested state", "Actual state", "Expected state",
          "Validation result", "Geometry check", "Functional check", "Vastu impact", "Explanation"]

    def feat_rows():
        for cid in sorted(d.features):
            c = d.reg.get(cid, {})
            for f in d.features[cid]:
                yield [cid, c.get("house_type"), c.get("storey_label"), f.get("feature"), j(f.get("requested")),
                       j(f.get("actual")), j(f.get("expected")), f.get("result"), j(f.get("geometry_check")),
                       j(f.get("functional_check")), j(f.get("vastu_impact")), (f.get("explanation") or "")[:800]]
    counts["Building Features"] = B.sheet("Building Features", H7, feat_rows(), status_col="Validation result",
                                          widths={"Test case ID": 60, "Explanation": 70})

    # 8 Failure Investigation
    H8 = ["Test case ID", "Plot dimensions", "House type", "Floor configuration", "Lift", "Parking", "Vastu settings",
          "Original status", "Failure category (runner)", "Error code", "Error message", "Validation findings",
          "Solver state", "Candidate count", "Last successful stage", "Reproduction command", "Re-run alone",
          "Reproducible", "Wider search (4x trees)", "Free placement", "Root cause", "Evidence", "Proposed correction",
          "Fix status", "Regression test ID"]

    def fail_rows():
        for cid, r in sorted(d.res.items()):
            if r["status"] not in UNEXPECTED and (r.get("as_expected", True) or r["status"] in ("NOT_APPLICABLE",)):
                continue
            c = d.reg.get(cid, {})
            ev = d.inv.get(cid) or {}
            iso = ev.get("isolation") or {}
            fix = meta["fixes"].get(cid) or meta["fixes"].get(ev.get("root_cause") or "") or {}
            yield [cid, f"{c.get('width')} x {c.get('depth')} ft", c.get("house_type"), c.get("storey_label"),
                   j(c.get("lift")), "required" if c.get("parking_required") else yn(c.get("parking")),
                   f"{c.get('vastu_profile')}/{c.get('vastu_strength')}" if c.get("vastu_enabled") else "off",
                   r["status"], r.get("failure_category"),
                   ((r.get("infeasibility") or {}).get("code") if isinstance(r.get("infeasibility"), dict) else None),
                   (r.get("failure_reason") or "")[:800], j(r.get("req_findings")), j(r.get("solver")),
                   r.get("candidates"), r.get("stage"), f"python -m scripts.full_coverage_matrix --case-id {cid}",
                   iso.get("status"), yn(ev.get("reproducible")) if ev else None, j(ev.get("wide")), j(ev.get("free")),
                   ev.get("root_cause") or "not yet investigated", ev.get("evidence_summary"),
                   ev.get("proposed_correction"), fix.get("status", "open"), fix.get("test")]
    counts["Failure Investigation"] = B.sheet("Failure Investigation", H8, fail_rows(), status_col="Original status",
                                              widths={"Test case ID": 60, "Error message": 70, "Evidence": 70})

    # 9 Performance (+ grouped percentiles)
    H9 = ["Case ID", "Tier", "Plot dimensions", "Plot area (sq ft)", "House type", "Floor count", "Candidate count",
          "Requirements (s)", "Search + solver (s)", "Narrow fallback (s)", "Validation / checks (s)",
          "Vastu evaluation (s)", "Export (s)", "Total runtime (s)", "Solver time inside search (s)", "Layout trees",
          "Peak memory (MB RSS)", "Memory growth (MB)", "Timeout status", "Worker count", "Performance category"]
    workers_by_time = max((r.get("workers") or 1 for r in d.runlog), default=1)

    def perf_rows():
        for cid in sorted(d.perf):
            p, c, r = d.perf[cid], d.reg.get(cid, {}), d.res.get(cid, {})
            t = p.get("total_s") or 0
            cat = "timeout" if r.get("status") == "TIMEOUT" else ("fast <5 s" if t < 5 else "normal 5-30 s" if t < 30
                                                                 else "slow 30-120 s" if t < 120 else "very slow >120 s")
            yield [cid, c.get("tier"), f"{c.get('width')} x {c.get('depth')}", c.get("plot_area"), c.get("house_type"),
                   c.get("storeys"), r.get("candidates"), p.get("requirements_s"), p.get("generation_s"),
                   p.get("narrow_s"), p.get("checks_s"), p.get("vastu_s"), p.get("export_s"), p.get("total_s"),
                   (r.get("solver") or {}).get("solver_seconds"), (r.get("solver") or {}).get("trees"),
                   p.get("rss_peak_mb"), p.get("mem_growth_mb"), "TIMEOUT" if r.get("status") == "TIMEOUT" else "ok",
                   workers_by_time, cat]
    counts["Performance"] = B.sheet("Performance", H9, perf_rows(), widths={"Case ID": 60})
    Hg = ["Group (house type / storeys)", "Cases", "Mean (s)", "P50 (s)", "P90 (s)", "P95 (s)", "Max (s)",
          "Mean generation (s)", "Mean export (s)", "Peak memory (MB)"]
    g = collections.defaultdict(list)
    for cid, p in d.perf.items():
        c = d.reg.get(cid, {})
        g[(c.get("house_type"), c.get("storey_label") if c.get("house_type") != "apartment" else f"{c.get('storeys')} storeys")].append(p)

    def grp_rows():
        for k in sorted(g, key=lambda x: (HT_ORDER.index(x[0]) if x[0] in HT_ORDER else 99, str(x[1]))):
            ps = g[k]
            tt = [p.get("total_s") for p in ps]
            yield [f"{k[0]} / {k[1]}", len(ps), mean(tt), quant(tt, .5) if len(ps) >= 5 else None,
                   quant(tt, .9) if len(ps) >= 10 else None, quant(tt, .95) if len(ps) >= 20 else None,
                   max((x for x in tt if x is not None), default=None), mean([p.get("generation_s") for p in ps]),
                   mean([p.get("export_s") for p in ps]), max((p.get("rss_peak_mb") or 0 for p in ps), default=None)]
    counts["Performance by group"] = B.sheet("Performance by group", Hg, grp_rows(), table=True,
                                             notes="P50 needs ≥5 samples, P90 ≥10, P95 ≥20 (blank otherwise).",
                                             widths={"Group (house type / storeys)": 34})

    # 10 House Type Summary
    H10 = ["House type", "Registered cases", "Completed cases", "Valid plans", "PASS", "PARTIAL", "Expected infeasible",
           "Expected invalid", "Needs clarification", "Unexpected failures (FAIL)", "Errors", "Timeouts",
           "Not applicable", "Not run", "Valid-plan rate %", "Validation pass rate % (candidates)",
           "Average Vastu score", "Exact anchor rate %", "Lift success rate %", "Parking success rate %",
           "Export success rate %", "Average runtime (s)", "P95 runtime (s)"]
    hrows = [[x["group"], x["registered"], x["completed"], x["valid"], x["pass"], x["partial"], x["infeasible"],
              x["invalid"], x["clarify"], x["fail"], x["error"], x["timeout"], x["na"], x["not_run"], x["valid_rate"],
              x["hard_rate"], x["vastu"], x["anchor_rate"], x["lift_rate"], x["park_rate"], x["export_rate"],
              x["runtime"], x["p95"]] for x in group_stats(d, lambda c: c["house_type"])]
    meta["house_rows"] = hrows
    counts["House Type Summary"] = B.sheet("House Type Summary", H10, hrows, table=True,
                                           scales=("Valid-plan rate %", "Average Vastu score", "Exact anchor rate %"),
                                           pcts=("Valid-plan rate %", "Exact anchor rate %"))

    # 11 Plot Dimension Heatmap: five blocks, every plot; missing = NOT RUN (never 0)
    hm = B.wb.create_sheet("Plot Dimension Heatmap")
    hm.freeze_panes = "B4"
    hm.column_dimensions["A"].width = 16
    per_plot = collections.defaultdict(list)
    for k, c in d.reg.items():
        if c["tier"] in ("A1", "A2", "B", "D") and c["unit"] == "ft" and not c.get("setbacks_known"):
            per_plot[(c["width"], c["depth"])].append(k)
    metrics = [
        ("Generation success % (PASS+PARTIAL among executed, excl. invalid/clarify/N-A)", "gen"),
        ("Valid-plan rate % (every hard check passed; among cases that returned a plan)", "valid"),
        ("Mean official Vastu score (selected plans)", "vastu"),
        ("Anchor success % (exact / feasible anchors, selected plans)", "anchor"),
        ("Failure rate % (FAIL+ERROR+TIMEOUT among executed)", "fail")]

    def plot_metric(ids, m):
        ran = [k for k in ids if k in d.res and d.status(k) not in ("NOT_APPLICABLE", "EXPECTED_INVALID",
                                                                    "NEEDS_CLARIFICATION")]
        if not ran:
            return "NOT RUN"
        if m == "gen":
            return pct(sum(1 for k in ran if d.status(k) in GENERATED), len(ran))
        if m == "fail":
            return pct(sum(1 for k in ran if d.status(k) in UNEXPECTED), len(ran))
        withplan = [k for k in ran if (d.res[k].get("candidates") or 0) > 0]
        if m == "valid":
            return pct(sum(1 for k in withplan if d.status(k) in GENERATED), len(withplan)) if withplan else "NO PLAN"
        sel = [d.selected(k) for k in ran if d.status(k) in GENERATED]
        sel = [v for v in sel if v and v.get("enabled")]
        if not sel:
            return "NO PLAN"
        if m == "vastu":
            return mean([v.get("score") for v in sel])
        fe = sum(v.get("anchor_feasible") or 0 for v in sel)
        return pct(sum(v.get("exact_anchors") or 0 for v in sel), fe) if fe else "NO FEASIBLE"
    hm.append(["Rows: plot width (frontage) 20–80 ft. Columns: plot depth 20–60 ft. Each cell aggregates every "
               "registered case on that exact plot (A1: 4 facings, A2: one stratified configuration, plus B/D cases "
               "on the plot). 'NOT RUN' = no executed case yet (never shown as 0); 'NO PLAN' = cases ran but none "
               "returned a plan."])
    hm.append([])
    r_at = 3
    for title, m in metrics:
        hm.append([title])
        hm.append(["W \\ D (ft)", *range(20, 61)])
        top = r_at + 2
        for w in range(20, 81):
            hm.append([w, *[plot_metric(per_plot.get((w, dd), []), m) for dd in range(20, 61)]])
        bottom = top + 60
        rng = f"B{top}:AP{bottom}"
        if m == "fail":
            hm.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=0, start_color="63BE7B",
                                                              end_type="num", end_value=100, end_color="F8696B"))
        else:
            hm.conditional_formatting.add(rng, ColorScaleRule(start_type="num", start_value=0, start_color="F8696B",
                                                              mid_type="num", mid_value=50, mid_color="FFEB84",
                                                              end_type="num", end_value=100, end_color="63BE7B"))
        for txt in ("NOT RUN", "NO PLAN", "NO FEASIBLE"):
            hm.conditional_formatting.add(rng, CellIsRule(operator="equal", formula=[f'"{txt}"'],
                                                          fill=PatternFill("solid", fgColor="BFBFBF")))
        hm.append([])
        r_at = bottom + 2
    counts["Plot Dimension Heatmap"] = 5 * 61

    # 12 Skipped and Inapplicable
    H12 = ["Test case ID", "Tier", "House type", "Plot ID", "State", "Exact reason", "Next action"]

    def skip_rows():
        for cid in sorted(d.reg):
            s = d.status(cid)
            c = d.reg[cid]
            if s == "NOT_APPLICABLE":
                yield [cid, c["tier"], c["house_type"], c["plot_id"], "NOT_APPLICABLE",
                       (d.res[cid].get("failure_reason") or c.get("expected_reason")), "none: the domain rules exclude it"]
            elif s == "NOT_RUN":
                yield [cid, c["tier"], c["house_type"], c["plot_id"], "NOT_RUN",
                       "registered; the campaign's time budget ended before it ran",
                       f"python -m scripts.full_coverage_matrix --resume (or --case-id {cid})"]
            elif s in ("TIMEOUT",):
                yield [cid, c["tier"], c["house_type"], c["plot_id"], "TIMEOUT (deferred evidence)",
                       d.res[cid].get("failure_reason"), "see Failure Investigation"]
    counts["Skipped and Inapplicable"] = B.sheet("Skipped and Inapplicable", H12, skip_rows(), status_col="State",
                                                 widths={"Test case ID": 60, "Exact reason": 80, "Next action": 60})

    # extra: API / E2E / probes
    Hapi = ["Check", "Result", "Detail", "Seconds"]
    counts["API and Persistence"] = B.sheet("API and Persistence", Hapi,
                                            ([a.get("check") or a.get("name"), "PASS" if a.get("ok") else "FAIL", (a.get("detail") or "")[:800],
                                              a.get("seconds")] for a in d.api), status_col="Result", table=bool(d.api),
                                            widths={"Check": 50, "Detail": 90})
    He = ["Run", "Spec / journey", "Viewport / project", "Result", "Duration (s)", "Note"]
    counts["Frontend E2E"] = B.sheet("Frontend E2E", He, ([t.get("run"), t.get("title"), t.get("project"), t.get("status"),
                                                           t.get("seconds"), t.get("note")]
                                                          for t in (d.e2e or {}).get("tests", [])),
                                     status_col="Result", widths={"Spec / journey": 70, "Note": 70},
                                     notes=(d.e2e or {}).get("summary", "Frontend E2E results not recorded"))
    Hp = ["Test case ID", "Plot", "Facing", "Profile", "Selected plan: exact anchors", "Selected statuses",
          "Max exact among 4 shown", "Max exact among 30 kept", "Max exact, 4x search, 30 kept",
          "Arrangement search: max exact", "Arrangements generated / passing / solved", "Arrangement search complete",
          "Classification (A–H)", "Seconds"]
    counts["Vastu Probe Evidence"] = B.sheet("Vastu Probe Evidence", Hp, (
        [p["case_id"], f"{p['width']} x {p['depth']}", p["facing"], p.get("profile"),
         (p.get("selected") or {}).get("exact"), j((p.get("selected") or {}).get("status")),
         max((x["exact"] for x in p.get("shown") or []), default=None), (p.get("pool") or {}).get("max_exact"),
         (p.get("wide") or {}).get("max_exact"), (p.get("arrange") or {}).get("max_exact"),
         f"{(p.get('arrange') or {}).get('arrangements')} / {(p.get('arrange') or {}).get('structurally_ok')} / "
         f"{(p.get('arrange') or {}).get('solved')}" if p.get("arrange") else "not supported (not one home)",
         yn((p.get("arrange") or {}).get("complete")), p.get("classification"), p.get("seconds")]
        for p in d.probes), widths={"Test case ID": 60, "Selected statuses": 60})

    # DATA_DICTIONARY
    DD = [
        ("Status", "PASS", "Expected generation succeeded; every hard check passed on every option; no shortfall."),
        ("Status", "PARTIAL", "A valid plan (every hard check passed) but a non-mandatory target was missed: optional room "
                              "dropped, optional parking absent, a feasible Vastu anchor not exact, a strict Vastu "
                              "placement broken, or the narrow-plot free-placement fallback used."),
        ("Status", "FAIL", "Unexpected behaviour: a returned option failed a hard check, or the outcome contradicts the "
                           "expectation (e.g. no plan where a plan was clearly expected, a plan for a brief that must be "
                           "rejected)."),
        ("Status", "EXPECTED_INFEASIBLE", "No plan; the engine explained why (NO_FEASIBLE_LAYOUT with a report) and the "
                                          "expectation model allows infeasibility (capacity estimate or borderline)."),
        ("Status", "EXPECTED_INVALID", "Requirements rejected by validate_requirements (status invalid), as expected."),
        ("Status", "NEEDS_CLARIFICATION", "Requirements stopped with questions (missing / contradictory input)."),
        ("Status", "TIMEOUT", "No result inside the job deadline (300 s) plus a 150 s grace; the worker was stopped."),
        ("Status", "ERROR", "Unhandled exception or a worker crash."),
        ("Status", "NOT_APPLICABLE", "The domain rules exclude this exact combination (reason recorded)."),
        ("Status", "NOT_RUN", "Registered but not executed in the campaign's time budget."),
        ("Expectation", "capacity ratio", "Sum of catalog minimum room areas / 0.86 (walls+circulation) / footprint "
                                          "area. >1.0: infeasible expected; ≤0.60 with a short side ≥7 m: PASS "
                                          "expected; otherwise borderline (any clean outcome accepted)."),
        ("Score", "Official Vastu score", "VastuReport.score from app/rules/vastu.py for the active profile (0-100). "
                                          "Never replaced by a diagnostic."),
        ("Score", "Score recomputed", "evaluate_vastu re-run on the stored plan (consistency check)."),
        ("Score", "Diagnostic grade", "Campaign band, not the engine's: A ≥85, B ≥70, C ≥55, D below."),
        ("Score", "Total / area fit / functional / circulation / privacy", "Candidate.score components (app/scoring)."),
        ("Anchor", "exact / compromise / not_met / infeasible / not_evaluated",
         "AnchorReport statuses from app/rules/anchors.py; infeasible anchors are excluded from 'feasible anchors'."),
        ("Anchor", "Anchor satisfaction %", "exact anchors / feasible anchors over selected plans."),
        ("Anchor", "Deviation cost", "Profile's anchor deviation cost (0 = all exact)."),
        ("Anchor", "Pada", "Entrance pada 1-8 on its side; a good pada is not an exact NE match."),
        ("Rule", "Outcome", "met / partly_met / not_met / not_evaluated from VastuOutcome."),
        ("Rule", "Share % / Acceptable % / Avoid %", "Room-area share in preferred / acceptable / avoid zones."),
        ("Check", "Hard checks", "validator, floor_count, floor_levels, floor_names, room_ids_unique, required_rooms, "
                                 "master_present, attached_baths, stair_alignment, lift_requested, lift_absent, "
                                 "lift_alignment, parking_required, parking_bay (2.4 x 4.8 m clear), main_door, "
                                 "main_door_road_side, openings_refs, geometry_overlap, geometry_in_footprint, "
                                 "access_graph, basement_level, car_lift_alignment, twin_units, party_wall, "
                                 "unit_identity, json_roundtrip, no_unwanted_parking"),
        ("Check", "Soft checks", "lift_door, lift_size (≥1.4 m clear), parking_road_access, gate_road_side, "
                                 "windows_habitable, walls_in_plot, wall_thickness, party_wall_openings, apartment_flats"),
        ("Export", "Export status", "SVG per floor (XML parses), PDF (header/EOF/pages), DXF (ezdxf recover audit), "
                                    "Candidate JSON round trip."),
        ("Units", "Dimensions", "Plot width/depth/setbacks in ft as entered; geometry internally mm; times in seconds; "
                                "memory MB RSS of the worker process."),
        ("Probe", "Classification A–H", "A impossible; B possible not discovered; C discovered, rejected by the solver; "
                                        "D found, discarded by early stop / pruning; E retained, not selected; "
                                        "F measurement issue; G false infeasibility; H genuine conflict."),
        ("Re-runs", "attempt", "A case re-run is reported by its last run; 'Runs of this case' counts them."),
    ]
    B.sheet("DATA_DICTIONARY", ["Area", "Term", "Definition"], DD, table=True,
            widths={"Area": 14, "Term": 40, "Definition": 120})
    if B.partitions:
        B.sheet("Partitions", ["Sheet", "Companion workbook part", "Continued as sheet"],
                [[n, f"{XLSX[:-5]}_part{p + 1}.xlsx", s] for n, p, s in B.partitions], table=True)
    paths = B.save()
    return paths, counts


# ----------------------------------------------------------------------------------------------------- markdown
def md_table(headers, rows):
    out = ["| " + " | ".join(headers) + " |", "|" + "|".join("---" for _ in headers) + "|"]
    for r in rows:
        out.append("| " + " | ".join("" if v is None else str(v) for v in r) + " |")
    return "\n".join(out)


def vastu_tables(d: Data) -> dict:
    """The computed facts the Vastu report quotes."""
    T: dict = {}
    gen = [k for k in d.res if d.status(k) in GENERATED and k in d.reg]
    rows = []
    for k in gen:
        v = d.selected(k)
        if not v or not v.get("enabled"):
            continue
        c = d.reg[k]
        an = {a["anchor"]: a for a in d.sel_anchors(k)}
        rows.append((k, c, v, an))
    T["n"] = len(rows)

    def rate(sub, anchor, what="exact"):
        n = ex = inf = 0
        for _, _, _, an in sub:
            a = an.get(anchor)
            if not a:
                continue
            n += 1
            if a["status"] == "infeasible":
                inf += 1
            elif a["status"] == "exact":
                ex += 1
        return n, ex, inf, pct(ex, n - inf)

    for anchor in ("main_entrance", "kitchen", "master_bedroom"):
        T[anchor] = rate(rows, anchor)
        T[anchor + "_status"] = collections.Counter((an.get(anchor) or {}).get("status") for _, _, _, an in rows
                                                    if anchor in an)
    T["by_facing"] = []
    for f in ("north", "east", "south", "west"):
        sub = [x for x in rows if x[1]["facing"] == f]
        T["by_facing"].append([f, len(sub), mean([x[2]["score"] for x in sub]),
                               *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")],
                               pct(sum(1 for x in sub if (x[3].get("main_entrance") or {}).get("status") == "infeasible"),
                                   len(sub))])
    T["by_ht"] = []
    for h in HT_ORDER:
        sub = [x for x in rows if x[1]["house_type"] == h]
        if sub:
            T["by_ht"].append([h, len(sub), mean([x[2]["score"] for x in sub]),
                               *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")],
                               mean([x[2].get("strict_violations") for x in sub])])
    T["by_profile"] = []
    for p in sorted({x[2]["profile"] for x in rows}):
        for s in ("low", "balanced", "high"):
            sub = [x for x in rows if x[2]["profile"] == p and x[2]["strength"] == s]
            if sub:
                T["by_profile"].append([p, s, len(sub), mean([x[2]["score"] for x in sub]),
                                        *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")]])
    # plot size bands (A1/A2 only: one program family)
    T["by_w"], T["by_d"] = [], []
    for lo in range(20, 81, 10):
        sub = [x for x in rows if x[1]["tier"] in ("A1", "A2") and lo <= x[1]["width"] < lo + 10]
        if sub:
            T["by_w"].append([f"{lo}-{min(lo + 9, 80)}", len(sub), mean([x[2]["score"] for x in sub]),
                              *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")]])
    for lo in range(20, 61, 10):
        sub = [x for x in rows if x[1]["tier"] in ("A1", "A2") and lo <= x[1]["depth"] < lo + 10]
        if sub:
            T["by_d"].append([f"{lo}-{min(lo + 9, 60)}", len(sub), mean([x[2]["score"] for x in sub]),
                              *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")]])
    # A1 feasibility of a plan by plot (the dimension sweep)
    a1 = [k for k, c in d.reg.items() if c["tier"] == "A1"]
    a1r = [k for k in a1 if k in d.res]
    T["a1"] = (len(a1), len(a1r), sum(1 for k in a1r if d.status(k) in GENERATED),
               sum(1 for k in a1r if d.status(k) == "EXPECTED_INFEASIBLE"), sum(1 for k in a1r if d.status(k) in UNEXPECTED))
    by_area = collections.defaultdict(lambda: [0, 0])
    for k in a1r:
        c = d.reg[k]
        b = int(c["plot_area"] // 400) * 400
        by_area[b][0] += 1
        by_area[b][1] += d.status(k) in GENERATED
    T["a1_area"] = [[f"{b}-{b + 399}", n, g, pct(g, n)] for b, (n, g) in sorted(by_area.items())]
    # smallest plots with a plan, per facing
    small = []
    for f in ("north", "east", "south", "west"):
        ok = [(d.reg[k]["plot_area"], d.reg[k]["width"], d.reg[k]["depth"]) for k in a1r
              if d.reg[k]["facing"] == f and d.status(k) in GENERATED]
        small.append([f, (f"{min(ok)[1]} x {min(ok)[2]} ft ({min(ok)[0]} sq ft)" if ok else "none")])
    T["smallest"] = small
    # lift / parking / basement / stilt impact
    T["features"] = []
    for name, key in (("lift on", lambda c: c.get("lift") is True and c["house_type"] != "apartment"),
                      ("lift off", lambda c: c.get("lift") is False and c["house_type"] != "apartment" and (c.get("storeys") or 1) > 1),
                      ("lift auto (null)", lambda c: c.get("lift") is None and c["house_type"] != "apartment"),
                      ("parking required", lambda c: bool(c.get("parking_required"))),
                      ("parking optional", lambda c: bool(c.get("parking")) and not c.get("parking_required")),
                      ("no parking", lambda c: not c.get("parking")),
                      ("basement", lambda c: bool(c.get("basement"))),
                      ("stilt", lambda c: c["house_type"] == "stilt"),
                      ("multi-floor (≥2 storeys)", lambda c: (c.get("storeys") or 1) >= 2),
                      ("single storey", lambda c: (c.get("storeys") or 1) == 1)):
        sub = [x for x in rows if key(x[1])]
        if sub:
            T["features"].append([name, len(sub), mean([x[2]["score"] for x in sub]),
                                  *[rate(sub, a)[3] for a in ("main_entrance", "kitchen", "master_bedroom")],
                                  mean([x[2].get("strict_violations") for x in sub])])
    # most missed rules (selected plans)
    miss = collections.Counter()
    tot = collections.Counter()
    for x in d.sel_rules():
        if x["candidate_id"] != d.res[x["case_id"]].get("selected_candidate"):
            continue
        tot[x.get("rule_id")] += 1
        if x.get("outcome") in ("not_met", "partly_met"):
            miss[x.get("rule_id")] += 1
    T["missed_rules"] = [[r, tot[r], miss[r], pct(miss[r], tot[r])] for r, _ in miss.most_common(15)]
    # anchor reasons (not met / compromise) – most common first words
    why = collections.Counter()
    for _, c, _, an in rows:
        for a in an.values():
            if a["status"] in ("not_met", "compromise"):
                why[(a["anchor"], a["status"], (a.get("actual_zone") or "?"))] += 1
    T["anchor_actual"] = [[a, s, z, n] for (a, s, z), n in why.most_common(20)]
    # probes
    T["probes"] = collections.Counter(p.get("classification") for p in d.probes)
    T["probe_n"] = len(d.probes)
    return T


def write_markdown(d: Data, A: dict, meta: dict, paths: list[Path], counts: dict) -> None:
    T = vastu_tables(d)
    st = A["status"]
    hdrA = ["Anchor", "Selected plans graded", "Exact", "Infeasible (target not reachable)", "Exact % of feasible"]
    anc = [[a, *T[a][:3], T[a][3]] for a in ("main_entrance", "kitchen", "master_bedroom")]
    findings = (d.out / "analysis" / "vastu_findings.md")
    narrative = findings.read_text(encoding="utf-8") if findings.exists() else "_(analysis notes not written yet)_"
    complete = st["NOT_RUN"] == 0
    v = []
    v.append("# AI Floor Plan – Vastu Analysis and Improvement Report\n")
    v.append(f"Campaign `{meta['campaign_id']}` · engine commit `{meta['sha'][:12]}` · generated {meta['generated']} UTC · "
             f"**campaign state: {'COMPLETE' if complete else 'PARTIAL'}** ({A['completion_pct']}% of "
             f"{A['registered']:,} registered cases accounted for; {st['NOT_RUN']:,} NOT_RUN).\n")
    v.append("All figures below are computed by `backend/scripts/coverage_report.py` from `raw/*.jsonl`; the analysis "
             "text (sections marked *Analysis*) was written from those figures and the probe evidence in "
             "`evidence/vastu_probes.jsonl`. The official score is always the engine's own (`app/rules/vastu.py`).\n")
    v.append("## Computed overview\n")
    v.append(f"- Selected plans with Vastu enabled: **{T['n']:,}**; mean official score **{A['vastu_mean']}** "
             f"(median {A['vastu_median']}).")
    v.append(f"- Anchor satisfaction (exact / feasible anchors on the selected plans): **{A['anchor_sat']}%**.")
    v.append("- Score distribution (selected plans): " + ", ".join(f"{k}–{k + 9}: {A['vastu_hist'][k]}"
                                                                   for k in sorted(A["vastu_hist"])) + ".")
    v.append("- Diagnostic band (campaign's, not the engine's): " + ", ".join(f"{k}: {n}" for k, n in sorted(
        A["band"].items(), key=lambda x: str(x[0]))) + ".\n")
    v.append(md_table(hdrA, anc) + "\n")
    v.append("Anchor statuses on the selected plans:\n")
    v.append(md_table(["Anchor", "exact", "compromise", "not_met", "infeasible", "not_evaluated"],
                      [[a, *[T[a + "_status"].get(s, 0) for s in ("exact", "compromise", "not_met", "infeasible",
                                                                  "not_evaluated")]]
                       for a in ("main_entrance", "kitchen", "master_bedroom")]) + "\n")
    v.append("### By road facing\n")
    v.append(md_table(["Facing", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %", "Master exact %",
                       "Entrance infeasible %"], T["by_facing"]) + "\n")
    v.append("### By house type\n")
    v.append(md_table(["House type", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %", "Master exact %",
                       "Mean strict breaks"], T["by_ht"]) + "\n")
    v.append("### By profile and strength\n")
    v.append(md_table(["Profile", "Strength", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %",
                       "Master exact %"], T["by_profile"]) + "\n")
    v.append("### By plot width and depth (dimension sweep A1 + A2)\n")
    v.append(md_table(["Width band (ft)", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %", "Master exact %"],
                      T["by_w"]) + "\n")
    v.append(md_table(["Depth band (ft)", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %", "Master exact %"],
                      T["by_d"]) + "\n")
    v.append("### Lift, parking, basement, stilt, multi-floor\n")
    v.append(md_table(["Feature", "Plans", "Mean score", "Entrance exact %", "Kitchen exact %", "Master exact %",
                       "Mean strict breaks"], T["features"]) + "\n")
    v.append("### Most often missed rules (selected plans; not_met or partly_met)\n")
    v.append(md_table(["Rule", "Evaluated", "Missed", "Missed %"], T["missed_rules"]) + "\n")
    v.append("### Where missed anchors actually landed\n")
    v.append(md_table(["Anchor", "Status", "Actual zone", "Plans"], T["anchor_actual"]) + "\n")
    v.append("### Probe evidence (root-cause classification of sampled anchor misses)\n")
    v.append(f"{T['probe_n']} single-storey anchor misses were re-searched (4 shown, 30 kept, a 4x search, and every "
             "two-band / two-column ground-floor arrangement): " + (", ".join(f"{k}: {n}" for k, n in
                                                                          sorted(T["probes"].items(), key=lambda x: str(x[0])))
                                                                 or "none yet") + ".\n")
    v.append("---\n")
    v.append(narrative)
    (d.out / VASTU_MD).write_text("\n".join(v) + "\n", encoding="utf-8")

    # CAMPAIGN_SUMMARY.md
    s = []
    s.append("# Full test campaign – summary\n")
    s.append(f"Campaign `{meta['campaign_id']}`, engine commit `{meta['sha']}`, report generated {meta['generated']} UTC.\n")
    s.append(f"**State: {'COMPLETE' if complete else 'PARTIAL'}.** {A['accounted']:,} of {A['registered']:,} registered "
             f"cases accounted for ({A['completion_pct']}%); {st['NOT_RUN']:,} NOT_RUN" +
             ("" if complete else " (listed in the workbook's *Skipped and Inapplicable* sheet with the command to "
                                  "resume)") + ".\n")
    s.append("## Outcomes\n")
    s.append(md_table(["Status", "Cases", "% of registered"], [[k, f"{n:,}", pct(n, A["registered"], 2)]
                                                               for k, n in st.items()]) + "\n")
    s.append(md_table(["Tier", "Registered", "Run"], [[t, f"{A['tiers'][t]:,}", f"{A['tiers_done'].get(t, 0):,}"]
                                                      for t in sorted(A["tiers"])]) + "\n")
    s.append(f"- Dimension registry: {A['plots_registered']:,} unique plots (20–80 ft x 20–60 ft); "
             f"{A['plots_done']:,} have at least one A1 result.")
    a1 = T["a1"]
    s.append(f"- A1 sweep (independent G, 2BHK, 4 facings, planwright-priority Vastu): {a1[1]:,} of {a1[0]:,} run; "
             f"plan found {a1[2]:,}, expected infeasible {a1[3]:,}, unexpected {a1[4]:,}.")
    s.append(f"- Hard validation pass rate over every returned option: {A['hard_rate']}% ({A['cand_hard_ok']:,} / "
             f"{A['cand_total']:,}).")
    s.append(f"- Exports (SVG per floor, PDF, DXF, JSON): {A['export_rate']}% of {A['export_n']:,} checked cases.")
    s.append(f"- Generation time (generated cases): mean {A['gen_mean']} s, median {A['gen_median']} s, "
             f"P95 {A['gen_p95']} s; peak worker memory {A['peak_mb']} MB.")
    s.append(f"- Vastu: mean official score {A['vastu_mean']}; anchor satisfaction {A['anchor_sat']}%.\n")
    s.append("## House types\n")
    s.append(md_table(["House type", "Registered", "Completed", "Valid plans", "Exp. infeasible", "FAIL", "TIMEOUT",
                       "Valid-plan %", "Mean Vastu", "Anchor exact %", "Avg runtime s"],
                      [[r[0], r[1], r[2], r[3], r[6], r[9], r[11], r[14], r[16], r[17], r[21]]
                       for r in meta["house_rows"]]) + "\n")
    s.append("## Smallest A1 plot with a plan, per facing\n")
    s.append(md_table(["Facing", "Smallest plot with a plan"], T["smallest"]) + "\n")
    s.append("## A1 plan rate by plot area\n")
    s.append(md_table(["Area band (sq ft)", "Run", "Plan found", "%"], T["a1_area"]) + "\n")
    s.append("## API, persistence and frontend\n")
    if d.api:
        s.append(f"- In-process API checks: {sum(1 for a in d.api if a.get('ok'))} of {len(d.api)} passed "
                 "(details: workbook sheet *API and Persistence*).")
    if d.e2e:
        s.append(f"- Frontend E2E: {d.e2e.get('summary')}")
    s.append("\n## Files\n")
    for p in paths:
        s.append(f"- `{p.name}` ({p.stat().st_size / 1e6:.1f} MB)")
    s.append(f"- `{VASTU_MD}`")
    s.append("- `raw/*.jsonl(.gz)` – registry and every result row; `evidence/` – investigations, probes, reproduction cases")
    s.append("\n## Sheet row counts\n")
    s.append(md_table(["Sheet", "Rows"], [[k, f"{v:,}"] for k, v in counts.items()]) + "\n")
    s.append((d.out / "analysis" / "summary_notes.md").read_text(encoding="utf-8")
             if (d.out / "analysis" / "summary_notes.md").exists() else "")
    (d.out / "CAMPAIGN_SUMMARY.md").write_text("\n".join(s) + "\n", encoding="utf-8")

    # raw/vastu_results.jsonl: one line per case (selected plan)
    with open(d.out / "raw" / "vastu_results.jsonl", "w", encoding="utf-8") as f:
        for k in sorted(d.res):
            vv = d.selected(k)
            if vv:
                f.write(json.dumps({"case_id": k, "overview": vv, "anchors": d.sel_anchors(k)}, default=str) + "\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output-dir", default=str(CAMP))
    a = ap.parse_args()
    out = Path(a.output_dir)
    d = Data(out)
    base = d.baseline
    meta = {"campaign_id": base.get("campaign_id", "FTC-2026-12-18"), "repo": "MohammedBilalTanveer/AI-Floor-Plan",
            "branch": base.get("branch", "main"), "sha": base.get("sha", "unknown"),
            "generated": dt.datetime.utcnow().isoformat(sep=" ", timespec="seconds"),
            "env": base.get("env", "isolated local container (no production services)"),
            "python": base.get("python"), "os": base.get("os"), "cpu": base.get("cpu"), "ram": base.get("ram"),
            "rule_outcomes": {}, "fixes": base.get("fixes", {})}
    A = aggregates(d)
    # rule outcomes are counted while the rule sheet streams; the overview's chart table is written first, so count
    # them here once (one extra pass over the rule file)
    rc = collections.Counter()
    for x in d.sel_rules():
        if x["candidate_id"] == d.res[x["case_id"]].get("selected_candidate"):
            rc[x.get("outcome")] += 1
    meta["rule_outcomes"] = dict(rc)
    paths, counts = build_workbook(d, A, meta)
    write_markdown(d, A, meta, paths, counts)
    print(json.dumps({"status": A["status"], "registered": A["registered"], "completion_pct": A["completion_pct"],
                      "files": [str(p) for p in paths], "rows": counts}, indent=1, default=str))


if __name__ == "__main__":
    main()
