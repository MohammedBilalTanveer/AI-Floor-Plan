// Canonical plan → 3D parts. Every size and position comes from the plan: room cells and clear rectangles,
// wall rectangles (the same ones the 2D sheet draws), openings with their sill / head heights and swings, stairs,
// and the heights in wall_spec. Walls are split around each opening, so doors and windows are real gaps.

import type { BuildingPlan, FloorPlan, Opening, RoomGeometry, WallSegment } from "../../lib/types";
import { accentBay, CLAD_MM, FRONT_PARAPET, type Front, frontOf, onFront, RAIL_TOP, roofFacade, storeyFacade } from "./facade";
import { furnitureParts } from "./furniture";
import { attachRefs } from "./identity";
import { surroundingParts } from "./surroundings";
import {
  type Box, type BuiltModel, type Frame, frameOf, type Heights, heightsOf, type MaterialKey, type Part, rectArea, rectBox,
  type RoomInfo, type Storey, storeyWord,
} from "./model";
import { edgeStrips, freeSpans, fromRect, intersect, type R, subtract } from "./rects";
import { stairGuard, stairHole, stairParts, stairWalk } from "./stairs";
import { BEAM_DEPTH, DEEP_BEAM, openFrame } from "./structure";

export interface BuildOptions {
  /** cutaway: this storey's walls stop ``height`` metres above its floor (the viewer hides what is above) */
  cut?: { storey: number; height: number } | null;
  /** scaled furniture (never part of the plan's geometry) */
  furniture?: boolean;
}

const OPEN_TYPES = new Set(["parking", "terrace"]);
const SHAFT_TYPES = new Set(["lift", "shaft"]);
const LINING_MM = 12; // interior plaster on the room side of an outside wall
const FINISH = 0.012; // floor finish thickness, m
const PARAPET = 0.9;
const RAILING = 1.05;
const WET = new Set(["bathroom", "utility"]);

const FLOOR_FINISH: Record<string, MaterialKey> = {
  bedroom: "wood_floor_light", study: "wood_floor_light",
  living: "tile_large", dining: "tile_large", family_lounge: "tile_large", lobby: "tile_large", passage: "tile_large",
  pooja: "stone_floor", staircase: "stone_floor",
  kitchen: "tile_neutral", store: "tile_neutral", utility: "tile_small", bathroom: "tile_small",
  terrace: "terracotta_tile", parking: "paving",
};

function camel(s: string): string {
  return s.replace(/[^A-Za-z0-9]+/g, " ").trim().split(" ").map((w) => w[0].toUpperCase() + w.slice(1)).join("") || "Room";
}

/** The plan floor a storey shows (an apartment's typical floor stands for several storeys). */
function floorAt(floors: FloorPlan[], storey: number): FloorPlan | undefined {
  return floors.find((f) => storey >= f.level && storey < f.level + (f.repeats ?? 1));
}

