// The photo-real assets: furniture models, photo-scanned PBR textures and sky HDRIs, all CC0 from Poly Haven
// (see public/3d/LICENSES.md), downloaded and compressed by scripts/build_assets.mjs, which also writes the
// manifest (assets.json) with each model's size, each texture's real-world size and each sky's sun direction.
//
// Everything loads lazily and once: until an asset arrives (or if it never does, or in tests) the viewer draws
// its plain fallback (a box, a flat colour, a procedural sky), so the view never waits on a download.

import { useEffect, useMemo, useState } from "react";
import * as THREE from "three";
import { MeshoptDecoder } from "three/examples/jsm/libs/meshopt_decoder.module.js";
import { type GLTF, GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";
import manifest from "./assets.json";
import type { Part } from "./model";

export type ModelKey = keyof typeof manifest.models;
export type TextureKey = keyof typeof manifest.textures;
export type SkyKey = keyof typeof manifest.skies;

/** ``source``: the Poly Haven asset it was made from ("generated" when the build script drew it) */
export interface ModelMeta {
  source: string; file: string; min: number[]; max: number[];
  /** the part fitted to a part's box, where it is not the whole model (a door's slab: its handles stand proud) */
  fit?: { min: number[]; max: number[] };
}
export interface TextureMeta {
  source: string;
  /** metres covered by one copy of the texture */
  size: number[];
  maps: { diff?: string; nor?: string; rough?: string };
  /** the detailed tier for Realistic mode (2k scans: colour and relief at 2048 px, roughness and ambient occlusion) */
  hd?: { diff?: string; nor?: string; rough?: string; ao?: string };
  /** mean colour of the colour map, linear */
  mean: number[];
  /** the texture gives the pattern only; the material's colour is the paint */
  tint: boolean;
}
export interface SkyMeta { source: string; hdr: string; background: string; sun: number[] }

export const MODEL_META: Record<ModelKey, ModelMeta> = manifest.models;
export const TEXTURE_META: Record<TextureKey, TextureMeta> = manifest.textures;
export const SKY_META: Record<SkyKey, SkyMeta> = manifest.skies;

/** Where a model's front faces in its own file (radians about Y from +Z); the rest face +Z. */
export const MODEL_FRONT: Partial<Record<ModelKey, number>> = {
  bookshelf: -Math.PI / 2, coffee_table: Math.PI / 2, terrace_set: Math.PI / 2,
};

/** A model's natural size in its facing frame: width across its front, height, depth front to back (m). */
export function modelSize(key: ModelKey): [number, number, number] {
  const { min, max } = MODEL_META[key];
  const [x, y, z] = [max[0] - min[0], max[1] - min[1], max[2] - min[2]];
  return quarter(MODEL_FRONT[key] ?? 0) ? [z, y, x] : [x, y, z];
}

const quarter = (yaw: number) => Math.abs(Math.sin(yaw)) > 0.5;

/** Assets load only in a real browser; tests (jsdom) keep every fallback. */
export function canLoad(): boolean {
  return typeof window !== "undefined" && typeof navigator !== "undefined" && !/jsdom/i.test(navigator.userAgent);
}

const url = (path: string) => `${import.meta.env.BASE_URL ?? "/"}${path.replace(/^\//, "")}`;

// ---------------------------------------------------------------- models
const modelLoads = new Map<ModelKey, Promise<GLTF>>();
const models = new Map<ModelKey, GLTF>();
let gltfLoader: GLTFLoader | null = null;

export function loadModel(key: ModelKey): Promise<GLTF> {
  let p = modelLoads.get(key);
  if (!p) {
    gltfLoader ??= new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    p = gltfLoader.loadAsync(url(MODEL_META[key].file)).then((g) => {
      g.scene.traverse((o) => {
        if ((o as THREE.Mesh).isMesh) {
          o.castShadow = true;
          o.receiveShadow = true;
          // copies share it: an export never frees it
          (o as THREE.Mesh).geometry.userData.shared = true;
          clearGlass((o as THREE.Mesh).material);
        }
      });
      models.set(key, g);
      return g;
    });
    // a failed download stays a box; a later view may try again
    p.catch(() => modelLoads.delete(key));
    modelLoads.set(key, p);
  }
  return p;
}

/** Cover glass in a model (a picture frame's) drawn as clear glass: the scans' glass needs effects this viewer
 * does not run, and otherwise hides what is behind it. */
function clearGlass(material: THREE.Material | THREE.Material[]) {
  for (const m of Array.isArray(material) ? material : [material]) {
    if (!/glass/i.test(m.name) || !(m instanceof THREE.MeshStandardMaterial)) continue;
    m.map = null;
    m.metalnessMap = null;
    m.roughnessMap = null;
    m.color.set("#ffffff");
    m.metalness = 0;
    m.roughness = 0.05;
    m.transparent = true;
    m.opacity = 0.12;
    m.depthWrite = false;
    m.needsUpdate = true;
  }
}

/** A model that has already arrived, else null. */
export const loadedModel = (key: ModelKey): GLTF | null => models.get(key) ?? null;

// ---------------------------------------------------------------- the walkthrough character
/** The character of Character mode (Kenney Mini Characters, CC0), its size and its clips (idle, walk, sprint). */
export const CHARACTER_META: { source: string; file: string; min: number[]; max: number[]; clips: string[] } = manifest.characters.walker;
let characterLoad: Promise<GLTF> | null = null;

export function loadCharacter(): Promise<GLTF> {
  if (!characterLoad) {
    gltfLoader ??= new GLTFLoader().setMeshoptDecoder(MeshoptDecoder);
    characterLoad = gltfLoader.loadAsync(url(CHARACTER_META.file));
    characterLoad.catch(() => { characterLoad = null; });
  }
  return characterLoad;
}

/** The models among `keys` that have arrived; the component re-renders as each one does. */
export function useModels(keys: ModelKey[]): ReadonlyMap<ModelKey, GLTF> {
  const [arrived, setArrived] = useState(0);
  const want = [...new Set(keys)].sort().join(",");
  useEffect(() => {
    if (!canLoad() || !want) return;
    let live = true;
    for (const key of want.split(",") as ModelKey[]) {
      if (models.has(key)) continue;
      loadModel(key).then(() => live && setArrived((n) => n + 1), () => undefined);
    }
    return () => { live = false; };
  }, [want]);
  // a new map only when a model arrives, so copies are made once per arrival
  return useMemo(() => new Map((want ? (want.split(",") as ModelKey[]) : []).flatMap((k) => {
    const g = models.get(k);
    return g ? [[k, g] as const] : [];
  // eslint-disable-next-line react-hooks/exhaustive-deps
  })), [want, arrived]);
}

/** A copy of a model fitted to its part: stretched to the part's box, standing on its floor, turned to face
 * into the room. Copies share the model's geometry and materials. */
export function placeModel(part: Part, gltf: GLTF): THREE.Object3D {
  const { key, yaw } = part.model!;
  // fitted by its slab where it has one (a door: the handles stand proud of the leaf, and keep their size)
  const { min, max } = MODEL_META[key].fit ?? MODEL_META[key];
  const b = part.box;
  const [bx, by, bz] = [b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]];
  const [mx, my, mz] = [max[0] - min[0], max[1] - min[1], max[2] - min[2]];
  // the model's own X runs along the world's Z when it is turned a quarter
  const q = quarter(yaw);
  const s = new THREE.Vector3((q ? bz : bx) / mx, by / my, (q ? bx : bz) / mz);
  const inner = gltf.scene.clone(true);
  inner.scale.copy(s);
  inner.position.set(-((min[0] + max[0]) / 2) * s.x, -min[1] * s.y, -((min[2] + max[2]) / 2) * s.z);
  const outer = new THREE.Group();
  outer.add(inner);
  outer.position.set((b.min[0] + b.max[0]) / 2, b.min[1], (b.min[2] + b.max[2]) / 2);
  outer.rotation.y = yaw;
  outer.name = part.name;
  return outer;
}

