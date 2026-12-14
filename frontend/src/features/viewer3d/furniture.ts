// Furniture and fittings for the preview. Everything is placed inside each room's clear rectangle, against walls,
// clear of the space in front of every door and opening, and never changes the plan. Sizes are common Indian
// residential sizes (a 1.8 m queen bed, a 0.6 m deep kitchen counter, ...). Sofas, tables, chairs, bedside tables,
// shelves, plants, fans and lamps are real furniture models (assets.ts) fitted to their place; beds, wardrobes,
// kitchens and bathrooms are built from rounded and plain boxes. The main rooms get the finishes an Indian interior
// usually has: a feature wall behind the bed, wood slats behind the TV, a false-ceiling band with a cove light and
// downlights. Cars follow the 2D sheet's indicative bays.

import type { FloorPlan, RoomGeometry, WallSegment } from "../../lib/types";
import { MODEL_FRONT, type ModelKey, modelSize } from "./assets";
import { type Frame, type Heights, type MaterialKey, type Part, rectBox, type Shape } from "./model";
import { freeSpans, intersect, type R } from "./rects";

type Side = "S" | "N" | "W" | "E";

interface Item {
  /** along the wall, mm */
  w: number;
  /** away from the wall, mm */
  d: number;
  /** stays clear of windows (wardrobes, fridges) */
  tall?: boolean;
}

interface Placed { r: R; side: Side }

const CAR_BAY: [number, number] = [2700, 5000]; // as the 2D sheet's indicative bays
const DOOR_CLEAR = 900; // mm kept free in front of a door or opening
const OPPOSITE: Record<Side, Side> = { S: "N", N: "S", W: "E", E: "W" };
/** Turn (about the vertical) that makes a model's front face a plan direction; north is -Z in the scene. */
const FACING_YAW: Record<Side, number> = { S: 0, N: Math.PI, E: Math.PI / 2, W: -Math.PI / 2 };
const FAN_ROOMS = new Set(["bedroom", "living", "family_lounge", "study"]);
const CURTAIN_ROOMS = new Set(["bedroom", "living", "family_lounge", "dining", "study"]);
const LIT_ROOMS = new Set(["kitchen", "bathroom", "lobby", "passage", "pooja", "store", "utility"]);
/** Rooms with a false-ceiling band round the edge (a cove light and downlights in it). */
const COVE_ROOMS = new Set(["living", "family_lounge", "dining", "bedroom"]);
const COVE_W = 450; // band width, mm
/** The piece a room is furnished around (its part's label): a room without it is furnished again without
 * keeping a way through. */
const MAIN_PIECE: Record<string, string> = {
  bedroom: "BedFrame", living: "Sofa", family_lounge: "Sofa", dining: "DiningTableTop", kitchen: "CounterTop1", study: "DeskTop",
};
const COVE_DROP = 0.12; // m below the ceiling

type Ctx = ReturnType<typeof roomContext>;

/** Walls of the room's clear rectangle, with the spans of windows and the keep-free zones in front of doors.
 * With ``way``, the room also keeps a way through: ``blocks`` tells whether a piece would cut a person off between
 * two of its doors (or openings), so that spot is passed over for the next. */
function roomContext(room: RoomGeometry, fl: FloorPlan, way = true) {
  const c: R = { x0: room.clear.x, y0: room.clear.y, x1: room.clear.x + room.clear.w, y1: room.clear.y + room.clear.h };
  const walls = new Map(fl.walls.map((w) => [w.id, w]));
  const doors: R[] = [];
  const entries: [number, number][] = [];
  const windows: Record<Side, [number, number][]> = { S: [], N: [], W: [], E: [] };
  for (const o of fl.openings) {
    if (!o.rooms.includes(room.id)) continue;
    const w = walls.get(o.wall_id);
    if (!w) continue;
    const side = sideOf(w, c);
    const along = o.orientation === "h" ? o.center[0] : o.center[1];
    const [a0, a1] = [along - o.width / 2, along + o.width / 2];
    if (o.kind === "window" || o.kind === "ventilator") {
      windows[side].push([a0, a1]);
      continue;
    }
    doors.push(band(c, side, a0 - 150, a1 + 150, Math.max(DOOR_CLEAR, o.width)));
    // where a person stands just inside the door
    entries.push(side === "S" ? [along, c.y0 + 450] : side === "N" ? [along, c.y1 - 450] : side === "W" ? [c.x0 + 450, along] : [c.x1 - 450, along]);
  }
  const blocks = way && !NO_WAY.has(room.type) ? wayKeeper(c, entries) : () => false;
  return { c, doors, keepOut: doors, windows, blocks };
}

/** Rooms that need no way kept through them (a bath, a store, the halls themselves). */
const NO_WAY = new Set(["bathroom", "store", "utility", "lobby", "passage", "staircase", "lift", "shaft", "void", "parking", "pooja"]);
const WAY_CLEAR = 300; // mm a person keeps from furniture (half a shoulder width and a little)
const WAY_WALL = 250; // and from a wall
const WAY_STEP = 100; // grid, mm

/** Whether adding a piece cuts the way between the room's doors: a walk over a 10 cm grid from the first door,
 * past every piece placed so far (kept WAY_CLEAR away), must still reach each other door. */
export function wayKeeper(c: R, entries: [number, number][]): (r: R, taken: R[]) => boolean {
  if (entries.length < 2) return () => false;
  const nx = Math.max(1, Math.floor((c.x1 - c.x0) / WAY_STEP));
  const ny = Math.max(1, Math.floor((c.y1 - c.y0) / WAY_STEP));
  const cellOf = ([x, y]: [number, number]): number => {
    const i = Math.min(nx - 1, Math.max(0, Math.floor((x - c.x0) / WAY_STEP)));
    const j = Math.min(ny - 1, Math.max(0, Math.floor((y - c.y0) / WAY_STEP)));
    return j * nx + i;
  };
  const targets = entries.map(cellOf);
  return (r, taken) => {
    const obs = [...taken, r].map((o) => ({ x0: o.x0 - WAY_CLEAR, x1: o.x1 + WAY_CLEAR, y0: o.y0 - WAY_CLEAR, y1: o.y1 + WAY_CLEAR }));
    const open = (k: number) => {
      const x = c.x0 + ((k % nx) + 0.5) * WAY_STEP;
      const y = c.y0 + (Math.floor(k / nx) + 0.5) * WAY_STEP;
      if (x < c.x0 + WAY_WALL || x > c.x1 - WAY_WALL || y < c.y0 + WAY_WALL || y > c.y1 - WAY_WALL) return false;
      return !obs.some((o) => x > o.x0 && x < o.x1 && y > o.y0 && y < o.y1);
    };
    if (!open(targets[0])) return true;
    const seen = new Uint8Array(nx * ny);
    const queue = [targets[0]];
    seen[targets[0]] = 1;
    for (let h = 0; h < queue.length; h++) {
      const k = queue[h];
      const [i, j] = [k % nx, Math.floor(k / nx)];
      for (const [di, dj] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
        const [a, b] = [i + di, j + dj];
        if (a < 0 || b < 0 || a >= nx || b >= ny) continue;
        const n = b * nx + a;
        if (seen[n] || !open(n)) continue;
        seen[n] = 1;
        queue.push(n);
      }
    }
    return targets.slice(1).some((t) => !seen[t]);
  };
}

/** Which side of the room's clear rectangle a wall is on. */
function sideOf(w: WallSegment, c: R): Side {
  if (w.orientation === "h") return Math.abs(w.line - c.y0) < Math.abs(w.line - c.y1) ? "S" : "N";
  return Math.abs(w.line - c.x0) < Math.abs(w.line - c.x1) ? "W" : "E";
}

/** The strip ``depth`` deep along a side, between two along-axis positions. */
function band(c: R, side: Side, a0: number, a1: number, depth: number): R {
  return strip(c, side, a0, a1, 0, depth);
}