export function buildModel(plan: BuildingPlan, opts: BuildOptions = {}): BuiltModel {
  const f = frameOf(plan);
  const H = heightsOf(plan);
  const floors = [...plan.floors].sort((a, b) => a.level - b.level);
  const storeys: Storey[] = floors.flatMap((fl) => Array.from({ length: fl.repeats ?? 1 }, (_, k) => ({
    storey: fl.level + k, level: fl.level, source: fl.level, elevation: (fl.level + k) * H.storey,
    name: k === 0 ? fl.name : `${fl.name} · storey ${fl.level + k}`,
  })));
  const lowest = storeys[0].storey;
  const top = storeys[storeys.length - 1].storey;
  const basement = lowest < 0;
  const fp = fromRect(plan.plot.footprint);
  const parts: Part[] = [];
  const add = (p: Part) => parts.push(p);

  // a cut copy of a repeated floor gets its own parts (it no longer looks like the others)
  const cut = opts.cut ?? null;
  if (cut) {
    const s = storeys.find((x) => x.storey === cut.storey);
    if (s && s.source !== s.storey) s.source = s.storey;
  }
  const sources = [...new Set(storeys.map((s) => s.source))];
  // the lift car waits at the lowest floor the lift serves
  const liftBase = storeys.find((s) => floorAt(floors, s.storey)?.rooms.some((r) => r.type === "lift"))?.storey ?? null;
  // the road-side face, its accent bay and every opening on it (the bay's fins keep clear of all of them)
  const front = frontOf(plan);
  const bay = plan.plot.outline_mm ? null : accentBay(plan, front);
  const frontOpenings = floors.filter((fl) => fl.level >= 0)
    .map((fl) => ({ level: fl.level, openings: fl.openings.filter((o) => fl.walls.some((w) => w.id === o.wall_id && onFront(w, front))) }));
  const upward = (level: number) => frontOpenings.filter((x) => x.level >= level).map((x) => x.openings);

  /** Slab openings of a storey: the stair from the storey below, voids, and the lift / duct shafts. */
  const holesOf = (storey: number): R[] => {
    const fl = floorAt(floors, storey);
    if (!fl || storey <= lowest) return [];
    const below = floorAt(floors, storey - 1);
    const out: R[] = [];
    for (const st of [below?.stair, ...(below?.extra_stairs ?? [])]) {
      if (st && st.goes_up) out.push(...stairHole(st));
    }
    for (const r of fl.rooms) {
      if (r.type === "void" || SHAFT_TYPES.has(r.type)) out.push(fromRect(r.clear));
    }
    return out;
  };

  const cutTopOf = (storey: number) => (cut && cut.storey === storey ? storey * H.storey + cut.height : Infinity);
  // the site draws a compound wall with gates on the road side where the setback leaves room for one (siteParts)
  const plotR: R = { x0: 0, y0: 0, x1: plan.plot.width_x_mm, y1: plan.plot.depth_y_mm };
  const frontSetback = { south: fp.y0 - plotR.y0, north: plotR.y1 - fp.y1, west: fp.x0 - plotR.x0, east: plotR.x1 - fp.x1 }[plan.plot.road_side] ?? 0;
  const compoundFront = !plan.plot.outline_mm && frontSetback >= 600;

  for (const storey of sources) {
    const fl = floorAt(floors, storey)!;
    const elev = storey * H.storey;
    const word = storeyWord(storey);
    const rooms = new Map(fl.rooms.map((r) => [r.id, r]));
    const holes = holesOf(storey);
    const above = storey < top ? holesOf(storey + 1) : roofHoles(floors, top);
    const ground = storey === 0 && !basement;

    // ---------------------------------------------------------------- slab / plinth and floors
    if (ground) {
      const parking = fl.rooms.filter((r) => r.type === "parking").map((r) => fromRect(r.rect));
      subtract(fp, [...parking, ...holes]).forEach((r, i) => add({
        id: `s${storey}:plinth:${i}`, name: `${word}_Plinth_${i + 1}`, layer: "plinth", material: "stone_plinth", storey,
        box: rectBox(f, toRect(r), -H.plinth, 0),
      }));
    } else {
      subtract(fp, holes).forEach((r, i) => add({
        id: `s${storey}:slab:${i}`, name: `${word}_Slab_${i + 1}`, layer: "slab", material: "plaster_band", storey,
        box: rectBox(f, toRect(r), elev - H.slab, elev),
      }));
    }
    if (fl.car_lift) carLift(add, f, fl.car_lift, storey, elev, word, storey === lowest ? H.storey * (0 - storey) : 0);
    for (const r of fl.rooms) {
      if (r.type === "lift" && storey === liftBase) liftCar(add, f, r, storey, elev, word);
      if (r.type === "void" || SHAFT_TYPES.has(r.type)) continue;
      const atGrade = ground && r.type === "parking";
      const base = atGrade ? -H.plinth : elev;
      const area = atGrade ? fromRect(r.rect) : fromRect(r.clear);
      subtract(area, atGrade ? [] : holes).forEach((x, i) => add({
        id: `s${storey}:floor:${r.id}:${i}`, name: `${camel(r.name)}_${word}_Floor${i ? `_${i + 1}` : ""}`, layer: "floor",
        material: FLOOR_FINISH[r.type] ?? "tile_large", storey, roomId: r.id, box: rectBox(f, toRect(x), base, base + FINISH),
      }));
      // wall finishes at the floor: a tiled dado round a bathroom, a skirting of the floor's own tile elsewhere
      if (!OPEN_TYPES.has(r.type) && r.type !== "staircase") {
        const dado = WET.has(r.type);
        const top = Math.min(elev + (dado ? 2.1 : 0.1), cutTopOf(storey));
        wallFaces(r, fl, dado ? 14 : 20).forEach((x, i) => add({
          id: `s${storey}:${dado ? "dado" : "skirt"}:${r.id}:${i}`, name: `${camel(r.name)}_${word}_${dado ? "Tiles" : "Skirting"}_${i + 1}`,
          layer: "floor", material: dado ? "tile_wall" : FLOOR_FINISH[r.type] ?? "tile_large", storey, roomId: r.id,
          box: rectBox(f, toRect(x), elev, top),
        }));
      }
      if (!OPEN_TYPES.has(r.type)) {
        subtract(fromRect(r.clear), above).forEach((x, i) => add({
          id: `s${storey}:ceil:${r.id}:${i}`, name: `${camel(r.name)}_${word}_Ceiling${i ? `_${i + 1}` : ""}`, layer: "ceiling",
          material: "ceiling_white", storey, roomId: r.id, box: rectBox(f, toRect(x), elev + H.wall - 0.025, elev + H.wall - 0.005),
        }));
      }
    }

    // ---------------------------------------------------------------- walls, split around their openings
    const wallTop = elev + H.wall;
    const cutTop = cutTopOf(storey);
    const base = ground ? -H.plinth : elev;
    fl.walls.forEach((w, wi) => {
      const ops = fl.openings.filter((o) => o.wall_id === w.id);
      const types = w.rooms.map((id) => rooms.get(id)?.type ?? "");
      const railing = w.rooms.length === 2 && types.includes("void");
      const outer = w.kind !== "interior" && w.kind !== "party";
      const kindWord = w.kind === "interior" || w.kind === "party" ? "InteriorWall" : w.kind === "retaining" ? "RetainingWall" : "ExteriorWall";
      const name = `${word}_${kindWord}_${wi + 1}`;
      const extMat: MaterialKey = w.kind === "retaining" ? "concrete_neutral" : "plaster_exterior";
      const layer = outer ? "ext_wall" as const : "int_wall" as const;
      const height = Math.min(railing ? elev + RAILING : wallTop, cutTop);
      // the wall's along-axis extent, minus where another wall already stands (no doubled corners or junctions)
      const r = fromRect(w.rect);
      const [a0, a1] = w.orientation === "h" ? [r.x0, r.x1] : [r.y0, r.y1];
      const spans = freeSpans(a0, a1, junctions(fl.walls, wi));
      const gaps = ops.map((o) => gapOf(o, H, elev, railing)).filter((g) => g.hi - g.lo > 1);
      let piece = 0;
      let liningRoom: string | undefined; // the room a lining faces (its inside surface)
      const emit = (lo: number, hi: number, y0: number, y1: number, crossLo: number, crossHi: number, material: MaterialKey,
        lining = false) => {
        if (hi - lo < 1 || y1 - y0 < 1e-3) return;
        const box = w.orientation === "h"
          ? rectBox(f, { x: lo, y: crossLo, w: hi - lo, h: crossHi - crossLo }, y0, y1)
          : rectBox(f, { x: crossLo, y: lo, w: crossHi - crossLo, h: hi - lo }, y0, y1);
        piece += 1;
        add({ id: `s${storey}:${w.id}:${lining ? "lin" : "w"}${piece}`, name: `${name}${lining ? "_Lining" : ""}_${piece}`,
          layer: lining ? "int_wall" : layer, material, storey, box, solid: !lining, ...(lining ? { roomId: liningRoom } : {}) });
      };
      const [c0, c1] = w.orientation === "h" ? [r.y0, r.y1] : [r.x0, r.x1];
      const wallMat: MaterialKey = outer ? extMat : "plaster_interior";
      // vertical ranges of solid wall at an along-axis position: everything except the opening gaps there
      const solid = (y0: number, y1: number, cr0: number, cr1: number, mat: MaterialKey, lining: boolean, alongs: [number, number][]) => {
        for (const [s0, s1] of alongs) {
          const cuts = [...new Set([s0, s1, ...gaps.flatMap((g) => [g.lo, g.hi]).filter((v) => v > s0 && v < s1)])].sort((p, q) => p - q);
          for (let i = 0; i < cuts.length - 1; i++) {
            const mid = (cuts[i] + cuts[i + 1]) / 2;
            const g = gaps.find((x) => mid > x.lo && mid < x.hi);
            const ranges: [number, number][] = g ? [[y0, Math.min(y1, g.bottom)], [Math.max(y0, g.top), y1]] : [[y0, y1]];
            for (const [ya, yb] of ranges) {
              // an outside wall's plinth course below the floor is stone
              if (!lining && outer && ya < 0 && yb > 0 && ground) {
                emit(cuts[i], cuts[i + 1], ya, 0, cr0, cr1, "stone_plinth", lining);
                emit(cuts[i], cuts[i + 1], 0, yb, cr0, cr1, mat, lining);
              } else {
                emit(cuts[i], cuts[i + 1], ya, yb, cr0, cr1, ground && !lining && outer && yb <= 0 ? "stone_plinth" : mat, lining);
              }
            }
          }
        }
      };
      solid(base, height, c0, c1, wallMat, false, spans);
      // interior plaster lining on the room side of an outside wall (its outer face keeps the facade material)
      if (outer) {
        for (const rid of w.rooms) {
          const rm = rooms.get(rid);
          if (!rm || OPEN_TYPES.has(rm.type) || rm.type === "void" || SHAFT_TYPES.has(rm.type)) continue;
          const hiSide = w.orientation === "h" ? rm.rect.y + rm.rect.h / 2 > (c0 + c1) / 2 : rm.rect.x + rm.rect.w / 2 > (c0 + c1) / 2;
          const [l0, l1]: [number, number] = hiSide ? [c1, c1 + LINING_MM] : [c0 - LINING_MM, c0];
          const span: [number, number] = w.orientation === "h" ? [rm.clear.x, rm.clear.x + rm.clear.w] : [rm.clear.y, rm.clear.y + rm.clear.h];
          const alongs = freeSpans(Math.max(a0, span[0]), Math.min(a1, span[1]), []);
          liningRoom = rid;
          solid(elev, height, l0, l1, "plaster_interior", true, alongs);
        }
      }
      for (const o of ops) openingParts(add, f, H, w, o, rooms, storey, elev, word, cutTop, ground, onFront(w, front));
    });
    storeyFacade(add, f, H, fl, storey, elev, front, bay, cutTop, upward(fl.level));

    // ---------------------------------------------------------------- columns and beams under a slab over open space
    // (a stilt floor's parking: without them the floors above stand on the stair core alone and look afloat)
    const soffit = (storey + 1) * H.storey - H.slab;
    // a stilt parking's front gets its own gate unless a compound wall with a gate already stands in front of it
    const frame = openFrame(fl, storey, fp, subtract(fp, above), plan.plot.road_side, { gate: !compoundFront });
    frame.columns.forEach((c, i) => add({
      id: `s${storey}:col:${i}`, name: `${word}_Column_${i + 1}`, layer: "ext_wall", material: "plaster_exterior", storey, solid: true,
      box: rectBox(f, toRect(c), base, Math.min(soffit, cutTop)),
    }));
    if (soffit - BEAM_DEPTH < cutTop) {
      frame.beams.forEach((b, i) => add({
        id: `s${storey}:beam:${i}`, name: `${word}_Beam_${i + 1}`, layer: "ext_wall", material: "plaster_exterior", storey,
        box: rectBox(f, toRect(b), soffit - BEAM_DEPTH, soffit),
      }));
    }
    if (soffit - DEEP_BEAM < cutTop) {
      frame.deepBeams.forEach((b, i) => add({
        id: `s${storey}:beam:front${i}`, name: `${word}_FrontBeam_${i + 1}`, layer: "ext_wall", material: "plaster_exterior", storey,
        box: rectBox(f, toRect(b), soffit - DEEP_BEAM, soffit),
      }));
    }
    // the parking's back and sides, closed in between the columns up to the beam
    frame.infill.forEach((w, i) => add({
      id: `s${storey}:infill:${i}`, name: `${word}_ParkingWall_${i + 1}`, layer: "ext_wall", material: "plaster_exterior", storey,
      solid: true, box: rectBox(f, toRect(w), base, Math.min(soffit - BEAM_DEPTH, cutTop)),
    }));
    frame.gates.forEach((g, gi) => parkingGate(add, f, g.r, g.along, base, storey, word, gi, cutTop));

    // ---------------------------------------------------------------- stairs, terraces, furniture
    for (const st of [fl.stair, ...(fl.extra_stairs ?? [])]) {
      // cut open (cutaway, top, character): the flight shown up to the cut, as a plan draws it; the treads above
      // stood over the cut walls and hid the rooms round the stair
      if (st && st.goes_up) parts.push(...stairParts(f, st, storey, elev, `${word}_Stair`).filter((p) => p.box.min[1] < cutTopOf(storey)));
    }
    // where the stair from below arrives: a guard rail where the floor stops at the open well
    const below = storey > lowest ? floorAt(floors, storey - 1) : undefined;
    const goesOn = [fl.stair, ...(fl.extra_stairs ?? [])].some((st) => st && st.goes_up);
    for (const st of [below?.stair, ...(below?.extra_stairs ?? [])]) {
      if (st && st.goes_up) parts.push(...stairGuard(f, st, storey, elev, `${word}_Stair`, goesOn));
    }
    for (const r of fl.rooms.filter((x) => x.type === "terrace")) {
      edgeParapets(add, f, fp, fromRect(r.rect), elev, Math.min(elev + 1.0, cutTop), storey, `${word}_TerraceParapet`, "ext_wall",
        fl.walls.map((w) => fromRect(w.rect)));
    }
    if (opts.furniture !== false) {
      parts.push(...furnitureParts(f, fl, storey, elev, H, word, cutTop, plan.plot.road_side, above));
    }
  }

  // ---------------------------------------------------------------- roof, stair cabins, site
  const topFloor = floorAt(floors, top)!;
  const roofY = top * H.storey + H.wall;
  const roofTop = (top + 1) * H.storey;
  const roofHole = roofHoles(floors, top);
  const roofRects = subtract(fp, roofHole);
  roofRects.forEach((r, i) => add({
    id: `roof:${i}`, name: `Roof_Slab_${i + 1}`, layer: "roof", material: "roof_concrete", storey: top, box: rectBox(f, toRect(r), roofY, roofTop),
  }));
  // a parapet round the roof's own edge (also where it meets an open terrace below), not round a stair well
  const wells = roofHole.filter((h) => !topFloor.rooms.some((r) => r.type === "terrace" && intersect(fromRect(r.rect), h)));
  edgeStrips(roofRects, wells, 150).forEach((r, i) => {
    // on the road side a low parapet with a glass railing over it; elsewhere a solid one
    const glass = onFrontEdge(r, front);
    const solidTop = roofTop + (glass ? FRONT_PARAPET : PARAPET);
    add({
      id: `roof:parapet:${i}`, name: `Roof_Parapet_${i + 1}`, layer: "roof", material: "plaster_exterior", storey: top, solid: true,
      box: rectBox(f, toRect(r), roofTop, solidTop),
    });
    add({ id: `roof:coping:${i}`, name: `Roof_Coping_${i + 1}`, layer: "roof", material: "plaster_band", storey: top,
      box: coping(f, r, solidTop) });
    if (glass) {
      const mid = front.axis === "h" ? (r.y0 + r.y1) / 2 : (r.x0 + r.x1) / 2;
      const thin = (t: number): R => (front.axis === "h" ? { ...r, y0: mid - t / 2, y1: mid + t / 2 } : { ...r, x0: mid - t / 2, x1: mid + t / 2 });
      add({ id: `roof:railglass:${i}`, name: `Roof_GlassRailing_${i + 1}`, layer: "roof", material: "rail_glass", storey: top, solid: true,
        box: rectBox(f, toRect(thin(12)), solidTop + 0.06, roofTop + RAIL_TOP - 0.04) });
      add({ id: `roof:rail:${i}`, name: `Roof_HandRail_${i + 1}`, layer: "roof", material: "steel", storey: top,
        shape: { kind: "round", radius: 0.02 }, box: rectBox(f, toRect(thin(50)), roofTop + RAIL_TOP - 0.04, roofTop + RAIL_TOP) });
    }
  });
  let cabins = 0;
  for (const st of [topFloor.stair, ...(topFloor.extra_stairs ?? [])]) {
    const room = st && st.goes_up ? topFloor.rooms.find((r) => r.id === st.room_id) : undefined;
    if (room) {
      cabin(add, f, fromRect(room.rect), roofTop, top, "Roof_StairCabin", H);
      cabins += 1;
    }
  }
  roofFacade(add, f, H, roofTop, top, front, bay, cabins > 0, frontOpenings.find((x) => x.level === topFloor.level)?.openings ?? []);
  for (const room of topFloor.rooms.filter((r) => r.type === "lift")) {
    add({ id: `roof:liftroom:${room.id}`, name: "Roof_LiftMachineRoom", layer: "roof", material: "plaster_exterior", storey: top,
      box: rectBox(f, room.rect, roofTop, roofTop + 1.8) });
  }
  if (!plan.plot.outline_mm) {
    siteParts(add, plan, f, H);
    surroundingParts(add, plan, f, H);
  }
  if (basement) {
    // the sides of the excavation round a basement, seen when the cutaway looks down into it
    const t = 200;
    const sides: R[] = [{ x0: fp.x0 - t, x1: fp.x1 + t, y0: fp.y0 - t, y1: fp.y0 }, { x0: fp.x0 - t, x1: fp.x1 + t, y0: fp.y1, y1: fp.y1 + t },
      { x0: fp.x0 - t, x1: fp.x0, y0: fp.y0, y1: fp.y1 }, { x0: fp.x1, x1: fp.x1 + t, y0: fp.y0, y1: fp.y1 }];
    sides.forEach((r, i) => add({ id: `site:excavation:${i}`, name: `Site_Excavation_${i + 1}`, layer: "site", material: "concrete_neutral",
      storey: 0, box: rectBox(f, toRect(r), lowest * H.storey - H.slab, -H.plinth - 0.05) }));
  }

  // ---------------------------------------------------------------- what the viewer needs besides the parts
  const roomInfo: RoomInfo[] = storeys.flatMap((s) => {
    const fl = floorAt(floors, s.storey)!;
    return fl.rooms.map((r) => {
      const a = rectArea(f, r.clear);
      return {
        id: r.id, name: r.name, type: r.type, storey: s.storey, level: fl.level, area: a,
        floorY: s.elevation, ceilingY: s.elevation + H.wall,
        center: [(a[0] + a[2]) / 2, s.elevation + 1.2, (a[1] + a[3]) / 2] as [number, number, number],
        clearMm: { w: r.clear.w, h: r.clear.h }, areaM2: r.clear_area_m2, unit: r.unit ?? null,
      };
    });
  });
  const fpArea = rectArea(f, plan.plot.footprint);
  const bounds: Box = {
    min: [fpArea[0], basement ? lowest * H.storey - H.slab : -H.plinth, fpArea[1]],
    max: [fpArea[2], roofTop + PARAPET, fpArea[3]],
  };
  const plotArea = rectArea(f, { x: 0, y: 0, w: plan.plot.width_x_mm, h: plan.plot.depth_y_mm });
  // the stairs as a walker climbs them, on every storey (a repeated floor's too), and the openings each leaves in
  // the floor above (elsewhere a walker stands on that floor)
  const stairWalks = storeys.flatMap((s) => {
    const fl = floorAt(floors, s.storey)!;
    return [fl.stair, ...(fl.extra_stairs ?? [])].filter((st) => st && st.goes_up && s.storey < top)
      .map((st) => ({ ...stairWalk(f, st!, s.storey, s.elevation, H.storey), holes: stairHole(st!).map((h) => rectArea(f, toRect(h))) }));
  });
  attachRefs(parts, plan);
  return { parts, stairWalks, storeys, rooms: roomInfo, bounds, footprint: fpArea, plot: plotArea, entrance: entranceOf(plan, f),
    porch: porchOf(plan, f, H), heights: H };
}

