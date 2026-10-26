import { Maximize2, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import { cx } from "../ui";
import { PlanLegend } from "./PlanLegend";

export type LayerKey = "DIMENSION" | "ROOM_LABEL" | "ROOMS" | "OPENINGS" | "STAIR" | "ANNOTATION" | "SITE";

type View = { x: number; y: number; w: number; h: number };

/**
 * Interactive viewer for the server-rendered canonical SVG (same renderer as the export).
 * Pan/zoom only changes the viewBox; geometry is never modified client-side.
 */
export interface RoomHint { id: string; name: string; detail: string }

export function PlanViewer({
  svg, selectedId, onSelect, hiddenLayers = [], unitLabel, className, ariaLabel = "Floor plan drawing", rooms, legend = true,
}: {
  svg: string;
  selectedId?: string | null;
  onSelect?: (roomId: string | null) => void;
  hiddenLayers?: LayerKey[];
  unitLabel?: string;
  className?: string;
  ariaLabel?: string;
  /** names and sizes shown in a tooltip when hovering a room */
  rooms?: RoomHint[];
  /** show the "How to read this plan" key */
  legend?: boolean;
}) {
  const host = useRef<HTMLDivElement>(null);
  const base = useRef<View | null>(null);
  const [view, setView] = useState<View | null>(null);
  const drag = useRef<{ x: number; y: number; v: View; moved: boolean; target: Element | null } | null>(null);
  const [hover, setHover] = useState<{ id: string; x: number; y: number } | null>(null);
  const roomById = new Map((rooms ?? []).map((r) => [r.id, r]));

  const svgEl = () => host.current?.querySelector("svg") ?? null;

  // inject + read the intrinsic viewBox
  useLayoutEffect(() => {
    const el = svgEl();
    if (!el) return;
    const vb = el.getAttribute("viewBox")?.split(/\s+/).map(Number);
    if (vb && vb.length === 4) {
      base.current = { x: vb[0], y: vb[1], w: vb[2], h: vb[3] };
      setView(base.current);
    }
    el.setAttribute("role", "img");
    el.setAttribute("aria-label", ariaLabel);
  }, [svg, ariaLabel]);

  useEffect(() => {
    const el = svgEl();
    if (el && view) el.setAttribute("viewBox", `${view.x} ${view.y} ${view.w} ${view.h}`);
  }, [view]);

  // selection highlight
  useEffect(() => {
    const root = host.current;
    if (!root) return;
    root.querySelectorAll(".room.is-selected").forEach((n) => n.classList.remove("is-selected"));
    if (selectedId) {
      root.querySelectorAll("[data-room-id]").forEach((n) => {
        if (n.getAttribute("data-room-id") === selectedId) n.classList.add("is-selected");
      });
    }
  }, [selectedId, svg]);

  const zoomAt = useCallback((factor: number, cx?: number, cy?: number) => {
    setView((v) => {
      if (!v || !base.current) return v;
      const w = Math.min(base.current.w * 3, Math.max(base.current.w / 12, v.w * factor));
      const h = (w / v.w) * v.h;
      const px = cx ?? v.x + v.w / 2;
      const py = cy ?? v.y + v.h / 2;
      return { x: px - ((px - v.x) * w) / v.w, y: py - ((py - v.y) * h) / v.h, w, h };
    });
  }, []);

  const toSvg = (clientX: number, clientY: number) => {
    const el = svgEl();
    if (!el || !view) return null;
    const r = el.getBoundingClientRect();
    const s = Math.max(view.w / r.width, view.h / r.height);
    const ox = (r.width * s - view.w) / 2;
    const oy = (r.height * s - view.h) / 2;
    return { x: view.x - ox + (clientX - r.left) * s, y: view.y - oy + (clientY - r.top) * s, s };
  };

  // wheel zoom must be non-passive to prevent page scroll
  useEffect(() => {
    const root = host.current;
    if (!root) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const p = toSvg(e.clientX, e.clientY);
      zoomAt(e.deltaY > 0 ? 1.12 : 1 / 1.12, p?.x, p?.y);
    };
    root.addEventListener("wheel", onWheel, { passive: false });
    return () => root.removeEventListener("wheel", onWheel);
  });

  const fit = () => base.current && setView(base.current);

  const onKeyDown = (e: React.KeyboardEvent) => {
    const step = (view?.w ?? 1000) * 0.08;
    const pan = (dx: number, dy: number) => setView((v) => (v ? { ...v, x: v.x + dx, y: v.y + dy } : v));
    if (e.key === "+" || e.key === "=") zoomAt(1 / 1.2);
    else if (e.key === "-") zoomAt(1.2);
    else if (e.key === "0") fit();
    else if (e.key === "ArrowLeft") pan(-step, 0);
    else if (e.key === "ArrowRight") pan(step, 0);
    else if (e.key === "ArrowUp") pan(0, -step);
    else if (e.key === "ArrowDown") pan(0, step);
    else if (e.key === "Escape") onSelect?.(null);
    else return;
    e.preventDefault();
  };

  return (
    <div className={cx("relative h-full w-full overflow-hidden rounded-xl border border-line bg-[#FCFBF8]", className)}>
      <div
        ref={host}
        tabIndex={0}
        aria-label={`${ariaLabel}. Use plus and minus to zoom, arrow keys to pan, 0 to fit.`}
        className={cx("plan-viewer h-full w-full cursor-grab touch-none outline-none active:cursor-grabbing",
          ...hiddenLayers.map((l) => `hide-${l}`))}
        onKeyDown={onKeyDown}
        onPointerDown={(e) => {
          if (!view) return;
          (e.currentTarget as HTMLElement).setPointerCapture?.(e.pointerId);
          // remember what was pressed: with pointer capture, pointerup targets the host
          drag.current = { x: e.clientX, y: e.clientY, v: view, moved: false, target: e.target as Element };
        }}
        onPointerMove={(e) => {
          const d = drag.current;
          if (!d) {
            if (!roomById.size) return;
            const id = (e.target as Element).closest?.("[data-room-id]")?.getAttribute("data-room-id") ?? null;
            const box = host.current?.getBoundingClientRect();
            setHover(id && box ? { id, x: e.clientX - box.left, y: e.clientY - box.top } : null);
            return;
          }
          setHover(null);
          const p = toSvg(e.clientX, e.clientY);
          if (!p) return;
          const dx = (e.clientX - d.x) * p.s;
          const dy = (e.clientY - d.y) * p.s;
          if (Math.abs(e.clientX - d.x) + Math.abs(e.clientY - d.y) > 4) d.moved = true;
          if (d.moved) setView({ ...d.v, x: d.v.x - dx, y: d.v.y - dy });
        }}
        onPointerUp={() => {
          const d = drag.current;
          drag.current = null;
          if (d && !d.moved && onSelect) {
            const room = d.target?.closest?.("[data-room-id]") ?? null;
            onSelect(room?.getAttribute("data-room-id") ?? null);
          }
        }}
        onPointerLeave={() => setHover(null)}
        // server SVG: generated by our renderer, all text XML-escaped
        dangerouslySetInnerHTML={{ __html: svg }}
      />
      {hover && roomById.get(hover.id) && (
        <div role="tooltip" className="pointer-events-none absolute z-10 rounded-md border border-line bg-surface px-2.5 py-1.5 shadow-pop"
          style={{ left: hover.x + 14, top: hover.y + 14 }}>
          <p className="text-[12px] font-semibold text-ink">{roomById.get(hover.id)!.name}</p>
          <p className="text-[11px] text-muted">{roomById.get(hover.id)!.detail}</p>
        </div>
      )}
      {legend && <PlanLegend className="absolute bottom-3 left-3" />}
      <div className="pointer-events-none absolute left-3 top-3 flex items-center gap-2">
        <span className="rounded-md border border-line bg-surface/90 px-2 py-1 text-[11px] font-medium text-muted">
          North up {unitLabel ? `· ${unitLabel}` : ""}
        </span>
      </div>
      <div className="absolute bottom-3 right-3 flex flex-col overflow-hidden rounded-lg border border-line bg-surface shadow-card">
        <button className="p-2 text-muted hover:bg-sunken hover:text-ink" onClick={() => zoomAt(1 / 1.25)} aria-label="Zoom in"><Plus className="h-4 w-4" /></button>
        <button className="border-y border-line p-2 text-muted hover:bg-sunken hover:text-ink" onClick={() => zoomAt(1.25)} aria-label="Zoom out"><Minus className="h-4 w-4" /></button>
        <button className="p-2 text-muted hover:bg-sunken hover:text-ink" onClick={fit} aria-label="Fit to view"><Maximize2 className="h-4 w-4" /></button>
      </div>
    </div>
  );
}

/** Static, non-interactive thumbnail. */
export function PlanThumb({ svg, className }: { svg: string; className?: string }) {
  return <div className={cx("thumb", className)} aria-hidden dangerouslySetInnerHTML={{ __html: svg }} />;
}
