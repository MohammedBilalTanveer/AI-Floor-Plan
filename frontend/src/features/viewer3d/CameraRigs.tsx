// The camera for each view and how it moves:
//   exterior, cutaway  orbit round the building (drag), zoom (scroll), pan (right-drag); a chosen side frames it
//   top                plan of one floor, north up to start: turn and tilt (drag, or the on-screen buttons) to see the
//                      floor from any side, pan (right-drag or Shift+drag) on the floor, zoom to the pointer (scroll)
//   interior           stand in a room and look round in place (drag), zoom the lens (scroll)
//   walk               look round (drag) and walk (W A S D / arrows / on-screen buttons), stopped by walls and
//                      furniture, stepping down to the ground outside, teleported by the "Go to" menu and stairs
//   character          the same walking, seen from above and behind a character (CharacterRig.tsx)

import { OrbitControls, OrthographicCamera, PerspectiveCamera } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { type MutableRefObject, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitImpl } from "three-stdlib";
import type { BuildingPlan } from "../../lib/types";
import type { BuiltModel, RoomInfo } from "./model";
import { CharacterRig } from "./CharacterRig";
import { RUN_SPEED, useWalkKeys, WALK_SPEED } from "./walking";
import {
  EYE, FOV, framing, groundAt, INTERIOR_FOV, type Mode, obstaclesFor, roomAt, type Spot, startSpot, stepWalker, storeyReached, type View,
} from "./navigation";

export interface WalkInput {
  forward: number;
  turn: number;
  strafe: number;
  /** 1 while the on-screen Run button is on */
  run?: number;
}

/** A jump of the walker to a spot on a storey (the "Go to" menu, the stairs); ``n`` tells repeats apart. */
export interface Teleport extends Spot { storey: number; n: number }

export interface RigProps {
  model: BuiltModel;
  plan: BuildingPlan;
  mode: Mode;
  focus: number;
  selected: string | null;
  /** bumped to frame the view again */
  resetKey: number;
  /** a side of the building chosen outside */
  view: View | null;
  walk: MutableRefObject<WalkInput>;
  teleport: Teleport | null;
  onRoom?: (room: RoomInfo | null) => void;
  /** the walker climbed or went down the stairs to another storey */
  onStorey?: (storey: number) => void;
  /** the Top view's on-screen buttons pressed so far (zoom, turn, tilt), oldest first; ``n`` counts them, so presses
   * that arrive together are each carried out, in order */
  topCommands?: TopCommand[];
}

export type TopAction = "zoom-in" | "zoom-out" | "turn-left" | "turn-right" | "tilt" | "flat";
export interface TopCommand { action: TopAction; n: number }

/** The Top view's limits: how far in and out it zooms (times the zoom that fits the plot), how far it tilts from
 * straight down (never towards side-on, where the one floor shown would float with nothing round it), how far it is
 * tilted by the Tilt button, and how far its camera stands from the floor (orthographic: the distance changes nothing
 * on screen, but the haze is counted from it). Straight down is a hair off vertical so the plan keeps the turn given
 * to it (exactly vertical has no "which way is up"). */
export const TOP = {
  minZoom: 0.5, maxZoom: 16, flat: 0.001, tilted: (55 * Math.PI) / 180, maxTilt: (65 * Math.PI) / 180, step: 1.35, distance: 60,
} as const;

/** Where the Top view may look: a point on the floor in focus (``y``), kept over the plot (``x0 z0 x1 z1``) and a
 * margin round it, so panning never leaves the house for empty land or slides the view up or down off the floor. */
export function clampTopTarget(target: THREE.Vector3, footprint: readonly [number, number, number, number], y: number, margin = 4): THREE.Vector3 {
  const [x0, z0, x1, z1] = footprint;
  return new THREE.Vector3(
    THREE.MathUtils.clamp(target.x, x0 - margin, x1 + margin),
    y,
    THREE.MathUtils.clamp(target.z, z0 - margin, z1 + margin),
  );
}

/** Where the Top camera stands for a tilt ``phi`` (from straight down) and a turn ``theta`` (0: north up), at
 * ``distance`` from ``target``. */
export function topCameraPosition(target: THREE.Vector3, phi: number, theta: number, distance: number): THREE.Vector3 {
  return new THREE.Vector3().setFromSphericalCoords(distance, phi, theta).add(target);
}

/** The camera and its controls for a mode. Each camera kind gets its own controls, created once the camera
 * exists (controls built against a camera that is being swapped out would break the canvas). */