/** The strip between ``from`` and ``to`` mm off a side's wall, between two along-axis positions. */
function strip(c: R, side: Side, a0: number, a1: number, from: number, to: number): R {
  switch (side) {
    case "S": return { x0: a0, x1: a1, y0: c.y0 + from, y1: c.y0 + to };
    case "N": return { x0: a0, x1: a1, y0: c.y1 - to, y1: c.y1 - from };
    case "W": return { y0: a0, y1: a1, x0: c.x0 + from, x1: c.x0 + to };
    default: return { y0: a0, y1: a1, x0: c.x1 - to, x1: c.x1 - from };
  }
}

function span(c: R, side: Side): [number, number] {
  return side === "S" || side === "N" ? [c.x0, c.x1] : [c.y0, c.y1];
}

const alongOf = (r: R, side: Side): [number, number] => (side === "S" || side === "N" ? [r.x0, r.x1] : [r.y0, r.y1]);

/** No window on a side within ``half`` mm of a point along it (room for wall art or an air conditioner). */
function clearWall(ctx: Ctx, side: Side, at: number, half: number): boolean {
  return !ctx.windows[side].some(([w0, w1]) => w0 < at + half && at - half < w1);
}

/** The stretches along a side between ``a0`` and ``a1`` with no window and no door: where a wall finish can run. */
function wallRuns(ctx: Ctx, side: Side, a0: number, a1: number): [number, number][] {
  const doors = ctx.doors.filter((k) => {
    const d = { S: Math.abs(k.y0 - ctx.c.y0), N: Math.abs(k.y1 - ctx.c.y1), W: Math.abs(k.x0 - ctx.c.x0), E: Math.abs(k.x1 - ctx.c.x1) };
    return d[side] < 1;
  }).map((k) => alongOf(k, side));
  return freeSpans(a0, a1, [...ctx.windows[side], ...doors]).filter(([p, q]) => q - p >= 300);
}

function hits(r: R, others: R[]): boolean {
  return others.some((o) => intersect(r, o) !== null);
}

function within(r: R, c: R): boolean {
  return r.x0 >= c.x0 - 0.5 && r.x1 <= c.x1 + 0.5 && r.y0 >= c.y0 - 0.5 && r.y1 <= c.y1 + 0.5;
}

/** First spot along the given sides where the item fits: centred first, then sliding along the wall. */
function place(ctx: Ctx, taken: R[], item: Item, sides: Side[], prefer: "center" | "end" = "center"): Placed | null {
  for (const side of sides) {
    const [s0, s1] = span(ctx.c, side);
    const len = s1 - s0;
    const depth = side === "S" || side === "N" ? ctx.c.y1 - ctx.c.y0 : ctx.c.x1 - ctx.c.x0;
    if (item.w > len || item.d > depth - 300) continue;
    const starts: number[] = [];
    const mid = s0 + (len - item.w) / 2;
    if (prefer === "center") starts.push(mid);
    for (let a = s0; a + item.w <= s1 + 1; a += 100) starts.push(a);
    if (prefer === "end") starts.push(s1 - item.w);
    for (const a of starts) {
      const r = band(ctx.c, side, a, a + item.w, item.d);
      if (hits(r, ctx.keepOut) || hits(r, taken) || ctx.blocks(r, taken)) continue;
      if (item.tall && ctx.windows[side].some(([w0, w1]) => w0 < a + item.w && a < w1)) continue;
      return { r, side };
    }
  }
  return null;
}

/** The sides of a room ordered from the one facing its door (where a bed or sofa usually goes) round to the door's own. */
function sidesAwayFromDoor(ctx: Ctx): Side[] {
  const all: Side[] = ["S", "N", "W", "E"];
  const doorSides = new Set(ctx.doors.map((k) => {
    const d = { S: Math.abs(k.y0 - ctx.c.y0), N: Math.abs(k.y1 - ctx.c.y1), W: Math.abs(k.x0 - ctx.c.x0), E: Math.abs(k.x1 - ctx.c.x1) };
    return (Object.entries(d).sort((p, q) => p[1] - q[1])[0][0]) as Side;
  }));
  const first = [...doorSides].map((s) => OPPOSITE[s]).filter((s) => !doorSides.has(s));
  return [...new Set([...first, ...all.filter((s) => !doorSides.has(s)), ...all])];
}

/** A rectangle ``d`` mm deep starting ``from`` mm in front of ``p``, ``w`` wide and centred on it. */
function inFront(p: Placed, from: number, d: number, w: number): R {
  const { r, side } = p;
  const midA = side === "S" || side === "N" ? (r.x0 + r.x1) / 2 : (r.y0 + r.y1) / 2;
  const [a0, a1] = [midA - w / 2, midA + w / 2];
  switch (side) {
    case "S": return { x0: a0, x1: a1, y0: r.y1 + from, y1: r.y1 + from + d };
    case "N": return { x0: a0, x1: a1, y1: r.y0 - from, y0: r.y0 - from - d };
    case "W": return { y0: a0, y1: a1, x0: r.x1 + from, x1: r.x1 + from + d };
    default: return { y0: a0, y1: a1, x1: r.x0 - from, x0: r.x0 - from - d };
  }
}

/** The part of ``p`` between ``from`` and ``to`` mm off its wall side. */
function layer(p: Placed, from: number, to: number): R {
  const { r, side } = p;
  switch (side) {
    case "S": return { ...r, y0: r.y0 + from, y1: Math.min(r.y1, r.y0 + to) };
    case "N": return { ...r, y1: r.y1 - from, y0: Math.max(r.y0, r.y1 - to) };
    case "W": return { ...r, x0: r.x0 + from, x1: Math.min(r.x1, r.x0 + to) };
    default: return { ...r, x1: r.x1 - from, x0: Math.max(r.x0, r.x1 - to) };
  }
}

/** A strip of ``r`` next to its wall side, ``d`` deep (a headboard, a sofa back). */
function backStrip(p: Placed, d: number): R {
  return layer(p, 0, d);
}

/** ``r`` between two along-wall positions. */
function cutAlong(r: R, side: Side, a0: number, a1: number): R {
  return side === "S" || side === "N" ? { ...r, x0: a0, x1: a1 } : { ...r, y0: a0, y1: a1 };
}

function inset(r: R, m: number): R {
  return { x0: r.x0 + m, y0: r.y0 + m, x1: r.x1 - m, y1: r.y1 - m };
}

function centred(cx: number, cy: number, w: number, d: number): R {
  return { x0: cx - w / 2, x1: cx + w / 2, y0: cy - d / 2, y1: cy + d / 2 };
}

const mid = (r: R): [number, number] => [(r.x0 + r.x1) / 2, (r.y0 + r.y1) / 2];

/**
 * Where a furniture model goes in a region: its real size, stretched up to ``stretch`` (width, depth) to fill the
 * region or shrunk evenly to fit it, its back against the region's back (the side opposite ``facing``), centred.
 */
export function fitModel(region: R, facing: Side, key: ModelKey, stretch: [number, number] = [1, 1]): { r: R; h: number } {
  const [w, h, d] = modelSize(key).map((v) => v * 1000);
  const acrossX = facing === "N" || facing === "S";
  const availW = acrossX ? region.x1 - region.x0 : region.y1 - region.y0;
  const availD = acrossX ? region.y1 - region.y0 : region.x1 - region.x0;
  let [kw, kd, kh] = [Math.min(availW / w, stretch[0]), Math.min(availD / d, stretch[1]), 1];
  if (kw < 1 || kd < 1) kw = kd = kh = Math.min(availW / w, availD / d, 1);
  const [W, D] = [w * kw, d * kd];
  const [cx, cy] = mid(region);
  const r: R = facing === "N" ? { x0: cx - W / 2, x1: cx + W / 2, y0: region.y0, y1: region.y0 + D }
    : facing === "S" ? { x0: cx - W / 2, x1: cx + W / 2, y1: region.y1, y0: region.y1 - D }
      : facing === "E" ? { y0: cy - W / 2, y1: cy + W / 2, x0: region.x0, x1: region.x0 + D }
        : { y0: cy - W / 2, y1: cy + W / 2, x1: region.x1, x0: region.x1 - D };
  return { r, h: (h * kh) / 1000 };
}

