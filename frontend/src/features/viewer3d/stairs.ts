// A dog-leg stair from the plan's StairGeometry: flight 1 rises from the start end on its side of the well,
// the landing spans the far end, flight 2 comes back on the other side and arrives on the floor above. The same
// numbers (risers, treads, flight width, landing depth) drive the 2D sheet's tread lines.

import type { StairGeometry } from "../../lib/types";
import { type Frame, type Part, rectArea, rectBox, type StairWalk } from "./model";
import type { R } from "./rects";

interface Layout {
  along: [number, number];
  cross: [number, number];
  f1: [number, number];
  f2: [number, number];
  /** +1: the landing is at the high end of the travel axis */
  dir: 1 | -1;
  /** where flight 1 meets the landing (plan mm along the travel axis) */
  edge: number;
}

function layout(s: StairGeometry): Layout {
  const c = s.rect;
  const along: [number, number] = s.axis === "y" ? [c.y, c.y + c.h] : [c.x, c.x + c.w];
  const cross: [number, number] = s.axis === "y" ? [c.x, c.x + c.w] : [c.y, c.y + c.h];
  const low: [number, number] = [cross[0], cross[0] + s.flight_width];
  const high: [number, number] = [cross[1] - s.flight_width, cross[1]];
  const f1 = s.first_flight_side === "low" ? low : high;
  const f2 = s.first_flight_side === "low" ? high : low;
  const dir = s.start_end === "low" ? 1 : -1;
  const edge = dir === 1 ? along[1] - s.landing_depth : along[0] + s.landing_depth;
  return { along, cross, f1, f2, dir, edge };
}

/** Plan rectangle from travel-axis and cross-axis ranges. */
function rect(s: StairGeometry, al: [number, number], cr: [number, number]) {
  const [a0, a1] = al[0] < al[1] ? al : [al[1], al[0]];
  const [c0, c1] = cr[0] < cr[1] ? cr : [cr[1], cr[0]];
  return s.axis === "y" ? { x: c0, y: a0, w: c1 - c0, h: a1 - a0 } : { x: a0, y: c0, w: a1 - a0, h: c1 - c0 };
}

const HEADROOM_MM = 2100;
const SLAB_MM = 150;

/** The part of the well the floor above leaves open: over flight 2 and the turning landing, and over flight 1 (and
 * the well between the flights) from where someone climbing flight 1 would no longer have headroom under the floor
 * above. That floor runs on over the floor landing, over flight 1's first steps and the well beside them: it is
 * where a walker arriving at the top of flight 2 steps off. */
export function stairHole(s: StairGeometry): R[] {
  const L = layout(s);
  const n = s.treads_per_flight;
  const arrival = L.edge - L.dir * n * s.tread_mm;
  const storeyMm = s.risers * s.riser_mm;
  const covered = Math.max(0, Math.min(n - 1, Math.floor((storeyMm - SLAB_MM - HEADROOM_MM) / s.riser_mm)));
  const f1Open = arrival + L.dir * covered * s.tread_mm;
  const toR = (al: [number, number], cr: [number, number]): R => {
    const r = rect(s, al, cr);
    return { x0: r.x, y0: r.y, x1: r.x + r.w, y1: r.y + r.h };
  };
  const far = L.dir === 1 ? L.along[1] : L.along[0];
  // over flight 2, from the arrival; over flight 1 and the well beside it, from where headroom ends
  const f1AndWell: [number, number] = L.f1[0] === L.cross[0] ? [L.cross[0], L.f2[0]] : [L.f2[1], L.cross[1]];
  return [toR([arrival, far], L.f2), toR([f1Open, far], f1AndWell)];
}

/** The stair as a walker climbs it from ``elevation`` up ``rise`` metres: flight 1 to the landing, the landing,
 * flight 2 back to the floor above (the treads, as an even slope under the walker's feet). */
