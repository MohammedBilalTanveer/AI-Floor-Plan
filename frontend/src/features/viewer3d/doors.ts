// Realistic mode: the door leaves drawn as the panelled doors modelled in Blender (blender/fixtures.py) instead of
// plain slabs, the main door as the heavier six-panel leaf with brass furniture. Each model is fitted to its leaf's
// box (open, as on the 2D sheet) and turned so its handle is at the leaf's free edge; the leaf keeps the finish the
// design gives it (the model's "DoorLeaf" wood is swapped for it, see Scene). The separate handle box goes, since the
// model has its own levers. Only the drawing changes: the parts keep their ids, rooms and boxes, so picking, the
// design's per-door finishes and the 2D plan are untouched.

import * as THREE from "three";
import type { ModelKey } from "./assets";
import { MODEL_META } from "./assets";
import type { BuiltModel, Part } from "./model";

/** The name of the wood in the door models, which takes the door's finish. */
export const DOOR_WOOD = "DoorLeaf";

const centre = (p: Part, k: number) => (p.box.min[k] + p.box.max[k]) / 2;
const prefix = (p: Part) => p.id.slice(0, p.id.lastIndexOf(":") + 1);

/** The turn that points a model's +x (its handle edge) along the world direction (dx, dz). */
export function yawToward(dx: number, dz: number): number {
  return Math.atan2(-dz, dx);
}

export function withDoorModels(model: BuiltModel): BuiltModel {
  const have = (key: string): key is ModelKey => key in MODEL_META;
  if (!have("door_internal") || !have("door_main")) return model;
  const handles = new Map<string, Part>();
  for (const p of model.parts) if (p.layer === "door" && p.label === "Handle") handles.set(prefix(p), p);
  const gone = new Set<Part>();
  const parts = model.parts.map((p) => {
    if (p.layer !== "door" || p.label !== "Leaf" || p.model) return p;
    const handle = handles.get(prefix(p));
    if (!handle) return p;
    // the leaf's long side in plan is its width; the handle sits towards its free end
    const alongX = p.box.max[0] - p.box.min[0] >= p.box.max[2] - p.box.min[2];
    const toward = alongX ? Math.sign(centre(handle, 0) - centre(p, 0)) || 1 : Math.sign(centre(handle, 2) - centre(p, 2)) || 1;
    const yaw = alongX ? yawToward(toward, 0) : yawToward(0, toward);
    gone.add(handle);
    const key: ModelKey = p.name.includes("_MainDoor_") ? "door_main" : "door_internal";
    return { ...p, model: { key, yaw } };
  });
  return gone.size ? { ...model, parts: parts.filter((p) => !gone.has(p)) } : model;
}

/** Give a placed door model the door's finish: its "DoorLeaf" wood becomes ``material`` (levers keep their metal).
 * Called again when the finish changes: a mesh remembers that it is the wood. */
export function dressDoor(object: THREE.Object3D, material: THREE.Material | undefined): void {
  if (!material) return;
  object.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh || Array.isArray(mesh.material)) return;
    if (mesh.material.name === DOOR_WOOD) mesh.userData.doorWood = true;
    if (mesh.userData.doorWood) mesh.material = material;
  });
}