/** Furniture, fittings and cars of one storey. ``openAbove`` are the slab openings over this storey (a
 * double-height living room gets no ceiling fan). */
export function furnitureParts(f: Frame, fl: FloorPlan, storey: number, elev: number, H: Heights, word: string, cutTop: number,
  roadSide: string, openAbove: R[] = []): Part[] {
  const out: Part[] = [];
  const ceil = H.wall - 0.025; // underside of the ceiling finish above the floor
  for (const room of fl.rooms) {
    const name = `${word}_${room.name.replace(/[^A-Za-z0-9]+/g, "")}`;
    let n = 0;
    const clear: R = { x0: room.clear.x, y0: room.clear.y, x1: room.clear.x + room.clear.w, y1: room.clear.y + room.clear.h };
    const push = (want: R, y0: number, y1: number, material: MaterialKey, label: string, extra: Partial<Part> = {}) => {
      // nothing leaves the room (a headboard wider than its bed in a corner, a curtain past the wall's end)
      const r = intersect(want, clear);
      const yb = Math.min(elev + y1, cutTop);
      if (!r || yb - (elev + y0) < 1e-3 || r.x1 - r.x0 < 1 || r.y1 - r.y0 < 1) return;
      // a model cut by the cutaway would poke through the cut: its box stands in, cut
      const model = extra.model && elev + y1 <= cutTop + 1e-6 ? extra.model : undefined;
      n += 1;
      out.push({ id: `s${storey}:furn:${room.id}:${n}`, name: `${name}_${label}`, label, layer: "furniture", material, storey,
        roomId: room.id, solid: true, ...extra, model,
        box: rectBox(f, { x: r.x0, y: r.y0, w: r.x1 - r.x0, h: r.y1 - r.y0 }, elev + y0, yb) });
    };
    const box = (r: R, y0: number, y1: number, material: MaterialKey, label: string, solid = true) => push(r, y0, y1, material, label, { solid });
    const round = (r: R, y0: number, y1: number, material: MaterialKey, label: string, radius: number, solid = true) =>
      push(r, y0, y1, material, label, { solid, shape: { kind: "round", radius } });
    const cyl = (r: R, y0: number, y1: number, material: MaterialKey, label: string, axis: "x" | "y" | "z" = "y", solid = true) =>
      push(r, y0, y1, material, label, { solid, shape: { kind: "cyl", axis } as Shape });
    /** A furniture model in a region, facing a plan direction; returns where it went. */
    const model = (region: R, facing: Side, key: ModelKey, label: string, fallback: MaterialKey,
      opts: { y0?: number; stretch?: [number, number]; solid?: boolean; top?: number } = {}) => {
      const fit = fitModel(region, facing, key, opts.stretch);
      // hung from the ceiling (a fan, a pendant): ``top`` is where it ends
      const y0 = opts.top !== undefined ? opts.top - fit.h : opts.y0 ?? 0;
      push(fit.r, y0, y0 + fit.h, fallback, label, { solid: opts.solid ?? true, model: { key, yaw: FACING_YAW[facing] + (MODEL_FRONT[key] ?? 0) } });
      return fit;
    };

    if (room.type === "parking") {
      cars(room, f, H, storey, roadSide, out, fl.car_lift ?? null);
      continue;
    }
    // furnished keeping a way through between its doors; when the room's main piece (the bed, the sofa, ...)
    // cannot fit that way, furnished again without it
    const start = out.length;
    for (const way of [true, false]) {
      if (!way) {
        out.length = start;
        n = 0;
      }
      const ctx = roomContext(room, fl, way);
      const taken: R[] = [];
      const short = Math.min(ctx.c.x1 - ctx.c.x0, ctx.c.y1 - ctx.c.y0);
      const sides = sidesAwayFromDoor(ctx);
      const free = (r: R) => within(r, ctx.c) && !hits(r, ctx.keepOut) && !hits(r, taken) && !ctx.blocks(r, taken);
      const put = (item: Item, s: Side[] = sides, prefer: "center" | "end" = "center") => {
        const p = place(ctx, taken, item, s, prefer);
        if (p) taken.push(p.r);
        return p;
      };
      /** A free corner square ``size`` mm, farthest from the doors first. */
      const corner = (size: number): R | null => {
        const c = ctx.c;
        const spots = [centred(c.x0 + size / 2 + 50, c.y0 + size / 2 + 50, size, size), centred(c.x1 - size / 2 - 50, c.y0 + size / 2 + 50, size, size),
          centred(c.x0 + size / 2 + 50, c.y1 - size / 2 - 50, size, size), centred(c.x1 - size / 2 - 50, c.y1 - size / 2 - 50, size, size)];
        const doorDist = (r: R) => Math.min(...ctx.keepOut.map((k) => Math.hypot(mid(k)[0] - mid(r)[0], mid(k)[1] - mid(r)[1])), 1e9);
        const spot = spots.filter(free).sort((a, b) => doorDist(b) - doorDist(a))[0] ?? null;
        if (spot) taken.push(spot);
        return spot;
      };
      const centre = mid(ctx.c);
      const openOver = openAbove.some((h) => centre[0] > h.x0 && centre[0] < h.x1 && centre[1] > h.y0 && centre[1] < h.y1);

      if (room.type === "bedroom") {
        bed(room, ctx, taken, put, box, round, cyl, model, short, ceil);
        wardrobe(ctx, put, box, sides);
      } else if (room.type === "living" || room.type === "family_lounge") {
        const sofa = put({ w: Math.min(2300, short - 400), d: 900 });
        if (sofa) {
          const facing = OPPOSITE[sofa.side];
          model(sofa.r, facing, "sofa", "Sofa", "fabric_sofa", { stretch: [1.4, 1.2] });
          // wall art over the sofa
          const [a0, a1] = alongOf(sofa.r, sofa.side);
          if (clearWall(ctx, sofa.side, (a0 + a1) / 2, 450)) {
            model(strip(ctx.c, sofa.side, (a0 + a1) / 2 - 450, (a0 + a1) / 2 + 450, 0, 40), facing, "frame", "WallArt", "wood_furniture",
              { y0: 1.3, solid: false });
          }
          const rug = inFront(sofa, -150, 1900, Math.min(a1 - a0 + 300, 2600));
          const rugIn = intersect(rug, inset(ctx.c, 200));
          if (rugIn) box(rugIn, 0, 0.008, "rug", "Rug", false);
          // the coffee table, a smaller one when the full size would stand in the way through the room
          const table = [[650, 1200], [550, 900], [450, 700]].map(([d, w]) => inFront(sofa, 420, d, w)).find(free);
          if (table) {
            taken.push(table);
            model(table, facing, "coffee_table", "CoffeeTable", "wood_furniture");
            // an armchair at one end of the coffee table, turned to it
            const turn: Record<Side, [Side, Side]> = { N: ["E", "W"], S: ["E", "W"], E: ["N", "S"], W: ["N", "S"] };
            for (const look of turn[sofa.side]) {
              const [tx, ty] = mid(table);
              const off = 350 + (sofa.side === "N" || sofa.side === "S" ? (table.x1 - table.x0) / 2 : (table.y1 - table.y0) / 2) + 425;
              const at: [number, number] = look === "E" ? [tx - off, ty] : look === "W" ? [tx + off, ty] : look === "N" ? [tx, ty - off] : [tx, ty + off];
              const chair = centred(at[0], at[1], 850, 850);
              if (!free(chair)) continue;
              taken.push(chair);
              model(chair, look, "armchair", "Armchair", "fabric_sofa");
              break;
            }
          }
          const tv = put({ w: 1800, d: 450, tall: true }, [OPPOSITE[sofa.side]]);
          if (tv) {
            const [b0, b1] = alongOf(tv.r, tv.side);
            const m = (b0 + b1) / 2;
            // a TV wall: vertical wood slats on a painted backing, wider than the console
            for (const [s0, s1] of wallRuns(ctx, tv.side, m - 1300, m + 1300)) {
              box(strip(ctx.c, tv.side, s0, s1, 0, 6), 0.1, Math.min(2.45, ceil - 0.2), "accent_wall", "TvWallPanel", false);
              for (let a = s0 + 20, k = 0; a + 45 <= s1 - 20; a += 70, k++) {
                box(strip(ctx.c, tv.side, a, a + 45, 6, 24), 0.1, Math.min(2.45, ceil - 0.2), "wood_slat", `TvWallSlat${k + 1}`, false);
              }
            }
            const stand = model(tv.r, OPPOSITE[tv.side], "console", "TvConsole", "wood_furniture");
            round(strip(ctx.c, tv.side, m - 615, m + 615, 32, 62), stand.h + 0.3, stand.h + 1.0, "screen", "Tv", 0.008, false);
          }
        }
        const plant = corner(650);
        if (plant) model(plant, "S", "plant_large", "Plant", "leaf");
        const lamp = corner(450);
        if (lamp) floorLamp(lamp, box, cyl);
        // a large hall with no separate dining room gets the dining table too
        if (room.clear_area_m2 > 24 && !fl.rooms.some((x) => x.type === "dining")) dining(ctx, taken, box, round, model, ceil, openOver);
      } else if (room.type === "dining") {
        dining(ctx, taken, box, round, model, ceil, openOver);
      } else if (room.type === "kitchen") {
        kitchen(ctx, taken, put, box, round, cyl, ceil);
      } else if (room.type === "bathroom") {
        bathroom(ctx, taken, put, box, round, cyl, short);
      } else if (room.type === "study") {
        const desk = put({ w: Math.min(1400, short - 300), d: 650 });
        if (desk) {
          round(desk.r, 0.73, 0.76, "wood_furniture", "DeskTop", 0.004);
          const [a0, a1] = alongOf(desk.r, desk.side);
          box(cutAlong(layer(desk, 20, 630), desk.side, a0 + 20, a0 + 45), 0, 0.73, "lacquer", "DeskSideLeft");
          box(cutAlong(layer(desk, 20, 630), desk.side, a1 - 45, a1 - 20), 0, 0.73, "lacquer", "DeskSideRight");
          box(cutAlong(layer(desk, 20, 40), desk.side, a0 + 45, a1 - 45), 0.35, 0.73, "lacquer", "DeskModesty");
          const seat = inFront(desk, -150, 800, 750);
          if (within(seat, ctx.c) && !hits(seat, ctx.keepOut) && !ctx.blocks(seat, taken)) model(seat, desk.side, "armchair", "DeskChair", "fabric_sofa");
          const lamp = cutAlong(layer(desk, 60, 260), desk.side, a1 - 260, a1 - 60);
          model(lamp, OPPOSITE[desk.side], "plant_small", "DeskPlant", "leaf", { y0: 0.76 });
        }
        const shelf = put({ w: 1100, d: 380, tall: true });
        if (shelf) model(shelf.r, OPPOSITE[shelf.side], "bookshelf", "Bookshelf", "wood_furniture", { stretch: [1.1, 1.1] });
      } else if (room.type === "pooja") {
        const unit = put({ w: Math.min(900, short - 200), d: 450 });
        if (unit) {
          round(layer(unit, 0, 440), 0, 0.75, "wood_furniture", "PoojaBase", 0.01);
          box(unit.r, 0.75, 0.78, "tile_large", "PoojaTop");
          box(backStrip(unit, 40), 0.78, 1.9, "timber_main_door", "PoojaBack");
          box(backStrip(unit, 250), 1.35, 1.38, "wood_furniture", "PoojaShelf");
          const [a0, a1] = alongOf(unit.r, unit.side);
          const m = (a0 + a1) / 2;
          model(cutAlong(layer(unit, 150, 330), unit.side, m - 90, m + 90), OPPOSITE[unit.side], "diya", "Diya", "steel", { y0: 0.78, solid: false });
        }
      } else if (room.type === "store" || room.type === "utility") {
        const unit = put({ w: Math.min(1500, short), d: room.type === "utility" ? 620 : 450, tall: true });
        if (unit && room.type === "store") {
          const [a0, a1] = alongOf(unit.r, unit.side);
          box(cutAlong(unit.r, unit.side, a0, a0 + 30), 0, 1.8, "wood_furniture", "ShelfEndLeft");
          box(cutAlong(unit.r, unit.side, a1 - 30, a1), 0, 1.8, "wood_furniture", "ShelfEndRight");
          [0.1, 0.55, 1.0, 1.45, 1.78].forEach((y, i) => box(cutAlong(unit.r, unit.side, a0 + 30, a1 - 30), y, y + 0.022, "wood_furniture", `Shelf${i + 1}`));
        } else if (unit) {
          const [a0] = alongOf(unit.r, unit.side);
          const wm = cutAlong(layer(unit, 0, 600), unit.side, a0, a0 + 600);
          round(wm, 0, 0.85, "ceramic_white", "WashingMachine", 0.02);
          const door = { r: wm, side: unit.side };
          const [d0, d1] = alongOf(wm, unit.side);
          cyl(cutAlong(layer(door, 600, 625), unit.side, (d0 + d1) / 2 - 190, (d0 + d1) / 2 + 190), 0.27, 0.65, "car_glass", "WashingMachineDoor",
            unit.side === "N" || unit.side === "S" ? "z" : "x");
        }
      } else if (room.type === "lobby" || room.type === "passage") {
        if (room.clear_area_m2 >= 5) {
          const plant = corner(600);
          if (plant) model(plant, "S", "plant_large", "Plant", "leaf");
        }
      } else if (room.type === "terrace") {
        terrace(ctx, taken, model, corner);
        break;
      }

      // a false-ceiling band round the main rooms, with a cove light along its inner edge and downlights in it
      if (!openOver && COVE_ROOMS.has(room.type) && short >= 2700 && room.clear_area_m2 >= 9) {
        cove(ctx.c, ceil, (r, y0, y1, material, label, shape) => push(r, y0, y1, material, label, { solid: false, layer: "ceiling", shape }));
      }
      // ceiling: a fan in living rooms and bedrooms, a light panel elsewhere (none under a double-height void)
      if (!openOver && FAN_ROOMS.has(room.type) && short >= 2400) {
        model(centred(centre[0], centre[1], 1300, 1300), "S", "fan", "CeilingFan", "aluminium_dark", { top: ceil, solid: false });
      } else if (!openOver && LIT_ROOMS.has(room.type)) {
        cyl(centred(centre[0], centre[1], 450, 450), ceil - 0.02, ceil, "light_panel", "CeilingLight", "y", false);
      }
      if (CURTAIN_ROOMS.has(room.type)) curtains(ctx, taken, box, cyl, ceil);
      const key = MAIN_PIECE[room.type];
      if (!way || !key || out.slice(start).some((p) => p.name.endsWith(`_${key}`))) break;
    }
  }
  return out;
}

