// GLB export of the 3D model, built in the browser from the same parts the viewer draws. Each part is its own
// named mesh (GroundFloor_ExteriorWall_3.2, FirstFloor_Window_o12_Glass, Bedroom_FirstFloor_Floor, ...); a
// repeated typical floor is exported once per storey and shares its geometry. Furniture that is a model in the
// viewer is exported as that model when it has loaded (else as its box). Only the layers switched on in the
// viewer are exported. It is a visualisation asset, not a BIM or construction model.

import * as THREE from "three";
import { GLTFExporter } from "three/examples/jsm/exporters/GLTFExporter.js";
import { loadedModel, placeModel } from "./assets";
import { partsGeometry } from "./mesh";
import type { BuiltModel, Layer, MaterialKey, Part } from "./model";
import { storeyWord } from "./model";

const PER_PART_LIMIT = 8000; // beyond this, parts are exported merged per storey, layer and material

export function exportScene(model: BuiltModel, materials: Record<MaterialKey, THREE.Material>, layerOn: (l: Layer) => boolean): THREE.Scene {
  const scene = new THREE.Scene();
  scene.name = "Planwright_Model";
  const parts = model.parts.filter((p) => layerOn(p.layer));
  const perPart = parts.length <= PER_PART_LIMIT;
  const geometries = new Map<string, { g: THREE.BufferGeometry; name: string; material: MaterialKey }[]>();
  const bySource = new Map<number, Part[]>();
  for (const p of parts) {
    const k = p.layer === "site" || p.layer === "roof" || p.layer === "context" ? Number.NaN : p.storey;
    const list = bySource.get(k) ?? [];
    list.push(p);
    bySource.set(k, list);
  }
  const meshesFor = (key: number, list: Part[]) => {
    const cacheKey = String(key);
    if (!geometries.has(cacheKey)) {
      if (perPart) {
        geometries.set(cacheKey, list.filter((p) => !p.model || !loadedModel(p.model.key))
          .map((p) => ({ g: partsGeometry([p]).geometry, name: p.name, material: p.material })));
      } else {
        const groups = new Map<string, Part[]>();
        for (const p of list) {
          const gk = `${p.layer}|${p.material}`;
          groups.set(gk, [...(groups.get(gk) ?? []), p]);
        }
        geometries.set(cacheKey, [...groups.entries()].map(([gk, ps]) => ({ g: partsGeometry(ps).geometry, name: gk.replace("|", "_"), material: ps[0].material })));
      }
    }
    return geometries.get(cacheKey)!;
  };
  const fixed = bySource.get(Number.NaN) ?? [];
  if (fixed.length) {
    const g = new THREE.Group();
    g.name = "Site_And_Roof";
    for (const m of meshesFor(Number.NaN, fixed)) g.add(named(new THREE.Mesh(m.g, materials[m.material]), m.name));
    scene.add(g);
  }
  for (const s of model.storeys) {
    const list = bySource.get(s.source);
    if (!list) continue;
    const g = new THREE.Group();
    g.name = storeyWord(s.storey);
    g.position.y = (s.storey - s.source) * model.heights.storey;
    const rename = (name: string) => (s.storey === s.source ? name : name.replace(storeyWord(s.source), storeyWord(s.storey)));
    for (const m of meshesFor(s.source, list)) g.add(named(new THREE.Mesh(m.g, materials[m.material]), rename(m.name)));
    if (perPart) {
      for (const p of list) {
        const gltf = p.model ? loadedModel(p.model.key) : null;
        if (gltf) g.add(named(placeModel(p, gltf), rename(p.name)));
      }
    }
    scene.add(g);
  }
  return scene;
}

function named<T extends THREE.Object3D>(o: T, name: string): T {
  o.name = name;
  return o;
}

/** Photo textures of opaque materials travel as JPEG: the exporter would otherwise re-encode every one as PNG,
 * several times larger (tens of megabytes for a furnished house). Textures with transparency stay PNG. */
function preferJpeg(scene: THREE.Object3D) {
  scene.traverse((o) => {
    if (!(o instanceof THREE.Mesh)) return;
    for (const m of Array.isArray(o.material) ? o.material : [o.material]) {
      if (!(m instanceof THREE.MeshStandardMaterial) || m.transparent || m.alphaTest > 0) continue;
      for (const t of [m.map, m.normalMap, m.roughnessMap, m.metalnessMap, m.aoMap, m.emissiveMap]) {
        if (t) t.userData.mimeType = "image/jpeg";
      }
    }
  });
}

export async function exportGlb(scene: THREE.Scene): Promise<ArrayBuffer> {
  preferJpeg(scene);
  const exporter = new GLTFExporter();
  const out = await exporter.parseAsync(scene, { binary: true, onlyVisible: true });
  return out as ArrayBuffer;
}

export function disposeScene(scene: THREE.Scene) {
  scene.traverse((o) => {
    // furniture models share their geometry with the viewer: only the export's own boxes are freed
    if (o instanceof THREE.Mesh && !o.geometry.userData.shared) o.geometry.dispose();
  });
}
