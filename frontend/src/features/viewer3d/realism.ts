// The Realistic presentation: the same scene, drawn with more care. It is a real-time (rasterised) renderer: the
// light bounces of a path-traced still are the separate Photo feature.
//
//   materials     polished surfaces (stone, tile, ceramic, metal, glass, lacquer) reflect the sky photo more and read
//                 a little glossier; every texture is sampled at the card's full anisotropic filtering
//   textures      the 2k tier of every scan (colour and relief at 2048 px, roughness, and ambient occlusion in the
//                 grout, joints and grain), loaded the first time Realistic shows a finish; not on a weak device
//   effects       full-resolution ambient occlusion and a soft bloom on lamps and glowing glass (Live3DView)
//   indoors       the room photographed from where you stand lights and reflects (RoomProbe): polished floors
//                 and worktops mirror the room, walls get its warm bounce instead of the sky's blue
//   shadows       soft shadows (PCSS): sharp at the foot of a chair, blurred across the floor
//   resolution    device pixel ratio up to 2, 4096 px sun shadows (the "high" quality)
//   the device    a slow frame rate steps the resolution down (and fewer shadow samples); the look stays
//
// Standard mode keeps the original fast look; switching back restores every material exactly.

import type * as THREE from "three";
import { setTextureDetail } from "./materials";

/** What Realistic changes on a material, and by how much. */
export const POLISH = { envMapIntensity: 1.6, roughness: 0.55 } as const;

const POLISHED = /stone|granite|marble|kota|tile|ceramic|steel|chrome|brass|metal|glass|mirror|lacquer|counter|quartz|vitrified|aluminium/i;

/** Whether a material is a polished surface (by its id, or its catalogue category). */
export function isPolished(m: THREE.MeshStandardMaterial): boolean {
  const cat = m.userData.category as string | undefined;
  return POLISHED.test(m.name) || (cat !== undefined && /stone|tile|metal|glass|marble|granite|counter/.test(cat));
}

interface Saved { env: number; rough: number; aniso: Map<THREE.Texture, number> }

/** Realistic on (``maxAnisotropy`` from the renderer; ``detailed``: the 2k texture tier, off on a weak device) or
 * off, on every material; reversible, and safe to call again. */
export function applyRealism(materials: Record<string, THREE.MeshStandardMaterial>, on: boolean, maxAnisotropy = 8, detailed = on): void {
  for (const m of Object.values(materials)) {
    const saved = m.userData.realism as Saved | undefined;
    // a material made from a texture set switches its own maps (both levels); any other map is sampled sharper here
    const tracked = !!m.userData.tex;
    if (on) {
      const s: Saved = saved ?? { env: m.envMapIntensity, rough: m.roughness, aniso: new Map() };
      if (!saved) m.userData.realism = s;
      if (isPolished(m)) {
        m.envMapIntensity = s.env * POLISH.envMapIntensity;
        m.roughness = s.rough * POLISH.roughness;
      }
      if (!tracked) {
        for (const t of [m.map, m.normalMap, m.roughnessMap]) {
          if (!t) continue;
          if (!s.aniso.has(t)) s.aniso.set(t, t.anisotropy);
          if (t.anisotropy !== maxAnisotropy) {
            t.anisotropy = maxAnisotropy;
            t.needsUpdate = true;
          }
        }
      }
    } else if (saved) {
      m.envMapIntensity = saved.env;
      m.roughness = saved.rough;
      for (const [t, a] of saved.aniso) {
        if (t.anisotropy !== a) {
          t.anisotropy = a;
          t.needsUpdate = true;
        }
      }
      delete m.userData.realism;
    }
    if (tracked) setTextureDetail(m, on && detailed, on ? maxAnisotropy : 8);
  }
}


/** Whether to start Realistic stepped down: few cores or little memory (a phone, a basic laptop). */
export function weakDevice(nav: { hardwareConcurrency?: number; deviceMemory?: number } | undefined = typeof navigator === "undefined" ? undefined : navigator as never): boolean {
  if (!nav) return false;
  return (nav.hardwareConcurrency !== undefined && nav.hardwareConcurrency <= 4) || (nav.deviceMemory !== undefined && nav.deviceMemory <= 4);
}
