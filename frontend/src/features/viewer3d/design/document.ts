// The design document: how a plan looks (themes, finishes, furniture placement, saved views), kept apart from the
// canonical plan geometry. A wall colour never makes a new plan version; a moved wall never loses a finish silently.
//
// Scopes, broad to narrow (a narrower one wins, see resolve.ts):
//   building         doc.theme and doc.building.slots
//   floor            doc.floors["L<level>"]   a plan floor and every storey that repeats it (an apartment's typical floor)
//   storey           doc.floors["S<storey>"]  one physical storey of a repeated floor ("edit this floor only")
//   room             doc.rooms["L<level>:<room id>"] or ["S<storey>:<room id>"]
//   object           doc.objects["L<level>|<target>"] or ["S<storey>|<target>"]
// A target names the plan entity and its piece: "wall:L0-W3", "wall:L0-W3@f0_bed1" (the inside face toward that room),
// "opening:L0-O2#leaf", "floor:f0_liv1", "furniture:bed1@f0_bed1~fabric_bed" (that item's pieces in that material).

import type { BuildingPlan, FloorPlan, Opening, WallSegment } from "../../../lib/types";
import type { MaterialKey, PartRef } from "../model";
import { isValidTheme, isValidToken, type SlotId, SLOT_BY_ID } from "./catalog";

export const DESIGN_SCHEMA_VERSION = 1;

export interface ScopeStyle {
  /** a theme applied at this scope (its finishes fill the slots not set here) */
  theme?: string | null;
  /** finishes chosen for this scope, by slot */
  slots?: Partial<Record<SlotId, string>>;
}

export interface ObjectOverride {
  token: string;
  /** what the target was when the finish was chosen (a wall's rooms and orientation), to find it again after a geometry
   * edit renumbers the walls, and never to attach the finish to a different wall */
  fp?: string;
  /** texture scale (1 = real size) and turn in degrees */
  uv_scale?: number;
  uv_rotation?: number;
}

export interface FurnitureEdit {
  /** offset on the floor, plan millimetres (east, north) */
  dx?: number;
  dy?: number;
  /** quarter turns about the item's centre (box-built pieces turn in quarters) */
  turns?: number;
  removed?: boolean;
  /** size, 0.75 to 1.25 of the original, about its centre on the floor */
  scale?: number;
  /** a catalogue model drawn in place of the original (furniture models only) */
  model?: string | null;
}

export interface AddedFurniture {
  id: string;
  level: number;
  /** one storey of a repeated floor only; null for the floor and its repeats */
  storey?: number | null;
  room_id: string;
  model: string;
  /** centre, plan millimetres */
  x: number;
  y: number;
  /** quarter turns */
  turns: number;
}

export interface SavedView {
  id: string;
  name: string;
  mode: string;
  storey: number;
  position: [number, number, number];
  target: [number, number, number];
}

export interface DesignDocument {
  schema_version: number;
  theme: string | null;
  building: ScopeStyle;
  floors: Record<string, ScopeStyle>;
  rooms: Record<string, ScopeStyle>;
  objects: Record<string, ObjectOverride>;
  furniture: Record<string, FurnitureEdit>;
  added: AddedFurniture[];
  views: SavedView[];
  environment: { hour?: number; presentation?: "standard" | "realistic" };
}

export function emptyDesign(): DesignDocument {
  return { schema_version: DESIGN_SCHEMA_VERSION, theme: null, building: {}, floors: {}, rooms: {}, objects: {}, furniture: {}, added: [], views: [], environment: {} };
}

// ---------------------------------------------------------------- scopes and targets
export type DesignScope =
  | { kind: "building" }
  | { kind: "floor"; level: number; storey?: number | null }
  | { kind: "room"; level: number; storey?: number | null; roomId: string };

export const floorKey = (level: number) => `L${level}`;
export const storeyKey = (storey: number) => `S${storey}`;

/** "L<level>" for a floor and its repeats, "S<storey>" for one storey only. */
export function scopeKeyOf(level: number, storey?: number | null): string {
  return storey === null || storey === undefined ? floorKey(level) : storeyKey(storey);
}

