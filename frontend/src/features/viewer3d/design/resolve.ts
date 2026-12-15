// Which finish each part shows. A part belongs to a finish slot (the bedroom floors, the internal doors, the window
// glass, the sofa fabric ...) by what it is (identity.ts), what room it is in and its base material; the design
// document then answers, narrowest scope first:
//
//   object (this storey) > object (floor) > room (this storey) > room (floor) > storey > floor > building > theme
//
// and where nothing is chosen the part keeps its base material (the original look). The answer is a material id:
// a base MaterialKey, a catalogue finish id, or a finish id with a texture scale / turn ("wood-oak~1.5~90").

import type { BuildingPlan } from "../../../lib/types";
import type { BuiltModel, MaterialKey, Part } from "../model";
import { type SlotId, THEME_BY_ID } from "./catalog";
import { type DesignDocument, fingerprintOf, floorKey, objectKey, type ScopeStyle, storeyKey, targetOf } from "./document";

const FLOOR_SLOT: Record<string, SlotId> = {
  living: "livingFloor", dining: "livingFloor", family_lounge: "livingFloor", lobby: "livingFloor", passage: "livingFloor",
  bedroom: "bedroomFloor", study: "bedroomFloor", kitchen: "kitchenFloor", store: "kitchenFloor", bathroom: "bathroomFloor",
  utility: "bathroomFloor", pooja: "poojaFloor", staircase: "stairFinish", terrace: "terraceFloor", parking: "parkingFloor",
};

const FURNITURE_SLOT: Partial<Record<MaterialKey, SlotId>> = {
  fabric_sofa: "sofaFabric", fabric_bed: "bedFabric", wood_furniture: "cabinetry", lacquer: "cabinetry", counter_stone: "kitchenCounter",
  curtain: "curtain", rug: "rug", accent_wall: "featureWall", wood_slat: "featureWall", steel: "fixtureMetal",
};

/** The slot a part's finish comes from, or null (a part no slot covers keeps its base material: glass of a lit lamp,
 * the lawn, a car ...). ``roomType``: the type of the room the part belongs to. */
export function slotOf(part: Part, roomType: string | undefined, openingKind?: string): SlotId | null {
  const ref = part.ref;
  const m = part.material;
  if (!ref) return null;
  switch (ref.kind) {
    case "wall":
      if (ref.component === "inside") return "interiorWall";
      return m === "plaster_exterior" ? "exteriorWall" : m === "plaster_interior" ? "interiorWall" : m === "stone_plinth" ? "plinth" : null;
    case "floor": case "skirting":
      return roomType ? FLOOR_SLOT[roomType] ?? "livingFloor" : null;
    case "wall_tile": return "bathroomWall";
    case "ceiling": return "ceiling";
    case "opening":
      switch (ref.component) {
        case "leaf": return openingKind === "main_door" || openingKind === "side_door" ? "mainDoor" : "internalDoor";
        case "frame": return m === "door_frame" ? "doorFrame" : m === "aluminium_dark" ? "windowFrame" : null;
        case "glass": return m === "clear_glass" ? "glass" : null;
        case "handle": return "handle";
        case "grill": return "windowFrame";
        case "steps": return "plinth";
        case "surround":
          return m === "cladding" ? "cladding" : m === "plaster_accent" ? "exteriorAccent" : m === "plaster_band" ? "exteriorTrim"
            : m === "sill_stone" ? "plinth" : null;
        default: return null;
      }
    case "stair":
      return ref.component === "railing" ? (m === "steel" || m === "aluminium_dark" ? "railing" : null) : m === "stone_floor" ? "stairFinish" : null;
    case "furniture": case "fixture":
      return FURNITURE_SLOT[m] ?? null;
    case "facade": case "parapet": case "roof": case "slab": case "plinth":
      return m === "cladding" ? "cladding" : m === "plaster_accent" ? "exteriorAccent" : m === "plaster_band" ? "exteriorTrim"
        : m === "plaster_exterior" ? "exteriorWall" : m === "roof_concrete" ? "roof" : m === "stone_plinth" ? "plinth"
          : m === "steel" ? "railing" : null;
    case "site":
      return m === "stone_floor" ? "paving" : m === "plaster_exterior" ? "compoundWall" : m === "plaster_band" ? "exteriorTrim" : null;
    default: return null;
  }
}