// ---------------------------------------------------------------- textures
const textureLoads = new Map<string, Promise<THREE.Texture>>();
let textureLoader: THREE.TextureLoader | null = null;

export type TextureMap = "diff" | "nor" | "rough" | "ao";

/** One map of a texture set, shared by every material that uses it (each takes a clone for its own repeat); ``hd``
 * for the detailed tier (null where the set has none). */
export function loadTexture(key: TextureKey, map: TextureMap, hd = false): Promise<THREE.Texture> | null {
  const meta = TEXTURE_META[key];
  const path = hd ? meta?.hd?.[map] : map === "ao" ? undefined : meta?.maps[map];
  if (!path || !canLoad()) return null;
  let p = textureLoads.get(path);
  if (!p) {
    textureLoader ??= new THREE.TextureLoader();
    p = textureLoader.loadAsync(url(path)).then((t) => {
      t.wrapS = t.wrapT = THREE.RepeatWrapping;
      t.colorSpace = map === "diff" ? THREE.SRGBColorSpace : THREE.NoColorSpace;
      t.anisotropy = 8;
      return t;
    });
    p.catch(() => textureLoads.delete(path));
    textureLoads.set(path, p);
  }
  return p;
}

// ---------------------------------------------------------------- skies
export interface Sky {
  /** lighting: the HDR sky, equirectangular */
  environment: THREE.DataTexture;
  /** the picture behind the building (the same sky, sharper) */
  background: THREE.Texture;
  /** toward the sun in the sky's own frame */
  sun: THREE.Vector3;
  /** the sky's colour just above the horizon, for the haze over distant ground */
  horizon: THREE.Color;
}