/** The target a part stands for: the entity, its piece, and (for furniture) the material it is in. */
export function targetOf(ref: PartRef, material: MaterialKey | string): string {
  switch (ref.kind) {
    case "wall":
      if (ref.component === "inside" && ref.roomId) return `wall:${ref.id}@${ref.roomId}`;
      // the stone plinth course along the foot of an outside wall is its own surface (painting a wall leaves it stone)
      return material === "stone_plinth" ? `wall:${ref.id}~plinth` : `wall:${ref.id}`;
    case "opening": return `opening:${ref.id}#${ref.component ?? "frame"}`;
    case "stair": return `stair:${ref.id}#${ref.component ?? "steps"}`;
    case "furniture": case "fixture": case "vehicle": return `${ref.kind}:${ref.id}~${material}`;
    default: return `${ref.kind}:${ref.id}`;
  }
}

/** The key an object finish is kept under. */
export function objectKey(scope: string, target: string): string {
  return `${scope}|${target}`;
}

/** Fingerprints of the entities whose ids a geometry edit can renumber: what they join, not where they are. */
export function wallFingerprint(w: WallSegment): string {
  return `${w.orientation}|${w.kind}|${[...w.rooms].sort().join(",")}`;
}
export function openingFingerprint(o: Opening): string {
  return `${o.kind}|${[...o.rooms].sort().join(",")}`;
}

