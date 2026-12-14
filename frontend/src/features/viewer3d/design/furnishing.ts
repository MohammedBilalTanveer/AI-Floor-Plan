// The furniture of the design on top of the generated model: pieces moved, turned, resized, swapped for another
// catalogue model, removed, and pieces added. Only the parts of edited pieces are new objects; every other part is the
// same object as in the built model, so the merge cache (merge.ts) re-merges only the groups an edit touches, and the
// building's geometry is never rebuilt for a furniture change.
//
// A repeated typical floor keeps one set of parts for all its storeys while they are linked. A storey given furniture
// of its own ("only this storey") gets its own copy of the floor's parts; the storeys still linked keep sharing one.
//
// Edits are checked before they are kept (``checkPlacement``): a piece stays inside its room, clear of the other solid
// pieces, the walls, the stairs and the swing of the room's doors.

import type { BuildingPlan, Opening } from "../../../lib/types";
import { MODEL_FRONT, MODEL_META, type ModelKey, modelSize } from "../assets";
import { type Box, type BuiltModel, frameOf, type Part, type RoomInfo, type Storey, toScene } from "../model";
import { ITEM_WORDS } from "../identity";
import { type AddedFurniture, type DesignDocument, type FurnitureEdit, floorKey, storeyKey } from "./document";

/** Models a piece can be swapped for: the same kind of thing. */
export const MODEL_GROUPS: Record<string, ModelKey[]> = {
  seating: ["sofa", "armchair", "dining_chair"],
  tables: ["coffee_table", "bedside", "console"],
  storage: ["bookshelf", "console"],
  plants: ["plant_large", "plant_small", "planter"],
  decor: ["vase", "diya", "cushions"],
};

/** Models that stand on the floor and can be added to a room. */
export const ADDABLE: { key: ModelKey; label: string }[] = [
  { key: "sofa", label: "Sofa" }, { key: "armchair", label: "Armchair" }, { key: "coffee_table", label: "Coffee table" },
  { key: "console", label: "Console / TV unit" }, { key: "bookshelf", label: "Bookshelf" }, { key: "bedside", label: "Side table" },
  { key: "dining_chair", label: "Chair" }, { key: "plant_large", label: "Large plant" }, { key: "plant_small", label: "Small plant" },
  { key: "planter", label: "Planter box" }, { key: "vase", label: "Vase" }, { key: "terrace_set", label: "Outdoor table set" },
];

export const MODEL_LABEL: Record<string, string> = Object.fromEntries(ADDABLE.map((a) => [a.key, a.label]));
MODEL_LABEL.diya = "Brass diya";
MODEL_LABEL.cushions = "Cushions";

export const SCALE_RANGE: [number, number] = [0.75, 1.25];

/** The models a piece's model can be swapped for (none when it has no model, or its kind has no alternatives). */
export function alternativesFor(key: string | undefined): ModelKey[] {
  if (!key) return [];
  const out = new Set<ModelKey>();
  for (const g of Object.values(MODEL_GROUPS)) if (g.includes(key as ModelKey)) g.forEach((k) => out.add(k));
  out.delete(key as ModelKey);
  return [...out];
}

const quarterOf = (yaw: number) => Math.abs(Math.sin(yaw)) > 0.5;

// ---------------------------------------------------------------- storeys that keep their own furniture
/** Storeys with furniture of their own (an "only this storey" edit or addition). */
function customStoreys(doc: DesignDocument): Set<number> {
  const out = new Set<number>();
  for (const k of Object.keys(doc.furniture)) {
    const m = /^S(-?\d+)\|/.exec(k);
    if (m) out.add(Number(m[1]));
  }
  for (const a of doc.added) if (a.storey !== null && a.storey !== undefined) out.add(a.storey);
  return out;
}

