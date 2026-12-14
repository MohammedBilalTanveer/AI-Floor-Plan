// Reads and sets the camera and its orbit target from outside the canvas: a saved view is where the camera stood and
// what it looked at, restored on top of the camera rig of its mode once that rig has framed the scene.

import { useFrame, useThree } from "@react-three/fiber";
import { type MutableRefObject, useEffect, useRef } from "react";
import * as THREE from "three";

export interface CameraApi {
  /** where the camera is and what it looks at (scene metres), or null before the first frame */
  capture: () => { position: [number, number, number]; target: [number, number, number] } | null;
  /** move the camera there (applied over the next frames, after the rig's own framing) */
  restore: (position: [number, number, number], target: [number, number, number]) => void;
}

interface OrbitLike { target: THREE.Vector3; update: () => void }

export function CameraProbe({ api }: { api: MutableRefObject<CameraApi | null> }) {
  const camera = useThree((s) => s.camera);
  const controls = useThree((s) => s.controls) as unknown as OrbitLike | null;
  const pending = useRef<{ position: THREE.Vector3; target: THREE.Vector3; frames: number } | null>(null);
  const dir = useRef(new THREE.Vector3());

  useEffect(() => {
    api.current = {
      capture: () => {
        const target = controls?.target
          ? controls.target.clone()
          : camera.position.clone().add(camera.getWorldDirection(dir.current).multiplyScalar(5));
        const r = (v: THREE.Vector3): [number, number, number] => [round(v.x), round(v.y), round(v.z)];
        return { position: r(camera.position), target: r(target) };
      },
      restore: (position, target) => {
        pending.current = { position: new THREE.Vector3(...position), target: new THREE.Vector3(...target), frames: 3 };
      },
    };
    return () => { api.current = null; };
  }, [api, camera, controls]);

  useFrame(() => {
    const p = pending.current;
    if (!p) return;
    // a few frames in a row: the rig of a newly chosen mode frames the scene on its first frame, then this wins
    camera.position.copy(p.position);
    if (controls?.target) {
      controls.target.copy(p.target);
      controls.update();
    } else {
      camera.lookAt(p.target);
    }
    p.frames -= 1;
    if (p.frames <= 0) pending.current = null;
  });
  return null;
}

const round = (n: number) => Math.round(n * 1000) / 1000;
