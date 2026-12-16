// The scenes the theme pictures are made of: a living room and a house front, each built from the theme's own
// finishes (the same catalogue materials and photo-scanned textures as the 3D view, MaterialLibrary), the real
// furniture models dressed in the theme's sofa fabric and cabinetry (furnitureFinish.ts), and lit by the day sky's
// HDR, turned so the sun comes in through the room's window and falls across the house front.
//
// Two renderers use them: the picture generator (scripts/render_theme_pictures.mjs) path-traces them once into the
// WebP pictures the Themes tab shows (public/3d/themes), and the tab draws them live, rasterised, for a theme that has
// no picture yet. ``mode`` says which: path tracing takes area lights and real glass; rasterising, a sun and fills.

import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { canLoad, loadModel, loadSky, loadTexture, type ModelKey, placeModel, SKY_META } from "../assets";
import { type SlotId, THEME_BY_ID, tokenOf } from "../design/catalog";
import { MaterialLibrary } from "../design/library";
import { dressFurniture } from "../furnitureFinish";
import { setTextureDetail } from "../materials";
import { partsGeometry } from "../mesh";
import type { Box, Part } from "../model";

export type PictureKind = "room" | "front";
export type SceneMode = "trace" | "raster";

/** A box of the scene in a finish: the theme's token for ``slot`` where it sets one, else ``fallback``. */
interface Piece { box: Box; slot: SlotId | null; fallback: string }
/** A furniture model in a box, turned ``yaw``, dressed in the finish of ``slot`` (its own look where null). */
interface Model { key: ModelKey; box: Box; yaw: number; slot: SlotId | null; fallback?: string }

const b = (x0: number, y0: number, z0: number, x1: number, y1: number, z1: number): Box => ({ min: [x0, y0, z0], max: [x1, y1, z1] });

// ---------------------------------------------------------------- the living room
// Local frame: the room spans x -2.8..2.8, z -2.4..2.6, 2.9 m high; the window is in the left wall (x = -2.8), the
// feature wall behind the sofa on the back wall (z = -2.4). The camera stands near the front right corner.
const WIN = { z0: -1.55, z1: 0.35, y0: 0.75, y1: 2.3 };

export function roomPieces(): Piece[] {
  const W = "interiorWall" as const;
  const wall = "plaster_interior";
  return [
    { box: b(-2.8, -0.05, -2.4, 2.8, 0, 2.6), slot: "livingFloor", fallback: "tile_large" },
    { box: b(-2.95, 2.9, -2.55, 2.95, 3.0, 2.75), slot: "ceiling", fallback: "ceiling_white" },
    // back wall and the feature wall on it
    { box: b(-2.95, 0, -2.55, 2.95, 2.9, -2.4), slot: W, fallback: wall },
    { box: b(-1.75, 0, -2.4, 1.15, 2.9, -2.375), slot: "featureWall", fallback: wall },
    // the left wall, round the window opening
    { box: b(-2.95, 0, -2.4, -2.8, WIN.y0, 2.6), slot: W, fallback: wall },
    { box: b(-2.95, WIN.y1, -2.4, -2.8, 2.9, 2.6), slot: W, fallback: wall },
    { box: b(-2.95, WIN.y0, -2.4, -2.8, WIN.y1, WIN.z0), slot: W, fallback: wall },
    { box: b(-2.95, WIN.y0, WIN.z1, -2.8, WIN.y1, 2.6), slot: W, fallback: wall },
    // the walls behind the camera close the room (the light inside is the window's)
    { box: b(2.8, 0, -2.4, 2.95, 2.9, 2.6), slot: W, fallback: wall },
    { box: b(-2.95, 0, 2.6, 2.95, 2.9, 2.75), slot: W, fallback: wall },
    // skirting in the floor's finish
    { box: b(-1.75, 0, -2.375, 2.8, 0.09, -2.36), slot: "livingFloor", fallback: "tile_large" },
    { box: b(-2.8, 0, -2.4, -1.75, 0.09, -2.385), slot: "livingFloor", fallback: "tile_large" },
    { box: b(-2.8, 0, -2.4, -2.785, 0.09, 2.6), slot: "livingFloor", fallback: "tile_large" },
    // the window: frame, a mullion, a stone sill inside
    { box: b(-2.95, WIN.y0, WIN.z0, -2.84, WIN.y0 + 0.06, WIN.z1), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.95, WIN.y1 - 0.06, WIN.z0, -2.84, WIN.y1, WIN.z1), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.95, WIN.y0, WIN.z0, -2.84, WIN.y1, WIN.z0 + 0.06), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.95, WIN.y0, WIN.z1 - 0.06, -2.84, WIN.y1, WIN.z1), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.95, WIN.y0, -0.63, -2.84, WIN.y1, -0.57), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.84, WIN.y0 - 0.04, WIN.z0 - 0.08, -2.66, WIN.y0, WIN.z1 + 0.08), slot: "kitchenCounter", fallback: "counter_stone" },
    // the curtain rod
    { box: b(-2.74, 2.52, WIN.z0 - 0.5, -2.71, 2.55, WIN.z1 + 0.5), slot: "fixtureMetal", fallback: "steel" },
    // a rug under the coffee table
    { box: b(-1.7, 0, -1.5, 0.9, 0.012, 0.3), slot: "rug", fallback: "rug" },
  ];
}

