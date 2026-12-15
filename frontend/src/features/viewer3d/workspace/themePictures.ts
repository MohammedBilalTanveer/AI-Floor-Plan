// Pictures of the themes for the Themes tab: each theme rendered on a small room (its floor, walls, feature wall,
// ceiling, door, window, sofa, rug and cabinet) and on a house front (its exterior walls, bands, cladding, plinth,
// main door, window frames, glass, compound wall and paving). They are drawn with the same finishes and textures as
// the 3D view (MaterialLibrary), so a card shows what the theme will look like, not a mock-up.
//
// One small offscreen renderer draws them one after another and is released when the queue is empty; each picture
// is kept (as a JPEG data URL) for the rest of the visit. Where WebGL is not available (tests, an old device) there is
// no picture and the card keeps its swatch strip.

import * as THREE from "three";
import { RoomEnvironment } from "three/examples/jsm/environments/RoomEnvironment.js";
import { canLoad, loadTexture } from "../assets";
import { type SlotId, THEME_BY_ID, tokenOf } from "../design/catalog";
import { MaterialLibrary } from "../design/library";
import type { Box, Part } from "../model";
import { partsGeometry } from "../mesh";

export type PictureKind = "room" | "front";

export const PICTURE_SIZE = { width: 320, height: 200 } as const;

interface Piece { box: Box; slot: SlotId | null; fallback: string; cast?: boolean }

const b = (x0: number, y0: number, z0: number, x1: number, y1: number, z1: number): Box => ({ min: [x0, y0, z0], max: [x1, y1, z1] });

/** A corner of a living room: the camera stands in the room and looks into the corner. */
export function roomPieces(): Piece[] {
  return [
    { box: b(-2.6, -0.05, -2.2, 2.6, 0, 2.4), slot: "livingFloor", fallback: "tile_large" },
    { box: b(-2.75, 0, -2.35, 2.6, 2.9, -2.2), slot: "interiorWall", fallback: "plaster_interior" },
    { box: b(-0.9, 0, -2.2, 1.0, 2.9, -2.17), slot: "featureWall", fallback: "plaster_interior" },
    { box: b(-2.75, 0, -2.2, -2.6, 2.9, 2.4), slot: "interiorWall", fallback: "plaster_interior" },
    { box: b(-2.75, 2.9, -2.35, 2.6, 2.95, 2.4), slot: "ceiling", fallback: "ceiling_white" },
    // the door on the side wall: frame and leaf
    { box: b(-2.6, 0, 0.55, -2.52, 2.15, 0.62), slot: "doorFrame", fallback: "door_frame" },
    { box: b(-2.6, 0, 1.48, -2.52, 2.15, 1.55), slot: "doorFrame", fallback: "door_frame" },
    { box: b(-2.6, 2.08, 0.55, -2.52, 2.15, 1.55), slot: "doorFrame", fallback: "door_frame" },
    { box: b(-2.6, 0.01, 0.62, -2.56, 2.08, 1.48), slot: "internalDoor", fallback: "timber_door" },
    // the window on the back wall: frame round the glass
    { box: b(1.35, 0.9, -2.2, 2.35, 0.97, -2.12), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(1.35, 2.13, -2.2, 2.35, 2.2, -2.12), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(1.35, 0.9, -2.2, 1.42, 2.2, -2.12), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(2.28, 0.9, -2.2, 2.35, 2.2, -2.12), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(1.42, 0.97, -2.19, 2.28, 2.13, -2.17), slot: "glass", fallback: "clear_glass" },
    // a rug, a three-seat sofa and a low cabinet
    { box: b(-1.6, 0, -0.9, 1.0, 0.012, 1.0), slot: "rug", fallback: "rug" },
    { box: b(-1.4, 0.1, 0.9, 0.9, 0.45, 1.75), slot: "sofaFabric", fallback: "fabric_sofa", cast: true },
    { box: b(-1.4, 0.45, 1.5, 0.9, 0.9, 1.75), slot: "sofaFabric", fallback: "fabric_sofa", cast: true },
    { box: b(-1.55, 0.1, 0.9, -1.4, 0.65, 1.75), slot: "sofaFabric", fallback: "fabric_sofa", cast: true },
    { box: b(0.9, 0.1, 0.9, 1.05, 0.65, 1.75), slot: "sofaFabric", fallback: "fabric_sofa", cast: true },
    { box: b(-0.8, 0.12, -2.17, 0.9, 0.6, -1.75), slot: "cabinetry", fallback: "wood_furniture", cast: true },
  ];
}

