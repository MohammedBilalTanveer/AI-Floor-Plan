// The 3D design workspace of a plan. It shows the same plan version the 2D page showed, opens on the same floor and
// room, and "2D plan" goes back with the floor and room chosen here.
//
//   the viewport           Live3DView: views, floors, saved views, time of day, photo, GLB, drag-and-drop handles
//   the panel              Themes · Interior · Exterior · Selected (design/ and workspace/)
//   the header             save state, undo / redo, Standard / Realistic
//
// Two kinds of change, kept apart: how the plan *looks* (themes, finishes, furniture, views) is the design document,
// saved as its own versions and never touching the geometry; what the plan *is* (walls, doors, rooms) changes only
// by typed edits the server validates, each a new plan version. Undo / redo walks both in the order they were made.

import { ArrowLeft, Box as BoxIcon, Map as MapIcon, PanelRight, Redo2, Undo2 } from "lucide-react";
import { lazy, Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useParams, useSearchParams } from "react-router-dom";
import { Badge, buttonCls, cx, EmptyState, Segmented, Skeleton, Spinner, useToast } from "../../components/ui";
import { api, ApiError } from "../../lib/api";
import { formatArea, formatLength } from "../../lib/format";
import { HOUSE_TYPES } from "../../lib/houseTypes";
import type { EditCommand, HouseType, PlanResponse } from "../../lib/types";
import { buildModel } from "../viewer3d/build";
import { type AddedFurniture, type DesignDocument, editFurniture, type FurnitureEdit, type SavedView } from "../viewer3d/design/document";
import { applyFurniture, checkPlacement, pieceParts } from "../viewer3d/design/furnishing";
import { type SaveState, useDesign } from "../viewer3d/design/useDesign";
import type { SceneSelection } from "../viewer3d/identity";
import type { BuiltModel } from "../viewer3d/model";
import { DesignPanel, type PanelTab } from "../viewer3d/workspace/DesignPanel";
import { DragOverlay, type DropResult } from "../viewer3d/workspace/DragOverlay";
import { moveWallCommand } from "../viewer3d/workspace/GeometryTools";
import type { Workspace } from "../viewer3d/workspace/types";
import { demoPlanResponse, placeFrom, plan2dHref } from "./planLinks";

// three.js loads only on this page
const Live3DView = lazy(() => import("../viewer3d/Live3DView"));

type Step = { kind: "design"; label: string } | { kind: "plan"; label: string; from: number; to: number };

const SAVE_WORDS: Record<SaveState, string> = {
  loading: "Loading the design…", saved: "All changes saved", saving: "Saving…", unsaved: "Saving soon…",
  failed: "Not saved", conflict: "Changed elsewhere", local: "Demo: changes stay in this tab",
};

