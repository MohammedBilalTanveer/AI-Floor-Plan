// The right-hand panel of the 3D workspace: Themes, Interior, Exterior and Selected. One scope ("Apply to": the
// building, the floor in focus, the selected room) is shared by the first three tabs; each tab keeps its scroll place
// when another is opened and comes back. Leaving a tab, or changing the scope, while a preview is not applied asks first (``ws.guard``).

import { AlertTriangle, House, Paintbrush, Palette, Pointer, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { cx } from "../../../components/ui";
import { IconButton } from "../../../components/ui/studio";
import { FinishesTab } from "./FinishesTab";
import { ScopeBar } from "./ScopePicker";
import { SheetGrip, type SheetSize } from "./SheetGrip";
import { SelectedTab } from "./SelectedTab";
import { ThemesTab } from "./ThemesTab";
import type { Workspace } from "./types";

export type PanelTab = "themes" | "interior" | "exterior" | "selected";

const TABS: { id: PanelTab; label: string; icon: ReactNode; hint: string }[] = [
  { id: "themes", label: "Themes", icon: <Palette className="h-4 w-4" aria-hidden />, hint: "Coordinated looks for the house" },
  { id: "interior", label: "Interior", icon: <Paintbrush className="h-4 w-4" aria-hidden />, hint: "Walls, floors, ceilings, kitchen, bathrooms, doors" },
  { id: "exterior", label: "Exterior", icon: <House className="h-4 w-4" aria-hidden />, hint: "Facade, roof, site, doors and windows" },
  { id: "selected", label: "Selected", icon: <Pointer className="h-4 w-4" aria-hidden />, hint: "The building's rooms and objects, and the one selected" },
];

/** ``onClose``: where the panel folds away (a drawer or a sheet), a button to fold it. ``sheet``: its size as a sheet on
 * a phone (folded to its tabs, the content is hidden and a tab opens it to half). */
export function DesignPanel({ ws, tab, onTab, onClose, sheet }: {
  ws: Workspace; tab: PanelTab; onTab: (t: PanelTab) => void; onClose?: () => void;
  sheet?: { size: SheetSize; onSize: (s: SheetSize) => void; onDrag: (px: number | null) => void };
}) {
  const folded = sheet?.size === "tabs";
  const [scopeKey, setScopeKey] = useState("b");
  const scroller = useRef<HTMLDivElement>(null);
  const scrolls = useRef<Partial<Record<PanelTab, number>>>({});
  const tabs = useRef<HTMLDivElement>(null);

  // each tab comes back where it was left
  useLayoutEffect(() => {
    if (scroller.current) scroller.current.scrollTop = scrolls.current[tab] ?? 0;
  }, [tab]);
  const go = (t: PanelTab) => {
    if (folded && window.matchMedia?.("(max-width: 767.98px)").matches) sheet?.onSize("half");
    if (t === tab) return;
    ws.guard(() => {
      if (scroller.current) scrolls.current[tab] = scroller.current.scrollTop;
      onTab(t);
    });
  };
  const onKey = (e: KeyboardEvent) => {
    const i = TABS.findIndex((t) => t.id === tab);
    const next = e.key === "ArrowRight" ? i + 1 : e.key === "ArrowLeft" ? i - 1 : e.key === "Home" ? 0 : e.key === "End" ? TABS.length - 1 : null;
    if (next === null) return;
    e.preventDefault();
    const t = TABS[(next + TABS.length) % TABS.length];
    go(t.id);
    tabs.current?.querySelector<HTMLElement>(`#tab-${t.id}`)?.focus();
  };

  const ctx = { model: ws.model, storey: ws.storey, room: ws.room ? { id: ws.room.id, name: ws.room.name } : null };
  return (
    <aside aria-label="Customise" className="flex h-full min-h-0 flex-col overflow-hidden rounded-xl border border-line bg-surface shadow-sm">
      {onClose && (
        // a phone's sheet: only its grip (dragged down, it closes; so do Escape and the plan bar's Customise button)
        <div className="flex items-center justify-between gap-2 border-b border-line px-3 py-1 max-md:px-2 max-md:py-0.5 xl:hidden">
          {sheet && <span className="flex flex-1 md:hidden"><SheetGrip size={sheet.size} onSize={sheet.onSize} onDrag={sheet.onDrag} onClose={onClose} /></span>}
          <span className="text-xs font-semibold max-md:hidden">Customise</span>
          <IconButton label="Close the customise panel" size="sm" icon={<X className="h-4 w-4" />} onClick={onClose} className={sheet ? "max-md:!hidden" : undefined} />
        </div>
      )}
      <div ref={tabs} role="tablist" aria-label="Customise" className="grid shrink-0 grid-cols-4 gap-0.5 border-b border-line bg-surface p-1" onKeyDown={onKey}>
        {TABS.map((t) => {
          const on = tab === t.id;
          return (
            <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={on} aria-controls={`panel-${t.id}`} tabIndex={on ? 0 : -1}
              title={t.hint} onClick={() => go(t.id)}
              className={cx("relative flex flex-col items-center justify-center gap-0.5 rounded-lg px-1 py-1.5 text-xs font-medium transition-colors max-md:flex-row max-md:gap-1 max-md:py-2 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent",
                on ? "bg-accent-soft text-accent-ink" : "text-muted hover:bg-sunken hover:text-ink")}>
              {t.icon}<span>{t.label}</span>
              {t.id === "selected" && ws.selection && <span className="absolute right-1 top-1 h-1.5 w-1.5 rounded-full bg-accent ring-2 ring-surface" aria-hidden />}
            </button>
          );
        })}
      </div>
      <div ref={scroller} role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} tabIndex={-1}
        className={cx("studio-scroll min-h-0 flex-1 overflow-y-auto overflow-x-hidden overscroll-contain", folded && "max-md:hidden")}>
        {tab !== "selected" && (
          <div className="sticky top-0 z-10 border-b border-line bg-surface/95 p-3 pb-2 backdrop-blur">
            <ScopeBar ctx={ctx} value={scopeKey} onChange={(k) => { if (k !== scopeKey) ws.guard(() => setScopeKey(k)); }} rooms={tab !== "exterior"} />
          </div>
        )}
        <div className="p-3">
          {tab === "themes" && <ThemesTab ws={ws} scopeKey={scopeKey} />}
          {tab === "interior" && <FinishesTab key="interior" ws={ws} area="interior" scopeKey={scopeKey} />}
          {tab === "exterior" && <FinishesTab key="exterior" ws={ws} area="exterior" scopeKey={scopeKey} />}
          {tab === "selected" && <SelectedTab ws={ws} onRoomFinishes={() => ws.guard(() => { if (scroller.current) scrolls.current[tab] = scroller.current.scrollTop; setScopeKey("r"); onTab("interior"); })} />}
        </div>
        {ws.design.stale.length > 0 && (
          <p className="mx-3 mb-3 flex gap-2 rounded-lg border border-warn/30 bg-warn/10 p-2 text-2xs text-ink" role="note">
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-warn" aria-hidden />
            <span>
              {ws.design.stale.length} finish{ws.design.stale.length > 1 ? "es" : ""} chosen for walls or doors that are no longer in this version
              {ws.design.stale.length > 1 ? " are" : " is"} kept but not shown (the wall or door was moved or removed by a plan edit).
            </span>
          </p>
        )}
      </div>
    </aside>
  );
}