/** Which storey's parts each storey draws, once storeys with furniture of their own have their own parts. */
function owners(model: BuiltModel, custom: Set<number>): Map<number, number> {
  const out = new Map<number, number>();
  const groups = new Map<number, Storey[]>();
  for (const s of model.storeys) groups.set(s.source, [...(groups.get(s.source) ?? []), s]);
  for (const [src, members] of groups) {
    if (members.length === 1 || !members.some((s) => custom.has(s.storey))) {
      for (const s of members) out.set(s.storey, src);
      continue;
    }
    // the source keeps the original parts; the linked storeys share them unless the source is customised, in which
    // case the first linked storey owns a copy for the rest
    const linked = members.filter((s) => !custom.has(s.storey));
    const linkedOwner = custom.has(src) ? linked[0]?.storey : src;
    for (const s of members) out.set(s.storey, custom.has(s.storey) ? s.storey : linkedOwner ?? s.storey);
  }
  return out;
}

const shiftBox = (b: Box, dy: number): Box => ({ min: [b.min[0], b.min[1] + dy, b.min[2]], max: [b.max[0], b.max[1] + dy, b.max[2]] });

/** A copy of a storey's parts for another storey of the same repeated floor. */
function copyParts(parts: Part[], from: number, to: number, H: number): Part[] {
  const dy = (to - from) * H;
  return parts.map((p) => ({ ...p, id: p.id.replace(/^s-?\d+:/, `s${to}:`), storey: to, box: shiftBox(p.box, dy) }));
}

// ---------------------------------------------------------------- the edit of one piece
/** The parts of each furniture piece on one storey, by item id (its ref id). */
export function piecesOf(parts: Part[], storey: number): Map<string, Part[]> {
  const out = new Map<string, Part[]>();
  for (const p of parts) {
    if (p.storey !== storey || p.ref?.kind !== "furniture" || p.ref.movable === false) continue;
    (out.get(p.ref.id) ?? out.set(p.ref.id, []).get(p.ref.id)!).push(p);
  }
  return out;
}

/** Footprint (x0, z0, x1, z1) and floor of a set of parts. */
export function footprint(parts: Part[]): { area: [number, number, number, number]; y0: number; y1: number } {
  const a: [number, number, number, number] = [Infinity, Infinity, -Infinity, -Infinity];
  let y0 = Infinity;
  let y1 = -Infinity;
  for (const p of parts) {
    a[0] = Math.min(a[0], p.box.min[0]); a[1] = Math.min(a[1], p.box.min[2]);
    a[2] = Math.max(a[2], p.box.max[0]); a[3] = Math.max(a[3], p.box.max[2]);
    y0 = Math.min(y0, p.box.min[1]); y1 = Math.max(y1, p.box.max[1]);
  }
  return { area: a, y0, y1 };
}

