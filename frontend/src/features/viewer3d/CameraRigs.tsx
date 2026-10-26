// The camera for each view and how it moves:
//   exterior, cutaway  orbit round the building (drag), zoom (scroll), pan (right-drag); a chosen side frames it
//   top                plan of the floor in focus, north up: pan and zoom
//   interior           stand in a room and look round in place (drag), zoom the lens (scroll)
//   walk               look round (drag) and walk (W A S D / arrows / on-screen buttons), stopped by walls and
//                      furniture, stepping down to the ground outside, teleported by the "Go to" menu and stairs

import { OrbitControls, OrthographicCamera, PerspectiveCamera } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { type MutableRefObject, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { OrbitControls as OrbitImpl } from "three-stdlib";
import type { BuildingPlan } from "../../lib/types";
import type { BuiltModel, RoomInfo } from "./model";
import {
  blockedAt, EYE, FOV, framing, groundAt, INTERIOR_FOV, type Mode, obstaclesFor, roomAt, type Spot, startSpot, type View,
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
}

/** The camera and its controls for a mode. Each camera kind gets its own controls, created once the camera
 * exists (controls built against a camera that is being swapped out would break the canvas). */
export function CameraRig(props: RigProps) {
  switch (props.mode) {
    case "top": return <TopRig key="top" {...props} />;
    case "interior": return <InteriorRig key="interior" {...props} />;
    case "walk": return <WalkRig key="walk" {...props} />;
    default: return <OrbitRig key="orbit" {...props} />;
  }
}

/** Straight down on the floor in focus, north up as on the 2D sheet, orthographic (no perspective distortion). */
function TopRig({ model, focus, resetKey }: RigProps) {
  const [cam, setCam] = useState<THREE.OrthographicCamera | null>(null);
  const controls = useRef<OrbitImpl>(null);
  const size = useThree((s) => s.size);
  useEffect(() => {
    if (!cam) return;
    const [x0, z0, x1, z1] = model.footprint;
    const storey = model.storeys.find((s) => s.storey === focus) ?? model.storeys[0];
    const [cx, cz] = [(x0 + x1) / 2, (z0 + z1) / 2];
    cam.position.set(cx, storey.elevation + 60, cz);
    cam.up.set(0, 0, -1);
    cam.zoom = Math.min(size.width / ((x1 - x0) * 1.2), size.height / ((z1 - z0) * 1.2));
    cam.lookAt(cx, storey.elevation, cz);
    cam.updateProjectionMatrix();
    controls.current?.target.set(cx, storey.elevation, cz);
    controls.current?.update();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, focus, resetKey, model.footprint[0], model.footprint[2]]);
  return (
    <>
      <OrthographicCamera ref={setCam} makeDefault near={0.1} far={500} />
      {cam && <OrbitControls ref={controls} camera={cam} makeDefault enableRotate={false} screenSpacePanning />}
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

const WALK_SPEED = 1.8; // m/s, an easy indoor pace
const RUN_SPEED = 4;

/** First-person walking on one floor (and out into the garden on the ground floor). */
function WalkRig({ model, focus, resetKey, walk, teleport, onRoom, onStorey }: RigProps) {
  const [cam, setCam] = useState<THREE.PerspectiveCamera | null>(null);
  const keys = useRef(new Set<string>());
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

  useEffect(() => {
    const typing = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      return !!t && (t.tagName === "INPUT" || t.tagName === "TEXTAREA" || t.tagName === "SELECT" || t.isContentEditable);
    };
    const MOVE = new Set(["KeyW", "KeyA", "KeyS", "KeyD", "ArrowUp", "ArrowDown", "ArrowLeft", "ArrowRight"]);
    const down = (e: KeyboardEvent) => {
      if (typing(e)) return;
      keys.current.add(e.code);
      if (MOVE.has(e.code)) e.preventDefault(); // arrows would scroll the page
    };
    const up = (e: KeyboardEvent) => keys.current.delete(e.code);
    const blur = () => keys.current.clear(); // a key released in another window must not keep walking
    window.addEventListener("keydown", down);
    window.addEventListener("keyup", up);
    window.addEventListener("blur", blur);
    return () => {
      window.removeEventListener("keydown", down);
      window.removeEventListener("keyup", up);
      window.removeEventListener("blur", blur);
    };
  }, []);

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
      // a walker that somehow stands inside something may always step out of it; and never drops or jumps more than
      // a step (or the plinth at the front door): no falling into the stair well, no leaping onto a flight
      const feet = p.y - EYE;
      const maxStep = Math.max(0.5, model.heights.plinth + 0.1);
      const free = (x: number, z: number) => (!blockedAt(obstacles, x, z) || blockedAt(obstacles, p.x, p.z))
        && Math.abs(groundAt(model, focus, x, z, feet) - feet) <= maxStep;
      if (free(p.x + dx, p.z)) p.x += dx;
      if (free(p.x, p.z + dz)) p.z += dz;
    }
    // the eye follows the floor: down the entrance steps to the garden, up and down the stairs
    const feet = groundAt(model, focus, p.x, p.z, p.y - EYE);
    p.y += (feet + EYE - p.y) * Math.min(1, dt * 8);
    // climbing past half a storey up or down the stairs: that storey is now the one in focus
    const s = model.storeys.find((x) => x.storey === focus);
    if (s) {
      const next = model.storeys.find((x) => x.storey === focus + (feet > s.elevation ? 1 : -1));
      if (next && Math.abs(feet - next.elevation) < Math.abs(feet - s.elevation) - 0.05 && Math.abs(feet - s.elevation) > model.heights.storey / 2) {
        walkedTo.current = next.storey;
        onStorey?.(next.storey);
      }
    }
    const here = roomAt(model, focus, p.x, p.z);
    if ((here?.id ?? null) !== room.current) {
      room.current = here?.id ?? null;
      onRoom?.(here);
    }
  });

  return <PerspectiveCamera ref={setCam} makeDefault fov={INTERIOR_FOV} />;
}