type Push = (r: R, y0: number, y1: number, material: MaterialKey, label: string, solid?: boolean) => void;
type RoundPush = (r: R, y0: number, y1: number, material: MaterialKey, label: string, radius: number, solid?: boolean) => void;
type CylPush = (r: R, y0: number, y1: number, material: MaterialKey, label: string, axis?: "x" | "y" | "z", solid?: boolean) => void;
type ModelPush = (region: R, facing: Side, key: ModelKey, label: string, fallback: MaterialKey,
  opts?: { y0?: number; stretch?: [number, number]; solid?: boolean; top?: number }) => { r: R; h: number };
type Put = (item: Item, s?: Side[], prefer?: "center" | "end") => Placed | null;

/** A made bed: plinth and frame, mattress, duvet, pillows and an upholstered headboard; bedside tables, a cushion pair
 * on the larger beds, wall art over it and a split air conditioner on the wall it faces. */
function bed(room: RoomGeometry, ctx: Ctx, taken: R[], put: Put, box: Push, round: RoundPush, cyl: CylPush, model: ModelPush, short: number,
  ceil: number) {
  const bw = room.is_master && short >= 3000 ? 1800 : short >= 2700 ? 1500 : 1000;
  const b = put({ w: bw, d: 2080 });
  if (!b) return;
  const facing = OPPOSITE[b.side];
  const head = 80;
  const [a0, a1] = alongOf(b.r, b.side);
  // the wall behind the bed is the room's feature wall, painted (or clad) in the style's accent
  const [e0, e1] = span(ctx.c, b.side);
  for (const [s0, s1] of wallRuns(ctx, b.side, e0, e1)) {
    box(strip(ctx.c, b.side, s0, s1, 0, 6), 0.1, ceil - COVE_DROP - 0.005, "accent_wall", "FeatureWall", false);
  }
  // a rug under the foot of the bed, showing on three sides
  const rug = intersect(cutAlong(layer(b, 700, 2080 + 650), b.side, a0 - 550, a1 + 550), inset(ctx.c, 150));
  if (rug) box(rug, 0, 0.008, "rug", "Rug", false);
  round(cutAlong(backStrip(b, head), b.side, a0 - 40, a1 + 40), 0, 1.1, "fabric_sofa", "Headboard", 0.035);
  const body: Placed = { side: b.side, r: layer(b, head, 2080) };
  box(inset(body.r, 60), 0, 0.08, "aluminium_dark", "BedPlinth");
  round(inset(body.r, 10), 0.08, 0.32, "wood_furniture", "BedFrame", 0.01);
  round(inset(body.r, 30), 0.3, 0.52, "linen", "Mattress", 0.06);
  // the duvet covers the foot two-thirds, a little over the mattress's sides
  const duvet = layer(body, 640, 2000 - head + 20);
  round(cutAlong(duvet, b.side, a0 + 15, a1 - 15), 0.4, 0.565, "fabric_bed", "Duvet", 0.05);
  const pillows = bw >= 1400 ? 2 : 1;
  const pw = (bw - 160) / pillows - 40;
  for (let i = 0; i < pillows; i++) {
    const p0 = a0 + 80 + i * (pw + 40) + 20;
    round(cutAlong(layer(body, 60, 440), b.side, p0, p0 + pw), 0.5, 0.66, "linen", `Pillow${i + 1}`, 0.07, false);
  }
  if (bw >= 1500) {
    model(cutAlong(layer(body, 380, 640), b.side, a0 + 250, a1 - 250), facing, "cushions", "Cushions", "fabric_bed", { y0: 0.5, solid: false });
  }
  // bedside tables, where they fit beside the bed
  let lamp = false;
  for (const s of [-1, 1]) {
    const t = cutAlong(backStrip(b, 420), b.side, s < 0 ? a0 - 500 : a1 + 50, s < 0 ? a0 - 50 : a1 + 500);
    if (!within(t, ctx.c) || hits(t, ctx.keepOut) || hits(t, taken) || ctx.blocks(t, taken)) continue;
    taken.push(t);
    const fit = model(t, facing, "bedside", s < 0 ? "BedsideLeft" : "BedsideRight", "wood_furniture");
    const [m0, m1] = alongOf(fit.r, b.side);
    const mm = (m0 + m1) / 2;
    if (!lamp) {
      // a table lamp on the first bedside table, a plant on the second
      lamp = true;
      const at = (w: number, from: number) => cutAlong(layer({ r: fit.r, side: b.side }, from, from + w), b.side, mm - w / 2, mm + w / 2);
      cyl(at(130, 110), fit.h, fit.h + 0.26, "ceramic_white", "BedsideLampBase", "y", false);
      cyl(at(300, 25), fit.h + 0.24, fit.h + 0.47, "lamp_shade", "BedsideLampShade", "y", false);
    } else {
      model(cutAlong(layer({ r: fit.r, side: b.side }, 80, 300), b.side, mm - 110, mm + 110), facing, "plant_small",
        "BedsidePlant", "leaf", { y0: fit.h, solid: false });
    }
  }
  if (clearWall(ctx, b.side, (a0 + a1) / 2, 450)) {
    model(strip(ctx.c, b.side, (a0 + a1) / 2 - 450, (a0 + a1) / 2 + 450, 0, 40), facing, "frame", "WallArt", "wood_furniture", { y0: 1.4, solid: false });
  }
  // split air conditioner high on the wall the bed faces, clear of its windows
  const [w0, w1] = span(ctx.c, facing);
  const m = (w0 + w1) / 2;
  if (clearWall(ctx, facing, m, 500)) {
    round(strip(ctx.c, facing, m - 450, m + 450, 0, 230), 2.2, 2.5, "ceramic_white", "AirConditioner", 0.03, false);
  }
}