/** A strip of the roof's parapet along the road-side face. */
function onFrontEdge(r: R, front: Front): boolean {
  const long = front.axis === "h" ? r.x1 - r.x0 > r.y1 - r.y0 : r.y1 - r.y0 > r.x1 - r.x0;
  const [c0, c1] = front.axis === "h" ? [r.y0, r.y1] : [r.x0, r.x1];
  return long && Math.abs((front.sign < 0 ? c0 : c1) - front.at) < 2;
}

const PRIORITY = (w: WallSegment) => (w.kind === "interior" ? 1 : 2);

/** A wall's thickness interval and its along-axis interval (plan mm). */
function band(x: WallSegment): [number, number] {
  return x.orientation === "h" ? [x.rect.y, x.rect.y + x.rect.h] : [x.rect.x, x.rect.x + x.rect.w];
}
function run(x: WallSegment): [number, number] {
  return x.orientation === "h" ? [x.rect.x, x.rect.x + x.rect.w] : [x.rect.y, x.rect.y + x.rect.h];
}
function meets(a: WallSegment, b: WallSegment): boolean {
  return intersect(fromRect(a.rect), fromRect(b.rect)) !== null;
}

/** ``x`` and the walls continuing it on the same line that also reach ``other``. */
function line(walls: WallSegment[], x: WallSegment, other: WallSegment): WallSegment[] {
  const [b0, b1] = band(x);
  return walls.filter((p) => p.orientation === x.orientation && Math.abs(band(p)[0] - b0) < 1 && Math.abs(band(p)[1] - b1) < 1
    && meets(p, other));
}