export function roomModels(): Model[] {
  return [
    { key: "sofa", box: b(-1.35, 0, -2.36, 0.75, 0.84, -1.44), yaw: 0, slot: "sofaFabric" },
    { key: "frame", box: b(-0.85, 1.3, -2.375, 0.25, 2.02, -2.33), yaw: 0, slot: null },
    { key: "coffee_table", box: b(-0.95, 0, -0.95, 0.35, 0.4, -0.3), yaw: Math.PI / 2, slot: "cabinetry" },
    { key: "vase", box: b(-0.42, 0.4, -0.72, -0.24, 0.76, -0.54), yaw: 0, slot: null },
    { key: "armchair", box: b(1.2, 0, -1.6, 2.2, 1.04, -0.76), yaw: -Math.PI / 2, slot: "sofaFabric" },
    { key: "plant_large", box: b(-2.72, 0, -2.36, -1.8, 1.45, -1.55), yaw: Math.PI / 4, slot: null },
    { key: "pendant", box: b(-0.6, 1.75, -0.92, -0.06, 2.9, -0.38), yaw: 0, slot: null },
  ];
}

// ---------------------------------------------------------------- the house front
// Local frame: the facade is at z = 0 facing +z, the house 7 m wide (x -3.5..3.5) and 8 m deep, two floors; the camera
// stands at the front right corner of the plot.
export function frontPieces(): Piece[] {
  const X = "exteriorWall" as const;
  const wall = "plaster_exterior";
  const out: Piece[] = [
    { box: b(-14, -0.06, -14, 16, -0.02, 16), slot: null, fallback: "grass" },
    { box: b(-4.2, -0.03, 0, 4.6, 0, 2.4), slot: "paving", fallback: "paving" },
    { box: b(-2.7, -0.03, 2.4, -1.2, 0, 12), slot: "paving", fallback: "paving" },
    { box: b(-3.6, 0, -8.1, 3.6, 0.45, 0.1), slot: "plinth", fallback: "stone_plinth" },
    // two steps up to the door
    { box: b(-2.8, 0, 0.1, -1.0, 0.3, 0.45), slot: "plinth", fallback: "stone_plinth" },
    { box: b(-2.8, 0, 0.45, -1.0, 0.15, 0.8), slot: "plinth", fallback: "stone_plinth" },
    { box: b(-3.5, 0.45, -8, 3.5, 3.3, -0.2), slot: X, fallback: wall },
    { box: b(-3.5, 3.5, -8, 3.5, 6.4, -0.2), slot: X, fallback: wall },
    { box: b(-3.6, 3.3, -8.1, 3.6, 3.5, -0.1), slot: "exteriorTrim", fallback: "plaster_band" },
    // the parapet and its coping
    { box: b(-3.5, 6.4, -8, 3.5, 7.3, -0.2), slot: "exteriorAccent", fallback: "plaster_band" },
    { box: b(-3.58, 7.3, -8.08, 3.58, 7.38, -0.12), slot: "exteriorTrim", fallback: "plaster_band" },
    // a cladding bay on the right, both floors
    { box: b(1.0, 0.45, -0.26, 3.5, 6.4, -0.18), slot: "cladding", fallback: "cladding" },
    // the main door in its stone surround
    { box: b(-2.75, 0.45, -0.24, -1.05, 2.95, -0.16), slot: "plinth", fallback: "stone_plinth" },
    { box: b(-2.5, 0.45, -0.25, -1.3, 2.75, -0.15), slot: "mainDoor", fallback: "timber_main_door" },
    { box: b(-1.48, 1.3, -0.15, -1.44, 1.9, -0.11), slot: "fixtureMetal", fallback: "steel" },
    // the side compound wall with its coping
    { box: b(-6.3, 0, -8, -6.05, 1.5, 9), slot: "compoundWall", fallback: wall },
    { box: b(-6.35, 1.5, -8, -6.0, 1.58, 9), slot: "exteriorTrim", fallback: "plaster_band" },
  ];
  for (const w of FRONT_WINDOWS) {
    const [x0, x1, y0, y1, z] = w;
    // a dark room behind the glass, the frame round it (standing proud of the wall), a sunshade over it
    out.push(
      { box: b(x0, y0, z, x1, y1, z + 0.012), slot: null, fallback: "neighbour_window" },
      { box: b(x0 - 0.06, y0 - 0.06, z, x1 + 0.06, y0, z + 0.1), slot: "windowFrame", fallback: "aluminium_dark" },
      { box: b(x0 - 0.06, y1, z, x1 + 0.06, y1 + 0.06, z + 0.1), slot: "windowFrame", fallback: "aluminium_dark" },
      { box: b(x0 - 0.06, y0, z, x0, y1, z + 0.1), slot: "windowFrame", fallback: "aluminium_dark" },
      { box: b(x1, y0, z, x1 + 0.06, y1, z + 0.1), slot: "windowFrame", fallback: "aluminium_dark" },
      { box: b((x0 + x1) / 2 - 0.025, y0, z, (x0 + x1) / 2 + 0.025, y1, z + 0.08), slot: "windowFrame", fallback: "aluminium_dark" },
      { box: b(x0 - 0.25, y1 + 0.18, z, x1 + 0.25, y1 + 0.26, z + 0.6), slot: "exteriorTrim", fallback: "plaster_band" },
    );
  }
  return out;
}

