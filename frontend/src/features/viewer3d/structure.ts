// The frame that carries a slab over open space. A stilt floor's parking (or any open parking or covered terrace
// with a floor or roof over it) has no walls on its open sides, so the slab above would hang in the air with only
// the stair core under it. Here RCC columns stand at the corners of every open area and along its open edges (no
// more than MAX_SPAN apart, never in a parked car's lane), with a beam under the slab between them. Concept
// visualisation only: indicative sizes, not a structural design.

import type { FloorPlan } from "../../lib/types";
import { carLane, parkedBays } from "./furniture";
import { area, freeSpans, fromRect, intersect, type R } from "./rects";

const EMPTY: R = { x0: 0, y0: 0, x1: 0, y1: 0 };

const OPEN_TYPES = new Set(["parking", "terrace"]);
/** a 300 mm square column, a 230 mm wide beam 380 mm deep under the slab (common for a house in India) */
export const COLUMN_MM = 300;
export const BEAM_W_MM = 230;
export const BEAM_DEPTH = 0.38;
/** the longest beam between two supports */
export const MAX_SPAN_MM = 4500;
/** a wall this close to an open edge carries it */
const TOUCH_MM = 60;

export interface OpenFrame {
  columns: R[];
  beams: R[];
}

const overlap = (a: R, b: R, pad = 0) =>
  a.x0 < b.x1 + pad && b.x0 < a.x1 + pad && a.y0 < b.y1 + pad && b.y0 < a.y1 + pad;

/** A square of ``size`` centred on (x, y), moved inside ``fp`` if it sticks out. */
function squareIn(x: number, y: number, size: number, fp: R): R {
  const shift = (c: number, lo: number, hi: number) => Math.min(Math.max(c - size / 2, lo), hi - size);
  const x0 = shift(x, fp.x0, fp.x1);
  const y0 = shift(y, fp.y0, fp.y1);
  return { x0, y0, x1: x0 + size, y1: y0 + size };
}

/**
 * Columns and beams for the open areas of a floor under ``covered`` (the slab or roof above, plan mm). ``roadSide``
 * places the parked cars as the furniture does, so no column stands in a car's way. Walls already carry the slab
 * where they stand: no column or beam is put on one.
 */
export function openFrame(fl: FloorPlan, storey: number, fp: R, covered: R[], roadSide: string): OpenFrame {
  const walls = fl.walls.map((w) => fromRect(w.rect));
  const lanes: R[] = fl.rooms
    .filter((r) => r.type === "parking")
    .flatMap((r) => parkedBays(r, storey, roadSide, fl.car_lift ?? null))
    .map((b) => fromRect(carLane(b)));
  const columns: R[] = [];
  const beams: R[] = [];
  const free = (c: R) => !walls.some((w) => overlap(c, w, 10));
  const place = (c: R) => {
    if (free(c) && !columns.some((o) => overlap(o, c, 150))) columns.push(c);
  };

  for (const room of fl.rooms) {
    if (!OPEN_TYPES.has(room.type)) continue;
    const r = fromRect(room.rect);
    if (!covered.some((c) => intersect(c, r))) continue; // open to the sky: nothing to carry
    // each side of the area: the line it lies on, which axis it runs along, and its extent
    const sides: { at: number; along: "x" | "y"; a0: number; a1: number }[] = [
      { at: r.y0, along: "x", a0: r.x0, a1: r.x1 }, { at: r.y1, along: "x", a0: r.x0, a1: r.x1 },
      { at: r.x0, along: "y", a0: r.y0, a1: r.y1 }, { at: r.x1, along: "y", a0: r.y0, a1: r.y1 },
    ];
    for (const s of sides) {
      // where a wall runs along this side, it carries the slab
      const carried = walls
        .filter((w) => (s.along === "x" ? w.y0 - TOUCH_MM <= s.at && s.at <= w.y1 + TOUCH_MM : w.x0 - TOUCH_MM <= s.at && s.at <= w.x1 + TOUCH_MM))
        .map((w): [number, number] => (s.along === "x" ? [w.x0, w.x1] : [w.y0, w.y1]));
      const point = (a: number, size: number) => (s.along === "x" ? squareIn(a, s.at, size, fp) : squareIn(s.at, a, size, fp));
      for (const [s0, s1] of freeSpans(s.a0, s.a1, carried)) {
        if (s1 - s0 < COLUMN_MM) continue;
        // the beam: a strip under the slab along the open side, inside the footprint
        const strip = point((s0 + s1) / 2, BEAM_W_MM);
        const beam = s.along === "x" ? { x0: s0, x1: s1, y0: strip.y0, y1: strip.y1 } : { x0: strip.x0, x1: strip.x1, y0: s0, y1: s1 };
        // two open areas side by side share the part of a side no wall carries: one beam there
        // (beams meeting at a corner overlap there too: only one mostly lying on another is a repeat)
        if (!beams.some((b) => area(intersect(b, beam) ?? EMPTY) > 0.5 * area(beam))) beams.push(beam);
        // a column at each end (where no wall carries the beam already), and between them every MAX_SPAN at most,
        // moved along the side out of any car's lane
        place(point(s0 + COLUMN_MM / 2, COLUMN_MM));
        place(point(s1 - COLUMN_MM / 2, COLUMN_MM));
        const n = Math.ceil((s1 - s0) / MAX_SPAN_MM);
        for (let k = 1; k < n; k++) {
          const want = s0 + ((s1 - s0) * k) / n;
          let best: R | null = null;
          for (let d = 0; d <= 1500 && !best; d += 50) {
            for (const a of d ? [want - d, want + d] : [want]) {
              if (a - COLUMN_MM / 2 < s0 + COLUMN_MM || a + COLUMN_MM / 2 > s1 - COLUMN_MM) continue;
              const c = point(a, COLUMN_MM);
              if (!lanes.some((l) => overlap(c, l))) { best = c; break; }
            }
          }
          if (best) place(best);
        }
      }
    }
  }
  return { columns, beams };
}
