// Where a change applies: the whole building, the floor in focus (with its repeats, or that one storey only), or the
// selected room. Narrower scopes win over broader ones (an object over its room over its floor over the building).

import { Building2, Grid2x2, Layers, Link2, Unlink } from "lucide-react";
import { cx, Segmented, Select } from "../../../components/ui";
import type { DesignScope } from "../design/document";
import type { BuiltModel } from "../model";
import { storeyChip, storeyName } from "./FloorBar";

export interface ScopeContext {
  model: BuiltModel;
  /** the physical storey in focus */
  storey: number;
  /** the selected room on that storey, if any */
  room: { id: string; name: string } | null;
}

/** Is this storey one of a repeated typical floor (several storeys showing one plan level)? */
export function isRepeated(model: BuiltModel, storey: number): boolean {
  const level = model.storeys.find((s) => s.storey === storey)?.level;
  return model.storeys.filter((s) => s.level === level).length > 1;
}

export function scopeOptions(ctx: ScopeContext, rooms = true): { key: string; label: string; scope: DesignScope }[] {
  const st = ctx.model.storeys.find((s) => s.storey === ctx.storey) ?? ctx.model.storeys[0];
  const level = st?.level ?? 0;
  const rep = isRepeated(ctx.model, ctx.storey);
  const n = ctx.model.storeys.filter((s) => s.level === level).length;
  const out: { key: string; label: string; scope: DesignScope }[] = [{ key: "b", label: "Whole building", scope: { kind: "building" } }];
  out.push({ key: "f", label: rep ? `${storeyName(st.storey)} and its ${n - 1} repeat${n > 2 ? "s" : ""} (linked)` : storeyName(st.storey), scope: { kind: "floor", level } });
  if (rep) out.push({ key: "s", label: `${storeyName(st.storey)} only (unlinked)`, scope: { kind: "floor", level, storey: st.storey } });
  if (rooms && ctx.room) {
    out.push({ key: "r", label: `${ctx.room.name}${rep ? " (all repeats)" : ""}`, scope: { kind: "room", level, roomId: ctx.room.id } });
    if (rep) out.push({ key: "rs", label: `${ctx.room.name}, ${storeyName(st.storey)} only`, scope: { kind: "room", level, storey: st.storey, roomId: ctx.room.id } });
  }
  return out;
}

export function ScopePicker({ ctx, value, onChange, rooms = true, label = "Apply to" }: {
  ctx: ScopeContext;
  value: string;
  onChange: (key: string, scope: DesignScope) => void;
  rooms?: boolean;
  label?: string;
}) {
  const opts = scopeOptions(ctx, rooms);
  const cur = opts.find((o) => o.key === value) ?? opts[0];
  return (
    <label className="block text-xs">
      <span className="text-2xs font-medium text-muted">{label}</span>
      <Select aria-label={label} value={cur.key} onChange={(e) => { const o = opts.find((x) => x.key === e.target.value)!; onChange(o.key, o.scope); }}
        className="mt-0.5 !py-1 text-xs">
        {opts.map((o) => <option key={o.key} value={o.key}>{o.label}</option>)}
      </Select>
    </label>
  );
}

export function scopeFor(ctx: ScopeContext, key: string, rooms = true): DesignScope {
  return (scopeOptions(ctx, rooms).find((o) => o.key === key) ?? scopeOptions(ctx, rooms)[0]).scope;
}

export function scopeWords(scope: DesignScope, ctx: ScopeContext): string {
  if (scope.kind === "building") return "the whole building";
  const st = ctx.model.storeys.find((s) => s.level === scope.level && (scope.storey === undefined || scope.storey === null || s.storey === scope.storey));
  const fl = st ? storeyName(scope.storey ?? st.storey) : "this floor";
  if (scope.kind === "floor") return scope.storey !== undefined && scope.storey !== null ? `${fl} only` : fl;
  return `${ctx.room?.name ?? "the room"}${scope.storey !== undefined && scope.storey !== null ? `, ${fl} only` : ""}`;
}