/** The fingerprint of a target on a floor (null when the target is not a wall or opening, or is not there). */
export function fingerprintOf(fl: FloorPlan | undefined, target: string): string | null {
  if (!fl) return null;
  const m = /^(wall|opening):([^@#~]+)/.exec(target);
  if (!m) return null;
  if (m[1] === "wall") {
    const w = fl.walls.find((x) => x.id === m[2]);
    return w ? wallFingerprint(w) : null;
  }
  const o = fl.openings.find((x) => x.id === m[2]);
  return o ? openingFingerprint(o) : null;
}

// ---------------------------------------------------------------- edits (each returns a new document)
const clone = (d: DesignDocument): DesignDocument => JSON.parse(JSON.stringify(d)) as DesignDocument;

function scopeStyle(doc: DesignDocument, scope: DesignScope): { map: Record<string, ScopeStyle> | null; key: string } {
  if (scope.kind === "building") return { map: null, key: "" };
  const s = scopeKeyOf(scope.level, scope.storey);
  return scope.kind === "floor" ? { map: doc.floors, key: s } : { map: doc.rooms, key: `${s}:${scope.roomId}` };
}

/** Objects and rooms that sit inside a scope (to tell the user what a broad change leaves customised). */
export function customisedWithin(doc: DesignDocument, scope: DesignScope): { rooms: string[]; objects: string[]; floors: string[] } {
  if (scope.kind === "building") return { rooms: Object.keys(doc.rooms), objects: Object.keys(doc.objects), floors: Object.keys(doc.floors) };
  const s = scopeKeyOf(scope.level, scope.storey);
  const inScope = (k: string) => k.startsWith(`${s}:`) || k.startsWith(`${s}|`);
  if (scope.kind === "floor") {
    return { rooms: Object.keys(doc.rooms).filter(inScope), objects: Object.keys(doc.objects).filter(inScope), floors: [] };
  }
  return { rooms: [], objects: Object.keys(doc.objects).filter((k) => k.startsWith(`${s}|`) && k.includes(scope.roomId)), floors: [] };
}

/** Apply a theme at a scope. The narrower finishes already chosen inside that scope stay (they still win) unless
 * ``replace`` is set, which clears them too. Applying to the whole building replaces only the building layer. */
export function applyTheme(doc: DesignDocument, themeId: string | null, scope: DesignScope, replace = false): DesignDocument {
  if (themeId !== null && !isValidTheme(themeId)) throw new Error(`Unknown theme ${themeId}`);
  const out = clone(doc);
  if (scope.kind === "building") {
    out.theme = themeId;
    out.building = {};
    if (replace) { out.floors = {}; out.rooms = {}; out.objects = {}; }
    return out;
  }
  const { map, key } = scopeStyle(out, scope);
  map![key] = { theme: themeId, slots: {} };
  if (replace) {
    const inner = customisedWithin(out, scope);
    for (const k of inner.rooms) delete out.rooms[k];
    for (const k of inner.objects) delete out.objects[k];
  }
  return out;
}

/** Choose a finish for a slot at a scope ("all similar surfaces in this room / floor / building"). */
export function setSlot(doc: DesignDocument, scope: DesignScope, slot: SlotId, token: string | null): DesignDocument {
  if (!SLOT_BY_ID.has(slot)) throw new Error(`Unknown slot ${slot}`);
  if (token !== null && !isValidToken(token)) throw new Error(`Unknown finish ${token}`);
  const out = clone(doc);
  const target: ScopeStyle = scope.kind === "building" ? out.building : (() => {
    const { map, key } = scopeStyle(out, scope);
    map![key] ??= {};
    return map![key];
  })();
  target.slots ??= {};
  if (token === null) delete target.slots[slot];
  else target.slots[slot] = token;
  return out;
}

/** Choose a finish for one object (``token`` null: back to what its room / floor / theme gives it). */
export function setObject(doc: DesignDocument, scope: string, target: string, token: string | null, opts: { fp?: string | null; uv_scale?: number; uv_rotation?: number } = {}): DesignDocument {
  if (token !== null && !isValidToken(token)) throw new Error(`Unknown finish ${token}`);
  const out = clone(doc);
  const key = objectKey(scope, target);
  if (token === null) {
    delete out.objects[key];
    return out;
  }
  const o: ObjectOverride = { token };
  if (opts.fp) o.fp = opts.fp;
  const scale = opts.uv_scale ?? doc.objects[key]?.uv_scale;
  const turn = opts.uv_rotation ?? doc.objects[key]?.uv_rotation;
  if (scale !== undefined && scale !== 1) o.uv_scale = Math.min(4, Math.max(0.25, scale));
  if (turn !== undefined && turn % 360 !== 0) o.uv_rotation = ((Math.round(turn / 15) * 15) % 360 + 360) % 360;
  out.objects[key] = o;
  return out;
}

/** Clear a scope's own choices (its theme and slots): it shows what the scope above gives. */
export function resetScope(doc: DesignDocument, scope: DesignScope): DesignDocument {
  const out = clone(doc);
  if (scope.kind === "building") {
    out.theme = null;
    out.building = {};
    return out;
  }
  const { map, key } = scopeStyle(out, scope);
  delete map![key];
  return out;
}

/** Everything back to the defaults: the original look of the plan (furniture as generated, no saved views kept). */
export function resetAll(doc: DesignDocument): DesignDocument {
  return { ...emptyDesign(), views: doc.views };
}

// ---------------------------------------------------------------- furniture
export function furnitureKey(scope: string, itemId: string): string {
  return `${scope}|${itemId}`;
}

export function editFurniture(doc: DesignDocument, scope: string, itemId: string, edit: FurnitureEdit | null): DesignDocument {
  const out = clone(doc);
  const key = furnitureKey(scope, itemId);
  if (edit === null) delete out.furniture[key];
  else {
    const merged: FurnitureEdit = { ...(out.furniture[key] ?? {}), ...edit };
    if (merged.turns !== undefined) merged.turns = ((Math.round(merged.turns) % 4) + 4) % 4;
    out.furniture[key] = merged;
  }
  return out;
}

// ---------------------------------------------------------------- loading
const KEY = /^[A-Za-z0-9_:|@#~.,-]{1,200}$/;
const SCOPE = /^[LS]-?\d{1,3}$/;
const finite = (v: unknown, lo: number, hi: number): number | undefined =>
  (typeof v === "number" && Number.isFinite(v) && v >= lo && v <= hi ? v : undefined);

function sanitizeStyle(s: unknown): ScopeStyle | null {
  if (!s || typeof s !== "object") return null;
  const raw = s as Record<string, unknown>;
  const out: ScopeStyle = {};
  if (raw.theme === null || isValidTheme(raw.theme)) out.theme = (raw.theme as string | null) ?? null;
  if (raw.slots && typeof raw.slots === "object") {
    out.slots = {};
    for (const [k, v] of Object.entries(raw.slots as Record<string, unknown>)) {
      if (SLOT_BY_ID.has(k as SlotId) && isValidToken(v)) out.slots[k as SlotId] = v;
    }
  }
  return out;
}

/** A design from storage or the network, with anything unknown or malformed dropped (never trusted as it came). */
export function sanitizeDesign(raw: unknown): DesignDocument {
  const d = emptyDesign();
  if (!raw || typeof raw !== "object") return d;
  const r = raw as Record<string, unknown>;
  if (isValidTheme(r.theme)) d.theme = r.theme;
  d.building = sanitizeStyle(r.building) ?? {};
  delete d.building.theme;
  for (const [field, check] of [["floors", (k: string) => SCOPE.test(k)], ["rooms", (k: string) => /^[LS]-?\d{1,3}:[A-Za-z0-9_\-.]{1,64}$/.test(k)]] as const) {
    const src = r[field];
    if (src && typeof src === "object") {
      for (const [k, v] of Object.entries(src as Record<string, unknown>)) {
        const s = sanitizeStyle(v);
        if (check(k) && s) d[field][k] = s;
      }
    }
  }
  if (r.objects && typeof r.objects === "object") {
    for (const [k, v] of Object.entries(r.objects as Record<string, unknown>)) {
      if (!KEY.test(k) || !SCOPE.test(k.split("|")[0]) || !v || typeof v !== "object") continue;
      const o = v as Record<string, unknown>;
      if (!isValidToken(o.token)) continue;
      const ov: ObjectOverride = { token: o.token };
      if (typeof o.fp === "string" && o.fp.length <= 300) ov.fp = o.fp;
      const sc = finite(o.uv_scale, 0.25, 4);
      if (sc !== undefined) ov.uv_scale = sc;
      const rt = finite(o.uv_rotation, 0, 359);
      if (rt !== undefined) ov.uv_rotation = rt;
      d.objects[k] = ov;
    }
  }
  if (r.furniture && typeof r.furniture === "object") {
    for (const [k, v] of Object.entries(r.furniture as Record<string, unknown>)) {
      if (!KEY.test(k) || !v || typeof v !== "object") continue;
      const e = v as Record<string, unknown>;
      const fe: FurnitureEdit = {};
      const dx = finite(e.dx, -20000, 20000); if (dx !== undefined) fe.dx = dx;
      const dy = finite(e.dy, -20000, 20000); if (dy !== undefined) fe.dy = dy;
      const t = finite(e.turns, 0, 3); if (t !== undefined) fe.turns = Math.round(t);
      if (e.removed === true) fe.removed = true;
      const sc = finite(e.scale, 0.75, 1.25); if (sc !== undefined) fe.scale = sc;
      if (typeof e.model === "string" && /^[a-z0-9_]{1,40}$/.test(e.model)) fe.model = e.model;
      d.furniture[k] = fe;
    }
  }
  if (Array.isArray(r.added)) {
    for (const a of r.added.slice(0, 200)) {
      if (!a || typeof a !== "object") continue;
      const x = a as Record<string, unknown>;
      const ok = typeof x.id === "string" && /^[a-z0-9_-]{1,40}$/i.test(x.id) && Number.isInteger(x.level) && typeof x.room_id === "string"
        && /^[A-Za-z0-9_\-.]{1,64}$/.test(x.room_id) && typeof x.model === "string" && /^[a-z0-9_]{1,40}$/.test(x.model)
        && finite(x.x, -1e6, 1e6) !== undefined && finite(x.y, -1e6, 1e6) !== undefined;
      if (ok) {
        d.added.push({ id: x.id as string, level: x.level as number, storey: Number.isInteger(x.storey) ? x.storey as number : null,
          room_id: x.room_id as string, model: x.model as string, x: x.x as number, y: x.y as number, turns: Math.round(finite(x.turns, 0, 3) ?? 0) });
      }
    }
  }
  if (Array.isArray(r.views)) {
    for (const v of r.views.slice(0, 30)) {
      if (!v || typeof v !== "object") continue;
      const x = v as Record<string, unknown>;
      const vec = (q: unknown) => Array.isArray(q) && q.length === 3 && q.every((n) => finite(n, -1e5, 1e5) !== undefined);
      if (typeof x.id === "string" && typeof x.name === "string" && x.name.length <= 60 && typeof x.mode === "string" && Number.isInteger(x.storey)
        && vec(x.position) && vec(x.target)) {
        d.views.push({ id: x.id.slice(0, 40), name: x.name, mode: x.mode, storey: x.storey as number,
          position: x.position as [number, number, number], target: x.target as [number, number, number] });
      }
    }
  }
  if (r.environment && typeof r.environment === "object") {
    const e = r.environment as Record<string, unknown>;
    const h = finite(e.hour, 0, 24); if (h !== undefined) d.environment.hour = h;
    if (e.presentation === "standard" || e.presentation === "realistic") d.environment.presentation = e.presentation;
  }
  return d;
}

// ---------------------------------------------------------------- a new plan version
export interface Reconciled {
  doc: DesignDocument;
  /** object finishes whose target is no longer in the plan (kept in the document, not drawn) */
  stale: string[];
  /** object finishes moved to their wall or opening's new id after a geometry edit renumbered them */
  remapped: number;
}

/** Fit a design to a plan version: finishes on walls and openings whose ids changed follow them by fingerprint when
 * exactly one entity matches; anything that no longer exists is reported stale (never attached to something else). */
export function reconcile(doc: DesignDocument, plan: BuildingPlan): Reconciled {
  const out = clone(doc);
  const stale: string[] = [];
  let remapped = 0;
  const floorOfScope = (scope: string) => {
    const n = Number(scope.slice(1));
    return scope[0] === "L" ? plan.floors.find((f) => f.level === n) : plan.floors.find((f) => n >= f.level && n < f.level + (f.repeats ?? 1));
  };
  for (const [key, ov] of Object.entries(doc.objects)) {
    const [scope, target] = key.split("|");
    const fl = floorOfScope(scope);
    if (!fl) { stale.push(key); continue; }
    const m = /^(\w+):([^@#~]+)(.*)$/.exec(target);
    if (!m) { stale.push(key); continue; }
    const [, kind, id, rest] = m;
    const roomIds = new Set(fl.rooms.map((r) => r.id));
    if (kind === "wall" || kind === "opening") {
      const now = fingerprintOf(fl, target);
      if (now !== null && (!ov.fp || now === ov.fp)) continue;
      // renumbered: the one entity with the same fingerprint, if exactly one
      const matches = kind === "wall"
        ? fl.walls.filter((w) => ov.fp && wallFingerprint(w) === ov.fp).map((w) => w.id)
        : fl.openings.filter((o) => ov.fp && openingFingerprint(o) === ov.fp).map((o) => o.id);
      delete out.objects[key];
      if (matches.length === 1) {
        out.objects[objectKey(scope, `${kind}:${matches[0]}${rest}`)] = ov;
        remapped += 1;
      } else {
        out.objects[key] = ov;
        stale.push(key);
      }
      continue;
    }
    // finishes on a room's surfaces or furniture: the room must still be there
    const room = kind === "furniture" || kind === "fixture" || kind === "vehicle" ? id.split("@")[1] : id;
    if (["floor", "ceiling", "skirting", "wall_tile", "furniture", "fixture", "vehicle", "stair"].includes(kind) && room && !roomIds.has(room)) stale.push(key);
  }
  return { doc: out, stale, remapped };
}
