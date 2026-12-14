// Selected: the object picked in the 3D view (or in the list here, without a mouse): its finish, applied to this object
// only or to every surface like it in the room, on the floor or in the building; its texture's scale and turn; and for
// furniture, its place, turn, size and model, or removing and restoring it. Geometry changes (walls, doors, windows,
// rooms) are in GeometryTools: they go to the server, which checks them against the plan's rules.

import { ArrowDown, ArrowLeft, ArrowRight, ArrowUp, Plus, RotateCcw, RotateCw, Trash2, Undo2, X } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import { cx } from "../../../components/ui";
import { formatArea, formatLength } from "../../../lib/format";
import { SLOT_BY_ID, tokenLabel, tokenOf } from "../design/catalog";
import { fingerprintOf, floorKey, objectKey, setObject, setSlot, storeyKey, targetOf } from "../design/document";
import { ADDABLE, alternativesFor, MODEL_LABEL, pieceParts, removedPieces, SCALE_RANGE } from "../design/furnishing";
import { finishSource, makeResolver, parseVariant, slotOf } from "../design/resolve";
import { ITEM_WORDS, type SceneSelection, selectionOf } from "../identity";
import type { Part } from "../model";
import { storeyName } from "./FloorBar";
import { GeometryTools } from "./GeometryTools";
import { isRepeated } from "./ScopePicker";
import { FinishPicker, Swatch } from "./Swatches";
import type { Workspace } from "./types";

const NUDGE = 100;

export function SelectedTab({ ws }: { ws: Workspace }) {
  const sel = ws.selection;
  if (!sel) return <Browser ws={ws} />;
  return <Inspector key={`${sel.kind}:${sel.id}:${sel.component ?? ""}:${sel.storey}`} ws={ws} sel={sel} />;
}

/** Nothing selected: the rooms and objects of the floor in focus, to select without the 3D view, and what was removed. */
function Browser({ ws }: { ws: Workspace }) {
  const st = ws.model.storeys.find((s) => s.storey === ws.storey);
  const rooms = ws.model.rooms.filter((r) => r.storey === ws.storey && !["void", "shaft"].includes(r.type));
  const [open, setOpen] = useState<string | null>(ws.room?.id ?? null);
  const objectsIn = (roomId: string) => {
    const seen = new Map<string, Part>();
    for (const p of ws.model.parts) {
      if (p.storey !== st?.source || !p.ref || (p.ref.roomId ?? p.roomId) !== roomId) continue;
      if (!["furniture", "fixture", "floor", "ceiling", "wall_tile"].includes(p.ref.kind)) continue;
      const k = `${p.ref.kind}:${p.ref.id}`;
      if (!seen.has(k)) seen.set(k, p);
    }
    return [...seen.values()];
  };
  const removed = removedPieces(ws.design.doc);
  return (
    <div className="space-y-3 text-xs">
      <p className="text-2xs text-muted">Click anything in the 3D view to select it, or choose it here. {storeyName(ws.storey)}:</p>
      <ul className="divide-y divide-line rounded-lg border border-line" aria-label="Rooms and objects">
        {rooms.map((r) => (
          <li key={r.id}>
            <button type="button" aria-expanded={open === r.id} onClick={() => { setOpen(open === r.id ? null : r.id); ws.selectRoom(r.id); }}
              className={cx("flex w-full items-center justify-between px-2 py-1.5 text-left hover:bg-sunken", ws.room?.id === r.id && "font-medium text-accent")}>
              <span>{r.name}</span><span className="text-2xs text-muted">{formatArea(r.areaM2, ws.unit)}</span>
            </button>
            {open === r.id && (
              <ul className="bg-sunken/40 px-2 pb-1.5">
                {objectsIn(r.id).map((p) => {
                  const s = selectionOf(ws.model, ws.plan, p, ws.storey);
                  return (
                    <li key={p.id}>
                      <button type="button" onClick={() => ws.select(s)} className="w-full truncate rounded px-1.5 py-0.5 text-left text-2xs hover:bg-surface">{s.label}</button>
                    </li>
                  );
                })}
                <li><AddFurniture ws={ws} roomId={r.id} /></li>
              </ul>
            )}
          </li>
        ))}
      </ul>
      {removed.length > 0 && (
        <div>
          <p className="mb-1 text-2xs font-medium text-muted">Removed furniture</p>
          <ul className="space-y-1">
            {removed.map((r) => {
              const kind = r.item.split("@")[0].replace(/\d+$/, "");
              return (
                <li key={r.key} className="flex items-center justify-between rounded border border-line px-2 py-1">
                  <span className="text-2xs">{ITEM_WORDS[kind] ?? kind} · {r.item.split("@")[1]} · {r.scope.startsWith("S") ? storeyName(Number(r.scope.slice(1))) : "all repeats"}</span>
                  <button type="button" onClick={() => ws.furnish(r.scope, r.item, { removed: false }, `Restored the ${(ITEM_WORDS[kind] ?? kind).toLowerCase()}`)}
                    className="flex items-center gap-1 rounded-md border border-line px-1.5 py-0.5 text-2xs font-medium hover:bg-sunken"><Undo2 className="h-3 w-3" /> Restore</button>
                </li>
              );
            })}
          </ul>
        </div>
      )}
    </div>
  );
}

