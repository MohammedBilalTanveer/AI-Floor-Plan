// Selected: the building's rooms and objects as a tree (the floor in focus: each room with its walls and surfaces,
// doors and windows, furniture, fixtures, lighting and decor; then the outside), searchable, kept in step with the 3D
// view (a click there opens and marks the row here, a row here selects the object there); and above it, what is
// selected. A room: its size and area, and its finishes. An object: its finish, applied to this object only or to
// every surface like it in the room, on the floor or in the building; its texture's scale and turn; for furniture,
// its place, turn, size and model, or removing and restoring it. Geometry changes (walls, doors, windows, rooms) are
// in GeometryTools: they go to the server, which checks them against the plan's rules.

import { AlertTriangle, ArrowDown, ArrowLeft, ArrowRight, ArrowUp, ChevronDown, ChevronRight, ListTree, Paintbrush, Plus, RotateCcw, RotateCw, Trash2, Undo2, X } from "lucide-react";
import { type KeyboardEvent, useEffect, useMemo, useRef, useState } from "react";
import { cx } from "../../../components/ui";
import { arrowFocus, IconButton, PanelEmpty, SearchInput } from "../../../components/ui/studio";
import { formatArea, formatLength } from "../../../lib/format";
import { SLOT_BY_ID, tokenLabel, tokenOf } from "../design/catalog";
import { fingerprintOf, floorKey, objectKey, setObject, setSlot, storeyKey, targetOf } from "../design/document";
import { ADDABLE, alternativesFor, MODEL_LABEL, pieceParts, removedPieces, SCALE_RANGE } from "../design/furnishing";
import { finishSource, makeResolver, parseVariant, slotOf } from "../design/resolve";
import { ITEM_WORDS, type SceneSelection, selectionOf } from "../identity";
import { storeyName } from "./FloorBar";
import { GeometryTools } from "./GeometryTools";
import { buildTree, filterTree, KIND_ICON, pathTo, rowName, type TreeNode } from "./objectTree";
import { isRepeated } from "./ScopePicker";
import { FinishPicker, Swatch } from "./Swatches";
import type { Workspace } from "./types";

const NUDGE = 100;

/** Does a tree row stand for this selection? */
function sameObject(n: TreeNode, sel: SceneSelection): boolean {
  const s = n.selection;
  if (!s || s.kind !== sel.kind || s.id !== sel.id) return false;
  return sel.kind !== "wall" || sel.component !== "inside" || s.roomId === sel.roomId;
}

const roomWords = (type: string) => type.replace(/_/g, " ").replace(/^\w/, (c) => c.toUpperCase());

/** ``onRoomFinishes``: open the Interior finishes of the selected room. */
export function SelectedTab({ ws, onRoomFinishes }: { ws: Workspace; onRoomFinishes?: () => void }) {
  const sel = ws.selection;
  return (
    <div className="space-y-4 text-xs">
      {sel ? <Inspector key={`${sel.kind}:${sel.id}:${sel.component ?? ""}:${sel.storey}`} ws={ws} sel={sel} />
        : ws.room ? <RoomCard ws={ws} onRoomFinishes={onRoomFinishes} />
          : <p className="rounded-lg bg-sunken/60 p-2.5 text-2xs text-muted">Click anything in the 3D view to select it, or choose it below.</p>}
      <ObjectTree ws={ws} />
      <RemovedFurniture ws={ws} />
    </div>
  );
}

