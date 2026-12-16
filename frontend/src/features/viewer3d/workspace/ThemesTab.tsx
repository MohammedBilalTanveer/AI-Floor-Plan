// Themes: coordinated sets of finishes. A card previews its theme on the scope chosen above the tabs (the whole
// building, a floor, one storey of a repeated floor, a room) and opens its details: a larger picture of the theme on
// a living room and on a house front, and the finishes it sets, inside and out. Apply keeps it, Cancel goes back.
// Finishes chosen for narrower scopes inside stay unless "replace" is ticked. Search and the style filters narrow the
// list; the filters are the tags the themes actually carry.

import { Check, Palette, RotateCcw, Sparkles, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState } from "react";
import { cx, Segmented } from "../../../components/ui";
import { ConfirmDialog, FilterChip, PanelEmpty, SearchInput } from "../../../components/ui/studio";
import { SLOTS, type SlotId, THEMES, THEME_BY_ID, tokenLabel } from "../design/catalog";
import { applyTheme, customisedWithin, type DesignScope, resetAll, resetScope } from "../design/document";
import { scopeFor, scopeWords } from "./ScopePicker";
import { Swatch } from "./Swatches";
import { ThemePicture } from "./ThemePicture";
import type { PictureKind } from "./themePictures";
import type { Workspace } from "./types";

function themeAt(ws: Workspace, scope: DesignScope): string | null {
  const d = ws.design.doc;
  if (scope.kind === "building") return d.theme;
  const key = `${scope.storey !== undefined && scope.storey !== null ? `S${scope.storey}` : `L${scope.level}`}`;
  return (scope.kind === "floor" ? d.floors[key] : d.rooms[`${key}:${scope.roomId}`])?.theme ?? null;
}

/** The style tags the themes carry, most common first (the filters: none is offered that no theme has). */
export const THEME_TAGS = (() => {
  const n = new Map<string, number>();
  for (const t of THEMES) for (const tag of t.tags) n.set(tag, (n.get(tag) ?? 0) + 1);
  return [...n].sort((a, b) => b[1] - a[1] || a[0].localeCompare(b[0])).map(([tag]) => tag);
})();

/** A theme's finishes, in the order of the Interior and Exterior tabs. */
export function finishesOf(themeId: string): { area: "interior" | "exterior"; slot: SlotId; label: string; token: string }[] {
  const t = THEME_BY_ID.get(themeId);
  if (!t) return [];
  return SLOTS.filter((s) => t.finishes[s.id]).map((s) => ({ area: s.area, slot: s.id, label: s.label, token: t.finishes[s.id]! }));
}

