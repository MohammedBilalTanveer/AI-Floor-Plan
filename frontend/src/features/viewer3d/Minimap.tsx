// A small plan of the floor in focus, north up, in the corner of the 3D view: where the camera stands and which
// way it looks, the room you are in, and the road. Clicking a room goes there (as the "Go to" menu does).

import { type MutableRefObject, useEffect, useState } from "react";
import { cx } from "../../components/ui";
import type { BuiltModel, RoomInfo } from "./model";
import type { CameraPose } from "./Scene";

const HIDDEN = new Set(["void", "shaft"]);
const SIZE = 168; // px, the longer side

export function Minimap({ model, storey, pose, current, roadSide, onRoom }: {
  model: BuiltModel;
  storey: number;
  pose: MutableRefObject<CameraPose>;
  /** the room you are in or looking at */
  current: string | null;
  roadSide: string;
  onRoom: (room: RoomInfo) => void;
}) {
  // the camera is read from the scene a few times a second (a re-render per frame would cost more than it shows)
  const [cam, setCam] = useState<CameraPose>(pose.current);
  useEffect(() => {
    const t = setInterval(() => {
      const p = pose.current;
      setCam((c) => (Math.abs(c.x - p.x) + Math.abs(c.z - p.z) + Math.abs(c.yaw - p.yaw) > 0.02 ? p : c));
    }, 120);
    return () => clearInterval(t);
  }, [pose]);

  const [px0, pz0, px1, pz1] = model.plot;
  const pad = 2.5;
  const [x0, z0, x1, z1] = [Math.min(px0, px1) - pad, Math.min(pz0, pz1) - pad, Math.max(px0, px1) + pad, Math.max(pz0, pz1) + pad];
  const [w, h] = [x1 - x0, z1 - z0];
  const k = SIZE / Math.max(w, h);
  const X = (x: number) => (x - x0) * k;
  const Y = (z: number) => (z - z0) * k;
  const rooms = model.rooms.filter((r) => r.storey === storey && !HIDDEN.has(r.type));
  const [fx0, fz0, fx1, fz1] = model.footprint;
  // the camera, kept on the map when it stands beyond it (looking from far outside)
  const inside = cam.x >= x0 && cam.x <= x1 && cam.z >= z0 && cam.z <= z1;
  const [mx, my] = [X(Math.min(x1, Math.max(x0, cam.x))), Y(Math.min(z1, Math.max(z0, cam.z)))];
  const road: Record<string, [number, number, number, number]> = {
    south: [0, h * k - 6, w * k, 6], north: [0, 0, w * k, 6], west: [0, 0, 6, h * k], east: [w * k - 6, 0, 6, h * k],
  };
  return (
    <figure className="pointer-events-auto rounded-lg border border-line bg-surface/90 p-1.5 shadow backdrop-blur" aria-label="Minimap">
      <svg width={w * k} height={h * k} viewBox={`0 0 ${w * k} ${h * k}`} role="img" aria-label="Plan of the floor in focus with the camera">
        <rect x={0} y={0} width={w * k} height={h * k} rx={4} className="fill-sunken" />
        {road[roadSide] && <rect x={road[roadSide][0]} y={road[roadSide][1]} width={road[roadSide][2]} height={road[roadSide][3]} className="fill-muted/40" />}
        <rect x={X(fx0)} y={Y(fz0)} width={(fx1 - fx0) * k} height={(fz1 - fz0) * k} className="fill-surface stroke-ink/60" strokeWidth={1.5} />
        {rooms.map((r) => {
          const [a, b, c, d] = r.area;
          const on = r.id === current;
          return (
            <g key={r.id} role="button" tabIndex={0} aria-label={`Go to ${r.name}`} className="cursor-pointer"
              onClick={() => onRoom(r)} onKeyDown={(e) => { if (e.key === "Enter" || e.key === " ") onRoom(r); }}>
              <title>{r.name}</title>
              <rect x={X(a)} y={Y(b)} width={(c - a) * k} height={(d - b) * k}
                className={cx("stroke-ink/30 transition-colors hover:fill-accent/25", on ? "fill-accent/35" : "fill-transparent")} strokeWidth={0.75} />
            </g>
          );
        })}
        {/* the camera: a dot and its field of view */}
        <g transform={`translate(${mx} ${my}) rotate(${(cam.yaw * 180) / Math.PI})`} className="pointer-events-none">
          <path d="M0 0 L-9 -20 A22 22 0 0 1 9 -20 Z" className="fill-accent/30" />
          <circle r={inside ? 4 : 3} className={inside ? "fill-accent stroke-surface" : "fill-muted stroke-surface"} strokeWidth={1.5} />
        </g>
        <g transform="translate(12 14)" className="pointer-events-none">
          <path d="M0 -8 L4 3 L0 1 L-4 3 Z" className="fill-ink" />
          <text y={12} textAnchor="middle" className="fill-ink text-[8px] font-semibold">N</text>
        </g>
      </svg>
      <figcaption className="mt-0.5 text-center text-[10px] text-muted">
        {storey < 0 ? "Basement" : storey === 0 ? "Ground floor" : `Floor ${storey}`} · click a room to go there
      </figcaption>
    </figure>
  );
}
