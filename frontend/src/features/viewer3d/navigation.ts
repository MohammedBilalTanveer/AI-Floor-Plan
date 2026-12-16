// Where the camera can go, in scene metres: the framing of each view and of each side of the building, standing
// spots for the walkthrough (outside on each side, inside any room), the ground under the walker, the room it is
// in and what stops it. Pure functions, tested without a browser.

import * as THREE from "three";
import type { BuildingPlan } from "../../lib/types";
import type { BuiltModel, RoomInfo } from "./model";

export type Mode = "exterior" | "top" | "interior" | "cutaway" | "walk" | "character";

/** On foot through the house: first person (walk) or behind a character (character). */
export const onFoot = (mode: Mode) => mode === "walk" || mode === "character";
/** Views that look down into the floor in focus: its walls cut low, its ceilings and the floors above hidden. The
 * character is seen from above at an angle, so its floor is opened up like the cutaway's. */
export const cutsOpen = (mode: Mode) => mode === "cutaway" || mode === "top" || mode === "character";
/** Where the walls of the floor in focus are cut in a view that opens it up. */
export const cutHeight = (mode: Mode) => (mode === "top" ? 1.4 : 1.2);
/** The sides of the building: the front is the road side; left and right as seen from the road. */
export type Side = "front" | "back" | "left" | "right";
/** "street": the house as seen from across the road, at eye height (the photograph an estate agent takes) */
export type View = Side | "above" | "street";

/** How far across the road the street view stands, past the plot's front edge (metres). */
export const STREET_ACROSS = 9;

export const FOV = 42;
/** a wider lens inside, as interior photographs use */
export const INTERIOR_FOV = 62;
export const EYE = 1.6;
/** the walker's half width: what a doorway must leave free */
export const RADIUS = 0.25;

/** Unit vectors (scene X, Z) from the building toward each side. */
export function sideVectors(roadSide: string): Record<Side, [number, number]> {
  const r = ({ south: [0, 1], north: [0, -1], east: [1, 0], west: [-1, 0] } as Record<string, [number, number]>)[roadSide] ?? [0, 1];
  // standing on the road facing the house you look along -r; your right hand points along (r.z, -r.x)
  const v = (x: number, z: number): [number, number] => [x || 0, z || 0]; // no negative zeros
  return { front: v(r[0], r[1]), back: v(-r[0], -r[1]), right: v(r[1], -r[0]), left: v(-r[1], r[0]) };
}

/** The compass direction a side faces (north is -Z). */
export function sideCompass(roadSide: string, side: Side): "north" | "south" | "east" | "west" {
  const [x, z] = sideVectors(roadSide)[side];
  return x > 0.5 ? "east" : x < -0.5 ? "west" : z > 0.5 ? "south" : "north";
}

