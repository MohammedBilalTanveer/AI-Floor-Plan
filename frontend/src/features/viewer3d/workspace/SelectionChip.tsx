// Over the 3D view, bottom left: what is selected (so it is clear whatever tab the panel shows, or when the panel is
// folded away), whether dragging moves it, and a way to its details; a design preview says it is only a preview.
// With nothing selected, a one-line hint that can be dismissed.

import { Eye, MousePointerClick, Move, X } from "lucide-react";
import { useState } from "react";
import { cx } from "../../../components/ui";
import { Kbd } from "../../../components/ui/studio";
import type { SceneSelection } from "../identity";
import { KIND_ICON } from "./objectTree";

export function SelectionChip({ selection, moveOn, canMove, previewing, onDetails, onClear, onToggleMove }: {
  selection: SceneSelection | null;
  /** the move tool is on (the selected object shows drag handles) */
  moveOn: boolean;
  /** the selected object can be dragged (furniture that moves, a door or window, an inside wall, a room's floor) */
  canMove: boolean;
  previewing: boolean;
  onDetails: () => void;
  onClear: () => void;
  onToggleMove?: () => void;
}) {
  const [hintGone, setHintGone] = useState(false);
  return (
    <div className="flex flex-col items-start gap-1.5">
      {previewing && (
        <span role="status" className="inline-flex items-center gap-1.5 rounded-full bg-warn px-2.5 py-1 text-2xs font-semibold text-white shadow-float">
          <Eye className="h-3 w-3" aria-hidden /> Preview: not applied yet
        </span>
      )}
      {selection ? (
        <div className="flex max-w-full items-center gap-1 rounded-xl border border-line bg-surface/95 py-1 pl-2 pr-1 text-xs shadow-float backdrop-blur" aria-label="Selected object" role="group">
          <span className="flex h-6 w-6 shrink-0 items-center justify-center rounded-md bg-accent-soft text-accent">{KIND_ICON(selection.kind, selection.id)}</span>
          <span className="min-w-0 truncate font-medium">{selection.label}</span>
          {canMove && (
            <button type="button" onClick={onToggleMove} aria-pressed={moveOn} disabled={!onToggleMove}
              title={moveOn ? "Move is on: drag the handles in the view. Click to turn it off" : "Move is off: dragging turns the camera. Click to move this"}
              className={cx("hit hidden shrink-0 items-center gap-1 rounded-md px-1.5 py-0.5 text-2xs sm:inline-flex", moveOn ? "bg-accent-soft text-accent-ink" : "text-muted hover:bg-sunken")}>
              <Move className="h-3 w-3" aria-hidden /> {moveOn ? "Moving: drag the handles" : "Move"}
            </button>
          )}
          <button type="button" onClick={onDetails} className="hit shrink-0 rounded-md px-2 py-0.5 font-medium text-accent-ink hover:bg-accent-soft">Details</button>
          <span className="hidden shrink-0 text-[10px] text-muted lg:inline" aria-hidden><Kbd>Esc</Kbd></span>
          <button type="button" onClick={onClear} aria-label="Deselect" title="Deselect (Esc)" className="hit shrink-0 rounded-md p-1 text-muted hover:bg-sunken hover:text-ink"><X className="h-3.5 w-3.5" /></button>
        </div>
      ) : !hintGone && (
        <div className="hidden items-center gap-1.5 rounded-xl border border-line bg-surface/90 py-1 pl-2 pr-1 text-2xs text-muted shadow-float sm:flex">
          <MousePointerClick className="h-3.5 w-3.5" aria-hidden /> Click a wall, floor, door, window or piece of furniture to select it
          <button type="button" onClick={() => setHintGone(true)} aria-label="Dismiss the hint" className="rounded p-0.5 hover:bg-sunken"><X className="h-3 w-3" /></button>
        </div>
      )}
    </div>
  );
}