/** A corner of a house front on its plot: walls, a band at each floor, cladding, plinth, main door and a window. */
export function frontPieces(): Piece[] {
  return [
    { box: b(-9, -0.06, -7, 11, -0.02, 10), slot: null, fallback: "grass" },
    { box: b(-3.8, -0.03, 0, 3.8, 0, 1.6), slot: "paving", fallback: "paving" },
    { box: b(-2.6, -0.03, 1.6, -1.1, 0, 10), slot: "paving", fallback: "paving" },
    { box: b(-3.5, 0, -3.5, 3.5, 0.45, 0), slot: "plinth", fallback: "stone_plinth" },
    { box: b(-3.5, 0.45, -3.5, 3.5, 6.4, -0.2), slot: "exteriorWall", fallback: "plaster_exterior" },
    { box: b(0.8, 0.45, -0.24, 3.5, 6.4, -0.08), slot: "cladding", fallback: "cladding" },
    { box: b(-3.6, 3.3, -3.6, 3.6, 3.5, 0.0), slot: "exteriorTrim", fallback: "plaster_band" },
    { box: b(-3.6, 6.4, -3.6, 3.6, 6.9, 0.05), slot: "exteriorAccent", fallback: "plaster_band" },
    // the main door, in a stone surround
    { box: b(-2.5, 0.45, -0.22, -1.2, 2.75, -0.12), slot: "mainDoor", fallback: "timber_main_door" },
    { box: b(-2.7, 0.45, -0.2, -1.0, 2.95, -0.16), slot: "plinth", fallback: "stone_plinth" },
    // a window upstairs: frame and glass
    { box: b(-2.6, 4.2, -0.22, -0.6, 5.7, -0.14), slot: "windowFrame", fallback: "aluminium_dark" },
    { box: b(-2.5, 4.3, -0.16, -0.7, 5.6, -0.12), slot: "glass", fallback: "clear_glass" },
    // the compound wall along the side of the plot
    { box: b(-6.2, 0, -3, -5.95, 1.5, 7), slot: "compoundWall", fallback: "plaster_exterior" },
  ];
}

const VIEWS: Record<PictureKind, { eye: [number, number, number]; look: [number, number, number]; fov: number; sky: string }> = {
  room: { eye: [2.1, 1.55, 2.25], look: [-0.9, 1.0, -1.2], fov: 62, sky: "#cfe3f2" },
  front: { eye: [7.5, 1.7, 10.5], look: [-0.6, 3.0, -1.5], fov: 45, sky: "#a9c9e8" },
};

/** The finish each piece of a picture takes in a theme (its own token where the theme sets the slot). */
export function pictureFinishes(themeId: string, kind: PictureKind): string[] {
  const theme = THEME_BY_ID.get(themeId);
  return (kind === "room" ? roomPieces() : frontPieces()).map((p) => (p.slot && theme?.finishes[p.slot]) || p.fallback);
}

let renderer: THREE.WebGLRenderer | null = null;
let environment: THREE.Texture | null = null;
let queue: Promise<unknown> = Promise.resolve();
let pending = 0;
const pictures = new Map<string, Promise<string | null>>();

function getRenderer(): THREE.WebGLRenderer {
  if (!renderer) {
    renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(2);
    renderer.setSize(PICTURE_SIZE.width, PICTURE_SIZE.height, false);
    renderer.toneMapping = THREE.NeutralToneMapping;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    const pmrem = new THREE.PMREMGenerator(renderer);
    environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
    pmrem.dispose();
  }
  return renderer;
}