/** A hinged wardrobe: carcass, shutters with fine gaps, and bar handles. */
function wardrobe(ctx: Ctx, put: Put, box: Push, sides: Side[]) {
  const short = Math.min(ctx.c.x1 - ctx.c.x0, ctx.c.y1 - ctx.c.y0);
  const w = put({ w: Math.min(1800, short - 600), d: 600, tall: true }, sides.slice().reverse());
  if (!w) return;
  box(layer(w, 0, 580), 0, 2.1, "wood_furniture", "Wardrobe");
  const [a0, a1] = alongOf(w.r, w.side);
  const doors = Math.max(2, Math.round((a1 - a0) / 450));
  const dw = (a1 - a0) / doors;
  for (let i = 0; i < doors; i++) {
    const d0 = a0 + i * dw + 2;
    const d1 = a0 + (i + 1) * dw - 2;
    box(cutAlong(layer(w, 580, 600), w.side, d0, d1), 0.04, 2.08, "lacquer", `WardrobeShutter${i + 1}`);
    // handles at the meeting edges of each pair of shutters
    const hx = i % 2 === 0 ? d1 - 50 : d0 + 35;
    box(cutAlong(layer(w, 600, 625), w.side, hx, hx + 15), 0.85, 1.35, "steel", `WardrobeHandle${i + 1}`, false);
  }
}

/** A dining table with chairs, in the middle of the space left over, a pendant lamp over it and a vase on it. */
function dining(ctx: Ctx, taken: R[], box: Push, round: RoundPush, model: ModelPush, ceil: number, openOver: boolean) {
  // six seats, four, or a small table for two
  for (const [len, wid, seats] of [[1600, 900, 3], [1200, 800, 2], [800, 750, 1]] as const) {
    if (diningTable(ctx, taken, box, round, model, len, wid, seats, ceil, openOver)) return;
  }
}

function diningTable(ctx: Ctx, taken: R[], box: Push, round: RoundPush, model: ModelPush, len: number, wid: number, seats: number,
  ceil: number, openOver: boolean): boolean {
  const c = ctx.c;
  const longX = c.x1 - c.x0 >= c.y1 - c.y0;
  const [tw, td] = longX ? [len, wid] : [wid, len];
  const tries: [number, number][] = [];
  for (let fx = 0.1; fx <= 0.9; fx += 0.05) for (let fy = 0.1; fy <= 0.9; fy += 0.05) tries.push([fx, fy]);
  tries.sort((a, b) => Math.hypot(a[0] - 0.5, a[1] - 0.5) - Math.hypot(b[0] - 0.5, b[1] - 0.5));
  for (const [fx, fy] of tries) {
    const cx = c.x0 + (c.x1 - c.x0) * fx;
    const cy = c.y0 + (c.y1 - c.y0) * fy;
    const t: R = { x0: cx - tw / 2, x1: cx + tw / 2, y0: cy - td / 2, y1: cy + td / 2 };
    const reach = { x0: t.x0 - (longX ? 100 : 600), x1: t.x1 + (longX ? 100 : 600), y0: t.y0 - (longX ? 600 : 100), y1: t.y1 + (longX ? 600 : 100) };
    if (reach.x0 < c.x0 || reach.x1 > c.x1 || reach.y0 < c.y0 || reach.y1 > c.y1) continue;
    if (hits(reach, ctx.keepOut) || hits(reach, taken) || ctx.blocks(reach, taken)) continue;
    taken.push(reach);
    round(t, 0.72, 0.76, "wood_furniture", "DiningTableTop", 0.006);
    for (const [lx, ly] of [[t.x0 + 60, t.y0 + 60], [t.x1 - 120, t.y0 + 60], [t.x0 + 60, t.y1 - 120], [t.x1 - 120, t.y1 - 120]]) {
      box({ x0: lx, y0: ly, x1: lx + 60, y1: ly + 60 }, 0, 0.72, "wood_furniture", "DiningTableLeg");
    }
    for (let k = 0; k < seats; k++) {
      for (const s of [-1, 1]) {
        const a = (longX ? t.x0 : t.y0) + ((longX ? tw : td) / seats) * (k + 0.5);
        // the chair tucks a little under the table, facing it
        const r: R = longX
          ? { x0: a - 240, x1: a + 240, y0: s < 0 ? t.y0 - 560 : t.y1 - 60, y1: s < 0 ? t.y0 + 60 : t.y1 + 560 }
          : { y0: a - 240, y1: a + 240, x0: s < 0 ? t.x0 - 560 : t.x1 - 60, x1: s < 0 ? t.x0 + 60 : t.x1 + 560 };
        const facing: Side = longX ? (s < 0 ? "N" : "S") : (s < 0 ? "E" : "W");
        model(r, facing, "dining_chair", `Chair${k + 1}${s < 0 ? "A" : "B"}`, "wood_furniture");
      }
    }
    model(centred(cx, cy, 160, 160), "S", "vase", "Vase", "ceramic_white", { y0: 0.76, solid: false });
    if (!openOver) model(centred(cx, cy, 450, 450), "S", "pendant", "PendantLamp", "light_panel", { top: ceil, solid: false });
    return true;
  }
  return false;
}