/** The three widths a change can have, as the scope bar shows them; ``own`` keeps it to the storey in focus where the
 * floor is a repeated typical floor. */
export type ScopeWidth = "b" | "f" | "r";
export const widthOf = (key: string): ScopeWidth => (key.startsWith("r") ? "r" : key === "b" ? "b" : "f");
export const keyOf = (width: ScopeWidth, own: boolean): string => (width === "b" ? "b" : width === "f" ? (own ? "s" : "f") : own ? "rs" : "r");

/** Where the Themes, Interior and Exterior changes apply, shared by the three tabs: the whole building, the floor in
 * focus, or the selected room; on a repeated typical floor, linked to its repeats or that storey only. */
export function ScopeBar({ ctx, value, onChange, rooms = true }: {
  ctx: ScopeContext;
  value: string;
  onChange: (key: string) => void;
  /** a room is a scope here (Interior and Themes; Exterior works on floors and the building) */
  rooms?: boolean;
}) {
  const rep = isRepeated(ctx.model, ctx.storey);
  const roomOk = rooms && !!ctx.room;
  // a room scope with no room (or on Exterior) falls back to the floor, and says so
  const width = widthOf(value) === "r" && !roomOk ? "f" : widthOf(value);
  const own = value === "s" || value === "rs";
  const scope = scopeFor(ctx, keyOf(width, own), rooms);
  return (
    <div className="space-y-1.5 rounded-lg border border-line bg-sunken/50 p-2" role="group" aria-label="Apply to">
      <div className="flex items-center justify-between gap-2">
        <span className="text-2xs font-medium uppercase tracking-wide text-muted">Apply to</span>
        <span className="truncate text-2xs text-ink" aria-live="polite">{scopeWords(scope, ctx).replace(/^the w/, "The w")}</span>
      </div>
      <Segmented ariaLabel="Apply to" size="sm" value={width} onChange={(w) => onChange(keyOf(w, own))} className="w-full"
        options={[
          { value: "b" as const, name: "Whole building", hint: "Every floor and room, unless a narrower choice says otherwise",
            label: <span className="flex items-center justify-center gap-1"><Building2 className="h-3.5 w-3.5" aria-hidden />Building</span> },
          { value: "f" as const, name: `Floor: ${storeyName(ctx.storey)}`, hint: `The floor in focus (change it under the view)`,
            label: <span className="flex items-center justify-center gap-1"><Layers className="h-3.5 w-3.5" aria-hidden />{storeyChip(ctx.storey)}</span> },
          { value: "r" as const, name: ctx.room ? `Room: ${ctx.room.name}` : "Room", disabled: !roomOk,
            hint: !rooms ? "Exterior finishes are set for a floor or the whole building" : ctx.room ? `Only ${ctx.room.name}` : "Select a room in the view (click its floor) or in Selected",
            label: <span className="flex min-w-0 items-center justify-center gap-1"><Grid2x2 className="h-3.5 w-3.5 shrink-0" aria-hidden /><span className="max-w-[7rem] truncate">{ctx.room && roomOk ? ctx.room.name : "Room"}</span></span> },
        ]} />
      {rep && width !== "b" && (
        <button type="button" onClick={() => onChange(keyOf(width, !own))} aria-pressed={own}
          className={cx("flex w-full items-center gap-1.5 rounded-md px-1.5 py-1 text-left text-2xs hover:bg-surface", own ? "text-warn" : "text-muted")}>
          {own ? <Unlink className="h-3 w-3 shrink-0" aria-hidden /> : <Link2 className="h-3 w-3 shrink-0" aria-hidden />}
          {own ? `${storeyName(ctx.storey)} only: its repeats keep their own finishes` : `Linked: the repeats of ${storeyName(ctx.storey)} change too`}
          <span className="ml-auto shrink-0 font-medium text-accent-ink">{own ? "Link" : "Unlink"}</span>
        </button>
      )}
    </div>
  );
}
