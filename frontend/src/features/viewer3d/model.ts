// The 3D model of a plan: axis-aligned boxes in scene metres (some drawn rounded, round, or as a furniture model
// fitted to the box), derived only from the canonical plan (rooms, walls, openings, stairs and the heights in
// wall_spec). Nothing here invents a size or a position of the building.
//
// Coordinates (the one transform, see `toScene`):
//   plan world  — millimetres, x east, y north, origin at the plot's south-west corner;
//   scene       — metres, X east, Y up, Z south (so north is -Z), origin at the centre of the building
//                 footprint at ground-floor level, which keeps numbers small near the model.

import type { BuildingPlan, Rect } from "../../lib/types";
import type { ModelKey } from "./assets";

export type Vec3 = [number, number, number];

/** min / max corners, scene metres */
export interface Box { min: Vec3; max: Vec3 }

/** What a part is, for visibility toggles and the export's names. */
export type Layer =
  | "site" | "plinth" | "slab" | "floor" | "ceiling" | "roof"
  | "ext_wall" | "int_wall" | "door" | "window" | "glass" | "stair" | "furniture"
  /** the street round the plot: neighbours, footpaths, lamps (indicative context, never the plan) */
  | "context";

/** Semantic material keys; the viewer maps them to tuned physical materials (see materials.ts). */
export type MaterialKey =
  | "plaster_exterior" | "plaster_interior" | "plaster_band" | "concrete_neutral" | "stone_plinth"
  | "tile_neutral" | "tile_large" | "tile_small" | "wood_floor_light" | "stone_floor" | "terracotta_tile" | "paving"
  | "ceiling_white" | "roof_concrete"
  | "timber_door" | "timber_main_door" | "door_frame" | "steel_lift"
  | "aluminium_dark" | "clear_glass" | "frosted_glass" | "sill_stone"
  | "fabric_sofa" | "fabric_bed" | "linen" | "wood_furniture" | "counter_stone" | "ceramic_white" | "appliance"
  | "car_body" | "car_glass" | "tyre" | "grass" | "asphalt"
  | "tile_wall" | "lacquer" | "steel" | "mirror" | "screen" | "light_panel" | "rug" | "leaf" | "bark" | "tank" | "curtain"
  /** the facade's accent: cladding on one bay, the paint of the window boxes; inside, a feature wall and slats */
  | "cladding" | "plaster_accent" | "accent_wall" | "wood_slat"
  /** light sources that glow with the time of day (cove strips, lamp shades, wall lights) */
  | "led_strip" | "lamp_shade"
  /** a glass railing (not lit from behind at night as window glass is) */
  | "rail_glass"
  /** the street: neighbours' paints, their windows (lit at dusk), road markings */
  | "neighbour_a" | "neighbour_b" | "neighbour_c" | "neighbour_window" | "road_marking"
  /** the land beyond the plot (not a part) */
  | "field";

/** Drawn as a rounded box, a cylinder or a leafy blob filling the part's box, instead of a plain box. */
export type Shape = { kind: "round"; radius: number } | { kind: "cyl"; axis: "x" | "y" | "z" } | { kind: "blob"; seed: number };

/** What a part is a piece of, for selection and per-object finishes (see identity.ts). The plan entity it comes from
 * (a wall, an opening, a room's floor, a furniture item ...), never its index or its place in a merged mesh. */
export type TargetKind =
  | "wall" | "opening" | "floor" | "skirting" | "wall_tile" | "ceiling" | "stair" | "furniture" | "fixture"
  | "facade" | "parapet" | "roof" | "site" | "slab" | "plinth" | "lift" | "vehicle" | "context";

export interface PartRef {
  kind: TargetKind;
  /** the plan entity: a wall id, an opening id, a room id, a stair's room id, a furniture item id ("bed1@f1_bed1") */
  id: string;
  /** the piece of a compound object: a door's "leaf" / "frame" / "handle", a window's "glass", a wall's "inside" */
  component?: string;
  /** the room it belongs to or faces (a wall's inside lining, a floor, a furniture item) */
  roomId?: string;
  /** furniture: can be moved, turned and removed (built-in fixtures, doors and windows cannot) */
  movable?: boolean;
}

export interface Part {
  /** stable within a plan revision, e.g. "s1:L1-W12:2" */
  id: string;
  /** the plan entity this part belongs to (filled by identity.ts after the build) */
  ref?: PartRef;
  /** what piece of its object it is ("Leaf", "Glass", "BedFrame"), for identity.ts */
  label?: string;
  /** export name, e.g. "FirstFloor_ExteriorWall_12" */
  name: string;
  layer: Layer;
  material: MaterialKey;
  /** the storey this copy stands on (an apartment's typical floor is copied to every storey) */
  storey: number;
  roomId?: string;
  box: Box;
  /** blocks walking (walls, furniture) */
  solid?: boolean;
  shape?: Shape;
  /** a furniture model drawn in the box once it has loaded (the box, in ``material``, stands in until then) */
  model?: { key: ModelKey; yaw: number };
}

