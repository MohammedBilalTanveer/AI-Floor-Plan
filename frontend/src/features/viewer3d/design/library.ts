// The materials a design needs, made once and shared: the base set of the style preset (the original look) and one
// material per catalogue finish (and per texture scale / turn of it) that the design uses. A finish change makes at
// most one new material; nothing else is rebuilt. Each material owns copies of the cached texture images (its own
// repeat and turn), so disposing one never frees a texture another material or the download cache still uses.

import * as THREE from "three";
import { applyLighting, disposeMaterials, makeMaterials, materialFromSpec, type Preset } from "../materials";
import type { MaterialKey } from "../model";
import { tokenOf } from "./catalog";
import { parseVariant } from "./resolve";

export class MaterialLibrary {
  readonly base: Record<MaterialKey, THREE.MeshStandardMaterial>;
  private extra = new Map<string, THREE.MeshStandardMaterial>();
  private lamps = 0;

  constructor(readonly preset: Preset) {
    this.base = makeMaterials(preset);
  }

  /** The material for an id: a base key, a finish id, or a finish variant ("wood-oak~1.5~90"). Unknown ids fall back
   * to a neutral plaster rather than failing (a saved design from a newer catalogue). */
  get(id: string): THREE.MeshStandardMaterial {
    if (id in this.base) return this.base[id as MaterialKey];
    let m = this.extra.get(id);
    if (m) return m;
    const { token, scale, rotation } = parseVariant(id);
    const t = tokenOf(token);
    if (!t) return this.base.plaster_interior;
    m = materialFromSpec(id, {
      color: t.color, roughness: t.roughness, metalness: t.metalness, tex: t.tex, texColor: t.texColor, normal: t.normal,
      plain: t.plain, turn: t.turn, opacity: t.opacity, envMapIntensity: t.envMapIntensity,
      side: t.category === "glass" ? THREE.DoubleSide : undefined,
    }, { scale, rotation });
    m.userData.category = t.category;
    m.userData.baseOpacity = t.opacity;
    this.extra.set(id, m);
    if (t.category === "glass") this.lightGlass(m);
    return m;
  }

  /** Every material made so far, by id (the scene, the photo and the export look materials up here). */
  all(): Record<string, THREE.MeshStandardMaterial> {
    return { ...this.base, ...Object.fromEntries(this.extra) };
  }

  /** Materials of finishes no longer in use (after a reset): freed, except those in ``keep``. */
  prune(keep: Set<string>) {
    for (const [id, m] of [...this.extra]) {
      if (keep.has(id)) continue;
      disposeMaterials({ [id]: m });
      this.extra.delete(id);
    }
  }

  /** The time of day: lamps and glowing glass (see materials.applyLighting), the chosen glass finishes too. */
  applyLighting(lamps: number) {
    this.lamps = lamps;
    applyLighting(this.base, lamps);
    for (const m of this.extra.values()) if (m.userData.category === "glass") this.lightGlass(m);
  }

  private lightGlass(m: THREE.MeshStandardMaterial) {
    const lamps = this.lamps;
    m.emissive.set(lamps > 0.05 ? "#ffcf8f" : "#000000");
    m.emissiveIntensity = 0.7 * lamps;
    const base = (m.userData.baseOpacity as number | undefined) ?? m.opacity;
    m.opacity = base + (Math.max(base, 0.6) - base) * lamps;
  }

  dispose() {
    disposeMaterials(this.base);
    disposeMaterials(Object.fromEntries(this.extra));
    this.extra.clear();
  }
}
