// The front of the house: what turns the plan's box of rooms into a street elevation. On the road side one bay
// is clad (stone, timber, brick or terracotta with the style) from the plinth to the parapet and framed by two
// fins and a beam; the windows on the road side get projecting box frames (their tops are the sunshades; see
// build.ts). Everything here stands just outside the walls the plan draws and leaves every opening clear: no room
// changes, and the 2D plan stays the source of every size.

import type { BuildingPlan, FloorPlan, Opening, WallSegment } from "../../lib/types";
import { type Frame, type Heights, type Part, rectBox, storeyWord } from "./model";
import { fromRect, type R, subtract } from "./rects";

/** The road-side face of the footprint: walls along ``axis`` whose outer face is at ``at``, outward ``sign``. */
export interface Front { axis: "h" | "v"; at: number; sign: 1 | -1; along: [number, number] }

export const CLAD_MM = 20; // cladding stands this far proud of the wall (less than a coping's overhang)
const FIN_W = 160;
const FIN_D = 350;
export const FRONT_PARAPET = 0.45; // the road-side parapet: solid to here, a glass railing above
export const RAIL_TOP = 1.04;
const CABIN = 2.7;

export function frontOf(plan: BuildingPlan): Front {
  const fp = fromRect(plan.plot.footprint);
  switch (plan.plot.road_side) {
    case "south": return { axis: "h", at: fp.y0, sign: -1, along: [fp.x0, fp.x1] };
    case "north": return { axis: "h", at: fp.y1, sign: 1, along: [fp.x0, fp.x1] };
    case "west": return { axis: "v", at: fp.x0, sign: -1, along: [fp.y0, fp.y1] };
    default: return { axis: "v", at: fp.x1, sign: 1, along: [fp.y0, fp.y1] };
  }
}

/** An outside wall whose outer face is the road-side face. */
export function onFront(w: WallSegment, front: Front): boolean {
  if (w.orientation !== front.axis || w.kind === "interior" || w.kind === "party") return false;
  const [c0, c1] = w.orientation === "h" ? [w.rect.y, w.rect.y + w.rect.h] : [w.rect.x, w.rect.x + w.rect.w];
  return Math.abs((front.sign < 0 ? c0 : c1) - front.at) < 2;
}

const alongOf = (r: { x: number; y: number; w: number; h: number }, front: Front): [number, number] =>
  front.axis === "h" ? [r.x, r.x + r.w] : [r.y, r.y + r.h];

/** A room cell that reaches the road-side face. */
function touches(r: { x: number; y: number; w: number; h: number }, front: Front): boolean {
  const [c0, c1] = front.axis === "h" ? [r.y, r.y + r.h] : [r.x, r.x + r.w];
  return Math.abs((front.sign < 0 ? c0 : c1) - front.at) < 2;
}

/** The bay to clad: the stair tower when it stands on the road side (it rises past the roof), else the narrowest
 * road-side room of the top floor that is a real bay (1.8 m up to 45 % of the front), else a strip at the end
 * away from the main door. None on a front too narrow to frame. */
export function accentBay(plan: BuildingPlan, front: Front): { span: [number, number]; stair: boolean } | null {
  const [f0, f1] = front.along;
  const width = f1 - f0;
  if (width < 4500) return null;
  const floors = [...plan.floors].filter((f) => f.level >= 0).sort((a, b) => a.level - b.level);
  if (!floors.length) return null;
  const clip = (s: [number, number]): [number, number] => [Math.max(f0, s[0]), Math.min(f1, s[1])];
  for (const fl of floors) {
    const stair = fl.rooms.find((r) => r.type === "staircase" && touches(r.rect, front));
    if (stair) return { span: clip(alongOf(stair.rect, front)), stair: true };
  }
  const top = floors[floors.length - 1];
  const rooms = top.rooms
    .filter((r) => touches(r.rect, front) && !["terrace", "void", "shaft", "lift"].includes(r.type))
    .map((r) => clip(alongOf(r.rect, front)))
    .filter(([a, b]) => b - a >= 1800 && b - a <= width * 0.45)
    .sort((p, q) => p[1] - p[0] - (q[1] - q[0]));
  if (rooms.length) return { span: rooms[0], stair: false };
  const door = floors[0].openings.find((o) => o.kind === "main_door");
  const at = door ? (front.axis === "h" ? door.center[0] : door.center[1]) : f0;
  return { span: at - f0 > f1 - at ? [f0, f0 + 1500] : [f1 - 1500, f1], stair: false };
}

/** Where a front opening and its frame, canopy or surround stand (along the face, and height above its floor, mm). */
function openingZone(o: Opening, H: Heights, front: Front): R {
  const a = front.axis === "h" ? o.center[0] : o.center[1];
  const win = o.kind === "window" || o.kind === "ventilator";
  const sill = win ? (o.sill_mm ?? 900) : 0;
  const head = o.head_mm ?? H.doorHead * 1000;
  const entrance = o.kind === "main_door" || o.kind === "side_door";
  const m = entrance ? 340 : 110;
  return { x0: a - o.width / 2 - m, x1: a + o.width / 2 + m, y0: win ? sill - 90 : -1, y1: head + (entrance ? 260 : 130) };
}