/** Where the camera goes for a view (scene metres); ``view`` picks a side of the building outside. */
export function framing(model: BuiltModel, plan: BuildingPlan, mode: Mode, focus: number, selected: string | null,
  view: View | null = null) {
  const b = model.bounds;
  const center = new THREE.Vector3((b.min[0] + b.max[0]) / 2, (b.min[1] + b.max[1]) / 2, (b.min[2] + b.max[2]) / 2);
  const sides = sideVectors(plan.plot.road_side);
  const road = sides.front;
  const storey = model.storeys.find((s) => s.storey === focus) ?? model.storeys[0];
  if (mode === "interior") {
    const room = (selected && model.rooms.find((r) => r.id === selected && r.storey === focus))
      || [...model.rooms.filter((r) => r.storey === focus && ["living", "family_lounge", "dining", "lobby"].includes(r.type))]
        .sort((a, c) => c.areaM2 - a.areaM2)[0]
      || model.rooms.find((r) => r.storey === focus);
    if (room) {
      const spot = roomSpot(model, room);
      const eye = new THREE.Vector3(spot.x, room.floorY + 1.55, spot.z);
      const [x0, z0, x1, z1] = room.area;
      const target = new THREE.Vector3((x0 + x1) / 2, room.floorY + 1.2, (z0 + z1) / 2);
      return { position: eye, target, maxDistance: Math.hypot(x1 - x0, z1 - z0) * 0.6 };
    }
  }
  if (mode === "cutaway") {
    const [x0, z0, x1, z1] = model.footprint;
    const span = Math.max(x1 - x0, z1 - z0);
    const target = new THREE.Vector3((x0 + x1) / 2, storey.elevation + 0.8, (z0 + z1) / 2);
    const d = span * 1.05 + 3;
    const side = new THREE.Vector3(road[0] - road[1] * 0.45, 0, road[1] + road[0] * 0.45).normalize();
    return { position: target.clone().add(new THREE.Vector3(side.x * d * 0.6, d * 0.85, side.z * d * 0.6)), target, maxDistance: span * 6 };
  }
  const radius = Math.hypot(b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]) / 2;
  // a box fills less of the view than its bounding sphere: closer than the sphere fit, so the house fills the view
  const d = radius / Math.sin(((FOV / 2) * Math.PI) / 180) * 0.74;
  const target = center.clone();
  if (view === "above") {
    // a bird's-eye view, a little toward the road so the front still reads
    return { position: target.clone().add(new THREE.Vector3(road[0] * d * 0.3, d * 1.05, road[1] * d * 0.3)), target, maxDistance: d * 4 };
  }
  if (view === "street") {
    // across the road, at eye height on the pavement, a little to one side so two faces show, and far enough back
    // for the whole height to fit
    const [fx0, fz0, fx1, fz1] = model.footprint;
    const [px0, pz0, px1, pz1] = model.plot;
    const [vx, vz] = road;
    const [face, edge, sign] = vx > 0.5 ? [fx1, px1, 1] : vx < -0.5 ? [fx0, px0, -1] : vz > 0.5 ? [fz1, pz1, 1] : [fz0, pz0, -1];
    const height = b.max[1] - b.min[1];
    // the view is centred just under eye height (the orbit camera never looks up), so the roof needs the top half
    const fit = (height - EYE + 1.2) / Math.tan(((FOV / 2) * Math.PI) / 180);
    const back = Math.max((edge - face) * sign + STREET_ACROSS, fit);
    const ground = -model.heights.plinth;
    const lat: [number, number] = [vz, -vx];
    const width = Math.abs(vx) > 0.5 ? fz1 - fz0 : fx1 - fx0;
    const along = width * 0.28;
    const position = new THREE.Vector3(
      (Math.abs(vx) > 0.5 ? face : center.x) + vx * back + lat[0] * along,
      ground + EYE,
      (Math.abs(vz) > 0.5 ? face : center.z) + vz * back + lat[1] * along,
    );
    const look = new THREE.Vector3(center.x, ground + EYE - 0.15, center.z);
    return { position, target: look, maxDistance: d * 4 };
  }
  if (view) {
    // square on to that side, turned a little so its depth shows
    const v = sides[view];
    const lat = [v[1], -v[0]];
    const dir = new THREE.Vector3(v[0] + lat[0] * 0.25, 0, v[1] + lat[1] * 0.25).normalize();
    return { position: target.clone().add(new THREE.Vector3(dir.x * d, d * 0.16, dir.z * d)), target, maxDistance: d * 4 };
  }
  // a three-quarter view from the road, a little above eye level, as a photographer would stand
  const side = new THREE.Vector3(road[0] - road[1] * 0.6, 0, road[1] + road[0] * 0.6).normalize();
  return { position: target.clone().add(new THREE.Vector3(side.x * d * 0.95, d * 0.22, side.z * d * 0.95)), target, maxDistance: d * 4 };
}

// ---------------------------------------------------------------- walking
export interface Obstacle { x0: number; z0: number; x1: number; z1: number }
/** A standing spot: where, and the turn of the head (rotation about Y; 0 looks toward -Z, north). */
export interface Spot { x: number; z: number; yaw: number }

/** The turn that looks from one point toward another. */
export function yawToward(fromX: number, fromZ: number, toX: number, toZ: number): number {
  return Math.atan2(-(toX - fromX), -(toZ - fromZ));
}

function storeyOf(model: BuiltModel, storey: number) {
  return model.storeys.find((s) => s.storey === storey) ?? model.storeys[0];
}

/** What stops a walker on a storey: walls, furniture, cars, trunks, the compound wall and the stair flights, at
 * the height of a body (low things such as rugs and steps, and anything overhead, do not). */
