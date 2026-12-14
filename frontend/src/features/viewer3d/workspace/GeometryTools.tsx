// Changing the plan itself from the 3D view: a door or window slid along its wall, made wider or narrower, its swing or
// hinge turned; an inside wall moved (the rooms on both sides change size); a room moved whole or resized by one of its
// walls. Each is a typed edit the server checks against the plan's rules; a rejected edit leaves the plan as it was
// and says why. The 2D sheet, the 3D model and the saved plan all show the new version.

import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, FlipHorizontal2, Minus, MoveHorizontal, Plus, Repeat } from "lucide-react";
import type { ReactNode } from "react";
import { cx, Spinner } from "../../../components/ui";
import { formatLength } from "../../../lib/format";
import type { EditCommand, FloorPlan, Opening, WallSegment } from "../../../lib/types";
import type { SceneSelection } from "../identity";
import type { Workspace } from "./types";

const STEP = 100;
type Side = "north" | "south" | "east" | "west";

/** The room and side through which an inside wall is moved by +delta toward +x (east) / +y (north). */
export function wallHandle(fl: FloorPlan, wall: WallSegment): { roomId: string; side: Side } | null {
  for (const id of wall.rooms) {
    const r = fl.rooms.find((x) => x.id === id);
    if (!r) continue;
    if (wall.orientation === "h" && Math.abs(r.rect.y + r.rect.h - wall.line) < 2) return { roomId: id, side: "north" };
    if (wall.orientation === "v" && Math.abs(r.rect.x + r.rect.w - wall.line) < 2) return { roomId: id, side: "east" };
  }
  for (const id of wall.rooms) {
    const r = fl.rooms.find((x) => x.id === id);
    if (!r) continue;
    if (wall.orientation === "h" && Math.abs(r.rect.y - wall.line) < 2) return { roomId: id, side: "south" };
    if (wall.orientation === "v" && Math.abs(r.rect.x - wall.line) < 2) return { roomId: id, side: "west" };
  }
  return null;
}

/** The edit moving an inside wall by ``delta`` mm toward +x / +y. */
export function moveWallCommand(fl: FloorPlan, wall: WallSegment, delta: number): EditCommand | null {
  const h = wallHandle(fl, wall);
  if (!h) return null;
  return { type: "move_wall", level: fl.level, room_id: h.roomId, side: h.side, delta_mm: delta };
}

const btn = "flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken disabled:opacity-40";

export function GeometryTools({ ws, sel }: { ws: Workspace; sel: SceneSelection }) {
  const fl = ws.plan.floors.find((f) => f.level === sel.level);
  if (!fl || !ws.editPlan) return null;
  const run = (c: EditCommand | null, label: string) => { if (c) void ws.editPlan!(c, label); };
  const busy = ws.planBusy;
  const len = (mm: number) => formatLength(mm, ws.unit);

  if (sel.kind === "opening") {
    const o = fl.openings.find((x) => x.id === sel.id);
    if (!o) return null;
    return <OpeningTools o={o} fl={fl} busy={busy} run={run} len={len} />;
  }
  if (sel.kind === "wall") {
    const w = fl.walls.find((x) => x.id === sel.id);
    if (!w) return null;
    if (w.kind !== "interior") {
      return <Box title="Wall"><p className="text-2xs text-muted">Outside walls stand on the house's footprint and stay where they are. Move an inside wall, or resize a room from the inside.</p></Box>;
    }
    const names = w.rooms.map((id) => fl.rooms.find((r) => r.id === id)?.name).filter(Boolean).join(" / ");
    const [neg, pos] = w.orientation === "h" ? ["south", "north"] : ["west", "east"];
    return (
      <Box title="Move this wall" busy={busy}>
        <p className="text-2xs text-muted">Between {names}. Drag it in the 3D view, or move it {len(STEP)} at a time: the rooms on both sides change size.</p>
        <div className="flex gap-1">
          <button type="button" disabled={busy} className={btn} onClick={() => run(moveWallCommand(fl, w, -STEP), `Moved the wall ${len(STEP)} ${neg}`)}>
            {w.orientation === "h" ? <ArrowDown className="h-3 w-3" /> : <ArrowLeft className="h-3 w-3" />} {len(STEP)} {neg}
          </button>
          <button type="button" disabled={busy} className={btn} onClick={() => run(moveWallCommand(fl, w, STEP), `Moved the wall ${len(STEP)} ${pos}`)}>
            {w.orientation === "h" ? <ArrowUp className="h-3 w-3" /> : <ArrowRight className="h-3 w-3" />} {len(STEP)} {pos}
          </button>
        </div>
      </Box>
    );
  }
  const roomId = sel.kind === "floor" || sel.kind === "ceiling" || sel.kind === "room" ? (sel.roomId ?? sel.id) : null;
  const room = roomId ? fl.rooms.find((r) => r.id === roomId) : null;
  if (!room) return null;
  const move = (dx: number, dy: number, words: string) => run({ type: "move_room", level: fl.level, room_id: room.id, dx_mm: dx, dy_mm: dy }, `Moved ${room.name} ${words}`);
  const side = (s: Side, d: number) => run({ type: "move_wall", level: fl.level, room_id: room.id, side: s, delta_mm: d }, `${d > 0 === (s === "north" || s === "east") ? "Enlarged" : "Reduced"} ${room.name} on the ${s}`);
  return (
    <Box title={`${room.name}: move or resize`} busy={busy}>
      <p className="text-2xs text-muted">Drag the floor in the 3D view to move the room, or use these. The rooms around it adjust; the server checks every change.</p>
      <div className="flex flex-wrap items-start gap-3">
        <div>
          <p className="mb-1 text-2xs font-medium">Move</p>
          <div className="grid grid-cols-3 gap-0.5">
            <span /><button type="button" aria-label="Move the room north" disabled={busy} className={btn} onClick={() => move(0, STEP, `${len(STEP)} north`)}><ArrowUp className="h-3 w-3" /></button><span />
            <button type="button" aria-label="Move the room west" disabled={busy} className={btn} onClick={() => move(-STEP, 0, `${len(STEP)} west`)}><ArrowLeft className="h-3 w-3" /></button>
            <span className="text-center text-2xs leading-6 text-muted">N</span>
            <button type="button" aria-label="Move the room east" disabled={busy} className={btn} onClick={() => move(STEP, 0, `${len(STEP)} east`)}><ArrowRight className="h-3 w-3" /></button>
            <span /><button type="button" aria-label="Move the room south" disabled={busy} className={btn} onClick={() => move(0, -STEP, `${len(STEP)} south`)}><ArrowDown className="h-3 w-3" /></button><span />
          </div>
        </div>
        <div>
          <p className="mb-1 text-2xs font-medium">Resize: move a wall</p>
          <div className="grid grid-cols-[auto_auto_auto] items-center gap-0.5 text-2xs">
            {(["north", "south", "east", "west"] as Side[]).map((s) => {
              const out = s === "north" || s === "east" ? STEP : -STEP;
              return [
                <span key={`${s}l`} className="pr-1 capitalize">{s}</span>,
                <button key={`${s}-`} type="button" aria-label={`Move the ${s} wall in`} disabled={busy} className={btn} onClick={() => side(s, -out)}><Minus className="h-3 w-3" /></button>,
                <button key={`${s}+`} type="button" aria-label={`Move the ${s} wall out`} disabled={busy} className={btn} onClick={() => side(s, out)}><Plus className="h-3 w-3" /></button>,
              ];
            })}
          </div>
        </div>
      </div>
    </Box>
  );
}