/** One piece with an edit applied: swapped model, scale, quarter turns about its centre, then the move. */
export function editPiece(parts: Part[], edit: FurnitureEdit): Part[] {
  if (edit.removed) return [];
  let out = parts;
  const fp = footprint(parts);
  const cx = (fp.area[0] + fp.area[2]) / 2;
  const cz = (fp.area[1] + fp.area[3]) / 2;
  if (edit.model && MODEL_META[edit.model as ModelKey]) {
    // the main model part takes the new model at its own proportions, fitted to the old footprint; the small pieces
    // round it (cushions, a lamp on it) go with the old model
    const main = [...parts].filter((p) => p.model).sort((a, b) => vol(b.box) - vol(a.box))[0];
    if (main) {
      const key = edit.model as ModelKey;
      const facing = main.model!.yaw - (MODEL_FRONT[main.model!.key] ?? 0);
      const [w, h, d] = modelSize(key);
      const across = quarterOf(facing);
      const [sx, sz] = across ? [d, w] : [w, d];
      const [ox, oz] = [main.box.max[0] - main.box.min[0], main.box.max[2] - main.box.min[2]];
      const fit = Math.min(1.6, Math.max(0.6, Math.min(ox / sx, oz / sz)));
      const [mx, mz] = [(main.box.min[0] + main.box.max[0]) / 2, (main.box.min[2] + main.box.max[2]) / 2];
      const y0 = main.box.min[1];
      out = [{
        ...main, id: `${main.id}~${key}`, name: `${main.name}_${key}`, label: MODEL_LABEL[key] ?? key,
        model: { key, yaw: facing + (MODEL_FRONT[key] ?? 0) },
        box: { min: [mx - (sx * fit) / 2, y0, mz - (sz * fit) / 2], max: [mx + (sx * fit) / 2, y0 + h * fit, mz + (sz * fit) / 2] },
      }];
    }
  }
  const s = edit.scale && edit.scale !== 1 ? Math.min(SCALE_RANGE[1], Math.max(SCALE_RANGE[0], edit.scale)) : 1;
  const turns = (((edit.turns ?? 0) % 4) + 4) % 4;
  const dx = (edit.dx ?? 0) / 1000;
  const dz = -(edit.dy ?? 0) / 1000;
  if (s === 1 && turns === 0 && dx === 0 && dz === 0 && out === parts) return parts;
  const y0 = fp.y0;
  return out.map((p) => {
    // scale about the centre of the footprint, standing on the floor
    let x0 = cx + (p.box.min[0] - cx) * s; let x1 = cx + (p.box.max[0] - cx) * s;
    let z0 = cz + (p.box.min[2] - cz) * s; let z1 = cz + (p.box.max[2] - cz) * s;
    const b0 = y0 + (p.box.min[1] - y0) * s; const b1 = y0 + (p.box.max[1] - y0) * s;
    // a quarter turn (as a model's yaw + π/2 turns it): (x, z) -> (z, -x) about the centre
    for (let t = 0; t < turns; t++) {
      const [ax, az, bx, bz] = [x0 - cx, z0 - cz, x1 - cx, z1 - cz];
      [x0, x1] = [cx + Math.min(az, bz), cx + Math.max(az, bz)];
      [z0, z1] = [cz + Math.min(-ax, -bx), cz + Math.max(-ax, -bx)];
    }
    const shape = p.shape?.kind === "cyl" && turns % 2 === 1 && p.shape.axis !== "y"
      ? { kind: "cyl" as const, axis: (p.shape.axis === "x" ? "z" : "x") as "x" | "z" } : p.shape;
    return {
      ...p,
      id: p.id.includes("~e") ? p.id : `${p.id}~e`,
      box: { min: [x0 + dx, b0, z0 + dz], max: [x1 + dx, b1, z1 + dz] },
      shape,
      model: p.model ? { ...p.model, yaw: p.model.yaw + (turns * Math.PI) / 2 } : undefined,
    };
  });
}

const vol = (b: Box) => (b.max[0] - b.min[0]) * (b.max[1] - b.min[1]) * (b.max[2] - b.min[2]);

/** The part of an added piece. */
export function addedPart(model: BuiltModel, plan: BuildingPlan, a: AddedFurniture, storey: number): Part | null {
  const key = a.model as ModelKey;
  if (!MODEL_META[key]) return null;
  const room = model.rooms.find((r) => r.storey === storey && r.id === a.room_id);
  if (!room) return null;
  const f = frameOf(plan);
  const [x, z] = toScene(f, a.x, a.y);
  const [w, h, d] = modelSize(key);
  const turns = ((a.turns % 4) + 4) % 4;
  const [sx, sz] = turns % 2 ? [d, w] : [w, d];
  const yaw = (turns * Math.PI) / 2 + (MODEL_FRONT[key] ?? 0);
  return {
    id: `s${storey}:add:${a.id}`, name: `Added_${key}_${a.id}`, label: MODEL_LABEL[key] ?? key, layer: "furniture", material: "wood_furniture",
    storey, roomId: a.room_id, solid: key !== "vase" && key !== "plant_small",
    box: { min: [x - sx / 2, room.floorY, z - sz / 2], max: [x + sx / 2, room.floorY + h, z + sz / 2] },
    model: { key, yaw },
    ref: { kind: "furniture", id: `${a.id}@${a.room_id}`, roomId: a.room_id, movable: true },
  };
}