/** The selected room: what it is, its size, and where to change it. */
function RoomCard({ ws, onRoomFinishes }: { ws: Workspace; onRoomFinishes?: () => void }) {
  const room = ws.room!;
  const info = ws.model.rooms.find((r) => r.id === room.id && r.storey === ws.storey);
  const floorPart = ws.model.parts.find((p) => p.ref?.kind === "floor" && p.ref.roomId === room.id
    && p.storey === ws.model.storeys.find((s) => s.storey === ws.storey)?.source);
  return (
    <section aria-label="Selected room" className="space-y-2.5 rounded-xl border border-line bg-surface p-3 shadow-sm">
      <div className="flex items-start gap-2.5">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">{KIND_ICON("room")}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{room.name}</p>
          <p className="truncate text-2xs text-muted">{storeyName(ws.storey)} · {roomWords(room.type)}</p>
        </div>
        <IconButton label="Deselect the room" size="sm" icon={<X className="h-3.5 w-3.5" />} onClick={() => ws.selectRoom(null)} />
      </div>
      <dl className="grid grid-cols-3 gap-2 rounded-lg bg-sunken/60 p-2 text-center">
        <div><dt className="text-[10px] text-muted">Width</dt><dd className="font-medium tabular-nums">{formatLength(room.clear.w, ws.unit)}</dd></div>
        <div><dt className="text-[10px] text-muted">Depth</dt><dd className="font-medium tabular-nums">{formatLength(room.clear.h, ws.unit)}</dd></div>
        <div><dt className="text-[10px] text-muted">Area</dt><dd className="font-medium tabular-nums">{formatArea(info?.areaM2 ?? room.clear_area_m2, ws.unit)}</dd></div>
      </dl>
      <div className="flex flex-wrap gap-1.5">
        {onRoomFinishes && (
          <button type="button" onClick={onRoomFinishes} className="flex h-8 items-center gap-1 rounded-lg bg-accent px-2.5 text-2xs font-semibold text-white hover:bg-accent-ink">
            <Paintbrush className="h-3 w-3" /> Finishes for this room
          </button>
        )}
        {floorPart && (
          <button type="button" onClick={() => ws.select(selectionOf(ws.model, ws.plan, floorPart, ws.storey))}
            className="flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-2xs font-medium hover:bg-sunken">Select its floor</button>
        )}
        <AddFurniture ws={ws} roomId={room.id} />
      </div>
    </section>
  );
}

