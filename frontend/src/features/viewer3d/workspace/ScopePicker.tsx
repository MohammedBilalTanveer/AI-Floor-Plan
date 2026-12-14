// Where a change applies: the whole building, the floor in focus (with its repeats, or that one storey only), or the
// selected room. Narrower scopes win over broader ones (an object over its room over its floor over the building).

import { Select } from "../../../components/ui";
import type { DesignScope } from "../design/document";
import type { BuiltModel } from "../model";
import { storeyName } from "./FloorBar";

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