/** The group of walls spans the target's whole thickness where they meet. */
function covers(group: WallSegment[], target: WallSegment): boolean {
  const [t0, t1] = band(target);
  return freeSpans(t0, t1, group.map(run)).length === 0;
}

/** Along-axis stretches of wall ``i`` that other walls already fill, so each junction is built once: where two
 * walls cross, the one whose line spans the other's whole thickness keeps the junction (outside walls over
 * interior ones, then horizontal over vertical, when both could); an earlier wall on the same line keeps an overlap. */
function junctions(walls: WallSegment[], i: number): [number, number][] {
  const w = walls[i];
  const out: [number, number][] = [];
  walls.forEach((p, j) => {
    if (j === i || !meets(p, w)) return;
    if (p.orientation === w.orientation) {
      if (j < i) out.push(run(p));
      return;
    }
    const coverW = covers(line(walls, p, w), w);
    const coverP = covers(line(walls, w, p), p);
    const pWins = PRIORITY(p) > PRIORITY(w) || (PRIORITY(p) === PRIORITY(w) && w.orientation === "v");
    if (coverW && (!coverP || pWins)) out.push(band(p));
  });
  return out;
}

function toRect(r: R) {
  return { x: r.x0, y: r.y0, w: r.x1 - r.x0, h: r.y1 - r.y0 };
}

/** Roof openings: top-floor terraces are open to the sky, and a stair that keeps rising ends in a cabin. */
function roofHoles(floors: FloorPlan[], top: number): R[] {
  const fl = floorAt(floors, top);
  if (!fl) return [];
  const out = fl.rooms.filter((r) => r.type === "terrace").map((r) => fromRect(r.rect));
  for (const st of [fl.stair, ...(fl.extra_stairs ?? [])]) if (st && st.goes_up) out.push(...stairHole(st));
  return out;
}

interface Gap { lo: number; hi: number; bottom: number; top: number }

/** Where an opening interrupts its wall: along-axis span and the heights it is open between. */
function gapOf(o: Opening, H: Heights, elev: number, railing: boolean): Gap {
  const along = o.orientation === "h" ? o.center[0] : o.center[1];
  const win = o.kind === "window" || o.kind === "ventilator";
  const sill = win ? (o.sill_mm ?? 900) / 1000 : 0;
  const head = (o.head_mm ?? H.doorHead * 1000) / 1000;
  return { lo: along - o.width / 2, hi: along + o.width / 2, bottom: elev + sill, top: railing ? elev + RAILING : elev + head };
}

/** Frames, glass, leaves, sills and sunshades for one opening. */
function openingParts(add: (p: Part) => void, f: Frame, H: Heights, w: WallSegment, o: Opening, rooms: Map<string, RoomGeometry>,
  storey: number, elev: number, word: string, cutTop: number, ground: boolean, front: boolean) {
  const along = o.orientation === "h" ? o.center[0] : o.center[1];
  const a0 = along - o.width / 2;
  const a1 = along + o.width / 2;
  const [c0, c1] = o.orientation === "h" ? [w.rect.y, w.rect.y + w.rect.h] : [w.rect.x, w.rect.x + w.rect.w];
  const mid = (c0 + c1) / 2;
  const g = gapOf(o, H, elev, false);
  const tag = `${word}_${o.kind === "window" || o.kind === "ventilator" ? "Window" : o.kind === "opening" ? "Opening" : o.kind === "main_door" ? "MainDoor" : "Door"}_${o.id}`;
  let n = 0;
  const box = (lo: number, hi: number, cr0: number, cr1: number, y0: number, y1: number, material: MaterialKey, layer: Part["layer"], label: string,
    solid = false) => {
    const yb = Math.min(y1, cutTop);
    if (yb - y0 < 1e-3) return;
    const [l, h] = lo < hi ? [lo, hi] : [hi, lo];
    const [k0, k1] = cr0 < cr1 ? [cr0, cr1] : [cr1, cr0];
    n += 1;
    add({ id: `s${storey}:${o.id}:${n}`, name: `${tag}_${label}`, label, layer, material, storey, solid,
      box: o.orientation === "h" ? rectBox(f, { x: l, y: k0, w: h - l, h: k1 - k0 }, y0, yb) : rectBox(f, { x: k0, y: l, w: k1 - k0, h: h - l }, y0, yb) });
  };
  // the outside of a boundary wall (for sills and sunshades): away from the room it serves
  const room = rooms.get(o.rooms[0]);
  const roomHigh = room ? (o.orientation === "h" ? room.rect.y + room.rect.h / 2 : room.rect.x + room.rect.w / 2) > mid : true;
  const outSign = roomHigh ? -1 : 1;
  const outFace = outSign > 0 ? c1 : c0;
  const exterior = w.kind === "exterior" && o.rooms.length === 1;

  if (o.kind === "window" || o.kind === "ventilator") {
    const fw = 50; // frame section, mm
    const fd = 70;
    const frost = o.kind === "ventilator" || (room && (room.type === "bathroom" || room.type === "utility"));
    box(a0, a1, mid - fd / 2, mid + fd / 2, g.bottom, g.bottom + fw / 1000, "aluminium_dark", "window", "FrameBottom");
    box(a0, a1, mid - fd / 2, mid + fd / 2, g.top - fw / 1000, g.top, "aluminium_dark", "window", "FrameTop");
    box(a0, a0 + fw, mid - fd / 2, mid + fd / 2, g.bottom, g.top, "aluminium_dark", "window", "FrameLeft");
    box(a1 - fw, a1, mid - fd / 2, mid + fd / 2, g.bottom, g.top, "aluminium_dark", "window", "FrameRight");
    if (o.width > 1200) box(along - fw / 2, along + fw / 2, mid - fd / 2, mid + fd / 2, g.bottom, g.top, "aluminium_dark", "window", "Mullion");
    box(a0 + fw, a1 - fw, mid - 4, mid + 4, g.bottom + fw / 1000, g.top - fw / 1000, frost ? "frosted_glass" : "clear_glass", "glass", "Glass");
    if (exterior && front && o.kind === "window") {
      // a projecting box frame round a road-side window: its top shades it, its sides and sill frame it
      const out = (d: number) => outFace + outSign * d;
      const [t, d] = [100, 420];
      box(a0 - t, a1 + t, out(0), out(d), g.top + 0.02, g.top + 0.14, "plaster_accent", "window", "BoxTop");
      box(a0 - t, a0, out(0), out(d), g.bottom - 0.08, g.top + 0.02, "plaster_accent", "window", "BoxLeft");
      box(a1, a1 + t, out(0), out(d), g.bottom - 0.08, g.top + 0.02, "plaster_accent", "window", "BoxRight");
      box(a0 - t, a1 + t, out(0), out(d), g.bottom - 0.08, g.bottom, "plaster_accent", "window", "BoxSill");
    } else if (exterior) {
      box(a0 - 40, a1 + 40, outFace, outFace + outSign * 40, g.bottom - 0.03, g.bottom, "sill_stone", "window", "Sill");
      if (o.kind === "window") {
        box(a0 - 150, a1 + 150, outFace, outFace + outSign * 450, g.top + 0.1, g.top + 0.17, "plaster_band", "window", "Sunshade");
      }
    }
    if (exterior && ground && o.kind === "window") {
      // a safety grill just inside the outer face, as ground-floor windows have: flat bars and two rails
      const inner = (d: number) => outFace - outSign * d;
      const bars = Math.max(2, Math.round((a1 - a0 - 2 * fw) / 120));
      for (let k = 1; k < bars; k++) {
        const at = a0 + fw + ((a1 - a0 - 2 * fw) * k) / bars;
        box(at - 8, at + 8, inner(22), inner(40), g.bottom + fw / 1000, g.top - fw / 1000, "aluminium_dark", "window", `GrillBar${k}`);
      }
      for (const [k, y] of [[1, g.bottom + 0.3], [2, g.top - 0.35]] as const) {
        box(a0 + fw, a1 - fw, inner(18), inner(44), y, y + 0.03, "aluminium_dark", "window", `GrillRail${k}`);
      }
    }
    return;
  }
  if (o.kind === "opening") {
    if (o.rooms.some((id) => rooms.get(id)?.type === "lift")) {
      // the landing: the lift's sliding doors, shut (solid: nobody walks into the shaft), a steel frame round them,
      // the floor indicator over them and the call button beside them, on the lobby's side
      box(a0, along, mid - 30, mid + 30, g.bottom, g.top, "steel_lift", "door", "LiftDoorLeft", true);
      box(along, a1, mid - 30, mid + 30, g.bottom, g.top, "steel_lift", "door", "LiftDoorRight", true);
      const hall = o.rooms.map((id) => rooms.get(id)).find((r) => r && r.type !== "lift");
      if (hall) {
        const hallHigh = (o.orientation === "h" ? hall.rect.y + hall.rect.h / 2 : hall.rect.x + hall.rect.w / 2) > mid;
        const face = hallHigh ? c1 : c0;
        const out = (d: number) => face + (hallHigh ? 1 : -1) * d;
        box(a0 - 80, a0, out(0), out(25), g.bottom, g.top + 0.08, "steel_lift", "door", "LiftFrameLeft");
        box(a1, a1 + 80, out(0), out(25), g.bottom, g.top + 0.08, "steel_lift", "door", "LiftFrameRight");
        box(a0 - 80, a1 + 80, out(0), out(25), g.top, g.top + 0.08, "steel_lift", "door", "LiftFrameHead");
        box(along - 160, along + 160, out(0), out(30), g.top + 0.14, g.top + 0.26, "screen", "door", "LiftIndicator");
        box(along - 60, along + 60, out(30), out(34), g.top + 0.17, g.top + 0.23, "led_strip", "door", "LiftIndicatorDigits");
        box(a1 + 160, a1 + 260, out(0), out(15), g.bottom + 1.0, g.bottom + 1.25, "steel", "door", "LiftCallPanel");
        box(a1 + 185, a1 + 235, out(15), out(25), g.bottom + 1.1, g.bottom + 1.15, "light_panel", "door", "LiftCallButton");
      }
    }
    return;
  }
  // door: frame, and the leaf drawn open as on the 2D sheet (hinged on the swing side)
  const main = o.kind === "main_door";
  const fw = 60;
  box(a0, a0 + fw, mid - 60, mid + 60, g.bottom, g.top, "door_frame", "door", "JambLeft");
  box(a1 - fw, a1, mid - 60, mid + 60, g.bottom, g.top, "door_frame", "door", "JambRight");
  box(a0, a1, mid - 60, mid + 60, g.top - 0.06, g.top, "door_frame", "door", "Head");
  const sign = o.swing_sign ?? 1;
  const face = sign > 0 ? c1 : c0;
  const hingeAt = o.hinge === "end" ? a1 - fw : a0 + fw;
  const leafW = o.width - 2 * fw;
  const lt = main ? 50 : 38;
  const [l0, l1] = o.hinge === "end" ? [hingeAt - lt, hingeAt] : [hingeAt, hingeAt + lt];
  box(l0, l1, face, face + sign * leafW, g.bottom + 0.01, g.top - 0.07, main ? "timber_main_door" : "timber_door", "door", "Leaf");
  const handleCr = face + sign * (leafW - 80);
  box(l0 - 25, l1 + 25, handleCr - 12, handleCr + 12, elev + 0.98, elev + 1.04, "aluminium_dark", "door", "Handle");
  if (main && exterior) {
    // a stone surround round the main door, and a wall light either side of it
    const out = (d: number) => outFace + outSign * d;
    const base = ground ? 0 : g.bottom;
    box(a0 - 180, a0, out(0), out(CLAD_MM + 15), base, g.top + 0.12, "cladding", "door", "SurroundLeft");
    box(a1, a1 + 180, out(0), out(CLAD_MM + 15), base, g.top + 0.12, "cladding", "door", "SurroundRight");
    box(a0 - 180, a1 + 180, out(0), out(CLAD_MM + 15), g.top, g.top + 0.12, "cladding", "door", "SurroundHead");
    for (const [k, at] of [["Left", a0 - 300], ["Right", a1 + 300]] as const) {
      box(at - 55, at + 55, out(0), out(30), g.bottom + 1.72, g.bottom + 2.0, "aluminium_dark", "door", `WallLight${k}Plate`);
      box(at - 45, at + 45, out(30), out(110), g.bottom + 1.75, g.bottom + 1.97, "lamp_shade", "door", `WallLight${k}`);
    }
  }
  if ((main || o.kind === "side_door") && exterior) {
    // canopy over the entrance, and steps up to the plinth
    box(a0 - 300, a1 + 300, outFace, outFace + outSign * 900, g.top + 0.12, g.top + 0.24, "plaster_band", "door", "Canopy");
    if (ground && H.plinth > 0.05) {
      const steps = Math.max(1, Math.round(H.plinth / 0.15));
      const rise = H.plinth / steps;
      for (let k = 0; k < steps; k++) {
        const depth = (steps - k) * 300;
        box(a0 - 200, a1 + 200, outFace, outFace + outSign * depth, -H.plinth, -H.plinth + (k + 1) * rise, "stone_plinth", "plinth", `Step${k + 1}`);
      }
    }
  }
}

