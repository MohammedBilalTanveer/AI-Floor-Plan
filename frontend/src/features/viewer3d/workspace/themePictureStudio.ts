// The picture generator's renderer (development only: loaded by tools/theme-pictures.html, driven by
// scripts/render_theme_pictures.mjs). It path-traces a theme's room or house front (themeScene.ts) with the photo
// renderer's tracer, light bouncing round the room and through the glass, and returns the finished picture as a PNG
// data URL. Nothing in the app imports it.

import * as THREE from "three";
import { fullPrecision } from "../Photo";
import { buildThemeScene, type PictureKind } from "./themeScene";

/** The tracer packs every texture into one array and traces nothing past about a hundred (see Photo.tsx): colour maps
 * first, then relief (normal, then roughness, then occlusion) while they fit. */
const TEXTURE_BUDGET = 72;
const ORDER = ["map", "normalMap", "roughnessMap", "aoMap", "metalnessMap"] as const;

function budgetTextures(scene: THREE.Scene) {
  const materials = new Set<THREE.MeshStandardMaterial>();
  scene.traverse((o) => {
    const m = (o as THREE.Mesh).material;
    if ((o as THREE.Mesh).isMesh && m) for (const x of [m].flat()) if ((x as THREE.MeshStandardMaterial).isMeshStandardMaterial) materials.add(x as THREE.MeshStandardMaterial);
  });
  let used = 0;
  for (const key of ORDER) {
    for (const m of materials) {
      if (!m[key]) continue;
      if (used < TEXTURE_BUDGET) used++;
      else { m[key] = null; m.needsUpdate = true; }
    }
  }
  // what the tracer does not use either
  for (const m of materials) for (const key of ["bumpMap", "displacementMap", "lightMap"] as const) if (m[key]) { m[key] = null; m.needsUpdate = true; }
  return used;
}

type Tracer = {
  renderSample: () => void; setScene: (s: THREE.Scene, c: THREE.Camera) => unknown; dispose: () => void;
  samples: number; tiles: THREE.Vector2; renderScale: number; minSamples: number; fadeDuration: number; renderDelay: number;
  bounces: number; transmissiveBounces: number; filterGlossyFactor: number; textureSize: THREE.Vector2; dynamicLowRes: boolean;
};

let studio: { renderer: THREE.WebGLRenderer; tracer: Tracer } | null = null;

/** One renderer and tracer for the whole run: the tracer's shader takes a minute or more to compile, once. */
async function getStudio() {
  if (studio) return studio;
  const canvas = document.createElement("canvas");
  const renderer = new THREE.WebGLRenderer({ canvas, antialias: false, preserveDrawingBuffer: true, powerPreference: "high-performance" });
  renderer.setPixelRatio(1);
  renderer.toneMapping = THREE.AgXToneMapping;
  renderer.outputColorSpace = THREE.SRGBColorSpace;
  const { WebGLPathTracer } = await import("three-gpu-pathtracer");
  const t = new WebGLPathTracer(renderer) as unknown as Tracer;
  // small tiles: each draw stays short, so the graphics driver does not reset the GPU mid-sample
  t.tiles.set(4, 4);
  t.renderScale = 1;
  t.minSamples = 1;
  t.fadeDuration = 0;
  t.renderDelay = 0;
  t.dynamicLowRes = false;
  t.bounces = 6;
  t.transmissiveBounces = 6;
  t.filterGlossyFactor = 0.4;
  t.textureSize.set(1024, 1024);
  studio = { renderer, tracer: t };
  return studio;
}

/** A theme's picture, path-traced at ``width`` x ``height`` to ``samples`` samples per pixel (PNG data URL).
 * ``tiles`` splits each sample into tiles x tiles draws: more for a scene whose rays bounce long (a mirror-polished
 * floor), so that no single draw runs long enough for the graphics driver to reset the GPU. The picture is the same. */
export async function renderThemePicture(themeId: string, kind: PictureKind, width: number, height: number, samples: number,
  onProgress?: (n: number) => void, tiles = 4): Promise<string> {
  const { renderer, tracer: t } = await getStudio();
  t.tiles.set(tiles, tiles);
  renderer.setSize(width, height, false);
  renderer.toneMappingExposure = kind === "room" ? 1.65 : 1.0;
  const built = await buildThemeScene(themeId, kind, "trace", width / height);
  if (!built) throw new Error(`No scene for ${themeId}`);
  const restore = fullPrecision(built.scene);
  budgetTextures(built.scene);
  try {
    t.setScene(built.scene, built.camera);
    let last = 0;
    while (t.samples < samples) {
      t.renderSample();
      const n = Math.floor(t.samples);
      if (n !== last) {
        last = n;
        onProgress?.(n);
      }
      // yield every step: the tracer compiles its shader in the background (no samples until it has), and the
      // graphics driver's watchdog wants to see the page between tiles
      await new Promise((r) => setTimeout(r, 0));
    }
    return renderer.domElement.toDataURL("image/png");
  } finally {
    restore();
    built.dispose();
  }
}
