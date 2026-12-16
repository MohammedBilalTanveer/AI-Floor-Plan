// The plan header of the 3D workspace: which plan, option and version is open (and the selected room), whether the
// design is saved, undo / redo, Standard / Realistic presentation, the customise panel and the way back to the 2D plan.
// One compact row on a laptop; on a phone two short rows: the title, then the actions with the save state as an icon.

import { AlertTriangle, ArrowLeft, Check, CloudOff, Info, Map as MapIcon, PanelRight, PanelRightClose, PanelRightOpen, Redo2, Undo2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { Badge, cx, Segmented, Spinner } from "../../../components/ui";
import { IconButton, Tooltip } from "../../../components/ui/studio";
import type { SaveState } from "../design/useDesign";

/** Is the browser online? (follows the online / offline events) */
export function useOnline(): boolean {
  const [online, setOnline] = useState(() => (typeof navigator === "undefined" ? true : navigator.onLine !== false));
  useEffect(() => {
    const on = () => setOnline(true);
    const off = () => setOnline(false);
    window.addEventListener("online", on);
    window.addEventListener("offline", off);
    return () => {
      window.removeEventListener("online", on);
      window.removeEventListener("offline", off);
    };
  }, []);
  return online;
}

export interface SaveStatusProps {
  state: SaveState;
  error?: string | null;
  /** a geometry edit is being checked by the server */
  checking?: boolean;
  online: boolean;
  onRetry: () => void;
  onReload: () => void;
  /** an icon alone (the words are its name and tooltip), for a phone's narrow bar; a Retry or Reload stays */
  compact?: boolean;
}

/** What the save queue is doing, in a few words and an icon (never only a colour). It follows the real state of the
 * design's save (useDesign), not a timer. */
export function SaveStatus({ state, error, checking, online, onRetry, onReload, compact }: SaveStatusProps) {
  let icon = <Check className="h-3.5 w-3.5 text-ok" aria-hidden />;
  let words = "All changes saved";
  let tone = "text-muted";
  let action: { label: string; run: () => void } | null = null;
  if (checking) { icon = <Spinner className="h-3.5 w-3.5" />; words = "Checking the change…"; }
  else if (!online && state !== "local") {
    icon = <CloudOff className="h-3.5 w-3.5 text-warn" aria-hidden />;
    words = state === "saved" ? "Offline" : "Offline · changes will save when you reconnect";
    tone = "text-warn";
  } else if (state === "loading") { icon = <Spinner className="h-3.5 w-3.5" />; words = "Loading the design…"; }
  else if (state === "saving") { icon = <Spinner className="h-3.5 w-3.5" />; words = "Saving…"; }
  else if (state === "unsaved") { icon = <span className="h-2 w-2 rounded-full bg-warn" aria-hidden />; words = "Unsaved changes"; }
  else if (state === "failed") {
    icon = <AlertTriangle className="h-3.5 w-3.5 text-bad" aria-hidden />; words = "Not saved"; tone = "text-bad";
    action = { label: "Retry", run: onRetry };
  } else if (state === "conflict") {
    icon = <AlertTriangle className="h-3.5 w-3.5 text-bad" aria-hidden />; words = "Changed elsewhere"; tone = "text-bad";
    action = { label: "Reload", run: onReload };
  } else if (state === "local") {
    icon = <Info className="h-3.5 w-3.5 text-muted" aria-hidden />; words = "Demo · changes stay in this tab";
  }
  return (
    <span role="status" aria-live="polite" title={error ?? (compact ? words : undefined)}
      className={cx("inline-flex min-w-0 items-center gap-1.5 whitespace-nowrap text-xs", tone, compact && "h-8 justify-center px-1")}>
      {icon}<span className={compact ? "sr-only" : "truncate"}>{words}</span>
      {action && (
        <button type="button" onClick={action.run} className="rounded-md px-1.5 py-0.5 font-medium text-accent-ink underline-offset-2 hover:bg-accent-soft hover:underline">
          {action.label}
        </button>
      )}
    </span>
  );
}

export interface PlanContextBarProps {
  title: string;
  /** "Option A · version 3 · Living Room, 18' × 11', 210 sq ft" */
  meta: string;
  houseType?: string | null;
  demo: boolean;
  backHref: string;
  save: SaveStatusProps;
  undo: { can: boolean; label: string | null; run: () => void };
  redo: { can: boolean; label: string | null; run: () => void };
  busy: boolean;
  presentation: "standard" | "realistic";
  onPresentation: (v: "standard" | "realistic") => void;
  /** the panel as a drawer (narrow screens) */
  panelOpen: boolean;
  onTogglePanel: () => void;
  /** the panel as a column (wide screens): folded away to give the 3D view the room */
  panelCollapsed: boolean;
  onToggleCollapsed: () => void;
}

export function PlanContextBar(p: PlanContextBarProps) {
  return (
    <header aria-label="Plan" className="border-b border-line bg-surface">
      <div className="mx-auto flex max-w-[1920px] flex-wrap items-center gap-x-3 gap-y-1 px-3 py-1.5 sm:px-4 md:py-2">
        <div className="flex min-w-0 flex-1 basis-[280px] items-center gap-2">
          <Tooltip text="Back to the 2D plan" align="start">
            <Link to={p.backHref} aria-label="Back to the 2D plan"
              className="hit inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-lg text-muted hover:bg-sunken hover:text-ink">
              <ArrowLeft className="h-4 w-4" />
            </Link>
          </Tooltip>
          <div className="min-w-0">
            <div className="flex min-w-0 items-center gap-2">
              <h1 className="truncate font-display text-base leading-tight sm:text-lg">{p.title}</h1>
              {p.houseType && <Badge tone="neutral" className="hidden shrink-0 sm:inline-flex">{p.houseType}</Badge>}
              {p.demo && <Badge tone="warn" className="shrink-0">Demo</Badge>}
            </div>
            <p className="truncate text-xs text-muted">{p.meta}</p>
          </div>
        </div>

        <div className="flex min-w-0 items-center gap-1.5 max-md:w-full max-md:justify-end sm:gap-3">
          <span className="hidden min-w-0 md:inline-flex"><SaveStatus {...p.save} /></span>
          <span className="inline-flex min-w-0 md:hidden max-md:mr-auto"><SaveStatus {...p.save} compact /></span>
          <div className="flex items-center" role="group" aria-label="History">
            <IconButton label="Undo" disabled={!p.undo.can || p.busy} onClick={p.undo.run}
              tip={p.undo.can ? <>Undo: {p.undo.label} <span className="opacity-70">(Ctrl+Z)</span></> : "Nothing to undo"}
              icon={<Undo2 className="h-4 w-4" />} className="rounded-r-none" />
            <IconButton label="Redo" disabled={!p.redo.can || p.busy} onClick={p.redo.run}
              tip={p.redo.can ? <>Redo: {p.redo.label} <span className="opacity-70">(Ctrl+Shift+Z)</span></> : "Nothing to redo"}
              icon={<Redo2 className="h-4 w-4" />} className="-ml-px rounded-l-none" />
          </div>
          <Segmented ariaLabel="Presentation" size="sm" nowrap value={p.presentation} onChange={p.onPresentation}
            options={[
              { value: "standard", label: "Standard", hint: "Standard presentation: clean real-time shading, fast on any laptop" },
              { value: "realistic", label: "Realistic", hint: "Realistic presentation: polished materials, softer shadows and bloom (still real-time; Photo path-traces a still)" },
            ]} />
          <button type="button" onClick={p.onTogglePanel} aria-expanded={p.panelOpen}
            className="hit inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium hover:bg-sunken xl:hidden">
            <PanelRight className="h-4 w-4" aria-hidden /> <span className="sr-only sm:not-sr-only">Customise</span>
          </button>
          <IconButton label={p.panelCollapsed ? "Show the customise panel" : "Hide the customise panel"} pressed={!p.panelCollapsed}
            icon={p.panelCollapsed ? <PanelRightOpen className="h-4 w-4" /> : <PanelRightClose className="h-4 w-4" />}
            onClick={p.onToggleCollapsed} className="!hidden xl:!inline-flex" tipAlign="end" />
          <Link to={p.backHref} className="hit inline-flex h-8 items-center gap-1.5 rounded-lg border border-line bg-surface px-2.5 text-xs font-medium hover:bg-sunken">
            <MapIcon className="h-4 w-4" aria-hidden /> <span className="sr-only sm:not-sr-only">2D plan</span>
          </Link>
        </div>
      </div>
    </header>
  );
}