export function obstaclesFor(model: BuiltModel, storey: number): Obstacle[] {
  const s = storeyOf(model, storey);
  const floorY = s.elevation;
  const dy = (s.storey - s.source) * model.heights.storey;
  return model.parts
    // the stair treads are walked on (see groundAt); their balustrades and guard rails (solid) stop the walker
    .filter((p) => p.solid
      && (p.storey === s.source || p.layer === "site" || p.layer === "context"))
    .map((p) => {
      const shift = p.layer === "site" || p.layer === "context" ? 0 : dy;
      return { x0: p.box.min[0], z0: p.box.min[2], x1: p.box.max[0], z1: p.box.max[2], y0: p.box.min[1] + shift, y1: p.box.max[1] + shift };
    })
    .filter((o) => o.y1 > floorY + 0.35 && o.y0 < floorY + 1.8)
    .map(({ x0, z0, x1, z1 }) => ({ x0, z0, x1, z1 }));
}

export function blockedAt(obstacles: Obstacle[], x: number, z: number, r = RADIUS): boolean {
  return obstacles.some((o) => x + r > o.x0 && x - r < o.x1 && z + r > o.z0 && z - r < o.z1);
}

/** The nearest free standing point to (x, z), searching outward, inside ``within`` when given. */
export function freeSpot(obstacles: Obstacle[], x: number, z: number, within?: [number, number, number, number]): [number, number] {
  const inside = (px: number, pz: number) => !within
    || (px - RADIUS >= within[0] && px + RADIUS <= within[2] && pz - RADIUS >= within[1] && pz + RADIUS <= within[3]);
  if (inside(x, z) && !blockedAt(obstacles, x, z)) return [x, z];
  for (let r = 0.15; r <= 4; r += 0.15) {
    const n = Math.max(8, Math.round((2 * Math.PI * r) / 0.15));
    for (let k = 0; k < n; k++) {
      const a = (k / n) * Math.PI * 2;
      const [px, pz] = [x + Math.cos(a) * r, z + Math.sin(a) * r];
      if (inside(px, pz) && !blockedAt(obstacles, px, pz)) return [px, pz];
    }
  }
  return [x, z];
}

/** The floor under a point: the storey's floor indoors; outside, or in a parking area at grade, the ground. */
/** The height of a stair under (x, z), from the stairs rising from this storey or arriving at it from below; of
 * several (stairs stand over each other), the one nearest ``near``. Null off the stairs. */
export function stairAt(model: BuiltModel, storey: number, x: number, z: number, near: number, only?: number): number | null {
  let best: number | null = null;
  for (const w of model.stairWalks) {
    if (only !== undefined ? w.storey !== only : w.storey !== storey && w.storey !== storey - 1) continue;
    for (const p of w.parts) {
      const [x0, z0, x1, z1] = p.area;
      if (x < x0 || x > x1 || z < z0 || z > z1) continue;
      const t = p.from === p.to ? 0 : Math.min(1, Math.max(0, ((p.axis === "x" ? x : z) - p.from) / (p.to - p.from)));
      const y = p.y0 + t * (p.y1 - p.y0);
      if (best === null || Math.abs(y - near) < Math.abs(best - near)) best = y;
    }
  }
  return best;
}

/** Where the walker's feet are: on a stair's flight or landing, else the floor of the storey (outside, the
 * garden below the plinth). ``near``: the walker's height now, to pick between stairs standing over each other. */