/** A car lift (basement parking): its steel platform on this floor and, from the lowest floor it serves, the four
 * guide posts up past the floor above (``rise``: from this floor up to the ground). */
function carLift(add: (p: Part) => void, f: Frame, c: { x: number; y: number; w: number; h: number }, storey: number, elev: number,
  word: string, rise: number) {
  const plate = { x: c.x + 60, y: c.y + 60, w: c.w - 120, h: c.h - 120 };
  add({ id: `s${storey}:carlift:plate`, name: `${word}_CarLift_Platform`, layer: "stair", material: "steel", storey,
    box: rectBox(f, plate, elev + 0.01, elev + 0.09) });
  if (rise <= 0) return;
  const post = 140;
  for (const [px, py] of [[c.x, c.y], [c.x + c.w - post, c.y], [c.x, c.y + c.h - post], [c.x + c.w - post, c.y + c.h - post]]) {
    add({ id: `s${storey}:carlift:post:${px}:${py}`, name: `${word}_CarLift_Post`, layer: "stair", material: "steel_lift", storey,
      box: rectBox(f, { x: px, y: py, w: post, h: post }, elev, elev + rise + 2.4) });
  }
}

/** The lift car in its shaft, at a landing: a steel cab with its ceiling light, on a pit floor (seen from the floors
 * above, down the shaft, behind the landing doors). */
function liftCar(add: (p: Part) => void, f: Frame, r: RoomGeometry, storey: number, elev: number, word: string) {
  const c = fromRect(r.clear);
  const gap = 90; // running clearance round the car
  const car: R = { x0: c.x0 + gap, x1: c.x1 - gap, y0: c.y0 + gap, y1: c.y1 - gap };
  if (car.x1 - car.x0 < 600 || car.y1 - car.y0 < 600) return;
  const part = (k: string, rr: R, y0: number, y1: number, material: MaterialKey) => add({ id: `s${storey}:lift:${r.id}:${k}`,
    name: `${word}_LiftCar_${k}`, layer: "stair", material, storey, box: rectBox(f, toRect(rr), elev + y0, elev + y1) });
  part("Pit", c, -0.15, -0.001, "concrete_neutral");
  part("Floor", car, 0, 0.05, "steel");
  const t = 30;
  part("WallS", { ...car, y1: car.y0 + t }, 0.05, 2.2, "steel_lift");
  part("WallN", { ...car, y0: car.y1 - t }, 0.05, 2.2, "steel_lift");
  part("WallW", { ...car, x1: car.x0 + t, y0: car.y0 + t, y1: car.y1 - t }, 0.05, 2.2, "steel_lift");
  part("WallE", { ...car, x0: car.x1 - t, y0: car.y0 + t, y1: car.y1 - t }, 0.05, 2.2, "steel_lift");
  part("Roof", car, 2.2, 2.26, "steel_lift");
  part("Light", { x0: car.x0 + 200, x1: car.x1 - 200, y0: car.y0 + 200, y1: car.y1 - 200 }, 2.18, 2.2, "light_panel");
}

/** Low parapets where a rectangle meets the footprint's edge (terraces, the roof). */
function edgeParapets(add: (p: Part) => void, f: Frame, fp: R, r: R, y0: number, y1: number, storey: number, name: string,
  layer: Part["layer"] = "ext_wall", walls: R[] = []) {
  const t = 150;
  const sides: [string, R][] = [];
  if (Math.abs(r.y0 - fp.y0) < 1) sides.push(["S", { x0: r.x0, y0: r.y0, x1: r.x1, y1: r.y0 + t }]);
  if (Math.abs(r.y1 - fp.y1) < 1) sides.push(["N", { x0: r.x0, y0: r.y1 - t, x1: r.x1, y1: r.y1 }]);
  if (Math.abs(r.x0 - fp.x0) < 1) sides.push(["W", { x0: r.x0, y0: r.y0 + t, x1: r.x0 + t, y1: r.y1 - t }]);
  if (Math.abs(r.x1 - fp.x1) < 1) sides.push(["E", { x0: r.x1 - t, y0: r.y0 + t, x1: r.x1, y1: r.y1 - t }]);
  for (const [s, x] of sides) {
    if (y1 - y0 < 1e-3) continue;
    subtract(x, walls).forEach((piece, i) => {
      add({ id: `s${storey}:${name}:${s}:${x.x0}:${x.y0}:${i}`, name: `${name}_${s}${i ? `_${i + 1}` : ""}`,
        layer, material: "plaster_exterior", storey, solid: true, box: rectBox(f, toRect(piece), y0, y1) });
      if (y1 - y0 > 0.95) {
        add({ id: `s${storey}:${name}:${s}:${x.x0}:${x.y0}:${i}:cap`, name: `${name}_${s}_Coping${i ? `_${i + 1}` : ""}`,
          layer, material: "plaster_band", storey, box: coping(f, piece, y1) });
      }
    });
  }
}