export function CameraRig(props: RigProps) {
  switch (props.mode) {
    case "top": return <TopRig key="top" {...props} />;
    case "interior": return <InteriorRig key="interior" {...props} />;
    case "walk": return <WalkRig key="walk" {...props} />;
    case "character": return <CharacterRig key="character" {...props} />;
    default: return <OrbitRig key="orbit" {...props} />;
  }
}

/** One floor from above, orthographic (no perspective distortion): north up and straight down to start, as on the
 * 2D sheet; then turned and tilted (drag, or the buttons) to look at the floor from any side, panned along the floor
 * (right-drag, Shift+drag, two fingers) and zoomed to the pointer (scroll). Another floor keeps the zoom, turn and
 * tilt: the camera only moves up or down. */
function TopRig({ model, focus, resetKey, topCommands }: RigProps) {
  const [cam, setCam] = useState<THREE.OrthographicCamera | null>(null);
  const controls = useRef<OrbitImpl>(null);
  const size = useThree((s) => s.size);
  const [x0, z0, x1, z1] = model.footprint;
  const fit = Math.min(size.width / ((x1 - x0) * 1.2), size.height / ((z1 - z0) * 1.2));
  const elevation = (model.storeys.find((s) => s.storey === focus) ?? model.storeys[0]).elevation;
  const framed = useRef<number | null>(null);
  // frame the plot: on entering the view, on Reset, or when the plot changes
  useEffect(() => {
    if (!cam) return;
    const target = new THREE.Vector3((x0 + x1) / 2, elevation, (z0 + z1) / 2);
    cam.up.set(0, 1, 0);
    cam.position.copy(topCameraPosition(target, TOP.flat, 0, TOP.distance));
    cam.zoom = fit;
    cam.lookAt(target);
    cam.updateProjectionMatrix();
    controls.current?.target.copy(target);
    controls.current?.update();
    framed.current = elevation;
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, resetKey, x0, x1, z0, z1]);
  // another floor: the same view, moved up or down to it
  useEffect(() => {
    const c = controls.current;
    if (!cam || !c || framed.current === null || framed.current === elevation) return;
    const dy = elevation - c.target.y;
    c.target.y += dy;
    cam.position.y += dy;
    c.update();
    framed.current = elevation;
  }, [cam, elevation]);
  // panning stays on the floor in focus and over the plot (the camera moves with the point it looks at)
  const keep = () => {
    const c = controls.current;
    if (!cam || !c) return;
    const want = clampTopTarget(c.target, model.footprint, framed.current ?? elevation);
    if (want.distanceToSquared(c.target) < 1e-8) return;
    cam.position.add(want.clone().sub(c.target));
    c.target.copy(want);
  };
  // the zoom limits follow the window
  useEffect(() => {
    if (!controls.current) return;
    controls.current.minZoom = fit * TOP.minZoom;
    controls.current.maxZoom = fit * TOP.maxZoom;
  }, [fit, cam]);
  // the on-screen buttons: each press not carried out yet (none from before the view opened)
  const done = useRef(topCommands?.length ? topCommands[topCommands.length - 1].n : 0);
  const last = topCommands?.length ? topCommands[topCommands.length - 1].n : 0;
  useEffect(() => {
    const c = controls.current;
    if (!cam || !c || !topCommands) return;
    for (const cmd of topCommands) {
      if (cmd.n <= done.current) continue;
      done.current = cmd.n;
      const sph = new THREE.Spherical().setFromVector3(cam.position.clone().sub(c.target));
      switch (cmd.action) {
        case "zoom-in": case "zoom-out": {
          const k = cmd.action === "zoom-in" ? TOP.step : 1 / TOP.step;
          cam.zoom = THREE.MathUtils.clamp(cam.zoom * k, fit * TOP.minZoom, fit * TOP.maxZoom);
          cam.updateProjectionMatrix();
          break;
        }
        case "turn-left": case "turn-right":
          sph.theta += (cmd.action === "turn-left" ? -1 : 1) * (Math.PI / 2);
          cam.position.copy(topCameraPosition(c.target, sph.phi, sph.theta, sph.radius));
          break;
        case "tilt": case "flat":
          cam.position.copy(topCameraPosition(c.target, cmd.action === "tilt" ? TOP.tilted : TOP.flat, sph.theta, sph.radius));
          break;
      }
      cam.lookAt(c.target);
      c.update();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, last]);
  return (
    <>
      <OrthographicCamera ref={setCam} makeDefault near={0.1} far={500} />
      {cam && (
        // drag turns and tilts (Shift, Ctrl or ⌘ with it pans); panning slides along the floor, not up the screen
        <OrbitControls ref={controls} camera={cam} makeDefault screenSpacePanning={false} zoomToCursor zoomSpeed={2} rotateSpeed={0.7}
          minPolarAngle={TOP.flat} maxPolarAngle={TOP.maxTilt} minZoom={fit * TOP.minZoom} maxZoom={fit * TOP.maxZoom}
          mouseButtons={{ LEFT: THREE.MOUSE.ROTATE, MIDDLE: THREE.MOUSE.DOLLY, RIGHT: THREE.MOUSE.PAN }}
          touches={{ ONE: THREE.TOUCH.ROTATE, TWO: THREE.TOUCH.DOLLY_PAN }} onChange={keep} />
      )}
    </>
  );
}

/** Orbiting the building (exterior) or the floor in focus (cutaway). */
function OrbitRig({ model, plan, mode, focus, selected, resetKey, view }: RigProps) {
  const [cam, setCam] = useState<THREE.PerspectiveCamera | null>(null);
  const controls = useRef<OrbitImpl>(null);
  const b = model.bounds;
  // re-frame on a new mode, floor, side, explicit reset, or when the building's size changes noticeably
  const sizeKey = [b.max[0] - b.min[0], b.max[1] - b.min[1], b.max[2] - b.min[2]].map((v) => Math.round(v * 2)).join(",");
  useEffect(() => {
    if (!cam) return;
    const f = framing(model, plan, mode, focus, selected, mode === "exterior" ? view : null);
    cam.position.copy(f.position);
    cam.up.set(0, 1, 0);
    cam.near = 0.2;
    cam.fov = FOV;
    cam.far = 4000;
    cam.updateProjectionMatrix();
    if (controls.current) {
      controls.current.target.copy(f.target);
      controls.current.maxDistance = f.maxDistance;
      controls.current.update();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, mode, focus, resetKey, sizeKey, view]);
  return (
    <>
      <PerspectiveCamera ref={setCam} makeDefault fov={FOV} />
      {cam && (
        <OrbitControls ref={controls} camera={cam} makeDefault enableDamping dampingFactor={0.08} rotateSpeed={0.6}
          maxPolarAngle={Math.PI / 2 - 0.04} minDistance={2} />
      )}
    </>
  );
}

/** Dragging on the view turns the head (as if grabbing the scene, like a street-level photo viewer); scroll
 * zooms the lens when ``zoom`` is set. Works with a mouse, a pen and a finger, with no pointer lock. */
function useDragLook(camera: THREE.PerspectiveCamera | null, zoom: boolean) {
  const gl = useThree((s) => s.gl);
  useEffect(() => {
    if (!camera) return;
    const el = gl.domElement;
    const touchAction = el.style.touchAction;
    el.style.touchAction = "none";
    let drag: { id: number; x: number; y: number; yaw: number; pitch: number } | null = null;
    const down = (e: PointerEvent) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      const r = new THREE.Euler().setFromQuaternion(camera.quaternion, "YXZ");
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, yaw: r.y, pitch: r.x };
    };
    const move = (e: PointerEvent) => {
      if (!drag || e.pointerId !== drag.id) return;
      // one pixel of drag turns the view by one pixel's worth of the lens
      const k = ((camera.fov * Math.PI) / 180) / Math.max(1, el.clientHeight);
      const yaw = drag.yaw + (e.clientX - drag.x) * k;
      const pitch = Math.max(-1.35, Math.min(1.35, drag.pitch + (e.clientY - drag.y) * k));
      camera.rotation.set(pitch, yaw, 0, "YXZ");
    };
    const up = (e: PointerEvent) => { if (drag && e.pointerId === drag.id) drag = null; };
    const wheel = (e: WheelEvent) => {
      if (!zoom) return;
      e.preventDefault();
      camera.fov = Math.max(30, Math.min(80, camera.fov + Math.sign(e.deltaY) * 3));
      camera.updateProjectionMatrix();
    };
    el.addEventListener("pointerdown", down);
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
    window.addEventListener("pointercancel", up);
    el.addEventListener("wheel", wheel, { passive: false });
    return () => {
      el.style.touchAction = touchAction;
      el.removeEventListener("pointerdown", down);
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      window.removeEventListener("pointercancel", up);
      el.removeEventListener("wheel", wheel);
    };
  }, [camera, gl, zoom]);
}