export function groundAt(model: BuiltModel, storey: number, x: number, z: number, near?: number): number {
  const s = storeyOf(model, storey);
  const at = near ?? s.elevation;
  // a flight rising from this storey, or one coming up from the storey below
  const up = stairAt(model, storey, x, z, at, storey);
  const down = stairAt(model, storey, x, z, at, storey - 1);
  if (up !== null || down !== null) {
    const pick = up === null ? down! : down === null ? up : Math.abs(up - at) <= Math.abs(down - at) ? up : down;
    // over the first steps of a flight from below this storey's floor runs on (the well is open only beyond them):
    // there, stand on whichever is nearer the feet
    if (pick === down && up === null) {
      const open = model.stairWalks.some((w) => w.storey === storey - 1
        && (w.holes ?? []).some(([x0, z0, x1, z1]) => x >= x0 && x <= x1 && z >= z0 && z <= z1));
      if (!open && Math.abs(s.elevation - at) < Math.abs(down - at)) return s.elevation;
    }
    return pick;
  }
  // the open well of a stair from below, between its flights: no floor here, only the floor below (far more than a
  // step down, so a walker never steps into it)
  const below = model.storeys.find((x) => x.storey === storey - 1);
  if (below && model.stairWalks.some((w) => w.storey === below.storey
    && (w.holes ?? []).some(([x0, z0, x1, z1]) => x >= x0 && x <= x1 && z >= z0 && z <= z1))) return below.elevation;
  if (s.storey !== 0) return s.elevation;
  const ground = -model.heights.plinth;
  const [x0, z0, x1, z1] = model.footprint;
  if (!(x > x0 && x < x1 && z > z0 && z < z1)) return ground;
  const basement = model.storeys[0].storey < 0;
  const atGrade = !basement && model.rooms.some((r) => r.storey === 0 && r.type === "parking"
    && x > r.area[0] && x < r.area[2] && z > r.area[1] && z < r.area[3]);
  return atGrade ? ground : 0;
}

/** The room a point is in on a storey (the smallest, where a room sits inside another), else null. */
export function roomAt(model: BuiltModel, storey: number, x: number, z: number): RoomInfo | null {
  const inRoom = model.rooms.filter((r) => r.storey === storey && x >= r.area[0] && x <= r.area[2] && z >= r.area[1] && z <= r.area[3]);
  return inRoom.sort((a, b) => a.areaM2 - b.areaM2)[0] ?? null;
}

/** Inside a room: a clear corner looking across the room. As a photographer would, it faces the room's feature
 * wall (behind the bed, the TV wall) when the room has one; otherwise it takes the corner with the most room round
 * it (not against a wardrobe). Never behind an open door leaf, which would fill half the view. */
export function roomSpot(model: BuiltModel, room: RoomInfo): Spot {
  const [x0, z0, x1, z1] = room.area;
  const [mx, mz] = [Math.min(0.6, (x1 - x0) / 4), Math.min(0.6, (z1 - z0) / 4)];
  const src = model.storeys.find((s) => s.storey === room.storey)?.source ?? room.storey;
  const leaves = model.parts.filter((p) => p.storey === src && p.layer === "door" && p.name.endsWith("_Leaf"))
    .map((p) => ({ x0: p.box.min[0], z0: p.box.min[2], x1: p.box.max[0], z1: p.box.max[2] }));
  const obstacles = [...obstaclesFor(model, room.storey), ...leaves];
  const clearance = (x: number, z: number) => (blockedAt(obstacles, x, z) ? -1 : Math.min(9, ...obstacles.map((o) => {
    const dx = Math.max(o.x0 - x, 0, x - o.x1);
    const dz = Math.max(o.z0 - z, 0, z - o.z1);
    return Math.hypot(dx, dz);
  })));
  const all: [number, number][] = [[x0 + mx, z1 - mz], [x1 - mx, z1 - mz], [x0 + mx, z0 + mz], [x1 - mx, z0 + mz]];
  const nearLeaf = (x: number, z: number) => leaves.some((o) => Math.hypot(Math.max(o.x0 - x, 0, x - o.x1), Math.max(o.z0 - z, 0, z - o.z1)) < 1.1);
  const corners = all.filter((c) => !nearLeaf(...c)).length ? all.filter((c) => !nearLeaf(...c)) : all;
  const source = model.storeys.find((s) => s.storey === room.storey)?.source ?? room.storey;
  const feature = model.parts.filter((p) => p.storey === source && p.roomId === room.id && /FeatureWall|TvWallPanel/.test(p.name));
  const mean = (k: 0 | 2) => feature.reduce((s, p) => s + p.box.min[k] + p.box.max[k], 0) / (2 * feature.length);
  const clear = corners.filter((c) => clearance(...c) >= 0.35);
  const best = feature.length && clear.length
    ? clear.reduce((a, c) => (Math.hypot(c[0] - mean(0), c[1] - mean(2)) > Math.hypot(a[0] - mean(0), a[1] - mean(2)) + 0.05 ? c : a))
    : corners.reduce((a, c) => (clearance(...c) > clearance(...a) + 0.05 ? c : a));
  const [x, z] = freeSpot(obstacles, best[0], best[1], room.area);
  return { x, z, yaw: yawToward(x, z, (x0 + x1) / 2, (z0 + z1) / 2) };
}

