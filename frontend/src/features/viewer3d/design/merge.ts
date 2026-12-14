// Merged meshes with finishes: the parts of each storey grouped by layer and *resolved* material (resolve.ts), merged
// (mesh.ts) and cached by what they hold. A finish change only moves the parts it touches into another group: the
// groups it does not touch keep their geometry (same parts, same material, same cache entry), so a recolour never
// rebuilds the building. Copies of a repeated floor with the same finishes share one geometry; a storey given its own
// finishes ("edit this floor only") gets groups of its own.

import type * as THREE from "three";
import type { BuiltModel, Layer, Part } from "../model";
import { type MergedMesh, partsGeometry } from "../mesh";
import type { Resolver } from "./resolve";

interface Entry { mesh: MergedMesh; used: boolean }

/** A cache of merged groups that lives as long as the viewer (dispose it with the viewer). */
export class MergeCache {
  private entries = new Map<string, Entry>();
  /** how many groups were merged (not found in the cache) by the last ``begin``/``sweep`` pass */
  built = 0;

  begin() {
    for (const e of this.entries.values()) e.used = false;
    this.built = 0;
  }

  /** The merged group for these parts in this material, from the cache when it holds exactly them. */
  group(storey: number, layer: Layer, material: string, parts: Part[]): MergedMesh {
    const key = `${storey}|${layer}|${material}|${signature(parts)}`;
    let e = this.entries.get(key);
    if (!e) {
      const { geometry, triPart } = partsGeometry(parts);
      e = { mesh: { key, storey, layer, material: material as MergedMesh["material"], geometry, parts, triPart }, used: true };
      this.entries.set(key, e);
      this.built += 1;
    }
    e.used = true;
    return e.mesh;
  }

  /** Frees the groups not used since ``begin``. */
  sweep() {
    for (const [k, e] of [...this.entries]) {
      if (e.used) continue;
      e.mesh.geometry.dispose();
      this.entries.delete(k);
    }
  }

  get size() {
    return this.entries.size;
  }

  dispose() {
    for (const e of this.entries.values()) e.mesh.geometry.dispose();
    this.entries.clear();
  }
}

/** FNV-1a over the parts' ids and boxes (a moved piece of furniture is another group). */
function signature(parts: Part[]): string {
  let h = 0x811c9dc5;
  const mix = (s: string) => {
    for (let i = 0; i < s.length; i++) {
      h ^= s.charCodeAt(i);
      h = Math.imul(h, 0x01000193);
    }
  };
  for (const p of parts) {
    mix(p.id);
    mix(`${Math.round(p.box.min[0] * 1000)},${Math.round(p.box.min[1] * 1000)},${Math.round(p.box.min[2] * 1000)},${Math.round(p.box.max[0] * 1000)},${Math.round(p.box.max[2] * 1000)}`);
  }
  return `${parts.length}:${(h >>> 0).toString(36)}`;
}

export interface MergedScene {
  /** per physical storey: its meshes, positioned at its source storey (the scene lifts a repeated copy) */
  byStorey: Map<number, MergedMesh[]>;
  /** the roof and the site, drawn once */
  shared: MergedMesh[];
  /** furniture boxes standing in for models not drawn (per physical storey) */
  fallback: Map<number, MergedMesh[]>;
  /** every material id in use */
  materials: Set<string>;
}

/** Group and merge a model's parts with the finishes ``resolve`` gives them. */
export function mergeResolved(model: BuiltModel, parts: Part[], resolve: Resolver, cache: MergeCache): MergedScene {
  cache.begin();
  const materials = new Set<string>();
  const bySource = new Map<number, Part[]>();
  const shared: Part[] = [];
  for (const p of parts) {
    if (p.layer === "context") continue;
    if (p.layer === "site" || p.layer === "roof") shared.push(p);
    else (bySource.get(p.storey) ?? bySource.set(p.storey, []).get(p.storey)!).push(p);
  }
  const groupAll = (list: Part[], storey: number, source: number, withModels: boolean): MergedMesh[] => {
    const groups = new Map<string, Part[]>();
    for (const p of list) {
      if (!!p.model !== withModels) continue;
      const m = resolve(p, storey);
      materials.add(m);
      const k = `${p.layer}|${m}`;
      (groups.get(k) ?? groups.set(k, []).get(k)!).push(p);
    }
    return [...groups.entries()].map(([k, ps]) => {
      const [layer, material] = [k.slice(0, k.indexOf("|")) as Layer, k.slice(k.indexOf("|") + 1)];
      return cache.group(source, layer, material, ps);
    });
  };
  const top = model.storeys[model.storeys.length - 1]?.storey ?? 0;
  const out: MergedScene = { byStorey: new Map(), shared: groupAll(shared, top, Number.NaN, false), fallback: new Map(), materials };
  for (const s of model.storeys) {
    const list = bySource.get(s.source) ?? [];
    out.byStorey.set(s.storey, groupAll(list, s.storey, s.source, false));
    out.fallback.set(s.storey, groupAll(list, s.storey, s.source, true));
  }
  cache.sweep();
  return out;
}

/** The materials of a merged scene, for a lookup by id. */
export function materialsOf(scene: MergedScene, get: (id: string) => THREE.Material): Record<string, THREE.Material> {
  return Object.fromEntries([...scene.materials].map((id) => [id, get(id)]));
}