/** The front's windows: x0, x1, sill, head, and the face they stand on (the wall's, or the cladding's). */
const FRONT_WINDOWS: [number, number, number, number, number][] = [
  [-0.6, 0.6, 1.2, 2.5, -0.2], [-2.7, -0.9, 4.2, 5.7, -0.2], [1.6, 2.9, 4.2, 5.7, -0.18],
];
/** The panes of the front's windows, in their frames. */
const FRONT_GLASS: Box[] = FRONT_WINDOWS.map(([x0, x1, y0, y1, z]) => b(x0, y0, z + 0.045, x1, y1, z + 0.05));
const ROOM_GLASS: Box[] = [b(-2.9, WIN.y0, WIN.z0, -2.89, WIN.y1, WIN.z1)];

export function frontModels(): Model[] {
  return [
    { key: "planter", box: b(-3.45, 0, 0.35, -2.85, 0.5, 0.75), yaw: 0, slot: null },
    { key: "plant_large", box: b(-3.5, 0.3, 0.3, -2.8, 1.5, 0.8), yaw: 0, slot: null },
    { key: "planter", box: b(-0.9, 0, 0.35, -0.3, 0.5, 0.75), yaw: 0, slot: null },
    { key: "plant_large", box: b(-0.95, 0.3, 0.3, -0.25, 1.5, 0.8), yaw: 1.2, slot: null },
  ];
}

// ---------------------------------------------------------------- views
interface View { eye: [number, number, number]; look: [number, number, number]; fov: number }
export const VIEWS: Record<PictureKind, View> = {
  room: { eye: [2.25, 1.32, 2.3], look: [-1.05, 1.02, -1.45], fov: 60 },
  front: { eye: [9.0, 1.65, 12.5], look: [-0.4, 3.4, -1.6], fov: 40 },
};

/** The way the sky is turned for each picture: the day sky's sun comes in through the room's window (whose outward
 * face looks along -x) and falls on the front from its left (the facade looks along +z). */
function skyYaw(kind: PictureKind): number {
  const [sx, , sz] = SKY_META.day.sun;
  const world = Math.atan2(sx, sz);
  const local = kind === "room" ? Math.atan2(-1, 0.25) : Math.atan2(-0.55, 1);
  return world - local;
}

/** The finish each piece and model of a picture takes in a theme. */
export function pictureFinishes(themeId: string, kind: PictureKind): string[] {
  const theme = THEME_BY_ID.get(themeId);
  const pieces = kind === "room" ? roomPieces() : frontPieces();
  const models = kind === "room" ? roomModels() : frontModels();
  return [...pieces, ...models.filter((m) => m.slot)].map((p) => (p.slot && theme?.finishes[p.slot]) || p.fallback || "plaster_interior");
}

export interface ThemeScene {
  scene: THREE.Scene;
  camera: THREE.PerspectiveCamera;
  dispose: () => void;
}