export interface Storey {
  storey: number;
  /** the plan floor it comes from */
  level: number;
  /** the storey whose parts it shows (itself, or the first storey of a repeated typical floor) */
  source: number;
  name: string;
  /** finished floor level, metres */
  elevation: number;
}

export interface RoomInfo {
  id: string;
  name: string;
  type: string;
  storey: number;
  level: number;
  /** clear rectangle in scene metres (x0, z0, x1, z1) */
  area: [number, number, number, number];
  floorY: number;
  ceilingY: number;
  center: Vec3;
  /** clear size (mm) and area, for labels */
  clearMm: { w: number; h: number };
  areaM2: number;
  /** the dwelling (an apartment's "Flat 3"), "common", or null for the one home */
  unit: string | null;
}

/** Where a walker climbs a stair: its two flights as ramps (height rising from ``y0`` at ``from`` to ``y1`` at ``to``
 * along ``axis``) and its flat landing (``from === to``), scene metres, the stair rising from ``storey``. */
export interface StairWalk {
  storey: number;
  /** where the floor above is open over this stair (x0, z0, x1, z1); elsewhere over it there is floor */
  holes?: [number, number, number, number][];
  parts: { area: [number, number, number, number]; axis: "x" | "z"; from: number; to: number; y0: number; y1: number }[];
}

export interface BuiltModel {
  parts: Part[];
  /** the stairs as a walker climbs them, one per storey a stair rises from */
  stairWalks: StairWalk[];
  storeys: Storey[];
  rooms: RoomInfo[];
  bounds: Box;
  /** footprint rectangle (x0, z0, x1, z1) */
  footprint: [number, number, number, number];
  /** the plot's bounding rectangle (x0, z0, x1, z1) */
  plot: [number, number, number, number];
  /** a point just inside the main entrance, ground-floor storey */
  entrance: Vec3 | null;
  /** outside the main entrance under its canopy, where the porch light is */
  porch: Vec3 | null;
  heights: Heights;
}

export interface Heights {
  /** floor to floor, slab and door head, plinth: metres */
  storey: number;
  slab: number;
  doorHead: number;
  plinth: number;
  wall: number;
}

export function heightsOf(plan: BuildingPlan): Heights {
  const w = plan.wall_spec;
  const storey = (w.floor_to_floor_mm ?? 3000) / 1000;
  const slab = (w.slab_mm ?? 150) / 1000;
  return { storey, slab, doorHead: (w.door_head_mm ?? 2100) / 1000, plinth: (w.plinth_mm ?? 450) / 1000, wall: storey - slab };
}

/** Scene origin: the footprint centre (plan millimetres). */
export interface Frame { ox: number; oy: number }

export function frameOf(plan: BuildingPlan): Frame {
  const fp = plan.plot.footprint;
  return { ox: fp.x + fp.w / 2, oy: fp.y + fp.h / 2 };
}

/** The one plan → scene transform: (x mm, y mm) → (X m, Z m). */
export function toScene(f: Frame, x: number, y: number): [number, number] {
  return [(x - f.ox) / 1000, -(y - f.oy) / 1000];
}

/** A plan rectangle between two heights, as a scene box. */
export function rectBox(f: Frame, r: { x: number; y: number; w: number; h: number }, y0: number, y1: number): Box {
  const [x0, z1] = toScene(f, r.x, r.y);
  const [x1, z0] = toScene(f, r.x + r.w, r.y + r.h);
  return { min: [x0, y0, z0], max: [x1, y1, z1] };
}

/** Plan rectangle → scene (x0, z0, x1, z1). */
export function rectArea(f: Frame, r: Rect): [number, number, number, number] {
  const [x0, z1] = toScene(f, r.x, r.y);
  const [x1, z0] = toScene(f, r.x + r.w, r.y + r.h);
  return [x0, z0, x1, z1];
}

export function boxVolume(b: Box): number {
  return Math.max(0, b.max[0] - b.min[0]) * Math.max(0, b.max[1] - b.min[1]) * Math.max(0, b.max[2] - b.min[2]);
}

export function overlaps(a: Box, b: Box, eps = 1e-6): boolean {
  return a.min[0] < b.max[0] - eps && b.min[0] < a.max[0] - eps
    && a.min[1] < b.max[1] - eps && b.min[1] < a.max[1] - eps
    && a.min[2] < b.max[2] - eps && b.min[2] < a.max[2] - eps;
}

const STOREY_WORDS = ["Ground", "First", "Second", "Third", "Fourth", "Fifth", "Sixth", "Seventh", "Eighth", "Ninth", "Tenth"];

/** "GroundFloor", "FirstFloor", "Floor12", "Basement" — for export names. */
export function storeyWord(storey: number): string {
  if (storey < 0) return storey === -1 ? "Basement" : `Basement${-storey}`;
  return STOREY_WORDS[storey] ? `${STOREY_WORDS[storey]}Floor` : `Floor${storey}`;
}
