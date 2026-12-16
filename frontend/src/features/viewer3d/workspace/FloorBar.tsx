// The floor navigator under the 3D view: which floor is in focus (the floor every Interior / Selected edit works on,
// and the floor the 2D plan opens on), and which floors are drawn: all of them, those up to the floor in focus, that
// floor only, or all of them pulled apart (a view only: the plan's levels never move). A repeated typical floor says
// that it is linked to its repeats.

import { ArrowUpToLine, Layers, Link2, Square, UnfoldVertical } from "lucide-react";
import type { ReactNode } from "react";
import { cx, Segmented, Select } from "../../../components/ui";
import { arrowFocus } from "../../../components/ui/studio";
import type { Storey } from "../model";
import type { FloorView } from "../Scene";

export const FLOOR_VIEWS: { value: FloorView; label: string; hint: string; icon: ReactNode }[] = [
  { value: "all", label: "All floors", hint: "The whole building", icon: <Layers className="h-3.5 w-3.5" aria-hidden /> },
  { value: "upto", label: "Up to selected", hint: "The floors up to the one in focus, open at the top", icon: <ArrowUpToLine className="h-3.5 w-3.5" aria-hidden /> },
  { value: "current", label: "Current only", hint: "Only the floor in focus", icon: <Square className="h-3.5 w-3.5" aria-hidden /> },
  { value: "explode", label: "Explode", hint: "Every floor, pulled apart (a view only: the plan's levels are unchanged)", icon: <UnfoldVertical className="h-3.5 w-3.5" aria-hidden /> },
];

export function storeyName(s: number): string {
  return s < 0 ? (s === -1 ? "Basement" : `Basement ${-s}`) : s === 0 ? "Ground floor" : `Floor ${s}`;
}

const ORDINAL = ["Ground", "First", "Second", "Third", "Fourth", "Fifth"];
/** A floor's name on its chip: "Basement", "Ground", "First" ... */
export function storeyChip(s: number): string {
  return s < 0 ? (s === -1 ? "Basement" : `B${-s}`) : ORDINAL[s] ?? `Floor ${s}`;
}

/** Above this many floors the chips become a list. */
const CHIPS_MAX = 6;

export function FloorBar({ storeys, focus, onFocus, view, onView, disabled, disabledHint }: {
  storeys: Storey[];
  focus: number;
  onFocus: (storey: number) => void;
  view: FloorView;
  onView: (v: FloorView) => void;
  /** walking and standing in a room draw every floor; the Top view one */
  disabled?: boolean;
  /** why the choice of floors shown is off */
  disabledHint?: string;
}) {
  const repeatOf = (s: Storey) => s.source !== s.storey || storeys.some((x) => x.source === s.storey && x.storey !== s.storey);
  const cur = storeys.find((s) => s.storey === focus);
  const linked = cur ? storeys.filter((s) => s.level === cur.level).length : 1;
  return (
    <div className="flex items-center gap-2 overflow-x-auto border-t border-line bg-surface px-2 py-1.5 studio-scroll" aria-label="Floors" role="group">
      <span className="flex shrink-0 items-center gap-1 text-xs font-medium text-muted"><Layers className="h-3.5 w-3.5" aria-hidden /> Floor</span>
      {storeys.length > CHIPS_MAX ? (
        <Select aria-label="Floor in focus" value={String(focus)} onChange={(e) => onFocus(Number(e.target.value))} className="!h-8 !w-44 shrink-0 !py-0 text-xs">
          {[...storeys].reverse().map((s) => <option key={s.storey} value={s.storey}>{storeyName(s.storey)}{repeatOf(s) ? " (typical, linked)" : ""}</option>)}
        </Select>
      ) : (
        <div role="radiogroup" aria-label="Floor in focus" className="flex shrink-0 items-center gap-1"
          onKeyDown={(e) => { const el = arrowFocus(e, "[role=radio]"); if (el) el.click(); }}>
          {[...storeys].reverse().map((s) => {
            const on = s.storey === focus;
            return (
              <button key={s.storey} type="button" role="radio" aria-checked={on} onClick={() => onFocus(s.storey)} tabIndex={on ? 0 : -1}
                aria-label={storeyName(s.storey)} title={`${storeyName(s.storey)}${repeatOf(s) ? " (a repeated typical floor, linked to its repeats)" : ""}`}
                className={cx("hit inline-flex h-8 min-w-[2.25rem] items-center justify-center gap-1 rounded-lg border px-2.5 text-xs font-medium tabular-nums transition-colors",
                  on ? "border-accent bg-accent text-white shadow-sm" : "border-line bg-surface text-ink hover:bg-sunken")}>
                {storeyChip(s.storey)}
                {repeatOf(s) && <Link2 className={cx("h-3 w-3", on ? "text-white/80" : "text-muted")} aria-hidden />}
              </button>
            );
          })}
        </div>
      )}
      <span className="hidden shrink-0 items-center gap-1.5 text-xs text-ink md:inline-flex">
        <span className="font-medium">{storeyName(focus)}</span>
        {linked > 1 && <span className="inline-flex items-center gap-1 rounded-full bg-accent-soft px-2 py-0.5 text-2xs font-medium text-accent-ink"><Link2 className="h-3 w-3" aria-hidden /> typical floor ×{linked}</span>}
      </span>
      <div className={cx("ml-auto shrink-0", disabled && "pointer-events-none opacity-50")} title={disabled ? disabledHint ?? "Walking and Interior always show every floor" : undefined}
        aria-disabled={disabled || undefined}>
        <Segmented ariaLabel="Floors shown" size="sm" nowrap value={view} onChange={onView}
          options={FLOOR_VIEWS.map((f) => ({
            value: f.value, hint: f.hint, name: f.label,
            label: <span className="flex items-center gap-1">{f.icon}<span className="hidden lg:inline">{f.label}</span></span>,
          }))} />
      </div>
    </div>
  );
}