/** The model with the design's furniture: storeys with furniture of their own get their own parts, edited pieces are
 * replaced by their edited parts, removed pieces are gone, added pieces are there. The model itself is untouched. */
export function applyFurniture(model: BuiltModel, plan: BuildingPlan, doc: DesignDocument): BuiltModel {
  if (!Object.keys(doc.furniture).length && !doc.added.length) return model;
  const own = owners(model, customStoreys(doc));
  const H = model.heights.storey;
  const levelOf = new Map(model.storeys.map((s) => [s.storey, s.level]));
  const bySource = new Map<number, Part[]>();
  const shared: Part[] = [];
  for (const p of model.parts) {
    if (p.layer === "site" || p.layer === "roof" || p.layer === "context") shared.push(p);
    else (bySource.get(p.storey) ?? bySource.set(p.storey, []).get(p.storey)!).push(p);
  }
  const parts: Part[] = [...shared];
  const ownerList = [...new Set(own.values())];
  for (const o of ownerList) {
    const st = model.storeys.find((s) => s.storey === o)!;
    const src = st.source;
    let list = bySource.get(src) ?? [];
    // (stair walks are already there for every storey: only the parts are copied)
    if (o !== src) list = copyParts(list, src, o, H);
    const level = levelOf.get(o) ?? o;
    // added pieces (the floor's, on every storey sharing it, and this storey's own) are edited like generated ones
    for (const a of doc.added) {
      const forStorey = a.storey !== null && a.storey !== undefined ? a.storey === o : a.level === level;
      const part = forStorey ? addedPart(model, plan, a, o) : null;
      if (part) list = [...list, part];
    }
    const pieces = piecesOf(list, o);
    const replaced = new Map<string, Part[]>();
    for (const [item, ps] of pieces) {
      const edit = doc.furniture[`${storeyKey(o)}|${item}`] ?? doc.furniture[`${floorKey(level)}|${item}`];
      if (edit) replaced.set(item, editPiece(ps, edit));
    }
    for (const p of list) {
      const item = p.ref?.kind === "furniture" && p.ref.movable !== false ? p.ref.id : null;
      if (item && replaced.has(item)) continue;
      parts.push(p);
    }
    for (const ps of replaced.values()) parts.push(...ps);
  }
  const storeys = model.storeys.map((s) => (own.get(s.storey) === s.source ? s : { ...s, source: own.get(s.storey)! }));
  return { ...model, parts, storeys };
}

// ---------------------------------------------------------------- checks
const EPS = 0.015;

const overlap = (a: [number, number, number, number], b: [number, number, number, number]) =>
  a[0] < b[2] - EPS && a[2] > b[0] + EPS && a[1] < b[3] - EPS && a[3] > b[1] + EPS;

/** Where a door's leaf swings into a room (scene x0, z0, x1, z1), or null for an opening without a leaf. */
export function doorSwing(plan: BuildingPlan, o: Opening, roomId: string): [number, number, number, number] | null {
  if (!["door", "main_door", "side_door"].includes(o.kind) || !o.rooms.includes(roomId)) return null;
  const fl = plan.floors.find((f) => f.openings.includes(o));
  const room = fl?.rooms.find((r) => r.id === roomId);
  const wall = fl?.walls.find((w) => w.id === o.wall_id);
  if (!room || !wall) return null;
  const f = frameOf(plan);
  const reach = Math.min(o.width, 900);
  const half = wall.thickness / 2;
  let rect: { x: number; y: number; w: number; h: number };
  if (o.orientation === "h") {
    const below = room.rect.y + room.rect.h / 2 < o.center[1];
    rect = { x: o.center[0] - o.width / 2, y: below ? o.center[1] - half - reach : o.center[1] + half, w: o.width, h: reach };
  } else {
    const left = room.rect.x + room.rect.w / 2 < o.center[0];
    rect = { x: left ? o.center[0] - half - reach : o.center[0] + half, y: o.center[1] - o.width / 2, w: reach, h: o.width };
  }
  const [x0, z1] = toScene(f, rect.x, rect.y);
  const [x1, z0] = toScene(f, rect.x + rect.w, rect.y + rect.h);
  return [x0, z0, x1, z1];
}