/** Counters along the two longest free walls (toe kick, cabinets with shutters and a profile handle, granite top,
 * tiled backsplash), a sink with a tap, a hob with a chimney, wall cabinets and a fridge. */
function kitchen(ctx: Ctx, taken: R[], put: Put, box: Push, round: RoundPush, cyl: CylPush, ceil: number) {
  const len = (s: Side) => { const [a, b] = span(ctx.c, s); return b - a; };
  const order = (["S", "N", "W", "E"] as Side[]).sort((a, b) => len(b) - len(a));
  const runs: Placed[] = [];
  for (const [i, s] of order.slice(0, 2).entries()) {
    const [a, b] = span(ctx.c, s);
    const counter = place(ctx, taken, { w: Math.max(900, Math.min(b - a - (i ? 600 : 0), 3600)), d: 600 }, [s], "end")
      ?? place(ctx, taken, { w: 1200, d: 600 }, [s]);
    if (!counter) continue;
    taken.push(counter.r);
    runs.push(counter);
  }
  runs.forEach((run, i) => {
    const [a0, a1] = alongOf(run.r, run.side);
    box(layer(run, 0, 540), 0, 0.1, "aluminium_dark", `ToeKick${i + 1}`);
    box(layer(run, 0, 580), 0.1, 0.86, "wood_furniture", `Cabinets${i + 1}`);
    const doors = Math.max(1, Math.round((a1 - a0) / 600));
    const dw = (a1 - a0) / doors;
    for (let k = 0; k < doors; k++) {
      box(cutAlong(layer(run, 580, 600), run.side, a0 + k * dw + 2, a0 + (k + 1) * dw - 2), 0.11, 0.8, "lacquer", `Shutter${i + 1}_${k + 1}`);
    }
    box(layer(run, 585, 605), 0.81, 0.83, "steel", `Handle${i + 1}`, false);
    box(layer(run, 0, 620), 0.86, 0.9, "counter_stone", `CounterTop${i + 1}`);
    // backsplash tiles where there is no window
    for (const [s0, s1] of freeSpans(a0, a1, ctx.windows[run.side])) {
      box(cutAlong(layer(run, 0, 10), run.side, s0, s1), 0.9, 1.5, "tile_wall", `Backsplash${i + 1}`, false);
    }
  });
  if (runs.length) {
    // the sink under a window when there is one, else at a third of the first run
    const run = runs[0];
    const [a0, a1] = alongOf(run.r, run.side);
    const win = ctx.windows[run.side].map(([w0, w1]) => (w0 + w1) / 2).find((m) => m > a0 + 450 && m < a1 - 450);
    const m = win ?? a0 + Math.max(450, (a1 - a0) / 3);
    const sink = cutAlong(layer(run, 70, 530), run.side, m - 400, m + 400);
    box(sink, 0.9, 0.905, "steel", "Sink", false);
    box(cutAlong(layer(run, 110, 490), run.side, m - 360, m + 360), 0.903, 0.907, "aluminium_dark", "SinkBowl", false);
    cyl(cutAlong(layer(run, 25, 60), run.side, m - 18, m + 18), 0.9, 1.22, "steel", "Tap", "y", false);
    box(cutAlong(layer(run, 25, 230), run.side, m - 12, m + 12), 1.18, 1.21, "steel", "TapSpout", false);
    // the hob on the second run (or the far end of the only one), a chimney over it when no window is behind
    const hobRun = runs[1] ?? run;
    const [h0, h1] = alongOf(hobRun.r, hobRun.side);
    const hm = runs[1] ? (h0 + h1) / 2 : h1 - 450;
    if (Math.abs(hm - m) > 700 || hobRun !== run) {
      box(cutAlong(layer(hobRun, 60, 560), hobRun.side, hm - 300, hm + 300), 0.9, 0.908, "screen", "Hob", false);
      for (const [da, dd] of [[-150, 180], [150, 180], [-150, 400], [150, 400]]) {
        cyl(cutAlong(layer(hobRun, dd - 50, dd + 50), hobRun.side, hm + da - 50, hm + da + 50), 0.908, 0.925, "aluminium_dark", "Burner", "y", false);
      }
      if (!ctx.windows[hobRun.side].some(([w0, w1]) => w0 < hm + 300 && hm - 300 < w1)) {
        box(cutAlong(layer(hobRun, 0, 500), hobRun.side, hm - 300, hm + 300), 1.62, 1.72, "steel", "ChimneyHood", false);
        box(cutAlong(layer(hobRun, 0, 230), hobRun.side, hm - 130, hm + 130), 1.72, ceil, "steel", "ChimneyFlue", false);
      }
    }
    // wall cabinets where there is no window and no chimney
    for (const [k, r] of runs.entries()) {
      const [b0, b1] = alongOf(r.r, r.side);
      const blocked: [number, number][] = [...ctx.windows[r.side]];
      if (r === hobRun) blocked.push([hm - 330, hm + 330]);
      const top = Math.min(2.25, ceil - 0.05);
      for (const [s0, s1] of freeSpans(b0, b1, blocked)) {
        if (s1 - s0 < 400) continue;
        box(cutAlong(layer(r, 0, 330), r.side, s0, s1), 1.55, top, "wood_furniture", `WallCabinet${k + 1}`, false);
        // a light strip under the cabinets, over the counter
        box(cutAlong(layer(r, 280, 310), r.side, s0 + 30, s1 - 30), 1.535, 1.55, "led_strip", `UnderCabinetLight${k + 1}`, false);
        const doors = Math.max(1, Math.round((s1 - s0) / 500));
        const dw = (s1 - s0) / doors;
        for (let d = 0; d < doors; d++) {
          box(cutAlong(layer(r, 330, 350), r.side, s0 + d * dw + 2, s0 + (d + 1) * dw - 2), 1.56, top - 0.01, "lacquer", `WallShutter${k + 1}_${d + 1}`, false);
        }
      }
    }
  }
  const fridge = put({ w: 700, d: 700, tall: true });
  if (fridge) {
    round(layer(fridge, 20, 680), 0, 1.24, "steel", "FridgeBottom", 0.02);
    round(layer(fridge, 20, 680), 1.25, 1.8, "steel", "FridgeTop", 0.02);
    const [f0] = alongOf(fridge.r, fridge.side);
    box(cutAlong(layer(fridge, 680, 700), fridge.side, f0 + 70, f0 + 90), 0.6, 1.15, "aluminium_dark", "FridgeHandle", false);
    box(cutAlong(layer(fridge, 680, 700), fridge.side, f0 + 70, f0 + 90), 1.35, 1.65, "aluminium_dark", "FreezerHandle", false);
  }
}

