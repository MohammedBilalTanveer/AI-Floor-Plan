// Drag-and-drop in the 3D view. The selected object gets a grab handle; dragging it moves a see-through preview only
// (the building is not rebuilt while the pointer moves), and letting go commits the move, snapped to 50 mm:
//   furniture        anywhere on its floor          -> a design edit (checked against the room before it is kept)
//   door / window    along its wall                 -> move_opening (checked by the server)
//   inside wall      across its line                -> move_wall (checked by the server)
//   a room's floor   anywhere on its floor          -> move_room (checked by the server)
// A rejected move puts the preview back and the reason is shown; the plan stays as it was.

import { Html } from "@react-three/drei";
import { type ThreeEvent, useThree } from "@react-three/fiber";
import { useEffect, useMemo, useRef, useState } from "react";
import * as THREE from "three";
import type { BuildingPlan } from "../../../lib/types";
import { partsOfSelection, type SceneSelection } from "../identity";
import type { BuiltModel } from "../model";
import { NO_PHOTO } from "../Photo";

export const SNAP_MM = 50;

export type DragKind = "furniture" | "opening" | "wall" | "room";

export interface DropResult {
  kind: DragKind;
  /** plan millimetres: east and north (an opening's and a wall's move is along / across its wall) */
  dx: number;
  dy: number;
}

/** What a selection can be dragged as, and along which axis (scene x / z, null: both). */
export function dragOf(plan: BuildingPlan, sel: SceneSelection | null): { kind: DragKind; axis: "x" | "z" | null } | null {
  if (!sel) return null;
  if (sel.kind === "furniture" && sel.movable !== false) return { kind: "furniture", axis: null };
  const fl = plan.floors.find((f) => f.level === sel.level);
  if (sel.kind === "opening") {
    const o = fl?.openings.find((x) => x.id === sel.id);
    return o ? { kind: "opening", axis: o.orientation === "h" ? "x" : "z" } : null;
  }
  if (sel.kind === "wall") {
    const w = fl?.walls.find((x) => x.id === sel.id);
    return w && w.kind === "interior" ? { kind: "wall", axis: w.orientation === "h" ? "z" : "x" } : null;
  }
  if (sel.kind === "floor" && sel.roomId) return { kind: "room", axis: null };
  return null;
}

const snap = (mm: number) => Math.round(mm / SNAP_MM) * SNAP_MM;

