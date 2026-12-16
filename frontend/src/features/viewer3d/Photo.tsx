// The "Photo" render: the view on screen, path traced. Light bounces between the walls, floors and ceilings and
// through the windows, glass refracts, and the lamps light the rooms, so a still comes out close to a photograph
// where the live view (real-time light, no bounces) only approximates one. It runs on the graphics card in the
// browser, takes a few seconds to a minute, and ends with a picture to save.
//
// Mounted inside the canvas while a photo is being made. It takes over drawing (a frame callback with priority 1
// stops the usual render), hides what is not part of the picture (the haze ring, the selection highlight, the
// real-time sun, which the photographed sky already holds), and puts everything back when it unmounts.

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";

export interface PhotoProgress { samples: number; target: number }

export interface PhotoProps {
  /** samples per pixel to stop at */
  target: number;
  /** "save now": stop early with what is there */
  finishNow: boolean;
  onProgress: (p: PhotoProgress) => void;
  onDone: (jpeg: string) => void;
  /** the path tracer could not run here: the caller falls back to a snapshot */
  onError: (message: string) => void;
  /** the building's own materials (their textures are kept first) */
  own: THREE.Material[];
}

/** Objects marked with this are left out of a photo. */
export const NO_PHOTO = "noPhoto";

/** The path tracer packs every texture of the scene into one array, and past about a hundred textures it traces
 * nothing at all (the picture comes out black). A photo keeps each material's colour map, which carries the look,
 * and leaves out the relief maps (normal, roughness, metalness, occlusion: subtle at photo distance); if the colour
 * maps alone are still too many, the furniture's go too and it keeps its plain colours. */
const TEXTURE_BUDGET = 64;
const RELIEF_MAPS = ["normalMap", "roughnessMap", "metalnessMap", "aoMap", "bumpMap", "displacementMap", "emissiveMap"] as const;

/** The furniture models store their vertices compressed (16-bit, normalised: KHR_mesh_quantization). The tracer
 * merges every mesh into one geometry, and mixing those with the building's full-precision geometry leaves the
 * whole picture black, so a photo traces full-precision copies; returns how to put the originals back. */
export function fullPrecision(scene: THREE.Scene): () => void {
  const copies = new Map<THREE.BufferGeometry, THREE.BufferGeometry>();
  const swapped: [THREE.Mesh, THREE.BufferGeometry][] = [];
  scene.traverse((o) => {
    const mesh = o as THREE.Mesh;
    if (!mesh.isMesh || !o.visible) return;
    const g = mesh.geometry;
    const packed = Object.values(g.attributes).some((a) => a.normalized || !(a.array instanceof Float32Array) || (a as THREE.InterleavedBufferAttribute).isInterleavedBufferAttribute);
    if (!packed) return;
    let copy = copies.get(g);
    if (!copy) {
      copy = new THREE.BufferGeometry();
      for (const [name, a] of Object.entries(g.attributes)) {
        const out = new Float32Array(a.count * a.itemSize);
        for (let i = 0; i < a.count; i++) for (let k = 0; k < a.itemSize; k++) out[i * a.itemSize + k] = a.getComponent(i, k);
        copy.setAttribute(name, new THREE.BufferAttribute(out, a.itemSize));
      }
      if (g.index) copy.setIndex(new THREE.BufferAttribute(Uint32Array.from(g.index.array as ArrayLike<number>), 1));
      for (const grp of g.groups) copy.addGroup(grp.start, grp.count, grp.materialIndex);
      copies.set(g, copy);
    }
    swapped.push([mesh, g]);
    mesh.geometry = copy;
  });
  return () => {
    for (const [mesh, g] of swapped) mesh.geometry = g;
    for (const c of copies.values()) c.dispose();
  };
}

/** Trims the scene's textures for the tracer; returns how to put them back. */
function trimTextures(scene: THREE.Scene, own: Set<THREE.Material>): () => void {
  const undo: (() => void)[] = [];
  const materials = new Set<THREE.MeshStandardMaterial>();
  scene.traverse((o) => {
    const m = (o as THREE.Mesh).material;
    if (o.visible && (o as THREE.Mesh).isMesh && m) for (const x of [m].flat()) if ((x as THREE.MeshStandardMaterial).isMeshStandardMaterial) materials.add(x as THREE.MeshStandardMaterial);
  });
  const take = (m: THREE.MeshStandardMaterial, key: (typeof RELIEF_MAPS)[number] | "map") => {
    const t = m[key];
    if (!t) return;
    m[key] = null;
    undo.push(() => { m[key] = t; m.needsUpdate = true; });
  };
  for (const m of materials) for (const key of RELIEF_MAPS) take(m, key);
  const maps = [...materials].filter((m) => m.map);
  if (maps.length > TEXTURE_BUDGET) {
    // the building's own finishes first (walls, floors, tiles), then as many furniture colour maps as still fit
    const keep = new Set([...maps.filter((m) => own.has(m)), ...maps.filter((m) => !own.has(m))].slice(0, TEXTURE_BUDGET));
    for (const m of maps) if (!keep.has(m)) take(m, "map");
  }
  return () => { for (const u of undo.reverse()) u(); };
}