/** A finish id with its texture scale and turn, as one material id. */
export function variantId(token: string, scale?: number, rotation?: number): string {
  const s = scale && scale !== 1 ? scale : 1;
  const r = rotation ? rotation % 360 : 0;
  return s === 1 && r === 0 ? token : `${token}~${s}~${r}`;
}

/** Splits a material id back into its finish and its texture scale / turn. */
export function parseVariant(id: string): { token: string; scale: number; rotation: number } {
  const [token, s, r] = id.split("~");
  return { token, scale: s ? Number(s) : 1, rotation: r ? Number(r) : 0 };
}

export interface ResolveContext {
  /** storey -> the plan level it shows */
  levelOf: Map<number, number>;
  /** level -> room id -> room type */
  roomType: Map<number, Map<string, string>>;
  /** level -> opening id -> kind */
  openingKind: Map<number, Map<string, string>>;
  /** level -> wall id -> its rooms */
  wallRooms: Map<number, Map<string, string[]>>;
}

export function resolveContext(plan: BuildingPlan, model: BuiltModel): ResolveContext {
  const levelOf = new Map(model.storeys.map((s) => [s.storey, s.level]));
  const roomType = new Map<number, Map<string, string>>();
  const openingKind = new Map<number, Map<string, string>>();
  const wallRooms = new Map<number, Map<string, string[]>>();
  for (const fl of plan.floors) {
    roomType.set(fl.level, new Map(fl.rooms.map((r) => [r.id, r.type])));
    openingKind.set(fl.level, new Map(fl.openings.map((o) => [o.id, o.kind])));
    wallRooms.set(fl.level, new Map(fl.walls.map((w) => [w.id, w.rooms])));
  }
  return { levelOf, roomType, openingKind, wallRooms };
}

/** The original material of each finish slot: what most of the surfaces the slot covers are made of before any
 * design finish (a slot that covers nothing in this plan is left out). For the "Original finish" swatches. */
export function originalFinishes(plan: BuildingPlan, model: BuiltModel): Map<SlotId, MaterialKey> {
  const ctx = resolveContext(plan, model);
  const counts = new Map<SlotId, Map<MaterialKey, number>>();
  for (const part of model.parts) {
    if (!part.ref) continue;
    const level = ctx.levelOf.get(part.storey) ?? part.storey;
    const roomId = part.ref.roomId ?? part.roomId;
    const slot = slotOf(part, roomId ? ctx.roomType.get(level)?.get(roomId) : undefined,
      part.ref.kind === "opening" ? ctx.openingKind.get(level)?.get(part.ref.id) : undefined);
    if (!slot) continue;
    const by = counts.get(slot) ?? counts.set(slot, new Map()).get(slot)!;
    by.set(part.material, (by.get(part.material) ?? 0) + 1);
  }
  return new Map([...counts].map(([slot, by]) => [slot, [...by].sort((a, b) => b[1] - a[1])[0][0]]));
}

/** (part, the physical storey it is drawn on) -> material id. */
export type Resolver = (part: Part, storey: number) => string;

/** The finish a scope gives a slot: its own choice, else its theme's. */
function fromStyle(style: ScopeStyle | undefined, slot: SlotId): string | undefined {
  if (!style) return undefined;
  return style.slots?.[slot] ?? (style.theme ? THEME_BY_ID.get(style.theme)?.finishes[slot] : undefined);
}