/** A WC with its cistern, a vanity with a basin and tap, a mirror, and a glass shower screen where there is room. */
function bathroom(ctx: Ctx, taken: R[], put: Put, box: Push, round: RoundPush, cyl: CylPush, short: number) {
  const wc = put({ w: 450, d: 700 });
  if (wc) {
    const [a0, a1] = alongOf(wc.r, wc.side);
    round(cutAlong(backStrip(wc, 190), wc.side, a0 - 10, a1 + 10), 0.36, 0.8, "ceramic_white", "WcCistern", 0.03);
    round(cutAlong(layer(wc, 150, 700), wc.side, a0 + 40, a1 - 40), 0, 0.39, "ceramic_white", "Wc", 0.12);
    round(cutAlong(layer(wc, 160, 690), wc.side, a0 + 35, a1 - 35), 0.39, 0.42, "ceramic_white", "WcSeat", 0.1);
    // the water heater high on the wall over the WC, as Indian bathrooms have, when no window is there
    const m = (a0 + a1) / 2;
    if (short >= 1200 && clearWall(ctx, wc.side, m, 220)) {
      cyl(strip(ctx.c, wc.side, m - 180, m + 180, 0, 360), 1.95, 2.45, "ceramic_white", "Geyser", "y", false);
    }
  }
  const vanity = put({ w: 600, d: 480 });
  if (vanity) {
    const [a0, a1] = alongOf(vanity.r, vanity.side);
    const m = (a0 + a1) / 2;
    round(layer(vanity, 0, 460), 0.2, 0.78, "wood_furniture", "Vanity", 0.008);
    round(vanity.r, 0.78, 0.82, "ceramic_white", "VanityTop", 0.015);
    round(cutAlong(layer(vanity, 80, 420), vanity.side, m - 220, m + 220), 0.82, 0.95, "ceramic_white", "Basin", 0.12);
    cyl(cutAlong(layer(vanity, 25, 60), vanity.side, m - 16, m + 16), 0.82, 1.08, "steel", "Tap", "y", false);
    box(cutAlong(layer(vanity, 25, 170), vanity.side, m - 11, m + 11), 1.05, 1.075, "steel", "TapSpout", false);
    box(cutAlong(layer(vanity, 0, 15), vanity.side, a0, a1), 1.1, 1.85, "mirror", "Mirror", false);
    // a towel rail beside the vanity where the wall is free
    const [w0, w1] = span(ctx.c, vanity.side);
    const free = [[a1 + 120, a1 + 720], [a0 - 720, a0 - 120]].find(([p, q]) => p >= w0 && q <= w1 && clearWall(ctx, vanity.side, (p + q) / 2, 300)
      && !hits(strip(ctx.c, vanity.side, p, q, 0, 120), [...ctx.keepOut, ...taken]));
    if (free) {
      cyl(strip(ctx.c, vanity.side, free[0], free[1], 70, 95), 1.45, 1.475, "steel", "TowelRail", vanity.side === "N" || vanity.side === "S" ? "x" : "z", false);
      box(strip(ctx.c, vanity.side, free[0] + 60, free[1] - 60, 40, 95), 1.1, 1.47, "linen", "Towel", false);
    }
  }
  // a shower corner with a glass screen, as far from the door as there is room
  const c = ctx.c;
  for (const [sx, sy] of [[c.x0, c.y0], [c.x1 - 900, c.y0], [c.x0, c.y1 - 900], [c.x1 - 900, c.y1 - 900]]) {
    const zone: R = { x0: sx, y0: sy, x1: sx + 900, y1: sy + 900 };
    if (!within(zone, c) || hits(zone, ctx.keepOut) || hits(zone, taken) || ctx.blocks(zone, taken)) continue;
    taken.push(zone);
    // the screen runs along the zone's edge that faces the room's middle
    const [cx] = mid(c);
    const screen: R = sx + 450 < cx ? { x0: zone.x1 - 10, x1: zone.x1, y0: zone.y0, y1: zone.y1 } : { x0: zone.x0, x1: zone.x0 + 10, y0: zone.y0, y1: zone.y1 };
    box(screen, 0.02, 2.0, "clear_glass", "ShowerScreen");
    const wallX = sx + 450 < cx ? zone.x0 : zone.x1;
    cyl(centred(wallX + (sx + 450 < cx ? 150 : -150), (zone.y0 + zone.y1) / 2, 200, 200), 2.02, 2.05, "steel", "ShowerHead", "y", false);
    return;
  }
}

/** A floor lamp in a corner: a weighted base, a steel stem and a linen shade that glows at dusk. */
function floorLamp(spot: R, box: Push, cyl: CylPush) {
  const [cx, cy] = mid(spot);
  cyl(centred(cx, cy, 300, 300), 0, 0.03, "aluminium_dark", "FloorLampBase", "y");
  cyl(centred(cx, cy, 30, 30), 0.03, 1.45, "steel", "FloorLampStem", "y", false);
  cyl(centred(cx, cy, 420, 420), 1.4, 1.72, "lamp_shade", "FloorLampShade", "y", false);
  box(centred(cx, cy, 10, 10), 1.72, 1.73, "steel", "FloorLampFinial", false);
}

type CovePush = (r: R, y0: number, y1: number, material: MaterialKey, label: string, shape?: Shape) => void;

/** A false-ceiling band round the room's edge: a glowing cove strip along its inner edge and round downlights in
 * it every 1.2 m or so. The fan or pendant hangs from the open middle. */
function cove(c: R, ceil: number, push: CovePush) {
  const w = COVE_W;
  const y0 = ceil - COVE_DROP;
  const bands: [string, R][] = [
    ["S", { x0: c.x0, x1: c.x1, y0: c.y0, y1: c.y0 + w }], ["N", { x0: c.x0, x1: c.x1, y0: c.y1 - w, y1: c.y1 }],
    ["W", { x0: c.x0, x1: c.x0 + w, y0: c.y0 + w, y1: c.y1 - w }], ["E", { x0: c.x1 - w, x1: c.x1, y0: c.y0 + w, y1: c.y1 - w }],
  ];
  for (const [s, r] of bands) push(r, y0, ceil, "ceiling_white", `FalseCeiling${s}`);
  const inner = inset(c, w);
  // the cove: a light line just inside the band's inner edge, washing the ceiling above
  const t = 15;
  const lines: [string, R][] = [
    ["S", { ...inner, y0: inner.y0, y1: inner.y0 + t }], ["N", { ...inner, y0: inner.y1 - t, y1: inner.y1 }],
    ["W", { ...inner, x0: inner.x0, x1: inner.x0 + t, y0: inner.y0 + t, y1: inner.y1 - t }],
    ["E", { ...inner, x0: inner.x1 - t, x1: inner.x1, y0: inner.y0 + t, y1: inner.y1 - t }],
  ];
  for (const [s, r] of lines) push(r, ceil - 0.05, ceil - 0.01, "led_strip", `CoveLight${s}`);
  // downlights along the middle of each band
  const lights: [number, number][] = [];
  for (const [y, x0, x1] of [[c.y0 + w / 2, c.x0 + w / 2, c.x1 - w / 2], [c.y1 - w / 2, c.x0 + w / 2, c.x1 - w / 2]]) {
    const n = Math.max(2, Math.round((x1 - x0) / 1200) + 1);
    for (let k = 0; k < n; k++) lights.push([x0 + ((x1 - x0) * k) / (n - 1), y]);
  }
  for (const [x, y0b, y1b] of [[c.x0 + w / 2, c.y0 + w / 2, c.y1 - w / 2], [c.x1 - w / 2, c.y0 + w / 2, c.y1 - w / 2]]) {
    const n = Math.max(2, Math.round((y1b - y0b) / 1200) + 1);
    for (let k = 1; k < n - 1; k++) lights.push([x, y0b + ((y1b - y0b) * k) / (n - 1)]);
  }
  lights.forEach(([x, y], k) => push(centred(x, y, 90, 90), y0 - 0.006, y0, "light_panel", `Downlight${k + 1}`, { kind: "cyl", axis: "y" }));
}