/** Outside on one side of the building, far enough back to see that side whole: in the setback when it is deep
 * (a garden), else a few metres beyond the compound wall (on the road at the front); facing the building. */
export function outsideSpot(model: BuiltModel, roadSide: string, side: Side): Spot {
  const [fx0, fz0, fx1, fz1] = model.footprint;
  const [px0, pz0, px1, pz1] = model.plot;
  const [vx, vz] = sideVectors(roadSide)[side];
  const [cx, cz] = [(fx0 + fx1) / 2, (fz0 + fz1) / 2];
  // the face of the building on this side, and the plot's edge beyond it
  const [face, edge, sign] = vx > 0.5 ? [fx1, px1, 1] : vx < -0.5 ? [fx0, px0, -1] : vz > 0.5 ? [fz1, pz1, 1] : [fz0, pz0, -1];
  const gap = (edge - face) * sign;
  const out = gap >= 6 ? Math.min(gap * 0.7, 9) : gap + 4.5;
  const along = face + sign * out;
  const [x, z] = Math.abs(vx) > 0.5 ? [along, cz] : [cx, along];
  const [fx, fz] = freeSpot(obstaclesFor(model, 0), x, z);
  return { x: fx, z: fz, yaw: yawToward(fx, fz, cx, cz) };
}

/** Where a walk starts on a storey: inside the front door on the ground floor, else in the floor's largest hall
 * (an apartment's corridor, where the lifts arrive). */
export function startSpot(model: BuiltModel, storey: number): Spot {
  const halls = ["living", "family_lounge", "dining", "lobby", "passage"];
  const rooms = model.rooms.filter((r) => r.storey === storey);
  const hall = [...rooms.filter((r) => halls.includes(r.type))].sort((a, b) => b.areaM2 - a.areaM2)[0]
    ?? rooms.find((r) => !["void", "lift", "shaft", "staircase"].includes(r.type));
  if (storey === 0 && model.entrance) {
    const [ex, , ez] = model.entrance;
    const at = roomAt(model, 0, ex, ez) ?? hall;
    const [x, z] = freeSpot(obstaclesFor(model, 0), ex, ez, at?.area);
    const look = at ? [(at.area[0] + at.area[2]) / 2, (at.area[1] + at.area[3]) / 2] : [x, z - 1];
    return { x, z, yaw: Math.hypot(look[0] - x, look[1] - z) > 0.3 ? yawToward(x, z, look[0], look[1]) : 0 };
  }
  if (hall) return roomSpot(model, hall);
  return { x: 0, z: 0, yaw: 0 };
}

/** The lift on a storey, and the lobby (or hall) its doors open onto. */
export function liftLanding(model: BuiltModel, storey: number): { lift: RoomInfo; hall: RoomInfo } | null {
  const lift = model.rooms.find((r) => r.storey === storey && r.type === "lift");
  if (!lift) return null;
  const touch = (r: RoomInfo) => {
    const [a0, b0, a1, b1] = r.area;
    const [c0, d0, c1, d1] = lift.area;
    const gx = Math.max(c0 - a1, a0 - c1);
    const gz = Math.max(d0 - b1, b0 - d1);
    return Math.max(gx, gz) < 0.45 && Math.min(gx, gz) < 0;
  };
  const halls = model.rooms.filter((r) => r.storey === storey && ["lobby", "passage", "living", "family_lounge", "dining"].includes(r.type) && touch(r));
  const hall = halls.sort((a, b) => (a.type === "lobby" ? -1 : 0) - (b.type === "lobby" ? -1 : 0))[0];
  return hall ? { lift, hall } : null;
}