export function ThemesTab({ ws, scopeKey }: { ws: Workspace; scopeKey: string }) {
  const ctx = { model: ws.model, storey: ws.storey, room: ws.room ? { id: ws.room.id, name: ws.room.name } : null };
  const scope = scopeFor(ctx, scopeKey);
  const [replace, setReplace] = useState(false);
  const [previewing, setPreviewing] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [tag, setTag] = useState<string | null>(null);
  const [view, setView] = useState<PictureKind>("room");
  const [confirmAll, setConfirmAll] = useState(false);
  const detail = useRef<HTMLElement>(null);
  const current = themeAt(ws, scope);
  const inner = customisedWithin(ws.design.doc, scope);
  const innerCount = inner.rooms.length + inner.objects.length + inner.floors.length;

  // leaving the tab ends a preview
  // leaving the tab drops a preview that was not applied, and says so rather than losing it silently
  const unapplied = useRef<string | null>(null);
  unapplied.current = previewing;
  const dropped = (id: string) =>
    ws.notify(`Not applied: the ${THEME_BY_ID.get(id)?.name ?? ""} theme was only a preview. Open it again and press Apply to keep it.`, "bad");
  useEffect(() => () => {
    ws.design.preview(null);
    if (unapplied.current) dropped(unapplied.current);
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const preview = (id: string) => {
    setPreviewing(id);
    ws.design.preview(applyTheme(ws.design.doc, id, scope, replace));
  };
  const cancel = () => { unapplied.current = null; setPreviewing(null); ws.design.preview(null); };
  // a preview was for the scope it was made on
  const scopeId = JSON.stringify(scope);
  useEffect(() => { if (previewing) { dropped(previewing); cancel(); } }, [scopeId]); // eslint-disable-line react-hooks/exhaustive-deps
  // the details open where they can be seen
  // bring the details into view from their top (the picture and its Room / Front switch), just under the panel's
  // sticky "Apply to" bar. Worked out by hand: the section appears above the card just clicked, and the browser's
  // scroll anchoring would otherwise cancel a scrollIntoView and leave the picture under the bar.
  useEffect(() => {
    if (!previewing) return;
    const id = requestAnimationFrame(() => {
      const sec = detail.current;
      const scroller = sec?.closest<HTMLElement>("[role=tabpanel]");
      if (!sec || !scroller) { sec?.scrollIntoView?.({ block: "start" }); return; }
      const bar = scroller.querySelector<HTMLElement>(":scope > .sticky");
      const gap = (bar?.offsetHeight ?? 0) + 8;
      const top = scroller.scrollTop + sec.getBoundingClientRect().top - scroller.getBoundingClientRect().top - gap;
      scroller.scrollTo?.({ top: Math.max(0, top), behavior: "smooth" });
    });
    return () => cancelAnimationFrame(id);
  }, [previewing]);
  const where = scopeWords(scope, ctx);
  const apply = () => {
    if (!previewing) return;
    const name = THEME_BY_ID.get(previewing)?.name;
    ws.design.change((d) => applyTheme(d, previewing, scope, replace), `${name} theme on ${where}`);
    unapplied.current = null;
    setPreviewing(null);
    ws.notify(`${name} applied to ${where}.`, "ok");
  };
  // the page asks before anything drops the preview
  useEffect(() => {
    ws.holdPreview(previewing ? {
      what: `The ${THEME_BY_ID.get(previewing)?.name ?? ""} theme on ${where}`,
      applyLabel: "Apply theme", apply, discard: cancel,
    } : null);
  });
  useEffect(() => () => ws.holdPreview(null), []); // eslint-disable-line react-hooks/exhaustive-deps

  const shown = useMemo(() => {
    const q = query.trim().toLowerCase();
    return THEMES.filter((t) => (!tag || t.tags.includes(tag))
      && (!q || t.name.toLowerCase().includes(q) || t.description.toLowerCase().includes(q) || t.tags.some((x) => x.toLowerCase().includes(q))));
  }, [query, tag]);
  const open = previewing ? THEME_BY_ID.get(previewing) : null;

  return (
    <div className="space-y-3">
      <p className="text-2xs text-muted">
        Now on {where}: <span className="font-medium text-ink">{current ? THEME_BY_ID.get(current)?.name : scope.kind === "building" ? "Original look" : "Same as the scope above"}</span>
        {innerCount > 0 && (
          <span className="ml-1 inline-flex items-center gap-1 rounded-full bg-warn/10 px-1.5 py-px text-[10px] font-medium text-warn"
            title={`${innerCount} narrower choice${innerCount > 1 ? "s" : ""} inside keep${innerCount > 1 ? "" : "s"} ${innerCount > 1 ? "their" : "its"} own finish`}>
            <Sparkles className="h-2.5 w-2.5" aria-hidden /> {innerCount} customised inside
          </span>
        )}
      </p>

      {open && (
        <section ref={detail} aria-label={`${open.name} theme`} className="overflow-hidden rounded-xl border border-accent bg-surface shadow-sm [overflow-anchor:none]">
          <div className="relative">
            <ThemePicture themeId={open.id} name={open.name} kind={view} inset={false} />
            <div className="absolute left-2 top-2">
              <Segmented ariaLabel="Picture" size="sm" value={view} onChange={setView} className="bg-surface/90 shadow-sm backdrop-blur"
                options={[{ value: "room" as const, label: "Room" }, { value: "front" as const, label: "Front" }]} />
            </div>
            <button type="button" onClick={cancel} aria-label="Close the theme details"
              className="hit absolute right-2 top-2 rounded-full bg-surface/90 p-1.5 text-ink shadow-sm backdrop-blur hover:bg-surface"><X className="h-3.5 w-3.5" /></button>
          </div>
          <div className="space-y-2.5 p-3">
            <div>
              <h3 className="font-display text-base leading-tight">{open.name}</h3>
              <p className="mt-0.5 text-xs leading-snug text-muted">{open.description}</p>
            </div>
            {(["interior", "exterior"] as const).map((area) => {
              const list = finishesOf(open.id).filter((f) => f.area === area);
              if (!list.length) return null;
              return (
                <div key={area}>
                  <p className="mb-1 text-[10px] font-semibold uppercase tracking-wide text-muted">{area === "interior" ? "Inside" : "Outside"}</p>
                  <ul className="grid grid-cols-2 gap-x-2 gap-y-1.5">
                    {list.map((f) => (
                      <li key={f.slot} className="flex min-w-0 items-center gap-1.5" title={`${f.label}: ${tokenLabel(f.token)}`}>
                        <Swatch id={f.token} size="sm" className="shrink-0" />
                        <span className="min-w-0 leading-tight">
                          <span className="block truncate text-[10px] text-muted">{f.label}</span>
                          <span className="block truncate text-2xs">{tokenLabel(f.token)}</span>
                        </span>
                      </li>
                    ))}
                  </ul>
                </div>
              );
            })}
            <label className="flex items-start gap-2 rounded-md bg-sunken/60 p-2 text-2xs">
              <input type="checkbox" checked={replace} onChange={(e) => { setReplace(e.target.checked); if (previewing) ws.design.preview(applyTheme(ws.design.doc, previewing, scope, e.target.checked)); }}
                className="mt-0.5 accent-accent" />
              <span>Also replace the finishes chosen for rooms and objects inside {where}{innerCount > 0 ? ` (${innerCount})` : ""}</span>
            </label>
          </div>
        </section>
      )}

      <SearchInput value={query} onChange={setQuery} placeholder="Search themes" label="Search themes" />
      <div className="-mx-1 flex gap-1 overflow-x-auto px-1 pb-0.5 studio-scroll" role="group" aria-label="Filter themes by style">
        <FilterChip active={tag === null} onClick={() => setTag(null)} count={THEMES.length}>All</FilterChip>
        {THEME_TAGS.map((t) => (
          <FilterChip key={t} active={tag === t} onClick={() => setTag(tag === t ? null : t)}>{t}</FilterChip>
        ))}
      </div>

      {shown.length === 0 ? (
        <PanelEmpty icon={<Palette className="h-5 w-5" />} title="No themes match"
          action={<button type="button" onClick={() => { setQuery(""); setTag(null); }} className="text-xs font-medium text-accent-ink hover:underline">Show every theme</button>}>
          Try another word or style.
        </PanelEmpty>
      ) : (
        <ul className="grid grid-cols-2 gap-2" aria-label="Themes">
          {shown.map((t) => {
            const on = previewing === t.id;
            const applied = current === t.id;
            return (
              <li key={t.id} className="flex">
              <button type="button" onClick={() => (on ? cancel() : preview(t.id))} aria-pressed={on}
                aria-label={`${t.name}${applied ? ", applied" : ""}`} aria-describedby={`theme-desc-${t.id}`}
                className={cx("group relative w-full overflow-hidden rounded-xl border bg-surface text-left transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                  on ? "border-accent ring-2 ring-accent/40" : applied ? "border-accent/60" : "border-line hover:border-line-strong hover:shadow-sm")}>
                <ThemePicture themeId={t.id} name={t.name} />
                {applied && (
                  <span className="absolute left-1.5 top-1.5 inline-flex items-center gap-0.5 rounded-full bg-accent px-1.5 py-0.5 text-[10px] font-semibold text-white shadow">
                    <Check className="h-2.5 w-2.5" aria-hidden /> Applied
                  </span>
                )}
                <div className="space-y-1 p-2">
                  <div className="flex h-2.5 overflow-hidden rounded-sm">{t.swatch.map((s, i) => <Swatch key={i} id={s} size="sm" className="!h-full flex-1 !rounded-none" />)}</div>
                  <p className="truncate text-xs font-semibold">{t.name}</p>
                  <p id={`theme-desc-${t.id}`} className="line-clamp-2 text-[11px] leading-snug text-muted">{t.description}</p>
                  {t.tags.length > 0 && (
                    <p className="flex flex-wrap gap-1">{t.tags.slice(0, 3).map((x) => <span key={x} className="rounded bg-sunken px-1 py-px text-[10px] text-muted">{x}</span>)}</p>
                  )}
                </div>
              </button>
              </li>
            );
          })}
        </ul>
      )}

      {previewing && (
        <div className="sticky bottom-0 z-10 -mx-3 -mb-3 flex items-center justify-between gap-2 border-t border-accent/40 bg-surface/95 px-3 py-2 text-xs shadow-[0_-6px_16px_-8px_rgba(0,0,0,0.2)] backdrop-blur" role="status">
          <span className="min-w-0 truncate">Previewing <b>{THEME_BY_ID.get(previewing)?.name}</b> on {where}</span>
          <span className="flex shrink-0 gap-1.5">
            <button type="button" onClick={cancel} className="h-8 rounded-lg border border-line px-3 font-medium hover:bg-sunken">Cancel</button>
            <button type="button" onClick={apply} className="h-8 rounded-lg bg-accent px-3 font-semibold text-white hover:bg-accent-ink">Apply</button>
          </span>
        </div>
      )}

      <div className="flex flex-wrap gap-1.5 border-t border-line pt-3">
        <button type="button" disabled={!current} onClick={() => { cancel(); ws.design.change((d) => resetScope(d, scope), `Reset ${where}`); }}
          className="flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-2xs font-medium hover:bg-sunken disabled:opacity-40">
          <RotateCcw className="h-3 w-3" /> Reset {scope.kind === "building" ? "the building theme" : where}
        </button>
        <button type="button" onClick={() => setConfirmAll(true)} className="flex h-8 items-center gap-1 rounded-lg border border-line px-2.5 text-2xs font-medium text-bad hover:bg-bad/5">
          Reset everything
        </button>
      </div>
      <ConfirmDialog open={confirmAll} title="Reset the whole design?" confirmLabel="Reset everything"
        onCancel={() => setConfirmAll(false)}
        onConfirm={() => { setConfirmAll(false); cancel(); ws.design.change(resetAll, "Reset the whole design"); ws.notify("The design is back to the original look. Undo brings it back.", "ok"); }}>
        Every theme, finish and furniture change goes back to the original look. Saved views are kept. You can undo this.
      </ConfirmDialog>
    </div>
  );
}