export function Plan3DPage({ demoMode = false }: { demoMode?: boolean }) {
  const { planId: routeId } = useParams();
  const [search] = useSearchParams();
  const start = placeFrom(search);
  const planId = demoMode ? "demo" : routeId!;
  const [resp, setResp] = useState<PlanResponse | null>(demoMode ? demoPlanResponse() : null);
  const [error, setError] = useState<string | null>(null);
  const [level, setLevel] = useState(start.level ?? 0);
  const [storey, setStorey] = useState(start.level ?? 0);
  const [selected, setSelected] = useState<string | null>(start.room);
  const [selection, setSelection] = useState<SceneSelection | null>(null);
  const [tab, setTab] = useState<PanelTab>("themes");
  const [panelOpen, setPanelOpen] = useState(false);
  const [planBusy, setPlanBusy] = useState(false);
  const [moveTool, setMoveTool] = useState(true);
  const toast = useToast();

  useEffect(() => {
    if (demoMode) return;
    let alive = true;
    api.plan(planId, start.version ?? undefined)
      .then((r) => alive && (setResp(r), setError(null)))
      .catch((e) => alive && setError(e instanceof ApiError ? e.message : "Could not load the plan."));
    return () => { alive = false; };
  }, [planId, start.version, demoMode]);

  const plan = resp?.candidate.plan ?? null;
  const design = useDesign(planId, resp?.version ?? 1, plan, demoMode);

  // ------------------------------------------------------------ one history for design and plan changes
  const past = useRef<Step[]>([]);
  const future = useRef<Step[]>([]);
  const [, bump] = useState(0);
  const designChange = useCallback((fn: (d: DesignDocument) => DesignDocument, label: string) => {
    design.change(fn, label);
    past.current = [...past.current, { kind: "design" as const, label }].slice(-80);
    future.current = [];
    bump((n) => n + 1);
  }, [design]);
  const designForPanels = useMemo(() => ({ ...design, change: designChange }), [design, designChange]);

  const notify = useCallback((text: string, tone: "ok" | "bad" = "ok") => toast({ tone, text }), [toast]);

  const editPlan = useCallback(async (command: EditCommand, label: string): Promise<boolean> => {
    if (!resp || demoMode) return false;
    setPlanBusy(true);
    try {
      const next = await api.edit(planId, resp.version, command, true);
      setResp(next);
      past.current = [...past.current, { kind: "plan" as const, label, from: resp.version, to: next.version }].slice(-80);
      future.current = [];
      notify(`${label} · version ${next.version}`, "ok");
      return true;
    } catch (e) {
      // the server's reasons (which check failed, on what), as the 2D editor shows them
      const reasons = e instanceof ApiError && Array.isArray(e.details)
        ? (e.details as { message?: unknown }[]).map((d) => d?.message).filter((m): m is string => typeof m === "string" && !!m).slice(0, 2) : [];
      const why = e instanceof ApiError
        ? [e.message, ...reasons, e.suggestion].filter(Boolean).join(" ") : "The change could not be made.";
      notify(`Not applied: ${why}`, "bad");
      if (e instanceof ApiError && e.status === 409) void api.plan(planId).then(setResp).catch(() => undefined);
      return false;
    } finally {
      setPlanBusy(false);
    }
  }, [resp, demoMode, planId, notify]);

  const restore = useCallback(async (version: number, label: string) => {
    if (!resp) return false;
    setPlanBusy(true);
    try {
      const next = await api.restore(planId, version, resp.version);
      setResp(next);
      notify(`${label} · version ${next.version}`, "ok");
      return true;
    } catch (e) {
      notify(`Could not ${label.toLowerCase()}: ${e instanceof ApiError ? e.message : "try again"}`, "bad");
      return false;
    } finally {
      setPlanBusy(false);
    }
  }, [resp, planId, notify]);

  const undo = useCallback(async () => {
    const step = past.current[past.current.length - 1];
    if (!step || planBusy) return;
    if (step.kind === "design") design.undo();
    else if (!(await restore(step.from, `Undid: ${step.label}`))) return;
    past.current = past.current.slice(0, -1);
    future.current = [...future.current, step];
    bump((n) => n + 1);
  }, [design, restore, planBusy]);
  const redo = useCallback(async () => {
    const step = future.current[future.current.length - 1];
    if (!step || planBusy) return;
    if (step.kind === "design") design.redo();
    else if (!(await restore(step.to, `Redid: ${step.label}`))) return;
    future.current = future.current.slice(0, -1);
    past.current = [...past.current, step];
    bump((n) => n + 1);
  }, [design, restore, planBusy]);
  useEffect(() => {
    const key = (e: KeyboardEvent) => {
      const t = e.target as HTMLElement | null;
      if (t && (["INPUT", "TEXTAREA", "SELECT"].includes(t.tagName) || t.isContentEditable)) return;
      if (!(e.ctrlKey || e.metaKey)) return;
      if (e.key.toLowerCase() === "z" && !e.shiftKey) { e.preventDefault(); void undo(); }
      else if ((e.key.toLowerCase() === "z" && e.shiftKey) || e.key.toLowerCase() === "y") { e.preventDefault(); void redo(); }
    };
    window.addEventListener("keydown", key);
    return () => window.removeEventListener("keydown", key);
  }, [undo, redo]);

  // ------------------------------------------------------------ the model the panels check against
  const base = useMemo<BuiltModel | null>(() => (plan ? buildModel(plan) : null), [plan]);
  const furnished = useMemo(() => (base && plan ? applyFurniture(base, plan, design.shown) : null), [base, plan, design.shown]);

  // a selection of something that is gone after a plan edit is dropped
  useEffect(() => {
    if (!selection || !plan) return;
    const fl = plan.floors.find((f) => f.level === selection.level);
    const gone = selection.kind === "wall" ? !fl?.walls.some((w) => w.id === selection.id)
      : selection.kind === "opening" ? !fl?.openings.some((o) => o.id === selection.id)
        : selection.roomId ? !fl?.rooms.some((r) => r.id === selection.roomId) : false;
    if (gone) setSelection(null);
  }, [plan, selection]);

  if (error) {
    return (
      <div className="mx-auto max-w-3xl px-4 py-16">
        <EmptyState title="Can't open this plan" action={<Link className={buttonCls("secondary")} to={demoMode ? "/" : "/projects"}>Go to projects</Link>}>{error}</EmptyState>
      </div>
    );
  }
  if (!resp || !plan || !base || !furnished) return <div className="mx-auto max-w-7xl px-4 py-8"><Skeleton className="h-[75vh]" /></div>;

  const unit = plan.display_unit ?? "ft";
  const floor = plan.floors.find((f) => level >= f.level && level < f.level + (f.repeats ?? 1)) ?? plan.floors[0];
  const room = selected ? floor?.rooms.find((r) => r.id === selected) ?? null : null;
  const back = plan2dHref(planId, { version: resp.version, level: floor?.level ?? level, room: room?.id, job: start.job });
  const doc = design.doc;
  const presentation = design.shown.environment.presentation ?? "standard";

  // ------------------------------------------------------------ furniture: checked before it is kept
  const storeyOfScope = (scope: string) => (scope.startsWith("S") ? Number(scope.slice(1))
    : furnished.storeys.find((s) => s.level === Number(scope.slice(1)) && s.storey === storey)?.storey
      ?? furnished.storeys.find((s) => s.level === Number(scope.slice(1)))?.storey ?? 0);
  const furnish = (scope: string, item: string, edit: FurnitureEdit | null, label: string): boolean => {
    const added = doc.added.find((a) => `${a.id}@${a.room_id}` === item);
    let next: DesignDocument;
    if (added && edit?.removed) {
      next = { ...doc, added: doc.added.filter((a) => a !== added), furniture: Object.fromEntries(Object.entries(doc.furniture).filter(([k]) => !k.endsWith(`|${item}`))) };
    } else {
      next = editFurniture(doc, scope, item, edit);
    }
    if (!edit?.removed) {
      const s = storeyOfScope(scope);
      const before = pieceParts(furnished, s, item);
      const reason = checkPlacement(applyFurniture(base, plan, next), plan, s, item, before.length ? before : null);
      if (reason) {
        notify(`Not moved: ${reason}`, "bad");
        return false;
      }
    }
    designChange(() => next, label);
    return true;
  };
  const addPiece = (a: AddedFurniture, label: string): boolean => {
    const r = plan.floors.find((f) => f.level === a.level)?.rooms.find((x) => x.id === a.room_id);
    if (!r) return false;
    const s = a.storey ?? storeyOfScope(`L${a.level}`);
    // the first free spot, from the room's centre outward on a 200 mm grid
    const spots: [number, number][] = [[a.x, a.y]];
    for (let ring = 1; ring <= 12; ring++) {
      for (let i = -ring; i <= ring; i++) {
        for (const [dx, dy] of [[i, -ring], [i, ring], [-ring, i], [ring, i]]) spots.push([a.x + dx * 200, a.y + dy * 200]);
      }
    }
    for (const [x, y] of spots) {
      if (x < r.clear.x || x > r.clear.x + r.clear.w || y < r.clear.y || y > r.clear.y + r.clear.h) continue;
      const next = { ...doc, added: [...doc.added, { ...a, x, y }] };
      if (!checkPlacement(applyFurniture(base, plan, next), plan, s, `${a.id}@${a.room_id}`, null)) {
        designChange(() => next, label);
        return true;
      }
    }
    notify(`Not added: there is no free spot for it in ${r.name}.`, "bad");
    return false;
  };

  // ------------------------------------------------------------ drag and drop from the 3D view
  const onDrop = (r: DropResult) => {
    if (!selection) return;
    const fl = plan.floors.find((f) => f.level === selection.level);
    if (r.kind === "furniture") {
      const own = doc.furniture[`S${selection.storey}|${selection.id}`]
        || doc.added.some((a) => a.storey === selection.storey && `${a.id}@${a.room_id}` === selection.id);
      const scope = own ? `S${selection.storey}` : `L${selection.level}`;
      const cur = doc.furniture[`${scope}|${selection.id}`] ?? {};
      furnish(scope, selection.id, { dx: (cur.dx ?? 0) + r.dx, dy: (cur.dy ?? 0) + r.dy }, `Moved the ${selection.label.split(" · ")[0].toLowerCase()}`);
    } else if (r.kind === "opening") {
      const o = fl?.openings.find((x) => x.id === selection.id);
      const d = o ? (o.orientation === "h" ? r.dx : r.dy) : 0;
      if (o && d) void editPlan({ type: "move_opening", level: selection.level, opening_id: o.id, delta_mm: d }, `Moved the ${o.kind === "window" ? "window" : "door"} ${formatLength(Math.abs(d), unit)}`);
    } else if (r.kind === "wall") {
      const w = fl?.walls.find((x) => x.id === selection.id);
      const d = w ? (w.orientation === "h" ? r.dy : r.dx) : 0;
      const c = w && fl && d ? moveWallCommand(fl, w, d) : null;
      if (c) void editPlan(c, `Moved the wall ${formatLength(Math.abs(d), unit)}`);
    } else if (r.kind === "room" && selection.roomId) {
      const name = fl?.rooms.find((x) => x.id === selection.roomId)?.name ?? "the room";
      void editPlan({ type: "move_room", level: selection.level, room_id: selection.roomId, dx_mm: r.dx, dy_mm: r.dy }, `Moved ${name}`);
    }
  };

  // selecting something opens its options: the Selected tab, and the panel itself where it folds away (narrow screens)
  const select = (s: SceneSelection | null) => {
    setSelection(s);
    if (s) { setTab("selected"); setPanelOpen(true); }
  };
  const ws: Workspace = {
    plan, version: resp.version, unit, base, model: furnished, design: designForPanels, storey, level: floor.level, room,
    selection, select, selectRoom: (id) => setSelected(id),
    notify, furnish, addPiece, editPlan: demoMode ? undefined : editPlan, planBusy, readOnlyPlan: demoMode,
  };
  const views = design.shown.views;
  const setViews = (v: SavedView[], label: string) => designChange((d) => ({ ...d, views: v }), label);

  return (
    <div className="flex h-[calc(100vh-4rem)] min-h-[560px] flex-col">
      <div className="border-b border-line bg-surface">
        <div className="mx-auto flex max-w-[1800px] flex-wrap items-center justify-between gap-3 px-4 py-2.5">
          <div className="flex min-w-0 items-center gap-3">
            <Link to={back} className="rounded-md p-1.5 text-muted hover:bg-sunken hover:text-ink" aria-label="Back to the 2D plan">
              <ArrowLeft className="h-4 w-4" />
            </Link>
            <div className="min-w-0">
              <div className="flex items-center gap-2">
                <h1 className="truncate font-display text-lg">{plan.title}</h1>
                <Badge tone="accent"><span className="flex items-center gap-1"><BoxIcon className="h-3 w-3" /> 3D view</span></Badge>
                {plan.house_type && plan.house_type !== "independent" && (
                  <Badge tone="neutral">{HOUSE_TYPES[plan.house_type as HouseType]?.label ?? plan.house_type}</Badge>
                )}
                {demoMode && <Badge tone="warn">Demo fixture</Badge>}
              </div>
              <p className="text-xs text-muted">
                {resp.candidate.label} · version {resp.version}
                {room ? ` · ${room.name}, ${formatLength(room.clear.w, unit)} × ${formatLength(room.clear.h, unit)}, ${formatArea(room.clear_area_m2, unit)}` : ""}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2">
            <span className={cx("flex items-center gap-1 text-2xs", design.saveState === "failed" || design.saveState === "conflict" ? "text-bad" : "text-muted")}
              role="status" aria-live="polite" title={design.saveError ?? undefined}>
              {(design.saveState === "saving" || planBusy) && <Spinner className="h-3 w-3" />}
              {planBusy ? "Checking the change…" : SAVE_WORDS[design.saveState]}
              {design.saveState === "failed" && <button type="button" onClick={design.saveNow} className="underline">Retry</button>}
              {design.saveState === "conflict" && <button type="button" onClick={design.reload} className="underline">Reload</button>}
            </span>
            <div className="flex">
              <button type="button" onClick={() => void undo()} disabled={!past.current.length || planBusy} aria-label="Undo"
                title={past.current.length ? `Undo: ${past.current[past.current.length - 1].label} (Ctrl+Z)` : "Nothing to undo"}
                className="rounded-l-md border border-line p-1.5 hover:bg-sunken disabled:opacity-40"><Undo2 className="h-4 w-4" /></button>
              <button type="button" onClick={() => void redo()} disabled={!future.current.length || planBusy} aria-label="Redo"
                title={future.current.length ? `Redo: ${future.current[future.current.length - 1].label} (Ctrl+Shift+Z)` : "Nothing to redo"}
                className="-ml-px rounded-r-md border border-line p-1.5 hover:bg-sunken disabled:opacity-40"><Redo2 className="h-4 w-4" /></button>
            </div>
            <Segmented ariaLabel="Presentation" size="sm" value={presentation}
              onChange={(v) => designChange((d) => ({ ...d, environment: { ...d.environment, presentation: v } }), v === "realistic" ? "Realistic presentation" : "Standard presentation")}
              options={[{ value: "standard", label: "Standard" }, { value: "realistic", label: "Realistic" }]} />
            <button type="button" onClick={() => setPanelOpen((v) => !v)} aria-expanded={panelOpen} className={cx(buttonCls("secondary", "sm"), "xl:hidden")}>
              <PanelRight className="h-4 w-4" /> Customise
            </button>
            <Link to={back} className={buttonCls("secondary", "sm")}><MapIcon className="h-4 w-4" /> 2D plan</Link>
          </div>
        </div>
      </div>
      <div className="relative mx-auto flex min-h-0 w-full max-w-[1800px] flex-1 gap-3 p-3">
        <div className="min-h-0 min-w-0 flex-1">
          <Suspense fallback={<div className="flex h-full items-center justify-center rounded-xl border border-line text-sm text-muted">Loading the 3D viewer…</div>}>
            <Live3DView plan={plan} revision={resp.version} level={level} unit={unit} title={plan.title}
              onLevel={setLevel} onStorey={setStorey} selectedRoom={selected}
              onSelectRoom={(id, l) => { setLevel(l); setSelected(id); }}
              selection={selection} onSelect={select}
              design={design.shown} presentation={presentation}
              views={views} onSaveView={(v) => setViews([...views, v], `Saved the view "${v.name}"`)}
              onDeleteView={(id) => setViews(views.filter((v) => v.id !== id), "Deleted a saved view")}
              overlay={moveTool && selection ? (m) => (
                <DragOverlay model={m} plan={plan} selection={selection} onDrop={onDrop} unitLabel={(mm) => formatLength(mm, unit)} />
              ) : undefined}
              toolbar={(
                <div className="flex flex-wrap items-center gap-2 border-b border-line bg-sunken/40 px-2 py-1 text-2xs">
                  <label className="flex items-center gap-1.5">
                    <input type="checkbox" checked={moveTool} onChange={(e) => setMoveTool(e.target.checked)} className="accent-accent" />
                    Drag to move the selected object
                  </label>
                  <span className="truncate text-muted">
                    {selection ? `Selected: ${selection.label}` : "Click a wall, floor, door, window or piece of furniture to customise it"}
                  </span>
                  {design.previewing && <Badge tone="warn">Preview</Badge>}
                </div>
              )} />
          </Suspense>
        </div>
        <div className={cx("min-h-0 w-[360px] max-w-[calc(100%-1.5rem)] shrink-0", panelOpen ? "absolute inset-y-3 right-3 z-30 block shadow-pop xl:static xl:shadow-none" : "hidden xl:block")}>
          <DesignPanel ws={ws} tab={tab} onTab={setTab} onClose={() => setPanelOpen(false)} />
        </div>
      </div>
    </div>
  );
}