function AddFurniture({ ws, roomId }: { ws: Workspace; roomId: string }) {
  const [open, setOpen] = useState(false);
  const add = (key: string) => {
    const room = ws.plan.floors.find((f) => f.level === ws.level)?.rooms.find((r) => r.id === roomId);
    if (!room) return;
    const only = isRepeated(ws.model, ws.storey);
    const ok = ws.addPiece({
      id: `a${Date.now().toString(36)}`, level: ws.level, storey: only ? ws.storey : null, room_id: roomId, model: key,
      x: room.clear.x + room.clear.w / 2, y: room.clear.y + room.clear.h / 2, turns: 0,
    }, `Added a ${(MODEL_LABEL[key] ?? key).toLowerCase()} to ${room.name}`);
    if (ok) setOpen(false);
  };
  return (
    <div className="pt-1">
      <button type="button" onClick={() => setOpen((v) => !v)} className="flex items-center gap-1 rounded px-1.5 py-0.5 text-2xs font-medium text-accent hover:bg-surface">
        <Plus className="h-3 w-3" /> Add furniture
      </button>
      {open && (
        <div className="mt-1 flex flex-wrap gap-1">
          {ADDABLE.map((a) => (
            <button key={a.key} type="button" onClick={() => add(a.key)} className="rounded border border-line bg-surface px-1.5 py-0.5 text-2xs hover:bg-sunken">{a.label}</button>
          ))}
        </div>
      )}
    </div>
  );
}