export function DragOverlay({ model, plan, selection, onDrop, unitLabel }: {
  model: BuiltModel;
  plan: BuildingPlan;
  selection: SceneSelection;
  onDrop: (r: DropResult) => void;
  /** formats a length in mm for the live readout */
  unitLabel: (mm: number) => string;
}) {
  const drag = useMemo(() => dragOf(plan, selection), [plan, selection]);
  const parts = useMemo(() => (drag ? partsOfSelection(model, selection) : []), [model, selection, drag]);
  const st = model.storeys.find((s) => s.storey === selection.storey);
  const dy = st ? (st.storey - st.source) * model.heights.storey : 0;
  const box = useMemo(() => {
    if (!parts.length) return null;
    const b = new THREE.Box3();
    for (const p of parts) b.union(new THREE.Box3(new THREE.Vector3(...p.box.min), new THREE.Vector3(...p.box.max)));
    // a floor's handle is thin: a slab you can grab without hiding the room
    if (drag?.kind === "room") b.max.y = b.min.y + 0.06;
    return b.expandByScalar(0.03);
  }, [parts, drag?.kind]);
  const { camera, gl } = useThree();
  const controls = useThree((s) => s.controls) as unknown as { enabled: boolean } | null;
  const [offset, setOffset] = useState<[number, number] | null>(null);
  const start = useRef<THREE.Vector3 | null>(null);
  const plane = useMemo(() => new THREE.Plane(new THREE.Vector3(0, 1, 0), 0), []);
  const ray = useMemo(() => new THREE.Raycaster(), []);
  const hit = useMemo(() => new THREE.Vector3(), []);
  const offsetRef = useRef<[number, number] | null>(null);

  useEffect(() => () => { if (controls) controls.enabled = true; document.body.style.cursor = ""; }, [controls]);
  if (!drag || !box) return null;

  const pointAt = (clientX: number, clientY: number) => {
    const r = gl.domElement.getBoundingClientRect();
    ray.setFromCamera(new THREE.Vector2(((clientX - r.left) / r.width) * 2 - 1, -((clientY - r.top) / r.height) * 2 + 1), camera);
    return ray.ray.intersectPlane(plane, hit) ? hit.clone() : null;
  };
  const onDown = (e: ThreeEvent<PointerEvent>) => {
    if (e.button !== 0) return;
    e.stopPropagation();
    plane.constant = -(box.min.y + dy);
    const p = pointAt(e.nativeEvent.clientX, e.nativeEvent.clientY);
    if (!p) return;
    start.current = p;
    if (controls) controls.enabled = false;
    const move = (ev: PointerEvent) => {
      const q = pointAt(ev.clientX, ev.clientY);
      if (!q || !start.current) return;
      let ox = q.x - start.current.x;
      let oz = q.z - start.current.z;
      if (drag.axis === "x") oz = 0;
      if (drag.axis === "z") ox = 0;
      // the preview snaps as the result will
      const o: [number, number] = [snap(ox * 1000) / 1000, snap(oz * 1000) / 1000];
      offsetRef.current = o;
      setOffset(o);
    };
    const up = () => {
      window.removeEventListener("pointermove", move);
      window.removeEventListener("pointerup", up);
      if (controls) controls.enabled = true;
      const o = offsetRef.current;
      offsetRef.current = null;
      start.current = null;
      setOffset(null);
      if (o && (Math.abs(o[0]) >= 0.025 || Math.abs(o[1]) >= 0.025)) onDrop({ kind: drag.kind, dx: Math.round(o[0] * 1000), dy: Math.round(-o[1] * 1000) });
    };
    window.addEventListener("pointermove", move);
    window.addEventListener("pointerup", up);
  };

  const size = box.getSize(new THREE.Vector3());
  const centre = box.getCenter(new THREE.Vector3());
  const moved = offset && (offset[0] !== 0 || offset[1] !== 0);
  const distance = offset ? Math.round(Math.hypot(offset[0], offset[1]) * 1000) : 0;
  return (
    <group position={[0, dy, 0]} userData={{ [NO_PHOTO]: true }}>
      {/* the handle: the object's box, grabbed to drag. It draws nothing (the selection outline shows what is
          selected, the cursor that it can be grabbed): a tinted box laid over the object turned a dark floor teal */}
      <mesh position={centre} onPointerDown={onDown}
        onPointerOver={(e) => { e.stopPropagation(); document.body.style.cursor = "grab"; }}
        onPointerOut={() => { document.body.style.cursor = ""; }}>
        <boxGeometry args={[size.x, size.y, size.z]} />
        <meshBasicMaterial transparent opacity={0} colorWrite={false} depthWrite={false} />
      </mesh>
      {/* the preview where it would go */}
      {moved && (
        <group position={[offset![0], 0, offset![1]]}>
          <mesh position={centre} renderOrder={7}>
            <boxGeometry args={[size.x, size.y, size.z]} />
            <meshBasicMaterial color="#f59e0b" transparent opacity={0.35} depthWrite={false} />
          </mesh>
          <Html position={[centre.x, box.max.y + 0.3, centre.z]} center zIndexRange={[20, 0]}>
            <div className="pointer-events-none whitespace-nowrap rounded bg-ink/80 px-1.5 py-0.5 text-2xs font-medium text-white">
              {unitLabel(distance)} · let go to {drag.kind === "furniture" ? "place it" : "apply"}
            </div>
          </Html>
        </group>
      )}
    </group>
  );
}
