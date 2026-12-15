// The floor bar under the 3D view: which floor is in focus (the floor every Interior / Selected edit works on), and
// which floors are drawn: all of them, those up to the floor in focus, that floor only, or all pulled apart.

import { Layers } from "lucide-react";
import { cx, Segmented } from "../../../components/ui";
import type { Storey } from "../model";
import type { FloorView } from "../Scene";

export const FLOOR_VIEWS: { value: FloorView; label: string; hint: string }[] = [
  { value: "all", label: "All floors", hint: "The whole building" },
  { value: "upto", label: "Up to selected", hint: "The floors up to the one in focus, open at the top" },
  { value: "current", label: "Current only", hint: "Only the floor in focus" },
  { value: "explode", label: "Explode", hint: "Every floor, pulled apart" },
];

export function storeyName(s: number): string {
  return s < 0 ? (s === -1 ? "Basement" : `Basement ${-s}`) : s === 0 ? "Ground floor" : `Floor ${s}`;
}

const short = (s: number) => (s < 0 ? `B${-s}` : s === 0 ? "G" : String(s));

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
  return (
    <div className="flex flex-wrap items-center gap-2 border-t border-line bg-surface px-2 py-1.5">
      <span className="flex items-center gap-1 text-2xs font-medium text-muted"><Layers className="h-3.5 w-3.5" aria-hidden /> Floor</span>
      <div role="radiogroup" aria-label="Floor in focus" className="flex flex-wrap gap-1">
        {[...storeys].reverse().map((s) => {
          const repeat = s.source !== s.storey || storeys.some((x) => x.source === s.storey && x.storey !== s.storey);
          return (
            <button key={s.storey} type="button" role="radio" aria-checked={s.storey === focus} onClick={() => onFocus(s.storey)}
              title={`${storeyName(s.storey)}${repeat ? " (a repeated typical floor)" : ""}`}
              className={cx("min-w-[2rem] rounded-md border px-2 py-0.5 text-xs font-medium tabular-nums",
                s.storey === focus ? "border-accent bg-accent text-white" : "border-line hover:bg-sunken")}>
              {short(s.storey)}
            </button>
          );
        })}
      </div>
      <span className="hidden text-2xs text-muted sm:inline">{storeyName(focus)}</span>
      <div className={cx("ml-auto", disabled && "pointer-events-none opacity-50")} title={disabled ? disabledHint ?? "Walking and Interior always show every floor" : undefined}>
        <Segmented ariaLabel="Floors shown" size="sm" value={view} onChange={onView}
          options={FLOOR_VIEWS.map((f) => ({ value: f.value, label: f.label }))} />
      </div>
    </div>
  );
}
