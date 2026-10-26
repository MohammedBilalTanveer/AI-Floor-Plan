// The street round the plot, so the house does not stand alone on an empty field: neighbouring houses along the
// street, across the road and behind (each two or three storeys, painted, with windows that light up at dusk, a
// parapet, a compound wall and a tree), footpaths with kerbs along the road, the road's centre line and street
// lamps. All of it is context (layer "context", shown with "Plot & road"): indicative, never part of the plan.
//
// A lane is left beside and behind the plot (LANE), so the views of each side and walking round the house outside
// have room; the viewer hides a neighbour that stands between the camera and the house.

import type { BuildingPlan } from "../../lib/types";
import { type Frame, type Heights, type MaterialKey, type Part, rectBox } from "./model";
import { intersect, type R } from "./rects";

const ROAD_W = 7000; // as the site's roads (build.ts)
const FOOTPATH = 1500;
const LANE = 6000; // free strip beside and behind the plot
const GAP = 1500; // between neighbouring plots
const PAINTS: MaterialKey[] = ["neighbour_a", "neighbour_b", "neighbour_c"];

type Add = (p: Part) => void;

/** Local street frame: u along the road, v from the road edge into the plot (positive) or across the road
 * (negative). The plot occupies u in [0, F], v in [0, P]. */
interface Street { F: number; P: number; toPlan: (u0: number, u1: number, v0: number, v1: number) => R }

function streetFrame(plan: BuildingPlan): Street {
  const W = plan.plot.width_x_mm;
  const D = plan.plot.depth_y_mm;
  const box = (x0: number, x1: number, y0: number, y1: number): R => ({ x0: Math.min(x0, x1), x1: Math.max(x0, x1), y0: Math.min(y0, y1), y1: Math.max(y0, y1) });
  switch (plan.plot.road_side) {
    case "south": return { F: W, P: D, toPlan: (u0, u1, v0, v1) => box(u0, u1, v0, v1) };
    case "north": return { F: W, P: D, toPlan: (u0, u1, v0, v1) => box(u0, u1, D - v0, D - v1) };
    case "west": return { F: D, P: W, toPlan: (u0, u1, v0, v1) => box(v0, v1, u0, u1) };
    default: return { F: D, P: W, toPlan: (u0, u1, v0, v1) => box(W - v0, W - v1, u0, u1) };
  }
}

/** The roads of the plot, as the site draws them (plan mm). */
function roadRects(plan: BuildingPlan): R[] {
  const [W, D] = [plan.plot.width_x_mm, plan.plot.depth_y_mm];
  const rw = ROAD_W;
  const all: Record<string, R> = {
    south: { x0: -rw, x1: W + rw, y0: -rw, y1: 0 }, north: { x0: -rw, x1: W + rw, y0: D, y1: D + rw },
    west: { x0: -rw, x1: 0, y0: -rw, y1: D + rw }, east: { x0: W, x1: W + rw, y0: -rw, y1: D + rw },
  };
  return plan.plot.road_sides.map((s) => all[s]).filter(Boolean);
}