/** Facade parts of one storey (the cladding and the fins on its height), drawn with that storey's other parts. */
export function storeyFacade(add: (p: Part) => void, f: Frame, H: Heights, fl: FloorPlan, storey: number, elev: number,
  front: Front, bay: { span: [number, number]; stair: boolean } | null, cutTop: number, upward: Opening[][]) {
  if (!bay || storey < 0) return;
  const word = storeyWord(storey);
  const [b0, b1] = bay.span;
  const ground = storey === 0;
  const top = elev + H.storey;
  const box = (a0: number, a1: number, o0: number, o1: number, y0: number, y1: number) => {
    const [k0, k1] = [front.at + front.sign * o0, front.at + front.sign * o1].sort((p, q) => p - q);
    const r = front.axis === "h" ? { x: a0, y: k0, w: a1 - a0, h: k1 - k0 } : { x: k0, y: a0, w: k1 - k0, h: a1 - a0 };
    return rectBox(f, r, y0, Math.min(y1, cutTop));
  };
  // cladding on the bay where this storey has a road-side wall, less its openings
  const walls = fl.walls.filter((w) => onFront(w, front));
  const holes = fl.openings.filter((o) => walls.some((w) => w.id === o.wall_id)).map((o) => openingZone(o, H, front));
  let n = 0;
  for (const w of walls) {
    const [s0, s1] = alongOf(w.rect, front);
    const [a0, a1] = [Math.max(s0, b0), Math.min(s1, b1)];
    if (a1 - a0 < 50) continue;
    for (const p of subtract({ x0: a0, x1: a1, y0: 0, y1: (top - elev) * 1000 }, holes)) {
      if (p.x1 - p.x0 < 60 || p.y1 - p.y0 < 60) continue;
      const [y0, y1] = [elev + p.y0 / 1000, elev + p.y1 / 1000];
      if (Math.min(y1, cutTop) - y0 < 1e-3) continue;
      n += 1;
      add({ id: `s${storey}:clad:${w.id}:${n}`, name: `${word}_Cladding_${n}`, layer: "ext_wall", material: "cladding", storey,
        box: box(p.x0, p.x1, 0, CLAD_MM, y0, y1) });
    }
  }
  // the fins framing the bay: a fin runs down from the roof as far as no road-side opening is in its way, so a front
  // door on the ground floor still leaves a frame round the floors above
  for (const [k, [c0, c1]] of finSpans(bay.span, front, upward, H).entries()) {
    const y0 = ground ? 0 : elev;
    if (Math.min(top, cutTop) - y0 < 1e-3) continue;
    add({ id: `s${storey}:fin:${k}`, name: `${word}_FacadeFin_${k + 1}`, layer: "ext_wall", material: "plaster_accent", storey, solid: true,
      box: box(c0, c1, 0, FIN_D, y0, top) });
  }
}

/** The fins either side of the bay; a fin that would cross a road-side opening (or its frame) on any of the given
 * floors is left out. */
function finSpans(span: [number, number], front: Front, openings: Opening[][], H: Heights): [number, number][] {
  const [f0, f1] = front.along;
  const zones = openings.flat().map((o) => openingZone(o, H, front));
  const out: [number, number][] = [];
  for (const [a0, a1] of [[span[0] - FIN_W, span[0]], [span[1], span[1] + FIN_W]] as [number, number][]) {
    const [c0, c1] = [Math.max(f0, a0), Math.min(f1, a1)];
    if (c1 - c0 < 80) continue;
    if (zones.some((z) => z.x0 < c1 && c0 < z.x1)) continue;
    out.push([c0, c1]);
  }
  return out;
}

/** Above the roof: the cladding on the parapet (or up the stair cabin), the fins' tops and the beam across them. */
export function roofFacade(add: (p: Part) => void, f: Frame, H: Heights, roofTop: number, top: number, front: Front,
  bay: { span: [number, number]; stair: boolean } | null, cabin: boolean, topOpenings: Opening[]) {
  if (!bay) return;
  const [b0, b1] = bay.span;
  const tower = bay.stair && cabin;
  const box = (a0: number, a1: number, o0: number, o1: number, y0: number, y1: number) => {
    const [k0, k1] = [front.at + front.sign * o0, front.at + front.sign * o1].sort((p, q) => p - q);
    const r = front.axis === "h" ? { x: a0, y: k0, w: a1 - a0, h: k1 - k0 } : { x: k0, y: a0, w: k1 - k0, h: a1 - a0 };
    return rectBox(f, r, y0, y1);
  };
  const cladTop = tower ? roofTop + CABIN : roofTop + FRONT_PARAPET;
  add({ id: "roof:clad", name: "Roof_Cladding", layer: "roof", material: "cladding", storey: top,
    box: box(b0, b1, 0, CLAD_MM, roofTop, cladTop) });
  const frameTop = tower ? roofTop + CABIN + H.slab + 0.15 : roofTop + RAIL_TOP + 0.12;
  const fins = finSpans(bay.span, front, [topOpenings], H);
  fins.forEach(([c0, c1], k) => add({ id: `roof:fin:${k}`, name: `Roof_FacadeFin_${k + 1}`, layer: "roof", material: "plaster_accent",
    storey: top, solid: true, box: box(c0, c1, 0, FIN_D, roofTop, frameTop) }));
  // the beam across the bay's top, from fin to fin (or to the corner when the bay ends at one)
  if (fins.length) {
    const [a0, a1] = [Math.min(fins[0][0], b0), Math.max(fins[fins.length - 1][1], b1)];
    add({ id: "roof:beam", name: "Roof_FacadeBeam", layer: "roof", material: "plaster_accent", storey: top,
      box: box(a0, a1, 0, FIN_D, frameTop - 0.2, frameTop) });
  }
}