/** A small room on the roof over a stair that keeps rising (the way up to the terrace). */
function cabin(add: (p: Part) => void, f: Frame, cell: R, y0: number, storey: number, name: string, H: Heights) {
  const t = 150;
  const y1 = y0 + 2.7;
  const walls: R[] = [
    { x0: cell.x0, y0: cell.y0, x1: cell.x1, y1: cell.y0 + t }, { x0: cell.x0, y0: cell.y1 - t, x1: cell.x1, y1: cell.y1 },
    { x0: cell.x0, y0: cell.y0 + t, x1: cell.x0 + t, y1: cell.y1 - t }, { x0: cell.x1 - t, y0: cell.y0 + t, x1: cell.x1, y1: cell.y1 - t },
  ];
  walls.forEach((w, i) => add({ id: `roof:${name}:${cell.x0}:${i}`, name: `${name}_Wall${i + 1}`, layer: "roof", material: "plaster_exterior",
    storey, box: rectBox(f, toRect(w), y0, y1) }));
  add({ id: `roof:${name}:${cell.x0}:top`, name: `${name}_Roof`, layer: "roof", material: "roof_concrete", storey,
    box: rectBox(f, toRect(cell), y1, y1 + H.slab) });
  // the overhead water tank most Indian houses keep on the stair cabin
  const d = Math.min(1100, cell.x1 - cell.x0 - 400, cell.y1 - cell.y0 - 400);
  if (d >= 700) {
    const [cx, cy] = [(cell.x0 + cell.x1) / 2, (cell.y0 + cell.y1) / 2];
    add({ id: `roof:${name}:${cell.x0}:tank`, name: `${name}_WaterTank`, layer: "roof", material: "tank", storey,
      shape: { kind: "cyl", axis: "y" }, box: rectBox(f, { x: cx - d / 2, y: cy - d / 2, w: d, h: d }, y1 + H.slab, y1 + H.slab + d * 1.15 / 1000) });
  }
}

/** A cap slightly wider than a parapet or a compound wall, along its length. */
function coping(f: Frame, r: R, y: number): Box {
  const along = r.x1 - r.x0 >= r.y1 - r.y0;
  const c = along ? { ...r, y0: r.y0 - 25, y1: r.y1 + 25 } : { ...r, x0: r.x0 - 25, x1: r.x1 + 25 };
  // the caps of crossing walls overlap at the corners: one sits a hair lower so their tops never fight
  return rectBox(f, toRect(c), y, y + (along ? 0.06 : 0.058));
}

/** Strips ``t`` mm deep inside a room's clear rectangle, along the faces of the walls round it, less its doors. */
function wallFaces(room: RoomGeometry, fl: FloorPlan, t: number): R[] {
  const c = fromRect(room.clear);
  const walls = new Map(fl.walls.map((w) => [w.id, w]));
  const out: R[] = [];
  const near = (a: number, b: number) => Math.abs(a - b) < 15;
  const sides: { s: "S" | "N" | "W" | "E"; h: boolean; face: (w: R) => boolean }[] = [
    { s: "S", h: true, face: (w) => near(w.y1, c.y0) }, { s: "N", h: true, face: (w) => near(w.y0, c.y1) },
    { s: "W", h: false, face: (w) => near(w.x1, c.x0) }, { s: "E", h: false, face: (w) => near(w.x0, c.x1) },
  ];
  for (const { s, h, face } of sides) {
    // where a wall stands along this side
    const covered = fl.walls.filter((w) => (w.orientation === "h") === h && face(fromRect(w.rect)))
      .map((w) => (h ? [w.rect.x, w.rect.x + w.rect.w] : [w.rect.y, w.rect.y + w.rect.h]) as [number, number]);
    const doors = fl.openings.filter((o) => o.rooms.includes(room.id) && o.kind !== "window" && o.kind !== "ventilator"
      && (o.orientation === "h") === h && walls.has(o.wall_id) && face(fromRect(walls.get(o.wall_id)!.rect)))
      .map((o) => { const a = h ? o.center[0] : o.center[1]; return [a - o.width / 2, a + o.width / 2] as [number, number]; });
    const [a0, a1] = h ? [c.x0, c.x1] : [c.y0 + t, c.y1 - t];
    const gaps = [...doors, ...freeSpans(a0, a1, covered)];
    for (const [p0, p1] of freeSpans(a0, a1, gaps)) {
      if (p1 - p0 < 20) continue;
      out.push(h ? { x0: p0, x1: p1, y0: s === "S" ? c.y0 : c.y1 - t, y1: s === "S" ? c.y0 + t : c.y1 }
        : { y0: p0, y1: p1, x0: s === "W" ? c.x0 : c.x1 - t, x1: s === "W" ? c.x0 + t : c.x1 });
    }
  }
  return out;
}

const GATE_HEIGHT = 2.1;

/** A large steel gate of two leaves across a stilt parking's road front: a frame of rails and stiles filled with
 * upright bars, standing in the middle of ``strip`` (between the front columns) from ``base``, cut at ``cutTop``. */
function parkingGate(add: (p: Part) => void, f: Frame, strip: R, along: "x" | "y", base: number, storey: number, word: string,
  gi: number, cutTop = Infinity) {
  const [a0, a1] = along === "x" ? [strip.x0, strip.x1] : [strip.y0, strip.y1];
  const mid = along === "x" ? (strip.y0 + strip.y1) / 2 : (strip.x0 + strip.x1) / 2;
  const top = base + GATE_HEIGHT;
  const piece = (s0: number, s1: number, depth: number): R => (along === "x"
    ? { x0: s0, x1: s1, y0: mid - depth / 2, y1: mid + depth / 2 } : { x0: mid - depth / 2, x1: mid + depth / 2, y0: s0, y1: s1 });
  const part = (label: string, r: R, y0: number, y1: number) => {
    const hi = Math.min(y1, cutTop);
    if (hi - y0 < 0.01) return;
    add({ id: `s${storey}:pgate:${gi}:${label}`, name: `${word}_ParkingGate_${gi + 1}_${label}`, layer: "ext_wall", material: "aluminium_dark",
      storey, box: rectBox(f, toRect(r), y0, hi) });
  };
  // rails along the whole opening, low, middle and top
  part("RailLow", piece(a0, a1, 50), base + 0.08, base + 0.16);
  part("RailMid", piece(a0, a1, 50), base + 1.0, base + 1.06);
  part("RailTop", piece(a0, a1, 50), top - 0.08, top);
  // a stile at each end and where the two leaves meet
  const centre = (a0 + a1) / 2;
  for (const [k, at] of [a0 + 35, centre, a1 - 35].entries()) part(`Stile${k + 1}`, piece(at - 35, at + 35, 60), base, top);
  // upright bars, about every 115 mm, in each leaf
  for (const [leaf, [l0, l1]] of [[a0 + 70, centre - 35], [centre + 35, a1 - 70]].entries()) {
    const n = Math.floor((l1 - l0) / 115);
    for (let k = 1; k < n; k++) {
      const at = l0 + ((l1 - l0) * k) / n;
      part(`Leaf${leaf + 1}_Bar${k}`, piece(at - 10, at + 10, 20), base + 0.16, top - 0.08);
    }
  }
}

