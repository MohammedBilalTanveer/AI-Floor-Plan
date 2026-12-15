// The right-hand panel of the 3D workspace: Themes, Interior, Exterior and Selected.

import { Home, Paintbrush, Palette, Pointer, X } from "lucide-react";
import type { ReactNode } from "react";
import { cx } from "../../../components/ui";
import { FinishesTab } from "./FinishesTab";
import { SelectedTab } from "./SelectedTab";
import { ThemesTab } from "./ThemesTab";
import type { Workspace } from "./types";

export type PanelTab = "themes" | "interior" | "exterior" | "selected";

const TABS: { id: PanelTab; label: string; icon: ReactNode }[] = [
  { id: "themes", label: "Themes", icon: <Palette className="h-3.5 w-3.5" /> },
  { id: "interior", label: "Interior", icon: <Paintbrush className="h-3.5 w-3.5" /> },
  { id: "exterior", label: "Exterior", icon: <Home className="h-3.5 w-3.5" /> },
  { id: "selected", label: "Selected", icon: <Pointer className="h-3.5 w-3.5" /> },
];

/** ``onClose``: where the panel folds away (a narrow screen), a button to fold it. */
export function DesignPanel({ ws, tab, onTab, onClose }: { ws: Workspace; tab: PanelTab; onTab: (t: PanelTab) => void; onClose?: () => void }) {
  return (
    <aside aria-label="Customise" className="flex h-full min-h-0 flex-col rounded-xl border border-line bg-surface">
      {onClose && (
        <div className="flex items-center justify-between border-b border-line px-3 py-1.5 xl:hidden">
          <span className="text-xs font-medium">Customise</span>
          <button type="button" onClick={onClose} aria-label="Close the customise panel" className="rounded p-1 hover:bg-sunken"><X className="h-3.5 w-3.5" /></button>
        </div>
      )}
      <div role="tablist" aria-label="Customise" className="grid grid-cols-4 border-b border-line">
        {TABS.map((t) => (
          <button key={t.id} type="button" role="tab" id={`tab-${t.id}`} aria-selected={tab === t.id} aria-controls={`panel-${t.id}`}
            onClick={() => onTab(t.id)}
            className={cx("flex items-center justify-center gap-1 border-b-2 px-1 py-2 text-xs font-medium",
              tab === t.id ? "border-accent text-accent" : "border-transparent text-muted hover:text-ink")}>
            {t.icon}<span>{t.label}</span>
            {t.id === "selected" && ws.selection && <span className="h-1.5 w-1.5 rounded-full bg-accent" aria-hidden />}
          </button>
        ))}
      </div>
      <div role="tabpanel" id={`panel-${tab}`} aria-labelledby={`tab-${tab}`} className="min-h-0 flex-1 overflow-y-auto p-3">
        {tab === "themes" && <ThemesTab ws={ws} />}
        {tab === "interior" && <FinishesTab key="interior" ws={ws} area="interior" />}
        {tab === "exterior" && <FinishesTab key="exterior" ws={ws} area="exterior" />}
        {tab === "selected" && <SelectedTab ws={ws} />}
        {ws.design.stale.length > 0 && (
          <p className="mt-3 rounded-md bg-warn/10 p-2 text-2xs text-ink">
            {ws.design.stale.length} finish{ws.design.stale.length > 1 ? "es" : ""} chosen for walls or doors that are no longer in this version
            {ws.design.stale.length > 1 ? " are" : " is"} kept but not shown (the wall or door was moved or removed by a plan edit).
          </p>
        )}
      </div>
    </aside>
  );
}