export function surroundingParts(add: Add, plan: BuildingPlan, f: Frame, H: Heights) {
  const g = -H.plinth;
  const st = streetFrame(plan);
  const roads = roadRects(plan);
  const blocked = [...roads, { x0: -LANE + 1, x1: plan.plot.width_x_mm + LANE - 1, y0: -LANE + 1, y1: plan.plot.depth_y_mm + LANE - 1 }];
  const clear = (r: R) => !blocked.some((b) => intersect(b, r));

  // ---------------------------------------------------------------- the street: footpaths, kerbs, centre line, lamps
  const len0 = -ROAD_W - 3 * (st.F + GAP);
  const len1 = st.F + ROAD_W + 3 * (st.F + GAP);
  const strip = (v0: number, v1: number) => st.toPlan(len0, len1, v0, v1);
  // the far footpath (across the road) and the centre line of the main road; the near side is the plot's own edge
  const far = strip(-ROAD_W - FOOTPATH, -ROAD_W);
  add({ id: "ctx:street:footpath", name: "Street_Footpath", layer: "context", material: "paving", storey: 0, box: rectBox(f, rr(far), g - 0.08, g + 0.07) });
  add({ id: "ctx:street:kerb", name: "Street_Kerb", layer: "context", material: "concrete_neutral", storey: 0,
    box: rectBox(f, rr(strip(-ROAD_W - 120, -ROAD_W)), g - 0.08, g + 0.12) });
  for (let u = len0 + 1500, k = 0; u < len1 - 3000; u += 6000, k++) {
    add({ id: `ctx:street:line${k}`, name: `Street_CentreLine_${k + 1}`, layer: "context", material: "road_marking", storey: 0,
      box: rectBox(f, rr(st.toPlan(u, u + 3000, -ROAD_W / 2 - 60, -ROAD_W / 2 + 60)), g - 0.03, g - 0.024) });
  }
  // street lamps on the far footpath, every 18 m, with an arm reaching over the road
  for (let u = len0 + 4000, k = 0; u < len1 - 2000; u += 18000, k++) {
    const pole = st.toPlan(u - 70, u + 70, -ROAD_W - 600, -ROAD_W - 460);
    add({ id: `ctx:lamp${k}:pole`, name: `Street_Lamp_${k + 1}_Pole`, layer: "context", material: "aluminium_dark", storey: 0, solid: true,
      shape: { kind: "cyl", axis: "y" }, box: rectBox(f, rr(pole), g + 0.07, g + 6.5) });
    add({ id: `ctx:lamp${k}:arm`, name: `Street_Lamp_${k + 1}_Arm`, layer: "context", material: "aluminium_dark", storey: 0,
      box: rectBox(f, rr(st.toPlan(u - 40, u + 40, -ROAD_W - 530, -ROAD_W + 900)), g + 6.4, g + 6.5) });
    add({ id: `ctx:lamp${k}:head`, name: `Street_Lamp_${k + 1}_Head`, layer: "context", material: "lamp_shade", storey: 0,
      shape: { kind: "round", radius: 0.04 }, box: rectBox(f, rr(st.toPlan(u - 160, u + 160, -ROAD_W + 600, -ROAD_W + 1100)), g + 6.3, g + 6.42) });
  }

  // ---------------------------------------------------------------- neighbouring houses
  const plots: { u0: number; u1: number; v0: number; v1: number; facing: 1 | -1 }[] = [];
  // along the street, beyond the side lanes
  for (const dir of [-1, 1]) {
    for (let k = 0; k < 3; k++) {
      const u0 = dir > 0 ? st.F + LANE + k * (st.F + GAP) : -LANE - (k + 1) * st.F - k * GAP;
      plots.push({ u0, u1: u0 + st.F, v0: 0, v1: st.P, facing: 1 });
    }
  }
  // across the road, facing it
  for (let k = -3; k <= 3; k++) {
    const u0 = k * (st.F + GAP);
    plots.push({ u0, u1: u0 + st.F, v0: -ROAD_W - FOOTPATH - st.P, v1: -ROAD_W - FOOTPATH, facing: -1 });
  }
  // behind, beyond the back lane
  for (let k = -1; k <= 1; k++) {
    const u0 = k * (st.F + GAP);
    plots.push({ u0, u1: u0 + st.F, v0: st.P + LANE, v1: st.P + LANE + st.P, facing: 1 });
  }
  plots.forEach((p, i) => {
    if (!clear(st.toPlan(p.u0, p.u1, p.v0, p.v1))) return;
    neighbour(add, f, st, p, i, g);
  });
}

const rr = (r: R) => ({ x: r.x0, y: r.y0, w: r.x1 - r.x0, h: r.y1 - r.y0 });

/** One neighbouring house on its plot: the body set back from its road, a parapet, windows on every face, a
 * front door, a compound wall with a gate gap and a tree in the front yard. */