export function stairWalk(f: Frame, s: StairGeometry, storey: number, elevation: number, rise: number): StairWalk {
  const L = layout(s);
  const n = s.treads_per_flight;
  const landTop = elevation + (n + 1) * (s.riser_mm / 1000);
  const start = L.edge - L.dir * n * s.tread_mm;
  // plan millimetres along the travel axis -> scene metres (plan y runs to scene -Z)
  const conv = (a: number) => (s.axis === "y" ? -(a - f.oy) / 1000 : (a - f.ox) / 1000);
  const axis = s.axis === "y" ? "z" : "x";
  return {
    storey,
    parts: [
      { area: rectArea(f, rect(s, [start, L.edge], L.f1)), axis, from: conv(start), to: conv(L.edge), y0: elevation, y1: landTop },
      { area: rectArea(f, rect(s, [L.edge, L.edge + L.dir * s.landing_depth], L.cross)), axis, from: 0, to: 0, y0: landTop, y1: landTop },
      { area: rectArea(f, rect(s, [L.edge, start], L.f2)), axis, from: conv(L.edge), to: conv(start), y0: landTop, y1: elevation + rise },
    ],
  };
}

const STEP_WAIST = 0.06; // m of stone under each tread (the flights are floating stepped slabs)
const LANDING_T = 0.15;
const RAIL_H = 0.9;
const GLASS_T = 12; // mm, toughened glass
const POST = 40; // mm, square steel posts
const POST_EVERY = 3; // treads between posts
const HANDRAIL = 50; // mm

/** Treads and landing from ``elevation`` (m) up one storey, a glass balustrade on the well side of each flight
 * (toughened glass under a steel handrail, with steel posts), and a handrail on the wall side. The balustrade is
 * solid: a walker keeps to the steps, and sees through it. */
export function stairParts(f: Frame, s: StairGeometry, storey: number, elevation: number, name: string): Part[] {
  const L = layout(s);
  const n = s.treads_per_flight;
  const r1 = n + 1; // risers of flight 1 (the last one lands on the landing)
  const riser = s.riser_mm / 1000;
  const out: Part[] = [];
  const add = (id: string, label: string, al: [number, number], cr: [number, number], y0: number, y1: number,
    material: Part["material"] = "stone_floor", solid = false) =>
    out.push({ id: `s${storey}:${s.room_id}:${id}`, name: `${name}_${label}`, label, layer: "stair", material, storey, solid,
      box: rectBox(f, rect(s, al, cr), y0, y1) });
  // the well side and the wall side of each flight (cross-axis strips)
  const well = (fl: [number, number], w: number): [number, number] => (fl[0] === L.cross[0] ? [fl[1] - w, fl[1]] : [fl[0], fl[0] + w]);
  const wall = (fl: [number, number], w: number, off: number): [number, number] =>
    (fl[0] === L.cross[0] ? [fl[0] + off, fl[0] + off + w] : [fl[1] - off - w, fl[1] - off]);
  /** One tread's share of the balustrade: a glass panel, a length of handrail and (every few treads) a post. */
  const grill = (key: string, al: [number, number], cr: [number, number], top: number, post: boolean) => {
    const [a0, a1] = al[0] < al[1] ? al : [al[1], al[0]];
    const mid = (cr[0] + cr[1]) / 2;
    add(`${key}-glass`, `${key}_Glass`, [a0, a1], [mid - GLASS_T / 2, mid + GLASS_T / 2], top + 0.05, top + RAIL_H - 0.04, "rail_glass", true);
    add(`${key}-rail`, `${key}_Handrail`, [a0, a1], [mid - HANDRAIL / 2, mid + HANDRAIL / 2], top + RAIL_H - 0.04, top + RAIL_H, "steel", true);
    if (post) add(`${key}-post`, `${key}_Post`, [a0, a0 + POST], [mid - POST / 2, mid + POST / 2], top, top + RAIL_H - 0.04, "steel", true);
  };
  const grill1 = well(L.f1, HANDRAIL);
  const grill2 = well(L.f2, HANDRAIL);
  // a compact stair (no floor landing at its foot) leaves its first steps open on the well side: arriving at the
  // top of the flight below, a walker steps across onto them to reach the floor's opening
  const foot = (L.along[1] - L.along[0]) - s.landing_depth - n * s.tread_mm;
  const openSteps = foot < 600 ? 2 : 0;
  for (let k = 1; k <= n; k++) {
    const al: [number, number] = [L.edge - L.dir * (n - k + 1) * s.tread_mm, L.edge - L.dir * (n - k) * s.tread_mm];
    const top = elevation + k * riser;
    add(`t1-${k}`, `Flight1_Tread${k}`, al, L.f1, top - riser - STEP_WAIST, top);
    if (k > openSteps) grill(`Flight1_Balustrade${k}`, al, grill1, top, (k - openSteps) % POST_EVERY === 1);
    add(`h1-${k}`, `Flight1_WallHandrail${k}`, al, wall(L.f1, 45, 40), top + 0.86, top + 0.9, "steel");
  }
  const land: [number, number] = [L.edge, L.edge + L.dir * s.landing_depth];
  const landTop = elevation + r1 * riser;
  add("landing", "Landing", land, L.cross, landTop - LANDING_T, landTop);
  for (let j = 1; j <= n; j++) {
    const al: [number, number] = [L.edge - L.dir * j * s.tread_mm, L.edge - L.dir * (j - 1) * s.tread_mm];
    const top = elevation + (r1 + j) * riser;
    add(`t2-${j}`, `Flight2_Tread${j}`, al, L.f2, top - riser - STEP_WAIST, top);
    if (j <= n - openSteps) grill(`Flight2_Balustrade${j}`, al, grill2, top, j % POST_EVERY === 1);
    add(`h2-${j}`, `Flight2_WallHandrail${j}`, al, wall(L.f2, 45, 40), top + 0.86, top + 0.9, "steel");
  }
  return out;
}