type Tracer = {
  renderSample: () => void;
  setScene: (scene: THREE.Scene, camera: THREE.Camera) => unknown;
  dispose: () => void;
  samples: number;
  tiles: THREE.Vector2;
  renderScale: number;
  minSamples: number;
  fadeDuration: number;
  renderDelay: number;
  bounces: number;
  filterGlossyFactor: number;
  textureSize: THREE.Vector2;
  dynamicLowRes: boolean;
};

/** What a photo leaves out (the walkthrough character, the selection outline, the drag preview, the sun's
 * shadow light when the sky lights the scene), hidden in place; returns them so they can be shown again. The finishes
 * are the scene's own: a photo shows the design as it is on screen. */
export function hideForPhoto(scene: THREE.Scene): THREE.Object3D[] {
  const hidden: THREE.Object3D[] = [];
  scene.traverse((o) => {
    const sun = (o as THREE.DirectionalLight).isDirectionalLight && scene.environment !== null && o.userData.sun;
    if (o.visible && (o.userData[NO_PHOTO] || sun)) {
      o.visible = false;
      hidden.push(o);
    }
  });
  return hidden;
}

export function PhotoRenderer({ target, finishNow, onProgress, onDone, onError, own }: PhotoProps) {
  const { gl, scene, camera } = useThree();
  const tracer = useRef<Tracer | null>(null);
  const done = useRef(false);
  const last = useRef(0);
  const finish = useRef(finishNow);
  finish.current = finishNow;
  const ownRef = useRef(own);
  const callbacks = useRef({ onProgress, onDone, onError });
  callbacks.current = { onProgress, onDone, onError };

  useEffect(() => {
    let live = true;
    const hidden = hideForPhoto(scene);
    const fog = scene.fog;
    scene.fog = null;
    const restore = trimTextures(scene, new Set(ownRef.current));
    const restoreGeometry = fullPrecision(scene);
    import("three-gpu-pathtracer").then(({ WebGLPathTracer }) => {
      if (!live) return;
      try {
        const t = new WebGLPathTracer(gl) as unknown as Tracer;
        t.tiles.set(2, 2);
        t.renderScale = 1;
        t.minSamples = 1;
        t.fadeDuration = 0;
        t.renderDelay = 0;
        t.dynamicLowRes = false;
        t.bounces = 6;
        t.filterGlossyFactor = 0.5;
        // every texture is packed into one array at this size: enough for a picture, light on graphics memory
        t.textureSize.set(512, 512);
        t.setScene(scene, camera);
        tracer.current = t;
      } catch (e) {
        callbacks.current.onError(e instanceof Error ? e.message : "The path tracer could not start.");
      }
    }, () => live && callbacks.current.onError("The photo renderer could not be loaded."));
    return () => {
      live = false;
      for (const o of hidden) o.visible = true;
      scene.fog = fog;
      restore();
      restoreGeometry();
      try { tracer.current?.dispose(); } catch { /* an incomplete dispose in the library: the context is kept */ }
      tracer.current = null;
    };
  }, [gl, scene, camera]);

  // priority 1: this callback draws the frame instead of the usual render
  useFrame(() => {
    const t = tracer.current;
    if (!t) {
      gl.render(scene, camera);
      return;
    }
    if (done.current) return;
    try {
      t.renderSample();
    } catch (e) {
      done.current = true;
      callbacks.current.onError(e instanceof Error ? e.message : "The path tracer stopped.");
      return;
    }
    const n = Math.floor(t.samples);
    if (n !== last.current) {
      last.current = n;
      callbacks.current.onProgress({ samples: n, target });
    }
    if (n >= target || (finish.current && n >= 1)) {
      done.current = true;
      // the canvas keeps its drawing buffer, so this frame can be read back as it is
      callbacks.current.onDone(gl.domElement.toDataURL("image/jpeg", 0.92));
    }
  }, 1);
  return null;
}

/** The view as it is, without path tracing (where the path tracer cannot run). */
export function SnapshotNow({ onDone }: { onDone: (jpeg: string) => void }) {
  const { gl, scene, camera } = useThree();
  const taken = useRef(false);
  useFrame(() => {
    gl.render(scene, camera);
    if (taken.current) return;
    taken.current = true;
    onDone(gl.domElement.toDataURL("image/jpeg", 0.92));
  }, 1);
  return null;
}
