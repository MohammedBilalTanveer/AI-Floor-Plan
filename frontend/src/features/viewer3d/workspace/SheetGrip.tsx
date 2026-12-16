// The Customise panel on a phone: a sheet under the 3D view (never over it), in three sizes. "tabs" leaves only the
// tab row, so the model has nearly the whole screen; "half" (where it opens) shares the screen; "full" leaves a strip
// of the view. Its grip is dragged to any height and settles at the nearest size (dragged below the tabs, the sheet
// closes), tapped to step to the next one, and takes the arrow keys.

import { type KeyboardEvent, type PointerEvent, useRef } from "react";

export type SheetSize = "tabs" | "half" | "full";

/** Each size's share of the workspace's height under the plan bar ("tabs": the grip and the tab row alone). */
export const SHEET_SHARE: Record<SheetSize, number | null> = { tabs: null, half: 0.45, full: 0.88 };
const ORDER: SheetSize[] = ["tabs", "half", "full"];
const WORDS: Record<SheetSize, string> = { tabs: "tabs only", half: "half the screen", full: "nearly the whole screen" };
/** The sheet's height with only the grip and the tabs showing, in pixels. */
export const SHEET_TABS_PX = 74;

/** The size nearest a dragged height ``h`` in a workspace ``total`` pixels high; null: dragged well below the tabs,
 * to close the sheet. */
export function nearestSheetSize(h: number, total: number): SheetSize | null {
  if (h < SHEET_TABS_PX * 0.6) return null;
  const at = (s: SheetSize) => (SHEET_SHARE[s] === null ? SHEET_TABS_PX : SHEET_SHARE[s]! * total);
  return ORDER.reduce((best, s) => (Math.abs(at(s) - h) < Math.abs(at(best) - h) ? s : best), ORDER[0]);
}

/** The next size a tap on the grip goes to: up to the full sheet, then back down to half. */
export function nextSheetSize(s: SheetSize): SheetSize {
  return s === "tabs" ? "half" : s === "half" ? "full" : "half";
}

/** The grip at the top of the sheet. ``onDrag`` gets the height being dragged to (null when the drag ends). */
export function SheetGrip({ size, onSize, onDrag, onClose }: {
  size: SheetSize; onSize: (s: SheetSize) => void; onDrag: (px: number | null) => void; onClose: () => void;
}) {
  const drag = useRef<{ id: number; y: number; h: number; total: number; moved: boolean } | null>(null);
  const sheetOf = (el: Element) => el.closest<HTMLElement>("[data-sheet]");

  const down = (e: PointerEvent<HTMLButtonElement>) => {
    const sheet = sheetOf(e.currentTarget);
    const total = sheet?.parentElement?.clientHeight ?? 0;
    if (!sheet || !total) return;
    e.currentTarget.setPointerCapture?.(e.pointerId);
    drag.current = { id: e.pointerId, y: e.clientY, h: sheet.getBoundingClientRect().height, total, moved: false };
  };
  const move = (e: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d || e.pointerId !== d.id) return;
    const dy = e.clientY - d.y;
    if (Math.abs(dy) > 4) d.moved = true;
    if (d.moved) onDrag(Math.max(SHEET_TABS_PX * 0.4, Math.min(d.total * 0.94, d.h - dy)));
  };
  const up = (e: PointerEvent<HTMLButtonElement>) => {
    const d = drag.current;
    if (!d || e.pointerId !== d.id) return;
    drag.current = null;
    onDrag(null);
    // a tap steps to the next size; a drag settles at the size nearest where it was let go
    if (!d.moved) { onSize(nextSheetSize(size)); return; }
    const to = nearestSheetSize(d.h - (e.clientY - d.y), d.total);
    if (to) onSize(to);
    else onClose();
  };
  const key = (e: KeyboardEvent<HTMLButtonElement>) => {
    const i = ORDER.indexOf(size);
    const to = e.key === "ArrowUp" ? ORDER[Math.min(ORDER.length - 1, i + 1)] : e.key === "ArrowDown" ? ORDER[Math.max(0, i - 1)] : null;
    if (!to) return;
    e.preventDefault();
    onSize(to);
  };

  return (
    // the click comes from the pointer handlers (a tap), so a keyboard's Enter / Space steps the size here
    <button type="button" onPointerDown={down} onPointerMove={move} onPointerUp={up} onPointerCancel={up} onKeyDown={key}
      onClick={(e) => { if (e.detail === 0) onSize(nextSheetSize(size)); }}
      aria-label={`Panel size: ${WORDS[size]}. Drag, tap, or use the up and down arrows to change it; drag it down to close`}
      className="flex h-7 flex-1 touch-none cursor-ns-resize items-center justify-center rounded-md focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      <span className="h-1.5 w-12 rounded-full bg-line-strong" aria-hidden />
    </button>
  );
}