/** Curtains drawn open on both sides of each window, on a rail just under the ceiling. */
function curtains(ctx: Ctx, taken: R[], box: Push, cyl: CylPush, ceil: number) {
  for (const side of ["S", "N", "W", "E"] as Side[]) {
    const [s0, s1] = span(ctx.c, side);
    for (const [w0, w1] of ctx.windows[side]) {
      const panels: [number, number][] = [[Math.max(s0, w0 - 260), Math.min(s1, w0 + 60)], [Math.max(s0, w1 - 60), Math.min(s1, w1 + 260)]];
      for (const [i, [p0, p1]] of panels.entries()) {
        if (p1 - p0 < 120) continue;
        const r = strip(ctx.c, side, p0, p1, 50, 110);
        if (hits(r, taken)) continue;
        box(r, 0.02, ceil - 0.12, "curtain", `Curtain${i ? "Right" : "Left"}`, false);
      }
      const rail = strip(ctx.c, side, Math.max(s0, w0 - 300), Math.min(s1, w1 + 300), 65, 95);
      cyl(rail, ceil - 0.12, ceil - 0.09, "aluminium_dark", "CurtainRail", side === "S" || side === "N" ? "x" : "z", false);
    }
  }
}

/** A bistro table and chairs on a terrace, and plants in its corners. */
function terrace(ctx: Ctx, taken: R[], model: ModelPush, corner: (size: number) => R | null) {
  const c = ctx.c;
  const longX = c.x1 - c.x0 >= c.y1 - c.y0;
  if ((c.x1 - c.x0) * (c.y1 - c.y0) >= 6e6) {
    const [cx, cy] = mid(c);
    const set = longX ? centred(cx, cy, 1750, 800) : centred(cx, cy, 800, 1750);
    if (!hits(set, ctx.keepOut) && within(set, c) && !ctx.blocks(set, taken)) {
      taken.push(set);
      model(set, longX ? "S" : "E", "terrace_set", "BistroSet", "wood_furniture");
    }
  }
  for (let i = 0; i < 2; i++) {
    const spot = corner(700);
    if (spot) model(spot, "S", i ? "planter" : "plant_large", i ? "Planter" : "Plant", "leaf", { stretch: [1, 1] });
  }
}

/** Parked cars in the 2D sheet's indicative bays (long side across the road, as cars drive in). */
function cars(room: RoomGeometry, f: Frame, H: Heights, storey: number, roadSide: string, out: Part[],
  lift: { x: number; y: number; w: number; h: number } | null) {
  // a ground-floor parking area is paved at the ground outside (no plinth under it); with a basement it is a floor
  const base = storey === 0 && !lift ? -H.plinth + 0.012 : storey * H.storey + 0.012;
  // below ground, the 2D sheet's bays along a drive aisle; none in the area beyond the stair core (two-wheelers)
  const bays = storey < 0
    ? (lift && !overlaps(room.clear, lift) ? [] : basementBays(room.clear, lift))
    : carBays(room.rect, roadSide);
  bays.forEach((b, i) => {
    const longX = b.w >= b.h;
    const L = Math.min(4300, (longX ? b.w : b.h) * 0.85);
    const W = Math.min(1800, (longX ? b.h : b.w) * 0.66);
    const cx = b.x + b.w / 2;
    const cy = b.y + b.h / 2;
    const rect = (l: number, w: number, dl = 0, dw = 0) => longX
      ? { x: cx - l / 2 + dl, y: cy - w / 2 + dw, w: l, h: w }
      : { x: cx - w / 2 + dw, y: cy - l / 2 + dl, w, h: l };
    const add = (r: { x: number; y: number; w: number; h: number }, y0: number, y1: number, material: MaterialKey, label: string, shape?: Shape) =>
      out.push({ id: `s${storey}:car:${room.id}:${i}:${label}`, name: `Car_${i + 1}_${label}`, layer: "furniture", material, storey,
        solid: true, roomId: room.id, shape, box: rectBox(f, r, base + y0, base + y1) });
    add(rect(L, W), 0.3, 0.8, "car_body", "Body", { kind: "round", radius: 0.14 });
    add(rect(L * 0.52, W * 0.86, -L * 0.04), 0.74, 1.3, "car_glass", "Cabin", { kind: "round", radius: 0.16 });
    add(rect(L * 0.44, W * 0.84, -L * 0.05), 1.25, 1.36, "car_body", "Roof", { kind: "round", radius: 0.05 });
    for (const end of [-1, 1]) {
      for (const sideW of [-1, 1]) {
        add(rect(180, 260, end * (L / 2 - 60), sideW * (W / 2 - 230)), 0.58, 0.66, "light_panel", `Lamp${end}${sideW}`, { kind: "round", radius: 0.03 });
      }
    }
    const axis = longX ? "z" : "x";
    for (const [dl, dw] of [[-1, -1], [-1, 1], [1, -1], [1, 1]]) {
      add(rect(660, 220, dl * L * 0.32, dw * (W / 2 - 90)), 0, 0.66, "tyre", `Wheel${dl}${dw}`, { kind: "cyl", axis });
    }
  });
}

type Box2 = { x: number; y: number; w: number; h: number };
const overlaps = (a: Box2, b: Box2) => Math.min(a.x + a.w, b.x + b.w) > Math.max(a.x, b.x) && Math.min(a.y + a.h, b.y + b.h) > Math.max(a.y, b.y);
const BASEMENT_BAY: [number, number] = [2500, 5000]; // as the 2D sheet's basement bays
const AISLE = 4000;
const NARROW_AISLE = 3500;

/** Basement bays as the 2D sheet draws them: square to the long wall with a drive aisle in front (two rows either
 * side of it when wide enough), parallel to the wall in a narrow area; none on the car lift. */
export function basementBays(area: Box2, lift: Box2 | null): Box2[] {
  const [bw, bd] = BASEMENT_BAY;
  const alongX = area.w >= area.h;
  const [span, depth] = alongX ? [area.w, area.h] : [area.h, area.w];
  const rect = (a0: number, a1: number, d0: number, d1: number): Box2 => alongX
    ? { x: area.x + a0, y: area.y + d0, w: a1 - a0, h: d1 - d0 } : { x: area.x + d0, y: area.y + a0, w: d1 - d0, h: a1 - a0 };
  let rows: [number, number, number][];
  if (depth >= 2 * bd + AISLE) rows = [[0, bd, bw], [depth - bd, depth, bw]];
  else if (depth >= bd + AISLE) rows = [[depth - bd, depth, bw]];
  else if (depth >= bw + NARROW_AISLE) rows = [[depth - bw, depth, bd]];
  else return lift && overlaps(area, lift) ? [] : [area];
  const out: Box2[] = [];
  for (const [d0, d1, length] of rows) {
    for (let i = 0; i < Math.floor(span / length); i++) {
      const b = rect(i * length, (i + 1) * length, d0, d1);
      const hit = lift ? Math.max(0, Math.min(b.x + b.w, lift.x + lift.w) - Math.max(b.x, lift.x))
        * Math.max(0, Math.min(b.y + b.h, lift.y + lift.h) - Math.max(b.y, lift.y)) : 0;
      if (hit < 0.2 * b.w * b.h) out.push(b);
    }
  }
  return out;
}

/** Indicative car spaces in a parking area: side by side along the road, one row behind another when deep enough. */
export function carBays(area: { x: number; y: number; w: number; h: number }, roadSide: string) {
  const alongX = roadSide === "south" || roadSide === "north";
  const [span, depth] = alongX ? [area.w, area.h] : [area.h, area.w];
  const n = Math.max(1, Math.floor(span / CAR_BAY[0]));
  const m = Math.max(1, Math.floor(depth / CAR_BAY[1]));
  if (n * m === 1) return [area];
  const [bw, bd] = [span / n, depth / m];
  const out = [];
  for (let i = 0; i < n; i++) {
    for (let j = 0; j < m; j++) {
      out.push(alongX ? { x: area.x + i * bw, y: area.y + j * bd, w: bw, h: bd } : { x: area.x + j * bd, y: area.y + i * bw, w: bd, h: bw });
    }
  }
  return out;
}
