// Character mode: walking through the house seen from above and behind a person. The walking itself is the Walk mode's (the same
// steps, walls, furniture, stairs and storeys, see navigation.stepWalker); what differs is the view:
//
//   the character   Kenney's Mini Characters (CC0), 1.3 m tall, idle / walk / sprint clips cross-faded; a plain
//                   figure stands in until it loads (and in tests)
//   the camera      a three-quarter view from above and behind the character (QUARTER_VIEW), dragged round it
//                   (drag), nearer or further (scroll). The floor it walks on is opened up as in the cutaway (walls
//                   cut at 1.2 m, no ceilings, the floors above hidden: navigation.cutsOpen), so nothing stands
//                   between the camera and the character
//   moving          W / S away from and towards the camera, A / D sideways, ← → turn the camera, Shift runs; the
//                   character turns to the way it walks
//
// It is not in photos (Photo hides it) nor in the GLB export (built from the plan model).

import { PerspectiveCamera } from "@react-three/drei";
import { useFrame, useThree } from "@react-three/fiber";
import { forwardRef, useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import { clone as cloneSkinned } from "three/examples/jsm/utils/SkeletonUtils.js";
import { canLoad, CHARACTER_META, loadCharacter } from "./assets";
import type { RigProps } from "./CameraRigs";
import { groundAt, obstaclesFor, roomAt, startSpot, stepWalker, storeyReached } from "./navigation";
import { NO_PHOTO } from "./Photo";
import { RUN_SPEED, useWalkKeys, WALK_SPEED } from "./walking";

/** How tall the character stands. The Mini Characters are cartoon-proportioned (a big head, a broad body: as wide
 * as they are tall in their bind pose), so at a person's 1.7 m it stood as tall as a door and nearly as wide as the
 * doorway; at 1.3 m it passes a 0.9 m door with room either side and sits right beside sofas, beds and worktops. */
export const CHARACTER_HEIGHT = 1.3;
export type Gait = "idle" | "walk" | "sprint";

/** The orbit of the camera round the character. */
export interface Follow { yaw: number; pitch: number; distance: number }
export const FOLLOW_LIMITS = { pitch: [0.55, 1.3] as [number, number], distance: [3.5, 16] as [number, number] };
/** The camera to start with: about 50° above the floor, far enough back to see the room round the character. */
export const QUARTER_VIEW: Follow = { yaw: 0, pitch: 0.88, distance: 8 };

/** Where the camera wants to be for a character standing at x, feet, z: behind it along the orbit, pulled in front of
 * anything between them (``blocked`` tests a point on the floor), and under ``ceiling`` when there is one. */
export function followCamera(x: number, feet: number, z: number, f: Follow, blocked: (x: number, z: number) => boolean,
  ceiling: number | null): { position: [number, number, number]; target: [number, number, number] } {
  const head: [number, number, number] = [x, feet + CHARACTER_HEIGHT * 0.88, z];
  const back = Math.cos(f.pitch);
  const ux = Math.sin(f.yaw) * back;
  const uz = Math.cos(f.yaw) * back;
  const uy = Math.sin(f.pitch);
  // march out from the head; stop short of the first wall or piece of furniture
  let d = f.distance;
  for (let t = 0.3; t <= f.distance; t += 0.1) {
    if (blocked(x + ux * t, z + uz * t)) {
      d = Math.max(0.35, t - 0.2);
      break;
    }
  }
  // pulled in close (a narrow lobby, a corner): rise over the head and look past it, so the character never fills the view
  const close = Math.max(0, 1.6 - d);
  let y = head[1] + uy * d + close * 0.55;
  if (ceiling !== null) y = Math.min(y, ceiling - 0.12);
  const ahead = close * 0.9;
  const target: [number, number, number] = [x - Math.sin(f.yaw) * ahead, head[1] - close * 0.25, z - Math.cos(f.yaw) * ahead];
  return { position: [x + ux * d, Math.max(feet + 0.3, y), z + uz * d], target };
}

/** The direction of a move (forward / sideways input) relative to a camera at orbit angle ``yaw``, on the floor. */
export function moveDirection(yaw: number, forward: number, side: number): [number, number] {
  // the camera looks along -(sin yaw, cos yaw); its right is (cos yaw, -sin yaw)
  const fx = -Math.sin(yaw);
  const fz = -Math.cos(yaw);
  const rx = Math.cos(yaw);
  const rz = -Math.sin(yaw);
  const x = fx * forward + rx * side;
  const z = fz * forward + rz * side;
  const n = Math.hypot(x, z);
  return n > 1e-6 ? [x / Math.max(1, n), z / Math.max(1, n)] : [0, 0];
}

export function CharacterRig({ model, focus, resetKey, walk, teleport, onRoom, onStorey }: RigProps) {
  const [cam, setCam] = useState<THREE.PerspectiveCamera | null>(null);
  const keys = useWalkKeys();
  const obstacles = useMemo(() => obstaclesFor(model, focus), [model, focus]);
  const body = useRef<THREE.Group>(null);
  const at = useRef({ x: 0, z: 0, feet: 0, facing: 0 });
  const follow = useRef<Follow>({ ...QUARTER_VIEW });
  const [gait, setGait] = useState<Gait>("idle");
  const gaitRef = useRef<Gait>("idle");
  const room = useRef<string | null>(null);
  const walkedTo = useRef<number | null>(null);
  const gl = useThree((s) => s.gl);

  // where it starts: the teleport target for this floor, else the default spot (as in Walk)
  const placed = useRef<{ n: number | null; reset: number }>({ n: null, reset: resetKey });
  useEffect(() => {
    if (walkedTo.current === focus) {
      walkedTo.current = null;
      return;
    }
    const reset = placed.current.reset !== resetKey;
    const t = !reset && teleport && teleport.storey === focus ? teleport : null;
    if (t && placed.current.n === t.n) return;
    const spot = t ?? startSpot(model, focus);
    placed.current = { n: t ? t.n : teleport?.n ?? null, reset: resetKey };
    at.current = { x: spot.x, z: spot.z, feet: groundAt(model, focus, spot.x, spot.z), facing: spot.yaw + Math.PI };
    // the camera behind and above, looking the way the spot faces
    follow.current = reset ? { ...QUARTER_VIEW, yaw: spot.yaw } : { ...follow.current, yaw: spot.yaw };
    if (cam) {
      cam.near = 0.05;
      cam.far = 4000;
      cam.fov = 60;
      cam.updateProjectionMatrix();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [cam, focus, resetKey, teleport?.n]);

  // drag round the character, scroll nearer or further
  useEffect(() => {
    const el = gl.domElement;
    const touchAction = el.style.touchAction;
    el.style.touchAction = "none";
    let drag: { id: number; x: number; y: number; yaw: number; pitch: number } | null = null;
    const down = (e: PointerEvent) => {
      if (e.pointerType === "mouse" && e.button !== 0) return;
      drag = { id: e.pointerId, x: e.clientX, y: e.clientY, yaw: follow.current.yaw, pitch: follow.current.pitch };
    };
    const move = (e: PointerEvent) => {
      if (!drag || e.pointerId !== drag.id) return;
      const k = 3 / Math.max(1, el.clientWidth);
      const [p0, p1] = FOLLOW_LIMITS.pitch;
      follow.current.yaw = drag.yaw - (e.clientX - drag.x) * k * 2;
      follow.current.pitch = Math.max(p0, Math.min(p1, drag.pitch + (e.clientY - drag.y) * k));
    };
    const up = (e: PointerEvent) => { if (drag && e.pointerId === drag.id) drag = null; };
    const wheel = (e: WheelEvent) => {
      e.preventDefault();
      const [d0, d1] = FOLLOW_LIMITS.distance;
      follow.current.distance = Math.max(d0, Math.min(d1, follow.current.distance * (e.deltaY > 0 ? 1.12 : 1 / 1.12)));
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
  }, [gl]);

  useFrame((_, delta) => {
    const dt = Math.min(delta, 0.1);
    const k = keys.current;
    const fwd = (k.has("KeyW") || k.has("ArrowUp") ? 1 : 0) - (k.has("KeyS") || k.has("ArrowDown") ? 1 : 0) + walk.current.forward;
    const side = (k.has("KeyD") ? 1 : 0) - (k.has("KeyA") ? 1 : 0) + walk.current.strafe;
    const turn = (k.has("ArrowLeft") ? 1 : 0) - (k.has("ArrowRight") ? 1 : 0) + walk.current.turn;
    const running = k.has("ShiftLeft") || k.has("ShiftRight") || !!walk.current.run;
    if (turn) follow.current.yaw += turn * dt * 1.8;
    const a = at.current;
    const [mx, mz] = moveDirection(follow.current.yaw, fwd, side);
    let next: Gait = "idle";
    if (mx || mz) {
      const step = (running ? RUN_SPEED : WALK_SPEED) * dt;
      const [x, z] = stepWalker(model, focus, obstacles, a.x, a.z, a.feet, mx * step, mz * step);
      const moved = Math.hypot(x - a.x, z - a.z) > step * 0.2;
      a.x = x;
      a.z = z;
      // turn to the way it walks (the model's front is +z): the shortest way round, quickly
      const want = Math.atan2(mx, mz);
      let d = want - a.facing;
      d = Math.atan2(Math.sin(d), Math.cos(d));
      a.facing += d * Math.min(1, dt * 10);
      next = moved ? (running ? "sprint" : "walk") : "idle";
    }
    if (next !== gaitRef.current) {
      gaitRef.current = next;
      setGait(next);
    }
    // the feet follow the floor: the entrance steps, the stairs
    const ground = groundAt(model, focus, a.x, a.z, a.feet);
    a.feet += (ground - a.feet) * Math.min(1, dt * 10);
    const reached = storeyReached(model, focus, a.feet);
    if (reached !== null) {
      walkedTo.current = reached;
      onStorey?.(reached);
    }
    const here = roomAt(model, focus, a.x, a.z);
    if ((here?.id ?? null) !== room.current) {
      room.current = here?.id ?? null;
      onRoom?.(here);
    }
    if (body.current) {
      body.current.position.set(a.x, a.feet, a.z);
      body.current.rotation.set(0, a.facing, 0);
    }
    if (cam) {
      // the floor is opened up (walls cut low, no ceiling, nothing above), so the camera looks down from where it is
      const f = followCamera(a.x, a.feet, a.z, follow.current, () => false, null);
      const p = new THREE.Vector3(...f.position);
      cam.position.lerp(p, Math.min(1, dt * 10));
      cam.lookAt(...f.target);
      // a camera squeezed in right behind the head (a stairwell, a corner) sees through a faded character
      if (body.current) {
        const near = cam.position.distanceTo(new THREE.Vector3(a.x, a.feet + CHARACTER_HEIGHT * 0.85, a.z));
        fadeCharacter(body.current, characterOpacity(near));
      }
    }
  });

  return (
    <>
      <PerspectiveCamera ref={setCam} makeDefault fov={60} />
      <Walker ref={body} gait={gait} />
    </>
  );
}

/** How see-through the character is with the camera ``near`` metres from its head: solid from a metre and a half. */
export function characterOpacity(near: number): number {
  return Math.max(0.2, Math.min(1, (near - 0.45) / 1.05));
}

function fadeCharacter(root: THREE.Object3D, opacity: number) {
  if (Math.abs(((root.userData.opacity as number | undefined) ?? 1) - opacity) < 0.03) return;
  root.userData.opacity = opacity;
  root.traverse((o) => {
    const m = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
    for (const x of m ? (Array.isArray(m) ? m : [m]) : []) {
      x.transparent = opacity < 1;
      x.opacity = opacity;
      x.depthWrite = opacity >= 1;
    }
  });
}

/** The character: Kenney's model with its clips once loaded, a plain figure before that. */
const Walker = forwardRef<THREE.Group, { gait: Gait }>(function Walker({ gait }, ref) {
  const [gltf, setGltf] = useState<{ scene: THREE.Object3D; animations: THREE.AnimationClip[] } | null>(null);
  useEffect(() => {
    if (!canLoad()) return;
    let live = true;
    loadCharacter().then((g) => live && setGltf(g), () => undefined);
    return () => { live = false; };
  }, []);
  const figure = useMemo(() => {
    if (!gltf) return null;
    const scene = cloneSkinned(gltf.scene);
    scene.traverse((o) => {
      const mesh = o as THREE.Mesh;
      if (mesh.isMesh) {
        mesh.castShadow = true;
        mesh.receiveShadow = true;
        // its own materials: fading it changes nothing else
        mesh.material = Array.isArray(mesh.material) ? mesh.material.map((x) => x.clone()) : mesh.material.clone();
      }
    });
    const scale = CHARACTER_HEIGHT / (CHARACTER_META.max[1] - CHARACTER_META.min[1]);
    scene.scale.setScalar(scale);
    const mixer = new THREE.AnimationMixer(scene);
    const actions = new Map(gltf.animations.map((c) => [c.name, mixer.clipAction(c)]));
    return { scene, mixer, actions };
  }, [gltf]);
  const playing = useRef<THREE.AnimationAction | null>(null);
  useEffect(() => {
    if (!figure) return;
    const next = figure.actions.get(gait) ?? figure.actions.get("idle");
    if (!next || next === playing.current) return;
    next.reset().play();
    if (playing.current) next.crossFadeFrom(playing.current, 0.2, false);
    playing.current = next;
  }, [figure, gait]);
  useEffect(() => () => {
    if (!figure) return;
    figure.mixer.stopAllAction();
    // its cloned materials are its own (the geometry and textures stay with the loaded model)
    figure.scene.traverse((o) => {
      const m = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
      for (const x of m ? (Array.isArray(m) ? m : [m]) : []) x.dispose();
    });
  }, [figure]);
  useFrame((_, dt) => figure?.mixer.update(Math.min(dt, 0.1)));
  return (
    <group ref={ref} userData={{ [NO_PHOTO]: true, character: true }} name="Character">
      {figure ? <primitive object={figure.scene} /> : (
        // drawn for 1.7 m, scaled to the character's height
        <group scale={CHARACTER_HEIGHT / 1.7}>
          <mesh position={[0, 0.5, 0]} castShadow>
            <capsuleGeometry args={[0.2, 0.6, 4, 12]} />
            <meshStandardMaterial color="#0d9488" roughness={0.6} />
          </mesh>
          <mesh position={[0, 1.42, 0]} castShadow>
            <sphereGeometry args={[0.15, 16, 12]} />
            <meshStandardMaterial color="#e8c4a0" roughness={0.7} />
          </mesh>
        </group>
      )}
    </group>
  );
});