/** Lawn, the roads, a compound wall with a gate on the main road, and paths to the door and the parking. */
function siteParts(add: (p: Part) => void, plan: BuildingPlan, f: Frame, H: Heights) {
  const plot: R = { x0: 0, y0: 0, x1: plan.plot.width_x_mm, y1: plan.plot.depth_y_mm };
  const fp = fromRect(plan.plot.footprint);
  const g = -H.plinth;
  const ground0 = plan.floors.find((x) => x.level === 0);
  const paths: R[] = [];
  const road = plan.plot.road_side;
  const main = ground0?.openings.find((o) => o.kind === "main_door");
  // paving from the road edge of the plot to the main door and in front of the parking
  const toRoad = (span: [number, number], width: number): R | null => {
    const [s0, s1] = [Math.max(span[0], 0), span[1]];
    if (road === "south" && fp.y0 > 1) return { x0: s0 - width / 2, x1: s1 + width / 2, y0: 0, y1: fp.y0 };
    if (road === "north" && plot.y1 - fp.y1 > 1) return { x0: s0 - width / 2, x1: s1 + width / 2, y0: fp.y1, y1: plot.y1 };
    if (road === "west" && fp.x0 > 1) return { y0: s0 - width / 2, y1: s1 + width / 2, x0: 0, x1: fp.x0 };
    if (road === "east" && plot.x1 - fp.x1 > 1) return { y0: s0 - width / 2, y1: s1 + width / 2, x0: fp.x1, x1: plot.x1 };
    return null;
  };
  const alongRoad = (r: { x: number; y: number; w: number; h: number }): [number, number] =>
    road === "south" || road === "north" ? [r.x, r.x + r.w] : [r.y, r.y + r.h];
  if (main) {
    const c = road === "south" || road === "north" ? main.center[0] : main.center[1];
    const p = toRoad([c, c], 1500);
    if (p) paths.push(p);
  }
  for (const pk of ground0?.rooms.filter((r) => r.type === "parking") ?? []) {
    const p = toRoad(alongRoad(pk.rect), 0);
    if (p) paths.push(p);
  }
  const clipped = paths.map((p) => intersect(p, plot)).filter((p): p is R => p !== null);
  subtract(plot, [fp, ...clipped]).forEach((r, i) => add({
    id: `site:lawn:${i}`, name: `Site_Lawn_${i + 1}`, layer: "site", material: "grass", storey: 0,
    box: rectBox(f, toRect(r), g - 0.05, g),
  }));
  clipped.forEach((r, i) => add({ id: `site:path:${i}`, name: `Site_Path_${i + 1}`, layer: "site", material: "stone_floor", storey: 0,
    box: rectBox(f, toRect(r), g - 0.05, g + 0.01) }));
  // roads, 7 m wide beyond every road side
  const RW = 7000;
  const roadRect: Record<string, R> = {
    south: { x0: -RW, x1: plot.x1 + RW, y0: -RW, y1: 0 }, north: { x0: -RW, x1: plot.x1 + RW, y0: plot.y1, y1: plot.y1 + RW },
    west: { x0: -RW, x1: 0, y0: -RW, y1: plot.y1 + RW }, east: { x0: plot.x1, x1: plot.x1 + RW, y0: -RW, y1: plot.y1 + RW },
  };
  for (const side of plan.plot.road_sides) {
    add({ id: `site:road:${side}`, name: `Site_Road_${side}`, layer: "site", material: "asphalt", storey: 0,
      box: rectBox(f, toRect(roadRect[side]), g - 0.08, g - 0.03) });
  }
  // compound wall along the plot edge where there is a setback, with gates where the paths meet the road
  const t = 200;
  const edges: [string, R, "x" | "y"][] = [
    ["south", { x0: 0, x1: plot.x1, y0: 0, y1: t }, "x"], ["north", { x0: 0, x1: plot.x1, y0: plot.y1 - t, y1: plot.y1 }, "x"],
    ["west", { x0: 0, x1: t, y0: t, y1: plot.y1 - t }, "y"], ["east", { x0: plot.x1 - t, x1: plot.x1, y0: t, y1: plot.y1 - t }, "y"],
  ];
  const setback: Record<string, number> = { south: fp.y0, north: plot.y1 - fp.y1, west: fp.x0, east: plot.x1 - fp.x1 };
  for (const [side, e, axis] of edges) {
    if (setback[side] < 600) continue;
    const gates = side === road
      ? clipped.map((p) => (axis === "x" ? [p.x0 - 300, p.x1 + 300] : [p.y0 - 300, p.y1 + 300]) as [number, number])
      : [];
    const [s0, s1] = axis === "x" ? [e.x0, e.x1] : [e.y0, e.y1];
    const piece = (a: number, b: number): R => (axis === "x" ? { x0: a, x1: b, y0: e.y0, y1: e.y1 } : { x0: e.x0, x1: e.x1, y0: a, y1: b });
    freeSpans(s0, s1, gates).forEach(([a, b], i) => {
      add({ id: `site:wall:${side}:${i}`, name: `Site_CompoundWall_${side}_${i + 1}`, layer: "site", material: "plaster_exterior", storey: 0,
        solid: true, box: rectBox(f, toRect(piece(a, b)), g, g + 1.2) });
      add({ id: `site:wall:${side}:${i}:cap`, name: `Site_CompoundWall_${side}_${i + 1}_Coping`, layer: "site", material: "plaster_band",
        storey: 0, box: coping(f, piece(a, b), g + 1.2) });
    });
    // a steel gate of upright bars across each opening in the front wall
    gates.forEach(([a, b], gi) => {
      const [lo, hi] = [Math.max(a, s0), Math.min(b, s1)];
      if (hi - lo < 600) return;
      // a pillar at each side of the gate, with a cap and a lamp on top
      const mid = axis === "x" ? (e.y0 + e.y1) / 2 : (e.x0 + e.x1) / 2;
      for (const [k, [p0, p1]] of [[lo - 360, lo], [hi, hi + 360]].entries()) {
        const c = (p0 + p1) / 2;
        const sq = (m: number, half: number, at: number): R => (axis === "x" ? { x0: at - half - m, x1: at + half + m, y0: mid - 180 - m, y1: mid + 180 + m }
          : { x0: mid - 180 - m, x1: mid + 180 + m, y0: at - half - m, y1: at + half + m });
        const lamp: R = axis === "x" ? { x0: c - 90, x1: c + 90, y0: mid - 90, y1: mid + 90 } : { x0: mid - 90, x1: mid + 90, y0: c - 90, y1: c + 90 };
        add({ id: `site:pillar:${side}:${gi}:${k}`, name: `Site_GatePillar_${gi + 1}_${k + 1}`, layer: "site", material: "plaster_accent",
          storey: 0, solid: true, box: rectBox(f, toRect(sq(0, 180, c)), g, g + 1.5) });
        add({ id: `site:pillar:${side}:${gi}:${k}:cap`, name: `Site_GatePillar_${gi + 1}_${k + 1}_Cap`, layer: "site", material: "plaster_band",
          storey: 0, box: rectBox(f, toRect(sq(30, 180, c)), g + 1.5, g + 1.56) });
        add({ id: `site:pillar:${side}:${gi}:${k}:lamp`, name: `Site_GatePillar_${gi + 1}_${k + 1}_Lamp`, layer: "site", material: "lamp_shade",
          storey: 0, shape: { kind: "round", radius: 0.02 }, box: rectBox(f, toRect(lamp), g + 1.56, g + 1.82) });
      }
      const rail = (y0: number, y1: number, k: string) => add({ id: `site:gate:${side}:${gi}:${k}`, name: `Site_Gate_${gi + 1}_${k}`, layer: "site",
        material: "aluminium_dark", storey: 0, box: rectBox(f, toRect(axis === "x" ? { x0: lo, x1: hi, y0: e.y0 + 80, y1: e.y0 + 120 }
          : { x0: e.x0 + 80, x1: e.x0 + 120, y0: lo, y1: hi }), y0, y1) });
      rail(g + 0.1, g + 0.16, "RailLow");
      rail(g + 1.24, g + 1.3, "RailHigh");
      const bars = Math.floor((hi - lo) / 130);
      for (let k = 1; k < bars; k++) {
        const at = lo + ((hi - lo) * k) / bars;
        add({ id: `site:gate:${side}:${gi}:bar${k}`, name: `Site_Gate_${gi + 1}_Bar${k}`, layer: "site", material: "aluminium_dark", storey: 0,
          box: rectBox(f, toRect(axis === "x" ? { x0: at - 12, x1: at + 12, y0: e.y0 + 88, y1: e.y0 + 112 }
            : { x0: e.x0 + 88, x1: e.x0 + 112, y0: at - 12, y1: at + 12 }), g + 0.16, g + 1.24) });
      }
    });
  }
  planting(add, f, plot, fp, clipped, road, plan.plot.road_sides, g);
}

/** Trees in the deeper setbacks, shrubs along the narrow ones, a clipped hedge inside the front wall (all clear of
 * the paths and the house), and street trees across the road (outside the plot). */
