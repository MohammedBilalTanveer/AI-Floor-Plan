// Pictures of the themes for the Themes tab: each theme on a living room and on a house front (themeScene.ts: the
// theme's own finishes and textures, the real furniture models, the day sky). The pictures are path-traced ahead of
// time by scripts/render_theme_pictures.mjs into public/3d/themes, and the tab shows those. A theme without one yet
// (a new theme, before the script is run again) is drawn live here instead, rasterised by one small offscreen
// renderer that is released when its queue is empty; each live picture is kept (a JPEG data URL) for the visit.
// Where WebGL is not available (tests, an old device) there is no live picture and the card shows its swatches.

import * as THREE from "three";
import { canLoad } from "../assets";
import { buildThemeScene, type PictureKind } from "./themeScene";

export type { PictureKind } from "./themeScene";
export { pictureFinishes } from "./themeScene";

/** The size the pictures are made at (and their shape everywhere they are shown). */
export const PICTURE_SIZE = { width: 960, height: 600 } as const;
const LIVE = { width: 480, height: 300 } as const;

/** Where a theme's pre-rendered picture is served. */
export const pictureUrl = (themeId: string, kind: PictureKind) => `${import.meta.env.BASE_URL ?? "/"}3d/themes/${themeId}-${kind}.webp`;

let renderer: THREE.WebGLRenderer | null = null;
let queue: Promise<unknown> = Promise.resolve();
let pending = 0;
const pictures = new Map<string, Promise<string | null>>();

function getRenderer(): THREE.WebGLRenderer {
  if (!renderer) {
    renderer = new THREE.WebGLRenderer({ antialias: true, preserveDrawingBuffer: true });
    renderer.setPixelRatio(1.5);
    renderer.setSize(LIVE.width, LIVE.height, false);
    renderer.toneMapping = THREE.AgXToneMapping;
    renderer.toneMappingExposure = 1.1;
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
  }
  return renderer;
}

function release() {
  renderer?.dispose();
  renderer?.forceContextLoss();
  renderer = null;
}

async function draw(themeId: string, kind: PictureKind): Promise<string | null> {
  const built = await buildThemeScene(themeId, kind, "raster", LIVE.width / LIVE.height);
  if (!built) return null;
  try {
    const gl = getRenderer();
    gl.render(built.scene, built.camera);
    return gl.domElement.toDataURL("image/jpeg", 0.86);
  } finally {
    built.dispose();
  }
}

/** A theme's picture drawn live (null where it cannot be drawn), made once per visit. */
export function livePicture(themeId: string, kind: PictureKind): Promise<string | null> {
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
