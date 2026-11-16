"""An indicative structural grid: columns where walls meet, more columns along long walls, and whether the columns of
one floor stand over those of the floor below.

Columns go where two wall lines cross or a wall run ends (``FloorPlan.walls``, the reference lines), and, along every
wall run, wherever the distance between two columns would be more than ``SPAN_MAX_MM`` (4.5 m): evenly spaced extra
columns. A column on an upper floor "stacks" when the floor below has a column within ``STACK_TOL_MM`` in x and y.
This is NOT a structural design (no loads, no beams, no foundations): it shows where a frame would naturally fall so a
plan that needs transfer beams or long spans can be seen. A structural engineer must design the frame.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

from app.domain.plan import BuildingPlan, FloorPlan

SPAN_MAX_MM = 4500.0
STACK_TOL_MM = 100.0
JOIN_TOL_MM = 300.0  # a wall run ends this close to another wall line: they meet
MERGE_TOL_MM = 150.0  # columns this close are one column
COLUMN_MM = 230.0  # side of the column drawn


@dataclass(frozen=True)
class Column:
    x: float
    y: float
    added: bool = False  # put in to keep a span within SPAN_MAX_MM


@dataclass
class FloorStructure:
    level: int
    columns: list[Column]
    spans_mm: list[float]  # the distance between neighbouring columns along each wall run, before extra columns


@dataclass
class StructureReport:
    floors: list[FloorStructure]
    stack_checked: int  # columns on floors that have a floor below
    stacked: int
    longest_span_mm: float

    @property
    def columns(self) -> int:
        return sum(len(f.columns) for f in self.floors)

    @property
    def added(self) -> int:
        return sum(1 for f in self.floors for c in f.columns if c.added)

    @property
    def spans(self) -> int:
        return sum(len(f.spans_mm) for f in self.floors)

    @property
    def spans_ok(self) -> int:
        return sum(1 for f in self.floors for s in f.spans_mm if s <= SPAN_MAX_MM)


def _runs(fl: FloorPlan) -> list[tuple[str, float, float, float]]:
    """Wall runs (orientation, line, from, to): the walls on one line, overlapping ones joined."""
    by_line: dict[tuple[str, int], list[tuple[float, float]]] = {}
    for w in fl.walls:
        by_line.setdefault((w.orientation, round(w.line)), []).append((min(w.start, w.end), max(w.start, w.end)))
    out = []
    for (orient, line), segs in by_line.items():
        segs.sort()
        a, b = segs[0]
        for s0, s1 in segs[1:]:
            if s0 <= b + 1.0:
                b = max(b, s1)
            else:
                out.append((orient, float(line), a, b))
                a, b = s0, s1
        out.append((orient, float(line), a, b))
    return out


def floor_structure(fl: FloorPlan) -> FloorStructure:
    runs = _runs(fl)
    hs = [r for r in runs if r[0] == "h"]
    vs = [r for r in runs if r[0] == "v"]
    pts: list[tuple[float, float, bool]] = []  # (x, y, added)
    spans: list[float] = []

    def along(run: tuple[str, float, float, float]) -> list[float]:
        """The natural column positions along a run: crossings with the other orientation's runs, and its two ends."""
        orient, line, a, b = run
        cross = []
        for o2, l2, c, d in (vs if orient == "h" else hs):
            if a - JOIN_TOL_MM <= l2 <= b + JOIN_TOL_MM and c - JOIN_TOL_MM <= line <= d + JOIN_TOL_MM:
                cross.append(l2)
        return sorted({round(v, 1) for v in [a, b, *cross]})

    for run in runs:
        orient, line = run[0], run[1]
        pos = along(run)
        merged = [pos[0]]
        for p in pos[1:]:
            if p - merged[-1] > MERGE_TOL_MM:
                merged.append(p)
        for p in merged:
            pts.append((p, line, False) if orient == "h" else (line, p, False))
        for p0, p1 in zip(merged, merged[1:]):
            gap = p1 - p0
            spans.append(gap)
            n = math.ceil(gap / SPAN_MAX_MM) - 1  # columns to add so that no span is longer than the limit
            for k in range(1, n + 1):
                p = p0 + gap * k / (n + 1)
                pts.append((p, line, True) if orient == "h" else (line, p, True))
    # one column where several walls give it (a natural one wins over an added one)
    pts.sort(key=lambda t: t[2])
    cols: list[Column] = []
    for x, y, added in pts:
        if not any(abs(c.x - x) <= MERGE_TOL_MM and abs(c.y - y) <= MERGE_TOL_MM for c in cols):
            cols.append(Column(x, y, added))
    return FloorStructure(level=fl.level, columns=cols, spans_mm=spans)


def analyse_structure(plan: BuildingPlan) -> StructureReport:
    floors = [floor_structure(fl) for fl in sorted(plan.floors, key=lambda f: f.level)]
    checked = stacked = 0
    for lower, upper in zip(floors, floors[1:]):
        for c in upper.columns:
            checked += 1
            if any(abs(c.x - b.x) <= STACK_TOL_MM and abs(c.y - b.y) <= STACK_TOL_MM for b in lower.columns):
                stacked += 1
    longest = max((s for f in floors for s in f.spans_mm), default=0.0)
    return StructureReport(floors=floors, stack_checked=checked, stacked=stacked, longest_span_mm=longest)