function planting(add: (p: Part) => void, f: Frame, plot: R, fp: R, paths: R[], road: string, roadSides: string[], g: number) {
  const keep = [...paths.map((p) => ({ x0: p.x0 - 600, y0: p.y0 - 600, x1: p.x1 + 600, y1: p.y1 + 600 })), fp];
  const strips: [string, R][] = [
    ["south", { x0: plot.x0 + 200, x1: plot.x1 - 200, y0: plot.y0 + 200, y1: fp.y0 }],
    ["north", { x0: plot.x0 + 200, x1: plot.x1 - 200, y0: fp.y1, y1: plot.y1 - 200 }],
    ["west", { x0: plot.x0 + 200, x1: fp.x0, y0: plot.y0 + 200, y1: plot.y1 - 200 }],
    ["east", { x0: fp.x1, x1: plot.x1 - 200, y0: plot.y0 + 200, y1: plot.y1 - 200 }],
  ];
  let seed = 0;
  for (const [side, st] of strips) {
    const along = side === "south" || side === "north";
    const depth = along ? st.y1 - st.y0 : st.x1 - st.x0;
    const len = along ? st.x1 - st.x0 : st.y1 - st.y0;
    const at = (a: number): [number, number] => (along ? [a, (st.y0 + st.y1) / 2] : [(st.x0 + st.x1) / 2, a]);
    const start = along ? st.x0 : st.y0;
    if (side === road && depth >= 1500) {
      // a hedge along the inside of the front wall
      const hedge: R = along ? { ...st, y0: side === "south" ? st.y0 : st.y1 - 550, y1: side === "south" ? st.y0 + 550 : st.y1 }
        : { ...st, x0: side === "west" ? st.x0 : st.x1 - 550, x1: side === "west" ? st.x0 + 550 : st.x1 };
      subtract(hedge, keep).filter((h) => Math.max(h.x1 - h.x0, h.y1 - h.y0) > 900).forEach((h, i) => add({
        id: `site:hedge:${side}:${i}`, name: `Site_Hedge_${side}_${i + 1}`, layer: "site", material: "leaf", storey: 0,
        shape: { kind: "round", radius: 0.22 }, box: rectBox(f, toRect(h), g, g + 0.9),
      }));
    } else if (side !== road && depth >= 2200) {
      const canopy = Math.min(4800, depth * 1.5);
      const count = Math.max(1, Math.floor(len / Math.max(5500, canopy * 1.3)));
      for (let k = 0; k < count; k++) {
        const [x, y] = at(start + (len * (k + 0.5)) / count);
        if (keep.some((r) => intersect(r, centredR(x, y, 240, 240)))) continue;
        seed += 1;
        tree(add, f, `site:tree:${side}:${k}`, `Site_Tree_${side}_${k + 1}`, x, y, canopy, g, seed);
      }
    } else if (depth >= 700) {
      // a row of shrubs in a narrow setback
      const size = Math.min(depth - 150, 900);
      const count = Math.floor(len / 2200);
      for (let k = 0; k < count; k++) {
        const [x, y] = at(start + (len * (k + 0.5)) / count);
        const r = centredR(x, y, size, size);
        if (keep.some((h) => intersect(h, r))) continue;
        seed += 1;
        add({ id: `site:shrub:${side}:${k}`, name: `Site_Shrub_${side}_${k + 1}`, layer: "site", material: "leaf", storey: 0,
          shape: { kind: "blob", seed }, box: rectBox(f, toRect(r), g - 0.05, g + (size * (0.7 + (seed % 3) * 0.12)) / 1000) });
      }
    }
  }
  // street trees on the far side of each road, every 9 m along it
  const RW = 7000;
  for (const side of roadSides) {
    const along = side === "south" || side === "north";
    const [a0, a1] = along ? [plot.x0 - RW, plot.x1 + RW] : [plot.y0 - RW, plot.y1 + RW];
    const off = side === "south" ? plot.y0 - RW - 1600 : side === "north" ? plot.y1 + RW + 1600 : side === "west" ? plot.x0 - RW - 1600 : plot.x1 + RW + 1600;
    // (none across the road from the plot or near it, so the front of the house stays in view from the road and
    // from the usual three-quarter view)
    const [p0, p1] = along ? [plot.x0 - 12000, plot.x1 + 12000] : [plot.y0 - 12000, plot.y1 + 12000];
    for (let a = a0 + 2500, k = 0; a < a1 - 2000; a += 9000, k++) {
      if (a > p0 && a < p1) continue;
      const [x, y] = along ? [a, off] : [off, a];
      seed += 1;
      tree(add, f, `site:street:${side}:${k}`, `Site_StreetTree_${side}_${k + 1}`, x, y, 4600, g, seed);
    }
  }
}

/** A tree: a trunk that forks into two limbs, and a crown of leafy lobes held clear of the ground (the head of a
 * tree is above a person's height). */
function tree(add: (p: Part) => void, f: Frame, id: string, name: string, x: number, y: number, canopy: number, g: number, seed: number) {
  const tall = 2.9 + (seed % 3) * 0.45; // where the crown starts
  const c = canopy / 1000;
  add({ id: `${id}:trunk`, name: `${name}_Trunk`, layer: "site", material: "bark", storey: 0, solid: true,
    shape: { kind: "cyl", axis: "y" }, box: rectBox(f, toRect(centredR(x, y, 260, 260)), g, g + tall + c * 0.2) });
  for (const [k, dx, dy] of [[0, -0.12, 0.05], [1, 0.1, -0.06]] as const) {
    add({ id: `${id}:limb${k}`, name: `${name}_Limb${k + 1}`, layer: "site", material: "bark", storey: 0,
      shape: { kind: "cyl", axis: "y" }, box: rectBox(f, toRect(centredR(x + dx * canopy, y + dy * canopy, 150, 150)), g + tall - 0.4, g + tall + c * 0.35) });
  }
  // lobes: a high middle one and a ring a little lower, each a different lumpy blob
  const lobes: [number, number, number, number][] = [[0, 0, 0.62, 0.42], [-0.3, 0.12, 0.46, 0.18], [0.28, -0.16, 0.44, 0.2], [0.1, 0.32, 0.42, 0.22],
    [-0.14, -0.3, 0.4, 0.16], [0.3, 0.2, 0.36, 0.3], [-0.32, -0.08, 0.34, 0.32]];
  lobes.forEach(([dx, dy, k, dh], i) => {
    const w = canopy * k;
    const y0 = g + tall + dh * c;
    add({ id: `${id}:crown${i}`, name: `${name}_Crown${i + 1}`, layer: "site", material: "leaf", storey: 0,
      shape: { kind: "blob", seed: seed * 7 + i },
      box: rectBox(f, toRect(centredR(x + dx * canopy, y + dy * canopy, w, w)), y0, y0 + (w * 0.82) / 1000) });
  });
}

function centredR(cx: number, cy: number, w: number, h: number): R {
  return { x0: cx - w / 2, x1: cx + w / 2, y0: cy - h / 2, y1: cy + h / 2 };
}

/** Outside the main door, under its canopy: where the porch light hangs at dusk. */
function porchOf(plan: BuildingPlan, f: Frame, H: Heights): [number, number, number] | null {
  const g = plan.floors.find((x) => x.level === 0);
  const o = g?.openings.find((x) => x.kind === "main_door");
  const room = o ? g!.rooms.find((r) => r.id === o.rooms[0]) : undefined;
  if (!o || !room) return null;
  const [dx, dy] = [o.center[0] - (room.clear.x + room.clear.w / 2), o.center[1] - (room.clear.y + room.clear.h / 2)];
  // straight out through the wall the door is in
  const out = o.orientation === "h" ? [0, Math.sign(dy) || 1] : [Math.sign(dx) || 1, 0];
  const [x, y] = [o.center[0] + out[0] * 900, o.center[1] + out[1] * 900];
  return [(x - f.ox) / 1000, H.doorHead + 0.05, -(y - f.oy) / 1000];
}

/** Just inside the main door, at ground-floor level (where a walkthrough starts). */
function entranceOf(plan: BuildingPlan, f: Frame): [number, number, number] | null {
  const g = plan.floors.find((x) => x.level === 0);
  const o = g?.openings.find((x) => x.kind === "main_door");
  const room = o ? g!.rooms.find((r) => r.id === o.rooms[0]) : undefined;
  if (!o || !room) return null;
  const cx = room.clear.x + room.clear.w / 2;
  const cy = room.clear.y + room.clear.h / 2;
  // step 0.9 m from the door toward the room's centre (half way in a small lobby, so you still face into it)
  const [dx, dy] = [cx - o.center[0], cy - o.center[1]];
  const d = Math.hypot(dx, dy) || 1;
  const step = Math.min(900, d / 2);
  const [x, z] = [(o.center[0] + (dx / d) * step - f.ox) / 1000, -(o.center[1] + (dy / d) * step - f.oy) / 1000];
  return [x, 0, z];
}
