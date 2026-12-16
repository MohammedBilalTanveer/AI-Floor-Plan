// Themes: coordinated sets of finishes. A click previews a theme on the chosen scope (the whole building, a floor, one
// storey of a repeated floor, a room); Apply keeps it, Cancel goes back. Finishes chosen for narrower scopes inside
// stay unless "replace" is ticked.

import { Check, RotateCcw } from "lucide-react";
import { useEffect, useState } from "react";
import { cx } from "../../../components/ui";
import { THEMES, THEME_BY_ID } from "../design/catalog";
import { applyTheme, customisedWithin, type DesignScope, resetAll, resetScope } from "../design/document";
import { scopeFor, scopeWords } from "./ScopePicker";
import { Swatch } from "./Swatches";
import { ThemePicture } from "./ThemePicture";
import type { Workspace } from "./types";

function themeAt(ws: Workspace, scope: DesignScope): string | null {
  const d = ws.design.doc;
  if (scope.kind === "building") return d.theme;
  const key = `${scope.storey !== undefined && scope.storey !== null ? `S${scope.storey}` : `L${scope.level}`}`;
  return (scope.kind === "floor" ? d.floors[key] : d.rooms[`${key}:${scope.roomId}`])?.theme ?? null;
}

export function ThemesTab({ ws, scopeKey }: { ws: Workspace; scopeKey: string }) {
  const ctx = { model: ws.model, storey: ws.storey, room: ws.room ? { id: ws.room.id, name: ws.room.name } : null };
  const scope = scopeFor(ctx, scopeKey);
  const [replace, setReplace] = useState(false);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const current = themeAt(ws, scope);
  const inner = customisedWithin(ws.design.doc, scope);
  const innerCount = inner.rooms.length + inner.objects.length + inner.floors.length;

  // leaving the tab or changing the scope ends a preview
  useEffect(() => () => ws.design.preview(null), []); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = (id: string) => {
    setPreviewing(id);
    ws.design.preview(applyTheme(ws.design.doc, id, scope, replace));
  };
  const cancel = () => { setPreviewing(null); ws.design.preview(null); };
  // a preview was for the scope it was made on
  const scopeId = JSON.stringify(scope);
  useEffect(() => { if (previewing) cancel(); }, [scopeId]); // eslint-disable-line react-hooks/exhaustive-deps
  const apply = () => {
    if (!previewing) return;
    ws.design.change((d) => applyTheme(d, previewing, scope, replace), `${THEME_BY_ID.get(previewing)?.name} theme on ${scopeWords(scope, ctx)}`);
    setPreviewing(null);
    ws.notify(`${THEME_BY_ID.get(previewing)?.name} applied to ${scopeWords(scope, ctx)}.`, "ok");
  };

  return (
    <div className="space-y-3">
      <p className="text-2xs text-muted">
        Now: <span className="font-medium text-ink">{current ? THEME_BY_ID.get(current)?.name : scope.kind === "building" ? "Original look" : "Same as the scope above"}</span>
        {innerCount > 0 && <> · {innerCount} narrower choice{innerCount > 1 ? "s" : ""} inside keep{innerCount > 1 ? "" : "s"} {innerCount > 1 ? "their" : "its"} own finish</>}
      </p>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2" role="list" aria-label="Themes">
        {THEMES.map((t) => {
          const on = (previewing ?? current) === t.id;
          return (
            <button key={t.id} type="button" role="listitem" onClick={() => preview(t.id)} aria-pressed={on}
              className={cx("group overflow-hidden rounded-lg border text-left transition", on ? "border-accent ring-1 ring-accent" : "border-line hover:border-ink/30 hover:shadow-sm")}>
              <ThemePicture themeId={t.id} name={t.name} />
              <div className="p-2">
                <div className="flex gap-0.5">{t.swatch.map((s, i) => <Swatch key={i} id={s} size="sm" className="h-3 flex-1" />)}</div>
                <p className="mt-1.5 flex items-center gap-1 text-xs font-medium">{t.name}{current === t.id && <Check className="h-3 w-3 text-accent" aria-label="applied" />}</p>
                <p className="line-clamp-2 text-2xs leading-snug text-muted">{t.description}</p>
                {t.tags.length > 0 && (
                  <p className="mt-1 flex flex-wrap gap-1">{t.tags.map((tag) => <span key={tag} className="rounded bg-sunken px-1 py-px text-[10px] text-muted">{tag}</span>)}</p>
                )}
              </div>
            </button>
          );
        })}
      </div>
      <label className="flex items-start gap-2 text-2xs">
        <input type="checkbox" checked={replace} onChange={(e) => { setReplace(e.target.checked); if (previewing) ws.design.preview(applyTheme(ws.design.doc, previewing, scope, e.target.checked)); }}
          className="mt-0.5 accent-accent" />
        <span>Also replace the finishes chosen for rooms and objects inside {scopeWords(scope, ctx)}</span>
      </label>
      {previewing && (
        <div className="sticky bottom-0 flex items-center justify-between gap-2 rounded-lg border border-accent bg-surface p-2 text-xs shadow" role="status">
          <span>Previewing <b>{THEME_BY_ID.get(previewing)?.name}</b> on {scopeWords(scope, ctx)}</span>
          <span className="flex gap-1">
            <button type="button" onClick={cancel} className="rounded-md border border-line px-2 py-1 font-medium hover:bg-sunken">Cancel</button>
            <button type="button" onClick={apply} className="rounded-md bg-accent px-2 py-1 font-medium text-white">Apply</button>
          </span>
        </div>
      )}
      <div className="flex flex-wrap gap-1.5 border-t border-line pt-2">
        <button type="button" disabled={!current} onClick={() => { cancel(); ws.design.change((d) => resetScope(d, scope), `Reset ${scopeWords(scope, ctx)}`); }}
          className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium hover:bg-sunken disabled:opacity-40">
          <RotateCcw className="h-3 w-3" /> Reset {scope.kind === "building" ? "the building theme" : scopeWords(scope, ctx)}
        </button>
        <button type="button" onClick={() => {
          if (!window.confirm("Reset every theme, finish and furniture change? Saved views are kept. You can undo this.")) return;
          cancel();
          ws.design.change(resetAll, "Reset the whole design");
        }} className="flex items-center gap-1 rounded-md border border-line px-2 py-1 text-2xs font-medium text-bad hover:bg-sunken">
          Reset everything
        </button>
      </div>
    </div>
  );
}
