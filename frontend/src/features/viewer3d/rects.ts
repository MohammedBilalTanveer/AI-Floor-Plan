// Axis-aligned rectangle arithmetic in plan millimetres (slabs with stair wells, floors clipped by holes).

export interface R { x0: number; y0: number; x1: number; y1: number }

const EPS = 0.5; // mm

export function fromRect(r: { x: number; y: number; w: number; h: number }): R {
  return { x0: r.x, y0: r.y, x1: r.x + r.w, y1: r.y + r.h };
}

export function area(r: R): number {
  return Math.max(0, r.x1 - r.x0) * Math.max(0, r.y1 - r.y0);
}

export function intersect(a: R, b: R): R | null {
  const r = { x0: Math.max(a.x0, b.x0), y0: Math.max(a.y0, b.y0), x1: Math.min(a.x1, b.x1), y1: Math.min(a.y1, b.y1) };
  return r.x1 - r.x0 > EPS && r.y1 - r.y0 > EPS ? r : null;
}

/** ``r`` minus every hole, as a few rectangles (grid decomposition, rows merged then stacked). */
export function subtract(r: R, holes: R[]): R[] {
  const hs = holes.map((h) => intersect(r, h)).filter((h): h is R => h !== null);
  if (!hs.length) return [r];
  const xs = [...new Set([r.x0, r.x1, ...hs.flatMap((h) => [h.x0, h.x1])])].sort((a, b) => a - b);
  const ys = [...new Set([r.y0, r.y1, ...hs.flatMap((h) => [h.y0, h.y1])])].sort((a, b) => a - b);
  const inHole = (x: number, y: number) => hs.some((h) => x > h.x0 && x < h.x1 && y > h.y0 && y < h.y1);
  // runs of free cells in each row
  const rows: R[][] = [];
  for (let j = 0; j < ys.length - 1; j++) {
    const row: R[] = [];
    let start: number | null = null;
    for (let i = 0; i < xs.length - 1; i++) {
      const free = !inHole((xs[i] + xs[i + 1]) / 2, (ys[j] + ys[j + 1]) / 2);
      if (free && start === null) start = xs[i];
      if (!free && start !== null) {
        row.push({ x0: start, x1: xs[i], y0: ys[j], y1: ys[j + 1] });
        start = null;
      }
    }
    if (start !== null) row.push({ x0: start, x1: xs[xs.length - 1], y0: ys[j], y1: ys[j + 1] });
    rows.push(row);
  }
  // stack identical runs of consecutive rows
  const out: R[] = [];
  let open: R[] = [];
  for (const row of rows) {
    const next: R[] = [];
    for (const run of row) {
      const prev = open.find((o) => Math.abs(o.x0 - run.x0) < EPS && Math.abs(o.x1 - run.x1) < EPS && Math.abs(o.y1 - run.y0) < EPS);
      if (prev) {
        prev.y1 = run.y1;
        next.push(prev);
      } else {
        next.push({ ...run });
      }
    }
    for (const o of open) if (!next.includes(o)) out.push(o);
    open = next;
  }
  return [...out, ...open].filter((x) => area(x) > EPS * EPS);
}

/** The parts of [a0, a1] not covered by any of the intervals. */
export function freeSpans(a0: number, a1: number, blocked: [number, number][]): [number, number][] {
  const bs = blocked.map(([s, e]) => [Math.max(a0, s), Math.min(a1, e)] as [number, number])
    .filter(([s, e]) => e - s > EPS).sort((p, q) => p[0] - q[0]);
  const out: [number, number][] = [];
  let at = a0;
  for (const [s, e] of bs) {
    if (s - at > EPS) out.push([at, s]);
    at = Math.max(at, e);
  }
  if (a1 - at > EPS) out.push([at, a1]);
  return out;
}

/** Strips ``t`` deep inside the outer edges of a region made of rectangles (a parapet round a roof): edges shared
 * with another rectangle of the region, or with a ``filled`` one (a stair well, which has its own cabin), are not
 * outer edges. Side strips stop at the end strips, so no two strips overlap. */
export function edgeStrips(rects: R[], filled: R[], t: number): R[] {
  const all = [...rects, ...filled];
  const ends: R[] = [];
  const sides: R[] = [];
  for (const a of rects) {
    const touching = (pick: (b: R) => boolean, span: (b: R) => [number, number]) =>
      all.filter((b) => b !== a && pick(b)).map(span);
    for (const [s0, s1] of freeSpans(a.x0, a.x1, touching((b) => Math.abs(b.y0 - a.y1) < EPS, (b) => [b.x0, b.x1]))) {
      ends.push({ x0: s0, x1: s1, y0: a.y1 - t, y1: a.y1 });
    }
    for (const [s0, s1] of freeSpans(a.x0, a.x1, touching((b) => Math.abs(b.y1 - a.y0) < EPS, (b) => [b.x0, b.x1]))) {
      ends.push({ x0: s0, x1: s1, y0: a.y0, y1: a.y0 + t });
    }
    for (const [s0, s1] of freeSpans(a.y0, a.y1, touching((b) => Math.abs(b.x0 - a.x1) < EPS, (b) => [b.y0, b.y1]))) {
      sides.push({ y0: s0, y1: s1, x0: a.x1 - t, x1: a.x1 });
    }
    for (const [s0, s1] of freeSpans(a.y0, a.y1, touching((b) => Math.abs(b.x1 - a.x0) < EPS, (b) => [b.y0, b.y1]))) {
      sides.push({ y0: s0, y1: s1, x0: a.x0, x1: a.x0 + t });
    }
  }
  return [...ends, ...sides.flatMap((x) => subtract(x, ends))].filter((x) => area(x) > EPS * EPS);
}