/** On the floor a stair arrives at: a glass guard rail across the edge where the floor stops and the well opens
 * (across the well between the flights, and across flight 1 too where no flight goes on up from this floor). The
 * arrival from flight 2 and the way off it stay open. Solid, like the balustrades. */
export function stairGuard(f: Frame, s: StairGeometry, storey: number, elevation: number, name: string, goesOn: boolean): Part[] {
  const L = layout(s);
  const n = s.treads_per_flight;
  const arrival = L.edge - L.dir * n * s.tread_mm;
  const covered = Math.max(0, Math.min(n - 1, Math.floor((s.risers * s.riser_mm - SLAB_MM - HEADROOM_MM) / s.riser_mm)));
  const f1Open = arrival + L.dir * covered * s.tread_mm;
  const out: Part[] = [];
  const add = (id: string, label: string, al: [number, number], cr: [number, number], y0: number, y1: number,
    material: Part["material"]) =>
    out.push({ id: `s${storey}:${s.room_id}:guard:${id}`, name: `${name}_${label}`, layer: "stair", material,
      storey, solid: true, box: rectBox(f, rect(s, al, cr), y0, y1) });
  /** A straight run of glass under a steel handrail, a post at each end, along or across the travel axis. */
  const fence = (key: string, along: boolean, a0: number, a1: number, at: number) => {
    const [lo, hi] = a0 < a1 ? [a0, a1] : [a1, a0];
    if (hi - lo < 200) return;
    const piece = (w: number): [number, number] => [at - w / 2, at + w / 2];
    const run = (w: number, y0: number, y1: number, label: string, material: Part["material"], span: [number, number]) => (along
      ? add(`${key}-${label}`, `${key}_${label}`, span, piece(w), y0, y1, material)
      : add(`${key}-${label}`, `${key}_${label}`, piece(w), span, y0, y1, material));
    run(GLASS_T, elevation + 0.05, elevation + RAIL_H - 0.04, "Glass", "rail_glass", [lo, hi]);
    run(HANDRAIL, elevation + RAIL_H - 0.04, elevation + RAIL_H + 0.01, "Handrail", "steel", [lo, hi]);
    run(POST, elevation, elevation + RAIL_H - 0.04, "PostStart", "steel", [lo, lo + POST]);
    run(POST, elevation, elevation + RAIL_H - 0.04, "PostEnd", "steel", [hi - POST, hi]);
  };
  const well: [number, number] = L.f1[0] === L.cross[0] ? [L.f1[1], L.f2[0]] : [L.f2[1], L.f1[0]];
  const across: [number, number] = goesOn ? well : [Math.min(well[0], L.f1[0]), Math.max(well[1], L.f1[1])];
  fence("GuardEnd", false, across[0], across[1], f1Open);
  return out;
}