function OpeningTools({ o, fl, busy, run, len }: {
  o: Opening; fl: FloorPlan; busy: boolean; run: (c: EditCommand, label: string) => void; len: (mm: number) => string;
}) {
  const word = o.kind === "window" ? "window" : o.kind === "ventilator" ? "ventilator" : o.kind === "opening" ? "opening" : "door";
  const [neg, pos] = o.orientation === "h" ? ["west", "east"] : ["south", "north"];
  const door = o.kind === "door" || o.kind === "main_door" || o.kind === "side_door";
  const level = fl.level;
  return (
    <Box title={`Change the ${word}`} busy={busy}>
      <p className="text-2xs text-muted">Drag it along its wall in the 3D view, or step it here. It stays in its wall, clear of corners and other openings.</p>
      <div className="flex flex-wrap gap-1">
        <button type="button" disabled={busy} className={btn} onClick={() => run({ type: "move_opening", level, opening_id: o.id, delta_mm: -STEP }, `Moved the ${word} ${len(STEP)} ${neg}`)}>
          <MoveHorizontal className="h-3 w-3" /> {len(STEP)} {neg}
        </button>
        <button type="button" disabled={busy} className={btn} onClick={() => run({ type: "move_opening", level, opening_id: o.id, delta_mm: STEP }, `Moved the ${word} ${len(STEP)} ${pos}`)}>
          <MoveHorizontal className="h-3 w-3" /> {len(STEP)} {pos}
        </button>
      </div>
      <div className="flex items-center gap-1 text-2xs">
        <span className="font-medium">Width {len(o.width)}</span>
        <button type="button" aria-label={`Make the ${word} narrower`} disabled={busy} className={btn}
          onClick={() => run({ type: "resize_opening", level, opening_id: o.id, width_mm: o.width - 50 }, `Narrowed the ${word} to ${len(o.width - 50)}`)}><Minus className="h-3 w-3" /></button>
        <button type="button" aria-label={`Make the ${word} wider`} disabled={busy} className={btn}
          onClick={() => run({ type: "resize_opening", level, opening_id: o.id, width_mm: o.width + 50 }, `Widened the ${word} to ${len(o.width + 50)}`)}><Plus className="h-3 w-3" /></button>
      </div>
      {door && (
        <div className="flex flex-wrap gap-1">
          {o.rooms.length === 2 && (
            <button type="button" disabled={busy} className={btn} onClick={() => run({ type: "flip_opening", level, opening_id: o.id, what: "swing" }, "Turned the door's swing")}>
              <Repeat className="h-3 w-3" /> Open into the other room
            </button>
          )}
          <button type="button" disabled={busy} className={btn} onClick={() => run({ type: "flip_opening", level, opening_id: o.id, what: "hinge" }, "Hinged the door on the other side")}>
            <FlipHorizontal2 className="h-3 w-3" /> Hinge on the other side
          </button>
        </div>
      )}
    </Box>
  );
}

function Box({ title, busy, children }: { title: string; busy?: boolean; children: ReactNode }) {
  return (
    <section aria-label={title} className={cx("space-y-2 rounded-lg border border-line p-2", busy && "opacity-80")}>
      <p className="flex items-center gap-1.5 font-medium">{title}{busy && <Spinner className="h-3 w-3" />}</p>
      {children}
    </section>
  );
}