/** Standing in a room, looking round in place: the camera never leaves the room. */
function InteriorRig({ model, plan, focus, selected, resetKey }: RigProps) {
  const [cam, setCam] = useState<THREE.PerspectiveCamera | null>(null);
  useDragLook(cam, true);
  useEffect(() => {
    if (!cam) return;
    const f = framing(model, plan, "interior", focus, selected);
    cam.position.copy(f.position);
    cam.up.set(0, 1, 0);
    cam.near = 0.05;
    cam.far = 4000;
    cam.fov = INTERIOR_FOV;
    cam.lookAt(f.target);
    cam.updateProjectionMatrix();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, focus, resetKey, selected]);
  return <PerspectiveCamera ref={setCam} makeDefault fov={INTERIOR_FOV} />;
}

/** First-person walking on one floor (and out into the garden on the ground floor). */
function WalkRig({ model, focus, resetKey, walk, teleport, onRoom, onStorey }: RigProps) {
  const [cam, setCam] = useState<THREE.PerspectiveCamera | null>(null);
  const keys = useWalkKeys();
  const obstacles = useMemo(() => obstaclesFor(model, focus), [model, focus]);
  const room = useRef<string | null>(null);
  // the storey the walker reached on foot: the floor in focus follows without moving them
  const walkedTo = useRef<number | null>(null);
  useDragLook(cam, false);

  // where the walk starts: the teleport target when there is one for this floor, else the default spot
  const placed = useRef<{ n: number | null; reset: number }>({ n: null, reset: resetKey });
  useEffect(() => {
    if (!cam) return;
    if (walkedTo.current === focus) {
      walkedTo.current = null;
      return;
    }
    // "reset camera" goes back to the start; otherwise a new teleport for this floor moves the walker there
    const reset = placed.current.reset !== resetKey;
    const t = !reset && teleport && teleport.storey === focus ? teleport : null;
    if (t && placed.current.n === t.n) return;
    const spot = t ?? startSpot(model, focus);
    placed.current = { n: t ? t.n : teleport?.n ?? null, reset: resetKey };
    cam.position.set(spot.x, groundAt(model, focus, spot.x, spot.z) + EYE, spot.z);
    cam.rotation.set(0, spot.yaw, 0, "YXZ");
    cam.near = 0.05;
    cam.far = 4000;
    cam.fov = INTERIOR_FOV;
    cam.updateProjectionMatrix();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, focus, resetKey, teleport?.n]);

  useFrame((_, delta) => {
    if (!cam) return;
    const dt = Math.min(delta, 0.1);
    const k = keys.current;
    const fwd = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0) + walk.current.forward;
    const side = (k.has("KeyD") ? 1 : 0) - (k.has("KeyA") ? 1 : 0) + walk.current.strafe;
    const turn = (k.has("ArrowLeft") ? 1 : 0) - (k.has("ArrowRight") ? 1 : 0) + walk.current.turn;
    if (turn) {
      const r = new THREE.Euler().setFromQuaternion(cam.quaternion, "YXZ");
      cam.rotation.set(r.x, r.y + turn * dt * 1.8, 0, "YXZ");
    }
    const p = cam.position;
    if (fwd || side) {
      const step = (k.has("ShiftLeft") || k.has("ShiftRight") || walk.current.run ? RUN_SPEED : WALK_SPEED) * dt;
      const dir = new THREE.Vector3();
      cam.getWorldDirection(dir);
      dir.y = 0;
      dir.normalize();
      const right = new THREE.Vector3(-dir.z, 0, dir.x);
      const dx = (dir.x * fwd + right.x * side) * step;
      const dz = (dir.z * fwd + right.z * side) * step;
      [p.x, p.z] = stepWalker(model, focus, obstacles, p.x, p.z, p.y - EYE, dx, dz);
    }
    // the eye follows the floor: down the entrance steps to the garden, up and down the stairs
    const feet = groundAt(model, focus, p.x, p.z, p.y - EYE);
    p.y += (feet + EYE - p.y) * Math.min(1, dt * 8);
    // climbing past half a storey up or down the stairs: that storey is now the one in focus
    const next = storeyReached(model, focus, feet);
    if (next !== null) {
      walkedTo.current = next;
      onStorey?.(next);
    }
    const here = roomAt(model, focus, p.x, p.z);
    if ((here?.id ?? null) !== room.current) {
      room.current = here?.id ?? null;
      onRoom?.(here);
    }
  });

  return <PerspectiveCamera ref={setCam} makeDefault fov={INTERIOR_FOV} />;
}