/** Every map the finishes need, at the level asked for, loaded (so a picture is never taken before its textures). */
async function texturesReady(library: MaterialLibrary, ids: string[], hd: boolean) {
  const loads: Promise<unknown>[] = [];
  for (const id of new Set(ids)) {
    const m = library.get(id);
    const t = tokenOf(id.split("~")[0]);
    const key = t?.tex ?? (m.userData.tex as { key?: string } | undefined)?.key;
    if (!key) continue;
    for (const map of ["diff", "nor", "rough"] as const) {
      const p = loadTexture(key as Parameters<typeof loadTexture>[0], map);
      if (p) loads.push(p.catch(() => undefined));
    }
    if (hd) {
      setTextureDetail(m, true, 8);
      for (const map of ["diff", "nor", "rough", "ao"] as const) {
        const p = loadTexture(key as Parameters<typeof loadTexture>[0], map, true);
        if (p) loads.push(p.catch(() => undefined));
      }
    }
  }
  await Promise.all(loads);
  // the materials take their maps in handlers queued on the same loads: let those run first
  await new Promise((r) => setTimeout(r, 0));
}

/** Clear glass: real transmission for the path tracer, a faint see-through pane for the rasteriser. */
function glassMaterial(mode: SceneMode, tint: string): THREE.Material {
  if (mode === "trace") {
    return new THREE.MeshPhysicalMaterial({ color: tint, metalness: 0, roughness: 0.02, transmission: 1, ior: 1.5, thickness: 0.006, side: THREE.DoubleSide });
  }
  return new THREE.MeshStandardMaterial({ color: tint, metalness: 0.1, roughness: 0.05, transparent: true, opacity: 0.18, depthWrite: false, side: THREE.DoubleSide });
}

/** A theme's room or house front, ready to render: every model and texture loaded, the sky in place. Null where
 * the 3D assets cannot load (tests) or the theme is unknown. */