/** Stepping out of the lift on a storey: in its hall, just clear of the lift doors, facing into the hall. */
export function liftArrival(model: BuiltModel, storey: number): Spot | null {
  const at = liftLanding(model, storey);
  if (!at) return null;
  const [x0, z0, x1, z1] = at.hall.area;
  const [lx, lz] = [(at.lift.area[0] + at.lift.area[2]) / 2, (at.lift.area[1] + at.lift.area[3]) / 2];
  // the point of the hall nearest the lift, then 0.7 m further in
  const px = Math.min(x1 - 0.35, Math.max(x0 + 0.35, lx));
  const pz = Math.min(z1 - 0.35, Math.max(z0 + 0.35, lz));
  const [cx, cz] = [(x0 + x1) / 2, (z0 + z1) / 2];
  const d = Math.hypot(cx - px, cz - pz) || 1;
  const step = Math.min(0.7, d);
  const [x, z] = freeSpot(obstaclesFor(model, storey), px + ((cx - px) / d) * step, pz + ((cz - pz) / d) * step, at.hall.area);
  return { x, z, yaw: yawToward(x, z, cx + (cx - lx), cz + (cz - lz)) };
}

/** The staircase a walker arrives at on the storey above or below, in the same stair column when there is one. */
export function stairArrival(model: BuiltModel, from: RoomInfo, storey: number): Spot | null {
  const stairs = model.rooms.filter((r) => r.storey === storey && r.type === "staircase");
  if (!stairs.length) return null;
  const overlap = (r: RoomInfo) => Math.max(0, Math.min(r.area[2], from.area[2]) - Math.max(r.area[0], from.area[0]))
    * Math.max(0, Math.min(r.area[3], from.area[3]) - Math.max(r.area[1], from.area[1]));
  const to = [...stairs].sort((a, b) => overlap(b) - overlap(a))[0];
  // stand off the flights (the stair parts are obstacles), facing out of the stair room
  const [x0, z0, x1, z1] = to.area;
  const [x, z] = freeSpot(obstaclesFor(model, storey), (x0 + x1) / 2, (z0 + z1) / 2, to.area);
  const halls = model.rooms.filter((r) => r.storey === storey && r.type !== "staircase" && !["void", "shaft", "lift"].includes(r.type));
  const near = halls.sort((a, b) => Math.hypot(a.center[0] - x, a.center[2] - z) - Math.hypot(b.center[0] - x, b.center[2] - z))[0];
  return { x, z, yaw: near ? yawToward(x, z, near.center[0], near.center[2]) : 0 };
}

// ---------------------------------------------------------------- moving on foot (shared by Walk and Character)

/** The most a walker steps up or down at once: a stair riser, or the plinth at the front door. */
export function maxStep(model: BuiltModel): number {
  return Math.max(0.5, model.heights.plinth + 0.1);
}

/** One step of a walker standing (feet at ``feet``) at x, z, moved by dx, dz where it may go: walls and furniture stop
 * it (each axis on its own, so it slides along a wall), it never drops or climbs more than a step (no falling into a
 * stair well, no leaping onto a flight), and one that somehow stands inside something may always step out. */
export function stepWalker(model: BuiltModel, storey: number, obstacles: Obstacle[], x: number, z: number, feet: number,
  dx: number, dz: number): [number, number] {
  const step = maxStep(model);
  const free = (fromX: number, fromZ: number, toX: number, toZ: number) => (!blockedAt(obstacles, toX, toZ) || blockedAt(obstacles, fromX, fromZ))
    && Math.abs(groundAt(model, storey, toX, toZ, feet) - feet) <= step;
  let nx = x;
  let nz = z;
  if (free(nx, nz, nx + dx, nz)) nx += dx;
  if (free(nx, nz, nx, nz + dz)) nz += dz;
  return [nx, nz];
}

/** The storey a walker whose feet are at ``feet`` has climbed or gone down to (past half a storey on the stairs), or
 * null while still on ``storey``. */
export function storeyReached(model: BuiltModel, storey: number, feet: number): number | null {
  const s = model.storeys.find((x) => x.storey === storey);
  if (!s) return null;
  const next = model.storeys.find((x) => x.storey === storey + (feet > s.elevation ? 1 : -1));
  if (next && Math.abs(feet - next.elevation) < Math.abs(feet - s.elevation) - 0.05 && Math.abs(feet - s.elevation) > model.heights.storey / 2) {
    return next.storey;
  }
  return null;
}
