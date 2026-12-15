// Realistic mode, indoors: the room seen from where you stand, as the light and the reflections of every surface.
//
// The sky photo lights the scene everywhere, so indoors a polished floor reflects the sky and the walls get the
// sky's blue fill. Here the room itself is photographed into a cube (6 small views from eye height, lit by the sun,
// the sky through the windows and the room lights), filtered for rough and glossy surfaces (PMREM), and used as the
// environment while you are in that room: floors, worktops and taps reflect its walls, windows and furniture, and
// the walls get the warm bounce of the room instead of the sky. It is taken again when you move to another room or
// a few metres within one, after the camera has settled; the character, outlines and previews are not in it.
//
// It is rasterised (one bounce, from one point), not traced; Photo remains the path-traced still.

import { useFrame, useThree } from "@react-three/fiber";
import { useEffect, useRef } from "react";
import * as THREE from "three";
import type { BuiltModel } from "./model";
import { roomAt } from "./navigation";
import { NO_PHOTO } from "./Photo";

/** Where to take the room's picture for a camera at x, z on ``storey``: in the room under it, at eye height, a little in
 * from its walls; null outside every room (the garden, a terrace: the sky lights it). */
export function probeSpot(model: BuiltModel, storey: number, x: number, z: number): { x: number; y: number; z: number; room: string } | null {
  const room = roomAt(model, storey, x, z);
  if (!room || ["terrace", "parking", "void", "shaft"].includes(room.type)) return null;
  const st = model.storeys.find((s) => s.storey === storey);
  if (!st) return null;
  const [x0, z0, x1, z1] = room.area;
  const inset = (a: number, b: number, v: number) => (b - a > 0.8 ? Math.min(b - 0.4, Math.max(a + 0.4, v)) : (a + b) / 2);
  const y = Math.min(st.elevation + 1.5, room.ceilingY - 0.3);
  return { x: inset(x0, x1, x), y, z: inset(z0, z1, z), room: room.id };
}

/** Whether a new picture is due: another room, or moved this far within one. */
export const PROBE_MOVE = 2.5;
export function probeDue(last: { x: number; z: number; room: string; key: string } | null, next: { x: number; z: number; room: string }, key: string): boolean {
  if (!last || last.room !== next.room || last.key !== key) return true;
  return Math.hypot(last.x - next.x, last.z - next.z) > PROBE_MOVE;
}

const SIZE = 128;
const SETTLE_S = 0.25;

/** Takes the room's picture when due and hands it to ``onProbe`` (null outside or when off). ``sky`` is the photographed
 * sky's lighting, used while the picture is taken so no picture is lit by the one before. ``version`` changes whenever
 * what the room looks like changes (finishes, furniture, the time of day). */
export function RoomProbe({ model, storey, sky, skyRotation, version, enabled, onProbe }: {
  model: BuiltModel; storey: number; sky: THREE.Texture; skyRotation: number; version: string; enabled: boolean;
  onProbe: (probe: THREE.Texture | null) => void;
}) {
  const gl = useThree((s) => s.gl);
  const scene = useThree((s) => s.scene);
  const rig = useRef<{ target: THREE.WebGLCubeRenderTarget; cube: THREE.CubeCamera; pmrem: THREE.PMREMGenerator } | null>(null);
  const current = useRef<THREE.WebGLRenderTarget | null>(null);
  // the picture before: still the scene's environment until the next frame draws, so freed one picture later
  const previous = useRef<THREE.WebGLRenderTarget | null>(null);
  const last = useRef<{ x: number; z: number; room: string; key: string } | null>(null);
  const still = useRef({ x: 0, z: 0, t: 0 });

  useEffect(() => {
    const target = new THREE.WebGLCubeRenderTarget(SIZE, { type: THREE.HalfFloatType, generateMipmaps: false });
    const cube = new THREE.CubeCamera(0.05, 60, target);
    const pmrem = new THREE.PMREMGenerator(gl);
    rig.current = { target, cube, pmrem };
    return () => {
      target.dispose();
      pmrem.dispose();
      current.current?.dispose();
      previous.current?.dispose();
      current.current = null;
      previous.current = null;
      rig.current = null;
      last.current = null;
    };
  }, [gl]);

  useEffect(() => {
    if (enabled) return;
    last.current = null;
    onProbe(null);
  }, [enabled, onProbe]);

  // the camera of the moment (a view's own camera replaces the default one), read each frame
  useFrame((state, dt) => {
    if (!enabled || !rig.current) return;
    const { x, z } = state.camera.position;
    // wait for the camera to settle: no pictures taken while walking or turning past
    const s = still.current;
    if (Math.hypot(s.x - x, s.z - z) > 0.05) {
      still.current = { x, z, t: 0 };
      return;
    }
    s.t += dt;
    if (s.t < SETTLE_S) return;
    const spot = probeSpot(model, storey, x, z);
    if (!spot) {
      if (last.current) {
        last.current = null;
        onProbe(null);
      }
      return;
    }
    if (!probeDue(last.current, spot, version)) return;
    last.current = { x: spot.x, z: spot.z, room: spot.room, key: version };

    // the picture: lit by the sky (not by the last picture), without the character and the editing aids
    const { cube, target, pmrem } = rig.current;
    const hidden: THREE.Object3D[] = [];
    scene.traverse((o) => {
      if (o.visible && o.userData[NO_PHOTO]) {
        o.visible = false;
        hidden.push(o);
      }
    });
    const env = scene.environment;
    const rotation = scene.environmentRotation.clone();
    scene.environment = sky;
    scene.environmentRotation.set(0, skyRotation, 0);
    cube.position.set(spot.x, spot.y, spot.z);
    cube.update(gl, scene);
    scene.environment = env;
    scene.environmentRotation.copy(rotation);
    for (const o of hidden) o.visible = true;
    const filtered = pmrem.fromCubemap(target.texture);
    previous.current?.dispose();
    previous.current = current.current;
    current.current = filtered;
    onProbe(filtered.texture);
  });

  return null;
}