function release() {
  environment?.dispose();
  environment = null;
  renderer?.dispose();
  renderer?.forceContextLoss();
  renderer = null;
}

/** Every texture map the finishes need, loaded (so the picture is not taken before its textures arrive). */
async function texturesFor(ids: string[]) {
  const loads: Promise<unknown>[] = [];
  for (const id of new Set(ids)) {
    const t = tokenOf(id.split("~")[0]);
    if (!t?.tex) continue;
    for (const map of ["diff", "nor", "rough"] as const) {
      const p = loadTexture(t.tex, map);
      if (p) loads.push(p.catch(() => undefined));
    }
  }
  await Promise.all(loads);
  // the materials attach their maps in handlers queued on the same loads: let those run first
  await new Promise((r) => setTimeout(r, 0));
}

async function draw(themeId: string, kind: PictureKind): Promise<string | null> {
  const theme = THEME_BY_ID.get(themeId);
  if (!theme) return null;
  const library = new MaterialLibrary(theme.preset);
  const pieces = kind === "room" ? roomPieces() : frontPieces();
  const finishes = pictureFinishes(themeId, kind);
  const materials = finishes.map((id) => library.get(id));
  const scene = new THREE.Scene();
  const geometries: THREE.BufferGeometry[] = [];
  try {
    await texturesFor(finishes);
    const gl = getRenderer();
    const view = VIEWS[kind];
    scene.background = new THREE.Color(view.sky);
    scene.environment = environment;
    scene.environmentIntensity = kind === "room" ? 0.55 : 0.8;
    pieces.forEach((p, i) => {
      const part: Part = { id: `pic:${i}`, name: `Piece_${i}`, layer: "furniture", material: "plaster_interior", storey: 0, box: p.box };
      const g = partsGeometry([part]).geometry;
      geometries.push(g);
      const mesh = new THREE.Mesh(g, materials[i]);
      mesh.castShadow = !!p.cast || kind === "front";
      mesh.receiveShadow = true;
      scene.add(mesh);
    });
    const sun = new THREE.DirectionalLight("#fff4e2", kind === "room" ? 1.4 : 2.6);
    sun.position.set(kind === "room" ? 3 : 9, kind === "room" ? 5 : 12, kind === "room" ? -1 : 7);
    sun.castShadow = true;
    sun.shadow.mapSize.set(1024, 1024);
    sun.shadow.bias = -0.0005;
    const c = sun.shadow.camera as THREE.OrthographicCamera;
    [c.left, c.right, c.top, c.bottom, c.near, c.far] = [-9, 9, 9, -9, 0.5, 40];
    scene.add(sun, new THREE.HemisphereLight("#dfe9f5", "#8a7a66", 0.35));
    // the room's ceiling light: a warm lamp under the ceiling (lighting the ceiling and the far corner)
    if (kind === "room") {
      const lamp = new THREE.PointLight("#ffe2bf", 5, 9, 1.6);
      lamp.position.set(0, 2.55, 0);
      scene.add(lamp);
    }
    const camera = new THREE.PerspectiveCamera(view.fov, PICTURE_SIZE.width / PICTURE_SIZE.height, 0.05, 80);
    camera.position.set(...view.eye);
    camera.lookAt(...view.look);
    gl.render(scene, camera);
    return gl.domElement.toDataURL("image/jpeg", 0.86);
  } finally {
    geometries.forEach((g) => g.dispose());
    library.dispose();
  }
}

/** A picture of a theme (null where it cannot be drawn), made once per visit. */
export function themePicture(themeId: string, kind: PictureKind): Promise<string | null> {
  const key = `${themeId}|${kind}`;
  let p = pictures.get(key);
  if (p) return p;
  if (!canLoad() || typeof document === "undefined") return Promise.resolve(null);
  pending++;
  p = queue.then(() => draw(themeId, kind)).catch(() => null).finally(() => {
    if (--pending === 0) release();
  });
  queue = p;
  pictures.set(key, p);
  return p;
}