export function makeResolver(doc: DesignDocument, plan: BuildingPlan, model: BuiltModel, ctx = resolveContext(plan, model)): Resolver {
  const floorsByLevel = new Map(plan.floors.map((f) => [f.level, f]));
  const themeFinish = (slot: SlotId) => (doc.theme ? THEME_BY_ID.get(doc.theme)?.finishes[slot] : undefined);
  const top = model.storeys[model.storeys.length - 1]?.storey ?? 0;
  const empty = !doc.theme && !Object.keys(doc.building.slots ?? {}).length && !Object.keys(doc.floors).length
    && !Object.keys(doc.rooms).length && !Object.keys(doc.objects).length;
  return (part: Part, storeyIn: number) => {
    if (empty || !part.ref) return part.material;
    // the roof and the site stand over the top storey / at the ground floor
    const storey = part.layer === "roof" ? top : part.layer === "site" || part.layer === "context" ? 0 : storeyIn;
    const level = ctx.levelOf.get(storey) ?? storey;
    const S = storeyKey(storey);
    const L = floorKey(level);
    // one object
    const target = targetOf(part.ref, part.material);
    const ov = doc.objects[objectKey(S, target)] ?? doc.objects[objectKey(L, target)];
    if (ov) {
      // a finish chosen for a wall or opening applies only while the target is what it was when chosen
      const fp = ov.fp ? fingerprintOf(floorsByLevel.get(level), target) : null;
      if (!ov.fp || fp === ov.fp) return variantId(ov.token, ov.uv_scale, ov.uv_rotation);
    }
    const roomTypes = ctx.roomType.get(level);
    const roomId = part.ref.roomId ?? part.roomId;
    const slot = slotOf(part, roomId ? roomTypes?.get(roomId) : undefined, part.ref.kind === "opening" ? ctx.openingKind.get(level)?.get(part.ref.id) : undefined);
    if (!slot) return part.material;
    // the room (an inside wall shared by two rooms takes the finish of the room that has one; the first by id if both)
    const rooms = roomId ? [roomId] : part.ref.kind === "wall" ? [...(ctx.wallRooms.get(level)?.get(part.ref.id) ?? [])].sort() : [];
    for (const r of rooms) {
      const t = fromStyle(doc.rooms[`${S}:${r}`], slot) ?? fromStyle(doc.rooms[`${L}:${r}`], slot);
      if (t) return t;
    }
    return fromStyle(doc.floors[S], slot) ?? fromStyle(doc.floors[L], slot) ?? doc.building.slots?.[slot] ?? themeFinish(slot) ?? part.material;
  };
}

/** The scope a finish on a part currently comes from, for the inspector ("Theme", "This floor", "This room", "This
 * object", "Default"). */
export function finishSource(doc: DesignDocument, plan: BuildingPlan, model: BuiltModel, part: Part, storey: number): string {
  const resolve = makeResolver(doc, plan, model);
  const id = resolve(part, storey);
  if (id === part.material) return "Default";
  const level = model.storeys.find((s) => s.storey === storey)?.level ?? storey;
  const target = part.ref ? targetOf(part.ref, part.material) : "";
  if (doc.objects[objectKey(storeyKey(storey), target)] || doc.objects[objectKey(floorKey(level), target)]) return "This object";
  const without = makeResolver({ ...doc, objects: {} }, plan, model);
  const viaRooms = without(part, storey);
  const noRooms = makeResolver({ ...doc, objects: {}, rooms: {} }, plan, model)(part, storey);
  if (viaRooms !== noRooms) return "This room";
  const noFloors = makeResolver({ ...doc, objects: {}, rooms: {}, floors: {} }, plan, model)(part, storey);
  if (noRooms !== noFloors) return model.storeys.find((s) => s.storey === storey && s.source !== s.storey) ? "This floor" : "This floor";
  if (doc.building.slots && Object.values(doc.building.slots).includes(noFloors)) return "Whole building";
  return "Theme";
}

/** The finish a slot has at a scope, and where it comes from ("Set here", "Theme", "Floor", "Whole building" ...):
 * what the Interior / Exterior panels show next to each slot. */
export function slotValueAt(doc: DesignDocument, scope: import("./document").DesignScope, slot: SlotId): { token: string | null; source: string } {
  const chain: { style: ScopeStyle | undefined; source: string }[] = [];
  if (scope.kind === "room") {
    if (scope.storey !== null && scope.storey !== undefined) chain.push({ style: doc.rooms[`${storeyKey(scope.storey)}:${scope.roomId}`], source: "This room, this storey" });
    chain.push({ style: doc.rooms[`${floorKey(scope.level)}:${scope.roomId}`], source: "This room" });
  }
  if (scope.kind === "room" || scope.kind === "floor") {
    if (scope.storey !== null && scope.storey !== undefined) chain.push({ style: doc.floors[storeyKey(scope.storey)], source: "This storey" });
    chain.push({ style: doc.floors[floorKey(scope.level)], source: "This floor" });
  }
  chain.push({ style: doc.building, source: "Whole building" });
  for (const [i, c] of chain.entries()) {
    const own = c.style?.slots?.[slot];
    if (own) return { token: own, source: i === 0 ? "Set here" : c.source };
    const viaTheme = c.style?.theme ? THEME_BY_ID.get(c.style.theme)?.finishes[slot] : undefined;
    if (viaTheme) return { token: viaTheme, source: i === 0 ? "This theme" : `${c.source} theme` };
  }
  const t = doc.theme ? THEME_BY_ID.get(doc.theme)?.finishes[slot] : undefined;
  return t ? { token: t, source: "Building theme" } : { token: null, source: "Original look" };
}