export async function buildThemeScene(themeId: string, kind: PictureKind, mode: SceneMode, aspect: number): Promise<ThemeScene | null> {
  const theme = THEME_BY_ID.get(themeId);
  if (!theme || !canLoad()) return null;
  const library = new MaterialLibrary(theme.preset);
  const geometries: THREE.BufferGeometry[] = [];
  const own: THREE.Material[] = [];
  const pieces = kind === "room" ? roomPieces() : frontPieces();
  const models = kind === "room" ? roomModels() : frontModels();
  const finishes = pictureFinishes(themeId, kind);
  const pick = (slot: SlotId | null, fallback = "plaster_interior") => (slot && theme.finishes[slot]) || fallback;

  const [sky, gltfs] = await Promise.all([
    loadSky("day"),
    Promise.all(models.map((m) => loadModel(m.key).catch(() => null))),
    texturesReady(library, finishes, mode === "trace"),
  ]);

  const scene = new THREE.Scene();
  const room = new THREE.Group();
  room.rotation.y = 0;
  scene.add(room);
  scene.background = sky.background;
  scene.environment = sky.environment;
  // turning the sky (rather than the house) keeps every texture the right way up
  const yaw = skyYaw(kind);
  scene.backgroundRotation.set(0, -yaw, 0);
  scene.environmentRotation.set(0, -yaw, 0);
  scene.environmentIntensity = kind === "room" ? 1 : 0.9;
  scene.backgroundIntensity = 1;

  pieces.forEach((p, i) => {
    const part: Part = { id: `pic:${i}`, name: `Piece_${i}`, layer: "furniture", material: "plaster_interior", storey: 0, box: p.box };
    const g = partsGeometry([part]).geometry;
    geometries.push(g);
    const id = pick(p.slot, p.fallback);
    let m: THREE.Material = library.get(id);
    if (p.fallback === "neighbour_window") {
      m = new THREE.MeshStandardMaterial({ color: "#2a2622", roughness: 0.9 });
      own.push(m);
    }
    const mesh = new THREE.Mesh(g, m);
    mesh.castShadow = true;
    mesh.receiveShadow = true;
    room.add(mesh);
  });

  const glassTint = tokenOf(pick("glass", "clear_glass"))?.color ?? "#dfe9ee";
  const glass = glassMaterial(mode, glassTint);
  own.push(glass);
  for (const box of kind === "room" ? ROOM_GLASS : FRONT_GLASS) {
    const g = partsGeometry([{ id: "pic:glass", name: "Glass", layer: "furniture", material: "clear_glass", storey: 0, box }]).geometry;
    geometries.push(g);
    room.add(new THREE.Mesh(g, glass));
  }

  models.forEach((m, i) => {
    const gltf = gltfs[i] as GLTF | null;
    if (!gltf) return;
    const part: Part = { id: `pic:m${i}`, name: m.key, layer: "furniture", material: "plaster_interior", storey: 0, box: m.box, model: { key: m.key, yaw: m.yaw } };
    const o = placeModel(part, gltf);
    if (m.slot) dressFurniture(o, library.get(pick(m.slot, m.fallback)));
    o.traverse((c) => { c.castShadow = true; c.receiveShadow = true; });
    room.add(o);
  });

  if (kind === "room") {
    // drapes either side of the window: folded cloth in the curtain finish
    const cloth = library.get(pick("curtain", "curtain"));
    for (const [z0, z1] of [[WIN.z0 - 0.5, WIN.z0 + 0.05], [WIN.z1 - 0.05, WIN.z1 + 0.5]]) {
      const g = drape(z1 - z0, 2.48, 7);
      geometries.push(g);
      const mesh = new THREE.Mesh(g, cloth);
      mesh.rotation.y = Math.PI / 2;
      mesh.position.set(-2.69, 0.04, (z0 + z1) / 2);
      mesh.castShadow = true;
      mesh.receiveShadow = true;
      room.add(mesh);
    }
  }

  // lights: the sky lights everything; inside, a ceiling panel (or a lamp) and the pendant's bulb add the room's own
  if (kind === "room") {
    if (mode === "trace") {
      const panel = new THREE.RectAreaLight("#ffeedd", 3.2, 2.2, 2.2);
      panel.position.set(0.1, 2.88, -0.1);
      panel.lookAt(0.1, 0, -0.1);
      room.add(panel);
    } else {
      const sun = new THREE.DirectionalLight("#fff1dc", 2.2);
      sun.position.set(-7, 6, -1.2);
      sun.target.position.set(-0.8, 0, -0.6);
      sun.castShadow = true;
      sun.shadow.mapSize.set(1024, 1024);
      sun.shadow.bias = -0.0004;
      const c = sun.shadow.camera as THREE.OrthographicCamera;
      [c.left, c.right, c.top, c.bottom, c.near, c.far] = [-5, 5, 5, -5, 0.5, 20];
      const lamp = new THREE.PointLight("#ffe2bf", 6, 9, 1.6);
      lamp.position.set(0.2, 2.5, -0.2);
      room.add(sun, sun.target, lamp, new THREE.HemisphereLight("#f3f0ea", "#8d7a66", 0.6));
    }
  } else if (mode === "raster") {
    const [sx, sy, sz] = SKY_META.day.sun;
    const v = new THREE.Vector3(sx, sy, sz).applyAxisAngle(new THREE.Vector3(0, 1, 0), -yaw).multiplyScalar(30);
    const sun = new THREE.DirectionalLight("#fff4e2", 3);
    sun.position.copy(v);
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    sun.shadow.bias = -0.0005;
    const c = sun.shadow.camera as THREE.OrthographicCamera;
    [c.left, c.right, c.top, c.bottom, c.near, c.far] = [-14, 14, 14, -14, 1, 70];
    room.add(sun);
  }

  const view = VIEWS[kind];
  const camera = new THREE.PerspectiveCamera(view.fov, aspect, 0.05, 200);
  camera.position.set(...view.eye);
  camera.lookAt(...view.look);
  camera.updateMatrixWorld();
  scene.updateMatrixWorld(true);
  return {
    scene,
    camera,
    dispose: () => {
      geometries.forEach((g) => g.dispose());
      own.forEach((m) => m.dispose());
      library.dispose();
    },
  };
}

/** A hanging curtain ``width`` wide and ``height`` tall, gathered in ``folds`` soft folds, its texture at real size. */
export function drape(width: number, height: number, folds: number): THREE.BufferGeometry {
  const g = new THREE.PlaneGeometry(width, height, folds * 8, 1);
  const pos = g.attributes.position as THREE.BufferAttribute;
  const uv = g.attributes.uv as THREE.BufferAttribute;
  for (let i = 0; i < pos.count; i++) {
    const x = pos.getX(i);
    const t = (x / width + 0.5) * folds * Math.PI * 2;
    pos.setZ(i, Math.sin(t) * 0.045);
    pos.setY(i, pos.getY(i) + height / 2);
    uv.setXY(i, uv.getX(i) * width * 1.6, uv.getY(i) * height);
  }
  g.computeVertexNormals();
  return g;
}