/** The floor in focus as a tree: rooms, their objects in groups, the outside. */
function ObjectTree({ ws }: { ws: Workspace }) {
  const tree = useMemo(() => buildTree(ws.model, ws.plan, ws.storey, (m2) => formatArea(m2, ws.unit)), [ws.model, ws.plan, ws.storey, ws.unit]);
  const [query, setQuery] = useState("");
  const sel = ws.selection;
  const [openRooms, setOpenRooms] = useState<Set<string>>(() => new Set([ws.room?.id, sel?.roomId].filter((x): x is string => !!x).map((id) => `room:${id}`)));
  const [closed, setClosed] = useState<Set<string>>(() => new Set());
  const box = useRef<HTMLDivElement>(null);
  const shown = useMemo(() => filterTree(tree, query.trim()), [tree, query]);
  const searching = query.trim().length > 0;

  // a selection made in the 3D view opens its room and group here, and brings its row into view
  useEffect(() => {
    if (!sel) return;
    const path = pathTo(tree, (n) => sameObject(n, sel));
    if (!path) return;
    setOpenRooms((o) => new Set([...o, ...path.filter((k) => k.startsWith("room:") || k === "outside")]));
    setClosed((c) => new Set([...c].filter((k) => !path.includes(k))));
    // scroll the tree's own box only (scrollIntoView would scroll the whole panel and push the inspector away)
    requestAnimationFrame(() => {
      const b = box.current;
      const row = b?.querySelector<HTMLElement>("[aria-current='true']");
      if (!b || !row) return;
      const r = row.getBoundingClientRect();
      const o = b.getBoundingClientRect();
      if (r.top < o.top) b.scrollTop -= o.top - r.top + 8;
      else if (r.bottom > o.bottom) b.scrollTop += r.bottom - o.bottom + 8;
    });
  }, [sel, tree]);
  useEffect(() => {
    if (ws.room) setOpenRooms((o) => (o.has(`room:${ws.room!.id}`) ? o : new Set([...o, `room:${ws.room!.id}`])));
  }, [ws.room]);

  const isRoomLike = (n: TreeNode) => n.key.startsWith("room:") || n.key === "outside";
  // rooms start closed (but the selected one); groups inside start open, but a bundle of many of one kind
  const [openBundles, setOpenBundles] = useState<Set<string>>(() => new Set());
  const toggle = (n: TreeNode) => {
    if (isRoomLike(n)) setOpenRooms((o) => { const s = new Set(o); if (s.has(n.key)) s.delete(n.key); else s.add(n.key); return s; });
    else if (isBundle(n)) setOpenBundles((o) => { const s = new Set(o); if (s.has(n.key)) s.delete(n.key); else s.add(n.key); return s; });
    else setClosed((c) => { const s = new Set(c); if (s.has(n.key)) s.delete(n.key); else s.add(n.key); return s; });
  };
  const isBundle = (n: TreeNode) => !n.selection && !isRoomLike(n) && n.key.split(":").length > 2;
  const open = (n: TreeNode) => searching || (isRoomLike(n) ? openRooms.has(n.key) : isBundle(n) ? openBundles.has(n.key) : !closed.has(n.key));
  const byKey = useMemo(() => {
    const m = new Map<string, TreeNode>();
    const walk = (ns: TreeNode[]) => ns.forEach((n) => { m.set(n.key, n); walk(n.children ?? []); });
    walk(tree);
    return m;
  }, [tree]);

  const activate = (n: TreeNode) => {
    if (n.selection) ws.select(n.selection);
    else if (n.roomId) {
      if (sel) ws.select(null);
      ws.selectRoom(n.roomId);
      setOpenRooms((o) => new Set([...o, n.key]));
    } else toggle(n);
  };
  const onKey = (e: KeyboardEvent<HTMLDivElement>) => {
    if (arrowFocus(e, "[data-tree-row]", { next: ["ArrowDown"], prev: ["ArrowUp"] })) return;
    const key = (document.activeElement as HTMLElement | null)?.dataset.treeRow;
    const n = key ? byKey.get(key) : undefined;
    if (!n?.children?.length) return;
    if ((e.key === "ArrowRight" && !open(n)) || (e.key === "ArrowLeft" && open(n))) { e.preventDefault(); toggle(n); }
  };

  const row = (n: TreeNode, depth: number): JSX.Element => {
    const kids = n.children ?? [];
    const on = sel ? sameObject(n, sel) : !!n.roomId && ws.room?.id === n.roomId;
    const expanded = kids.length > 0 && open(n);
    return (
      <li key={n.key} role="none">
        <div className={cx("group/row flex items-center rounded-md", on ? "bg-accent-soft" : "hover:bg-sunken/70")} style={{ paddingLeft: depth * 14 }}>
          {kids.length > 0 ? (
            <button type="button" tabIndex={-1} onClick={() => toggle(n)} aria-label={`${expanded ? "Collapse" : "Expand"} ${n.label}`} aria-expanded={expanded}
              className="flex h-7 w-6 shrink-0 items-center justify-center text-muted hover:text-ink">
              {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
            </button>
          ) : <span className="w-6 shrink-0" />}
          <button type="button" data-tree-row={n.key} onClick={() => activate(n)} aria-current={on ? "true" : undefined}
            aria-label={n.selection ? rowName(n) : n.roomId ? `${n.label}, ${n.detail ?? ""}`.replace(/, $/, "") : undefined}
            className={cx("flex min-h-[28px] min-w-0 flex-1 items-center gap-1.5 rounded-md py-1 pr-1.5 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
              on && "font-semibold text-accent-ink", !n.selection && !n.roomId && "text-muted")}>
            <span className={cx("shrink-0", on ? "text-accent" : "text-muted")}>{KIND_ICON(n.icon.kind, n.icon.id)}</span>
            <span className={cx("min-w-0 flex-1 truncate", n.roomId && "font-medium text-ink", !n.selection && !n.roomId && "text-2xs font-medium uppercase tracking-wide")}>{n.label}</span>
            {n.detail && <span className="shrink-0 text-[10px] tabular-nums text-muted">{n.detail}</span>}
          </button>
        </div>
        {expanded && <ul role="group">{kids.map((k) => row(k, depth + 1))}</ul>}
      </li>
    );
  };

  return (
    <section aria-label="Rooms and objects" className="space-y-2">
      <div className="flex items-center gap-1.5 text-2xs text-muted">
        <ListTree className="h-3.5 w-3.5" aria-hidden />
        <span>Building</span><ChevronRight className="h-3 w-3" aria-hidden /><span className="font-medium text-ink">{storeyName(ws.storey)}</span>
        <span className="ml-auto">other floors: under the view</span>
      </div>
      <SearchInput value={query} onChange={setQuery} placeholder="Search rooms and objects" label="Search rooms and objects" />
      {shown.length === 0 ? (
        <PanelEmpty title="Nothing matches" action={<button type="button" onClick={() => setQuery("")} className="text-xs font-medium text-accent-ink hover:underline">Clear the search</button>}>
          Try a room or object name, like "sofa" or "window".
        </PanelEmpty>
      ) : (
        <div ref={box} onKeyDown={onKey} className="studio-scroll max-h-[min(60vh,560px)] overflow-y-auto overflow-x-hidden overscroll-contain rounded-xl border border-line bg-surface p-1">
          <ul role="tree" aria-label={`Rooms and objects, ${storeyName(ws.storey)}`}>{shown.map((n) => row(n, 0))}</ul>
        </div>
      )}
    </section>
  );
}

function RemovedFurniture({ ws }: { ws: Workspace }) {
  const removed = removedPieces(ws.design.doc);
  if (!removed.length) return null;
  return (
    <section aria-label="Removed furniture">
      <p className="mb-1 text-2xs font-medium text-muted">Removed furniture</p>
      <ul className="space-y-1">
        {removed.map((r) => {
          const kind = r.item.split("@")[0].replace(/\d+$/, "");
          return (
            <li key={r.key} className="flex items-center justify-between rounded-lg border border-line px-2 py-1">
              <span className="text-2xs">{ITEM_WORDS[kind] ?? kind} · {r.item.split("@")[1]} · {r.scope.startsWith("S") ? storeyName(Number(r.scope.slice(1))) : "all repeats"}</span>
              <button type="button" onClick={() => ws.furnish(r.scope, r.item, { removed: false }, `Restored the ${(ITEM_WORDS[kind] ?? kind).toLowerCase()}`)}
                className="flex items-center gap-1 rounded-md border border-line px-1.5 py-0.5 text-2xs font-medium hover:bg-sunken"><Undo2 className="h-3 w-3" /> Restore</button>
            </li>
          );
        })}
      </ul>
    </section>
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
    <>
      <button type="button" onClick={() => setOpen((v) => !v)} aria-expanded={open}
        className="flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-2xs font-medium hover:bg-sunken">
        <Plus className="h-3 w-3" /> Add furniture
      </button>
      {open && (
        <div className="flex w-full flex-wrap gap-1 rounded-lg bg-sunken/60 p-1.5" role="group" aria-label="Add furniture">
          {ADDABLE.map((a) => (
            <button key={a.key} type="button" onClick={() => add(a.key)} className="rounded-md border border-line bg-surface px-2 py-1 text-2xs hover:bg-sunken">{a.label}</button>
          ))}
        </div>
      )}
    </>
  );
}

function Inspector({ ws, sel }: { ws: Workspace; sel: SceneSelection }) {
  // a new selection shows its name block first (the inspector is keyed by the selection, so this runs per object)
  const top = useRef<HTMLDivElement>(null);
  useEffect(() => { top.current?.scrollIntoView?.({ block: "start" }); }, []);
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
  // leaving the object (or the tab) drops a preview that was not applied, and says so rather than losing it silently
  const unapplied = useRef<string | null>(null);
  unapplied.current = pending;
  useEffect(() => () => {
    ws.design.preview(null);
    if (unapplied.current) ws.notify(`Not applied: ${tokenLabel(unapplied.current)} was only a preview on ${sel.label}. Pick it again and press Apply to keep it.`, "bad");
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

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
  const cancel = () => { unapplied.current = null; setPending(null); ws.design.preview(null); };
  const where = (what: "object" | "room" | "floor" | "building") => {
    if (!pending || !slotDef) return;
    const lvl = { level: sel.level, storey: onlyHere ? sel.storey : null };
    if (what === "object") ws.design.change(() => objectChange(pending)!, `${sel.label}: ${tokenLabel(pending)}`);
    else if (what === "room" && roomId) ws.design.change((d) => setSlot(d, { kind: "room", ...lvl, roomId }, slotDef.id, pending), `${slotDef.label} in ${room?.name}: ${tokenLabel(pending)}`);
    else if (what === "floor") ws.design.change((d) => setSlot(d, { kind: "floor", ...lvl }, slotDef.id, pending), `${slotDef.label} on ${storeyName(sel.storey)}: ${tokenLabel(pending)}`);
    else ws.design.change((d) => setSlot(d, { kind: "building" }, slotDef.id, pending), `${slotDef.label} everywhere: ${tokenLabel(pending)}`);
    unapplied.current = null;
    setPending(null);
  };
  // the page asks before anything drops the preview (applying from there keeps it on this object; the room, floor
  // and building choices are here)
  useEffect(() => {
    ws.holdPreview(pending ? { what: `${tokenLabel(pending)} on ${sel.label}`, applyLabel: "Apply to this object", apply: () => where("object"), discard: cancel } : null);
  });
  useEffect(() => () => ws.holdPreview(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  const textured = currentToken && tokenOf(currentToken)?.tex && !tokenOf(currentToken)?.plain;

  return (
    <div ref={top} className="scroll-mt-2 space-y-3">
      <div className="flex items-start gap-2.5 rounded-xl border border-line bg-surface p-3 shadow-sm" role="group" aria-label="Selected object">
        <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-lg bg-accent-soft text-accent">{KIND_ICON(sel.kind, sel.id)}</span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-sm font-semibold">{sel.label}</p>
          <p className="truncate text-2xs text-muted">{storeyName(sel.storey)}{room ? ` › ${room.name}` : ""}{rep ? " · a repeated floor" : ""}</p>
          {room && <p className="truncate text-[10px] text-muted">{room.name}: {formatLength(room.clear.w, ws.unit)} × {formatLength(room.clear.h, ws.unit)}</p>}
        </div>
        <IconButton label="Clear the selection" size="sm" tipAlign="end" icon={<X className="h-3.5 w-3.5" />} onClick={() => ws.select(null)} />
      </div>
      {!part && sel.kind !== "room" && (
        <p className="flex gap-2 rounded-lg border border-warn/30 bg-warn/10 p-2 text-2xs" role="note">
          <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warn" aria-hidden />
          This object is not in version {ws.version} of the plan any more (a plan edit moved or removed it). Clear the selection and pick it again.
        </p>
      )}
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
              <p className="truncate text-2xs text-muted">{pending ? `Preview: ${tokenLabel(pending)}` : currentToken ? `${tokenLabel(currentToken)} · ${source}` : "Original finish"}</p>
            </div>
          </div>
          <FinishPicker categories={slotDef.categories} value={pending ?? currentToken} label={sel.label} onPick={pick} />
          {pending && (
            <div className="sticky bottom-0 z-10 space-y-1 rounded-lg border border-accent bg-surface/95 p-2 shadow-[0_-6px_16px_-8px_rgba(0,0,0,0.25)] backdrop-blur" role="group" aria-label="Apply the finish">
              <p className="flex items-center gap-1.5 text-2xs font-medium"><Swatch id={pending} size="sm" /> Apply {tokenLabel(pending)} to</p>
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
  const [note, setNote] = useState<{ ok: boolean; text: string } | null>(null);
  const change = (e: Parameters<Workspace["furnish"]>[2], label: string) => {
    const ok = ws.furnish(scopeKey, item, e, label);
    setNote(ok ? { ok, text: `${label}.` } : { ok, text: `Not changed: that would not fit (see the message). The ${name} stays where it was.` });
    return ok;
  };
  const move = (dx: number, dy: number) => change({ dx: (edit.dx ?? 0) + dx, dy: (edit.dy ?? 0) + dy }, `Moved the ${name}`);
  return (
    <section aria-label="Placement" className="space-y-2 rounded-lg border border-line p-2">
      <p className="font-medium">Placement</p>
      <p className="text-2xs text-muted">Turn on Move and drag it in the 3D view, or nudge it {NUDGE} mm at a time. Every move is checked against the room.</p>
      {note && (
        <p role="status" className={cx("rounded-md px-2 py-1 text-2xs", note.ok ? "bg-ok/10 text-ok" : "bg-bad/10 text-bad")}>{note.text}</p>
      )}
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