/** What a piece would run into at a place: null when it fits, else why not. Things it already touched where it was
 * (as generated) are not held against a change. */
export function checkPlacement(edited: BuiltModel, plan: BuildingPlan, storey: number, item: string, before: Part[] | null): string | null {
  const st = edited.storeys.find((s) => s.storey === storey);
  if (!st) return null;
  const src = st.source;
  const mine = edited.parts.filter((p) => p.storey === src && p.ref?.kind === "furniture" && p.ref.id === item);
  if (!mine.length) return null;
  const { area, y0, y1 } = footprint(mine);
  const roomId = mine[0].ref?.roomId ?? mine[0].roomId;
  const room: RoomInfo | undefined = roomId ? edited.rooms.find((r) => r.storey === storey && r.id === roomId) : undefined;
  if (room) {
    const [r0, r1, r2, r3] = room.area;
    if (area[0] < r0 - EPS || area[1] < r1 - EPS || area[2] > r2 + EPS || area[3] > r3 + EPS) return `It would stand outside the ${room.name.toLowerCase()}.`;
  }
  const hits = (fp: { area: [number, number, number, number]; y0: number; y1: number }) => {
    const out = new Map<string, string>();
    for (const p of edited.parts) {
      if (p.storey !== src || !p.solid || p.ref?.id === item) continue;
      if (p.layer === "floor" || p.layer === "ceiling" || p.layer === "slab" || p.layer === "roof") continue;
      const b = p.box;
      if (b.max[1] <= fp.y0 + 0.02 || b.min[1] >= fp.y1 - 0.02) continue;
      if (overlap(fp.area, [b.min[0], b.min[2], b.max[0], b.max[2]])) out.set(p.id, describe(p));
    }
    return out;
  };
  const was = before && before.length ? hits(footprint(before)) : new Map<string, string>();
  const now = [...hits({ area, y0, y1 })].filter(([id]) => !was.has(id));
  if (now.length) return `It would run into ${now[0][1]}.`;
  if (room) {
    const level = st.level;
    const fl = plan.floors.find((f) => f.level === level);
    for (const o of fl?.openings ?? []) {
      const swing = doorSwing(plan, o, room.id);
      if (!swing || !overlap(area, swing)) continue;
      if (before && before.length && overlap(footprint(before).area, swing)) continue;
      return "It would block the swing of a door.";
    }
  }
  return null;
}

function describe(p: Part): string {
  const r = p.ref;
  if (!r || r.kind === "wall" || p.layer === "ext_wall" || p.layer === "int_wall") return "a wall";
  if (r.kind === "stair") return "the stairs";
  if (r.kind === "opening") return "a door or window";
  if (r.kind === "lift") return "the lift";
  if (r.kind === "furniture" || r.kind === "fixture") {
    const kind = r.id.split("@")[0].replace(/\d+$/, "");
    return `the ${(ITEM_WORDS[kind] ?? MODEL_LABEL[kind] ?? p.label ?? "furniture").toLowerCase()}`;
  }
  return "something in the room";
}

/** Parts of one piece on a storey of the edited model. */
export function pieceParts(edited: BuiltModel, storey: number, item: string): Part[] {
  const st = edited.storeys.find((s) => s.storey === storey);
  const src = st?.source ?? storey;
  return edited.parts.filter((p) => p.storey === src && p.ref?.kind === "furniture" && p.ref.id === item);
}

/** The pieces of furniture a design removed on a level / storey (for "Restore"). */
export function removedPieces(doc: DesignDocument): { key: string; scope: string; item: string }[] {
  return Object.entries(doc.furniture).filter(([, e]) => e.removed).map(([key]) => {
    const [scope, item] = [key.slice(0, key.indexOf("|")), key.slice(key.indexOf("|") + 1)];
    return { key, scope, item };
  });
}
