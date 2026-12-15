// The finish a design gives a piece of furniture, on its model. A placed model (a sofa, a coffee table, the fridge)
// is drawn with its own scanned or modelled materials; when the design gives the piece a finish (a theme, a room, the
// piece itself: sofa fabric, cabinetry, fixture metal ...), the model's main material takes that finish's colour,
// texture and sheen, and keeps its own relief (normal and occlusion maps), so a sofa stays a sofa in the new fabric.
// The rest of the model (the legs of a chair, a lamp's glass) keeps its own material. With no finish chosen the
// model is drawn exactly as it comes.

import * as THREE from "three";

/** The materials of each model that take the piece's finish, by the model's own material names. */
export const DRESSED_MATERIALS: ReadonlySet<string> = new Set([
  "Sofa_01", "modern_arm_chair_01_pillow", "throw_pillows_01", // sofa fabric (cushions: bed fabric)
  "modern_coffee_table_01", "side_table_01", "wooden_display_shelves_01", "modern_wooden_cabinet", "dining_chair_02",
  "outdoor_table_chair_set_01_table", "outdoor_table_chair_set_01_chair", // cabinetry
  "BrushedSteel", // fixture metal: the fridge, the kitchen sink
]);

/** How many times a finish's texture repeats across a model's own texture space (a model's UVs span the whole piece,
 * a finish's texture one tile of about half a metre). */
export const MODEL_TEXTURE_REPEAT = 3;

const dressed = new WeakMap<THREE.Material, Map<string, THREE.MeshStandardMaterial>>();

/** The model's material ``own`` in the finish ``finish``: one material per pair, shared by every piece that has it. */
export function dressedMaterial(own: THREE.Material, finish: THREE.MeshStandardMaterial): THREE.MeshStandardMaterial {
  let byFinish = dressed.get(own);
  if (!byFinish) dressed.set(own, (byFinish = new Map()));
  const hit = byFinish.get(finish.uuid);
  if (hit) return hit;
  const base = own as THREE.MeshStandardMaterial;
  const m = new THREE.MeshStandardMaterial({
    name: `${own.name}~${finish.name || finish.uuid}`,
    color: finish.color.clone(),
    roughness: finish.roughness,
    metalness: finish.metalness,
    envMapIntensity: finish.envMapIntensity,
    // the model's own relief: the seams and folds of a cushion, the grooves of a cabinet
    normalMap: base.normalMap ?? null,
    normalScale: base.normalScale ? base.normalScale.clone() : new THREE.Vector2(1, 1),
    aoMap: base.aoMap ?? null,
    side: base.side,
  });
  if (finish.map) {
    const map = finish.map.clone();
    map.wrapS = map.wrapT = THREE.RepeatWrapping;
    map.repeat.set(MODEL_TEXTURE_REPEAT, MODEL_TEXTURE_REPEAT);
    map.offset.set(0, 0);
    map.rotation = finish.map.rotation;
    map.needsUpdate = true;
    m.map = map;
  }
  m.userData.dressedFrom = own.uuid;
  byFinish.set(finish.uuid, m);
  return m;
}

/** Give a placed furniture model its piece's finish, or (``finish`` undefined: none chosen) its own look back. Called
 * again whenever the finish changes: each mesh remembers its own material. Returns how many meshes took the finish. */
export function dressFurniture(object: THREE.Object3D, finish: THREE.MeshStandardMaterial | undefined): number {
  let n = 0;
  object.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh || Array.isArray(mesh.material)) return;
    const own: THREE.Material = mesh.userData.ownMaterial ?? mesh.material;
    if (!DRESSED_MATERIALS.has(own.name)) return;
    mesh.userData.ownMaterial = own;
    mesh.material = finish ? dressedMaterial(own, finish) : own;
    if (finish) n++;
  });
  return n;
}