/** Mean colour of the band just above the horizon of an equirectangular picture. */
function horizonOf(image: CanvasImageSource): THREE.Color {
  const c = document.createElement("canvas");
  c.width = 64;
  c.height = 32;
  const g = c.getContext("2d", { willReadFrequently: true });
  if (!g) return new THREE.Color("#cdd6dd");
  g.drawImage(image, 0, 0, 64, 32);
  // row 15 of 32: a few degrees above the horizon, where the haze is
  const row = g.getImageData(0, 15, 64, 1).data;
  let [r, gr, b] = [0, 0, 0];
  for (let i = 0; i < row.length; i += 4) { r += row[i]; gr += row[i + 1]; b += row[i + 2]; }
  const n = row.length / 4;
  return new THREE.Color().setRGB(r / n / 255, gr / n / 255, b / n / 255, THREE.SRGBColorSpace);
}

const skyLoads = new Map<SkyKey, Promise<Sky>>();

/** The sky (its HDR and its picture), loaded once. */
export function loadSky(key: SkyKey): Promise<Sky> {
  let p = skyLoads.get(key);
  if (!p) {
    const meta = SKY_META[key];
    p = Promise.all([
      new RGBELoader().loadAsync(url(meta.hdr)),
      (textureLoader ??= new THREE.TextureLoader()).loadAsync(url(meta.background)),
    ]).then(([environment, background]) => {
      environment.mapping = THREE.EquirectangularReflectionMapping;
      background.mapping = THREE.EquirectangularReflectionMapping;
      background.colorSpace = THREE.SRGBColorSpace;
      return { environment, background, sun: new THREE.Vector3(...meta.sun).normalize(), horizon: horizonOf(background.image as CanvasImageSource) };
    });
    p.catch(() => skyLoads.delete(key));
    skyLoads.set(key, p);
  }
  return p;
}

/** The sky once it has arrived, else null (the viewer shows its procedural sky meanwhile). Switching skies keeps
 * the previous one until the next has arrived. */
export function useSky(key: SkyKey): Sky | null {
  const [sky, setSky] = useState<Sky | null>(null);
  useEffect(() => {
    if (!canLoad()) return;
    let live = true;
    loadSky(key).then((s) => live && setSky(s), () => undefined);
    return () => { live = false; };
  }, [key]);
  return sky;
}