function neighbour(add: Add, f: Frame, st: Street, p: { u0: number; u1: number; v0: number; v1: number; facing: 1 | -1 }, i: number,
  g: number) {
  const seed = (i * 7919) % 13;
  const floors = 1 + (seed % 3);
  const tall = floors * 3.0;
  const paint = PAINTS[seed % PAINTS.length];
  const id = `ctx:n${i}`;
  // the road edge of this plot is at v1 for a plot across the road (facing -1), at v0 otherwise
  const front = p.facing > 0 ? p.v0 : p.v1;
  const inward = p.facing; // from the plot's road edge into it
  const vFront = front + inward * 2500; // front setback
  const vBack = (p.facing > 0 ? p.v1 : p.v0) - inward * 1000;
  const [b0, b1] = [p.u0 + 700, p.u1 - 700];
  const body = st.toPlan(b0, b1, vFront, vBack);
  add({ id: `${id}:body`, name: `Neighbour_${i + 1}_House`, layer: "context", material: paint, storey: 0, solid: true,
    box: rectBox(f, rr(body), g, g + tall) });
  // parapet coping and a floor band at each storey
  add({ id: `${id}:coping`, name: `Neighbour_${i + 1}_Parapet`, layer: "context", material: "plaster_band", storey: 0,
    box: rectBox(f, rr({ x0: body.x0 - 60, x1: body.x1 + 60, y0: body.y0 - 60, y1: body.y1 + 60 }), g + tall, g + tall + 0.9) });
  for (let s = 1; s < floors; s++) {
    add({ id: `${id}:band${s}`, name: `Neighbour_${i + 1}_Band_${s}`, layer: "context", material: "plaster_band", storey: 0,
      box: rectBox(f, rr({ x0: body.x0 - 40, x1: body.x1 + 40, y0: body.y0 - 40, y1: body.y1 + 40 }), g + s * 3.0 - 0.15, g + s * 3.0) });
  }
  // windows on every face of every storey, 40 mm proud, about every 2.6 m
  let w = 0;
  const faces: [string, number, number, number, boolean][] = [ // [name, along from, along to, fixed coord, along x]
    ["S", body.x0, body.x1, body.y0, true], ["N", body.x0, body.x1, body.y1, true], ["W", body.y0, body.y1, body.x0, false], ["E", body.y0, body.y1, body.x1, false],
  ];
  for (const [face, a0, a1, at, alongX] of faces) {
    const out = face === "S" || face === "W" ? -1 : 1;
    const n = Math.max(1, Math.floor((a1 - a0) / 2600));
    for (let s = 0; s < floors; s++) {
      for (let k = 0; k < n; k++) {
        const c = a0 + ((a1 - a0) * (k + 0.5)) / n;
        const [c0, c1] = [at, at + out * 40].sort((x, y) => x - y);
        const r = alongX ? { x0: c - 600, x1: c + 600, y0: c0, y1: c1 } : { x0: c0, x1: c1, y0: c - 600, y1: c + 600 };
        w += 1;
        add({ id: `${id}:w${w}`, name: `Neighbour_${i + 1}_Window_${w}`, layer: "context", material: "neighbour_window", storey: 0,
          box: rectBox(f, rr(r), g + s * 3.0 + 0.9, g + s * 3.0 + 2.1) });
      }
    }
  }
  // the front door, on the face toward its road
  const doorAt = (b0 + b1) / 2 + (seed % 2 ? 1 : -1) * (b1 - b0) * 0.25;
  add({ id: `${id}:door`, name: `Neighbour_${i + 1}_Door`, layer: "context", material: "timber_main_door", storey: 0,
    box: rectBox(f, rr(st.toPlan(doorAt - 500, doorAt + 500, vFront - inward * 50, vFront)), g, g + 2.1) });
  // compound wall along the road edge with a gate gap in front of the door, and a tree in the yard
  const wallV: [number, number] = [front, front + inward * 200];
  for (const [k, [u0, u1]] of [[p.u0, doorAt - 1500], [doorAt + 1500, p.u1]].entries()) {
    if (u1 - u0 < 300) continue;
    add({ id: `${id}:wall${k}`, name: `Neighbour_${i + 1}_CompoundWall_${k + 1}`, layer: "context", material: "plaster_exterior", storey: 0,
      solid: true, box: rectBox(f, rr(st.toPlan(u0, u1, wallV[0], wallV[1])), g, g + 1.2) });
  }
  const tu = seed % 2 ? p.u0 + 1800 : p.u1 - 1800;
  const tv = front + inward * 1300;
  add({ id: `${id}:trunk`, name: `Neighbour_${i + 1}_Tree_Trunk`, layer: "context", material: "bark", storey: 0, solid: true,
    shape: { kind: "cyl", axis: "y" }, box: rectBox(f, rr(st.toPlan(tu - 110, tu + 110, tv - 110, tv + 110)), g, g + 2.6) });
  for (const [k, [du, dv, sz, dh]] of [[0, 0, 2600, 0.6], [-650, 300, 1700, 0.2], [600, -250, 1600, 0.3]].entries()) {
    add({ id: `${id}:crown${k}`, name: `Neighbour_${i + 1}_Tree_Crown_${k + 1}`, layer: "context", material: "leaf", storey: 0,
      shape: { kind: "blob", seed: seed * 3 + k },
      box: rectBox(f, rr(st.toPlan(tu + du - sz / 2, tu + du + sz / 2, tv + dv - sz / 2, tv + dv + sz / 2)), g + 2.3 + dh, g + 2.3 + dh + sz * 0.8 / 1000) });
  }
}