function Inspector({ ws, sel }: { ws: Workspace; sel: SceneSelection }) {
  const st = ws.model.storeys.find((s) => s.storey === sel.storey);
  const part = useMemo(() => ws.model.parts.find((p) => p.id === sel.partId)
    ?? ws.model.parts.find((p) => p.ref?.kind === sel.kind && p.ref.id === sel.id && (p.storey === st?.source || p.layer === "roof" || p.layer === "site")),
  [ws.model, sel, st]);
  const fl = ws.plan.floors.find((f) => f.level === sel.level);
  const rep = isRepeated(ws.model, sel.storey);
  const [onlyHere, setOnlyHere] = useState(false);
  const scopeKey = onlyHere ? storeyKey(sel.storey) : floorKey(sel.level);
  const roomId = part?.ref?.roomId ?? part?.roomId ?? sel.roomId;
  const room = roomId ? fl?.rooms.find((r) => r.id === roomId) : undefined;
  const slot = part ? slotOf(part, room?.type, part.ref?.kind === "opening" ? fl?.openings.find((o) => o.id === part.ref!.id)?.kind : undefined) : null;
  const resolver = useMemo(() => makeResolver(ws.design.doc, ws.plan, ws.model), [ws.design.doc, ws.plan, ws.model]);
  const resolved = part ? parseVariant(resolver(part, sel.storey)) : null;
  const source = part ? finishSource(ws.design.doc, ws.plan, ws.model, part, sel.storey) : "";
  const target = part?.ref ? targetOf(part.ref, part.material) : null;
  const own = target ? ws.design.doc.objects[objectKey(scopeKey, target)] : undefined;
  const [pending, setPending] = useState<string | null>(null);
  useEffect(() => () => ws.design.preview(null), []); // eslint-disable-line react-hooks/exhaustive-deps

  const currentToken = resolved && (tokenOf(resolved.token) ? resolved.token : null);
  const slotDef = slot ? SLOT_BY_ID.get(slot) : null;
  const objectChange = (token: string | null, opts: { uv_scale?: number; uv_rotation?: number } = {}) => {
    if (!target) return null;
    return setObject(ws.design.doc, scopeKey, target, token, { fp: fingerprintOf(fl, target), ...opts });
  };
  const pick = (t: string) => {
    setPending(t);
    const d = objectChange(t);
    if (d) ws.design.preview(d);
  };
  const cancel = () => { setPending(null); ws.design.preview(null); };
  const where = (what: "object" | "room" | "floor" | "building") => {
    if (!pending || !slotDef) return;
    const lvl = { level: sel.level, storey: onlyHere ? sel.storey : null };
    if (what === "object") ws.design.change(() => objectChange(pending)!, `${sel.label}: ${tokenLabel(pending)}`);
    else if (what === "room" && roomId) ws.design.change((d) => setSlot(d, { kind: "room", ...lvl, roomId }, slotDef.id, pending), `${slotDef.label} in ${room?.name}: ${tokenLabel(pending)}`);
    else if (what === "floor") ws.design.change((d) => setSlot(d, { kind: "floor", ...lvl }, slotDef.id, pending), `${slotDef.label} on ${storeyName(sel.storey)}: ${tokenLabel(pending)}`);
    else ws.design.change((d) => setSlot(d, { kind: "building" }, slotDef.id, pending), `${slotDef.label} everywhere: ${tokenLabel(pending)}`);
    setPending(null);
  };
  const textured = currentToken && tokenOf(currentToken)?.tex && !tokenOf(currentToken)?.plain;

  return (
    <div className="space-y-3 text-xs">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <p className="font-medium">{sel.label}</p>
          <p className="text-2xs text-muted">{storeyName(sel.storey)}{rep ? " · a repeated floor" : ""}{room ? ` · ${room.name}, ${formatLength(room.clear.w, ws.unit)} × ${formatLength(room.clear.h, ws.unit)}` : ""}</p>
        </div>
        <button type="button" onClick={() => ws.select(null)} aria-label="Clear the selection" className="rounded p-1 hover:bg-sunken"><X className="h-3.5 w-3.5" /></button>
      </div>
      {rep && (
        <label className="flex items-start gap-2 rounded-md bg-sunken/60 p-2 text-2xs">
          <input type="checkbox" checked={onlyHere} onChange={(e) => { cancel(); setOnlyHere(e.target.checked); }} className="mt-0.5 accent-accent" />
          <span><b>Only on {storeyName(sel.storey)}</b> (unlinked). Off: the change applies to every repeat of this floor.</span>
        </label>
      )}

      {/* finish */}
      {slotDef && part ? (
        <section aria-label="Finish" className="space-y-2">
          <div className="flex items-center gap-2">
            <Swatch id={pending ?? currentToken} />
            <div className="min-w-0 flex-1">
              <p className="font-medium">{slotDef.label}</p>
              <p className="truncate text-2xs text-muted">{pending ? `Preview: ${tokenLabel(pending)}` : currentToken ? tokenLabel(currentToken) : "Original finish"} · {source}</p>
            </div>
          </div>
          <FinishPicker categories={slotDef.categories} value={pending ?? currentToken} label={sel.label} onPick={pick} />
          {pending && (
            <div className="space-y-1 rounded-lg border border-accent p-2" role="group" aria-label="Apply the finish">
              <p className="text-2xs font-medium">Apply {tokenLabel(pending)} to</p>
              <div className="flex flex-wrap gap-1">
                <button type="button" onClick={() => where("object")} className="rounded-md bg-accent px-2 py-1 text-2xs font-medium text-white">This object</button>
                {roomId && <button type="button" onClick={() => where("room")} className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">All {slotDef.label.toLowerCase()} in {room?.name ?? "this room"}</button>}
                <button type="button" onClick={() => where("floor")} className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">On {storeyName(sel.storey)}{onlyHere ? " only" : ""}</button>
                <button type="button" onClick={() => where("building")} className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">Whole building</button>
                <button type="button" onClick={cancel} className="rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">Cancel</button>
              </div>
            </div>
          )}
          {textured && !pending && (
            <div className="space-y-1.5 rounded-lg border border-line p-2" role="group" aria-label="Texture">
              <label className="block text-2xs">
                <span className="flex justify-between"><span className="font-medium">Texture scale</span><span className="tabular-nums">{(own?.uv_scale ?? resolved!.scale).toFixed(2)}×</span></span>
                <input type="range" min={0.25} max={4} step={0.25} value={own?.uv_scale ?? resolved!.scale} aria-label="Texture scale" className="w-full accent-accent"
                  onChange={(e) => ws.design.change(() => objectChange(currentToken!, { uv_scale: Number(e.target.value) })!, `${sel.label}: texture scale`)} />
              </label>
              <div className="flex items-center gap-1 text-2xs">
                <span className="font-medium">Turn</span>
                {[0, 45, 90, 135].map((r) => (
                  <button key={r} type="button" aria-pressed={(own?.uv_rotation ?? resolved!.rotation) === r}
                    onClick={() => ws.design.change(() => objectChange(currentToken!, { uv_rotation: r })!, `${sel.label}: texture turned ${r}°`)}
                    className={cx("rounded border px-1.5 py-0.5", (own?.uv_rotation ?? resolved!.rotation) === r ? "border-accent bg-accent text-white" : "border-line hover:bg-sunken")}>{r}°</button>
                ))}
              </div>
            </div>
          )}
          {own && !pending && (
            <button type="button" onClick={() => ws.design.change(() => objectChange(null)!, `${sel.label}: back to its room's finish`)}
              className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken">
              <RotateCcw className="h-3 w-3" /> Reset this object's finish
            </button>
          )}
        </section>
      ) : part && (
        <p className="text-2xs text-muted">This part keeps its own material{sel.kind === "vehicle" ? " (the car is there to show the parking)" : ""}. Select a wall, floor, door, window or furniture to change its finish.</p>
      )}

      {sel.kind === "furniture" && sel.movable !== false && <Placement ws={ws} sel={sel} scopeKey={scopeKey} />}
      {ws.editPlan && <GeometryTools ws={ws} sel={sel} />}
    </div>
  );
}

/** Where a piece of furniture stands: moved, turned, resized, swapped, removed. */
function Placement({ ws, sel, scopeKey }: { ws: Workspace; sel: SceneSelection; scopeKey: string }) {
  const item = sel.id;
  const added = ws.design.doc.added.find((a) => `${a.id}@${a.room_id}` === item);
  const edit = ws.design.doc.furniture[`${scopeKey}|${item}`] ?? ws.design.doc.furniture[`${floorKey(sel.level)}|${item}`] ?? {};
  const parts = pieceParts(ws.model, sel.storey, item);
  const modelKey = parts.find((p) => p.model)?.model?.key;
  const alts = added ? [] : alternativesFor(edit.model ?? modelKey);
  const name = (ITEM_WORDS[item.split("@")[0].replace(/\d+$/, "")] ?? (added ? MODEL_LABEL[added.model] : null) ?? "piece").toLowerCase();
  const change = (e: Parameters<Workspace["furnish"]>[2], label: string) => ws.furnish(scopeKey, item, e, label);
  const move = (dx: number, dy: number) => change({ dx: (edit.dx ?? 0) + dx, dy: (edit.dy ?? 0) + dy }, `Moved the ${name}`);
  return (
    <section aria-label="Placement" className="space-y-2 rounded-lg border border-line p-2">
      <p className="font-medium">Placement</p>
      <p className="text-2xs text-muted">Drag it in the 3D view, or nudge it {NUDGE} mm at a time. Every move is checked against the room.</p>
      <div className="flex items-center gap-2">
        <div className="grid grid-cols-3 gap-0.5" role="group" aria-label="Move">
          <span />
          <button type="button" aria-label="Move north" onClick={() => move(0, NUDGE)} className="rounded border border-line p-1 hover:bg-sunken"><ArrowUp className="h-3 w-3" /></button>
          <span />
          <button type="button" aria-label="Move west" onClick={() => move(-NUDGE, 0)} className="rounded border border-line p-1 hover:bg-sunken"><ArrowLeft className="h-3 w-3" /></button>
          <span className="text-center text-2xs leading-6 text-muted">N</span>
          <button type="button" aria-label="Move east" onClick={() => move(NUDGE, 0)} className="rounded border border-line p-1 hover:bg-sunken"><ArrowRight className="h-3 w-3" /></button>
          <span />
          <button type="button" aria-label="Move south" onClick={() => move(0, -NUDGE)} className="rounded border border-line p-1 hover:bg-sunken"><ArrowDown className="h-3 w-3" /></button>
          <span />
        </div>
        <div className="flex flex-col gap-1">
          <button type="button" onClick={() => change({ turns: ((edit.turns ?? 0) + 1) % 4 }, `Turned the ${name}`)}
            className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken"><RotateCw className="h-3 w-3" /> Turn 90°</button>
          <button type="button" onClick={() => change({ removed: true }, `Removed the ${name}`)}
            className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium text-bad hover:bg-sunken"><Trash2 className="h-3 w-3" /> Remove</button>
          <button type="button" disabled={!Object.keys(edit).length} onClick={() => ws.furnish(scopeKey, item, null, `Put the ${name} back as generated`)}
            className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken disabled:opacity-40"><RotateCcw className="h-3 w-3" /> Reset</button>
        </div>
      </div>
      {!added && (
        <label className="block text-2xs">
          <span className="flex justify-between"><span className="font-medium">Size</span><span className="tabular-nums">{Math.round((edit.scale ?? 1) * 100)}%</span></span>
          <input type="range" aria-label="Size" min={SCALE_RANGE[0]} max={SCALE_RANGE[1]} step={0.05} value={edit.scale ?? 1} className="w-full accent-accent"
            onChange={(e) => change({ scale: Number(e.target.value) }, `Resized the ${name}`)} />
        </label>
      )}
      {alts.length > 0 && (
        <div>
          <p className="mb-1 text-2xs font-medium">Replace with</p>
          <div className="flex flex-wrap gap-1">
            {alts.map((k) => (
              <button key={k} type="button" onClick={() => change({ model: k }, `Swapped the ${name} for a ${(MODEL_LABEL[k] ?? k).toLowerCase()}`)}
                className="rounded border border-line px-1.5 py-0.5 text-2xs hover:bg-sunken">{MODEL_LABEL[k] ?? k}</button>
            ))}
            {edit.model && <button type="button" onClick={() => change({ model: null }, `The original ${name} back`)} className="rounded border border-line px-1.5 py-0.5 text-2xs hover:bg-sunken">Original</button>}
          </div>
        </div>
      )}
    </section>
  );
}
