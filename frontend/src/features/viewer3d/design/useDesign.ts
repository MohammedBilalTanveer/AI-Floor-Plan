// The design of a plan in the workspace: loaded from the server, fitted to the plan version on screen, edited with
// undo / redo, previewed without saving, and saved a moment after each change (one save at a time, against the design
// version it was made on: a newer save elsewhere is a conflict to reload, never overwritten). Without a server (the demo)
// it lives in this browser only and says so.

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, ApiError } from "../../../lib/api";
import type { BuildingPlan } from "../../../lib/types";
import { type DesignDocument, emptyDesign, reconcile, sanitizeDesign } from "./document";

export type SaveState = "loading" | "saved" | "saving" | "unsaved" | "failed" | "conflict" | "local";

const SAVE_DELAY_MS = 700;
const HISTORY = 100; // more than the workspace keeps (80), so its design steps can always be undone here

export interface DesignState {
  /** the design on screen: the preview while there is one, else the current design */
  shown: DesignDocument;
  doc: DesignDocument;
  previewing: boolean;
  saveState: SaveState;
  saveError: string | null;
  designVersion: number;
  /** finishes whose wall, opening, room or furniture is no longer in this plan version (kept, not drawn) */
  stale: string[];
  canUndo: boolean;
  canRedo: boolean;
  /** a change, as a function of the current design; ``label`` names it in the undo history */
  change: (fn: (d: DesignDocument) => DesignDocument, label: string) => void;
  undo: () => void;
  redo: () => void;
  lastLabel: string | null;
  preview: (d: DesignDocument | null) => void;
  commitPreview: (label: string) => void;
  reload: () => void;
  saveNow: () => void;
}

export function useDesign(planId: string, planVersion: number, plan: BuildingPlan | null, demoMode = false): DesignState {
  const [doc, setDoc] = useState<DesignDocument>(emptyDesign);
  const [preview, setPreview] = useState<DesignDocument | null>(null);
  const [saveState, setSaveState] = useState<SaveState>(demoMode ? "local" : "loading");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [designVersion, setDesignVersion] = useState(0);
  const past = useRef<{ doc: DesignDocument; label: string }[]>([]);
  const future = useRef<{ doc: DesignDocument; label: string }[]>([]);
  const [, bump] = useState(0);
  const [lastLabel, setLastLabel] = useState<string | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const saving = useRef(false);
  const latest = useRef({ doc, designVersion, planVersion, dirty: false });
  latest.current.doc = doc;
  latest.current.designVersion = designVersion;
  latest.current.planVersion = planVersion;
  const [loadKey, setLoadKey] = useState(0);

  // ------------------------------------------------------------ load
  useEffect(() => {
    if (demoMode) return;
    let alive = true;
    setSaveState("loading");
    api.design(planId).then((r) => {
      if (!alive) return;
      setDoc(sanitizeDesign(r.design));
      setDesignVersion(r.design_version);
      past.current = [];
      future.current = [];
      latest.current.dirty = false;
      setSaveState("saved");
      setSaveError(null);
    }).catch((e) => {
      if (!alive) return;
      setSaveState("failed");
      setSaveError(e instanceof ApiError ? e.message : "The design could not be loaded.");
    });
    return () => { alive = false; };
  }, [planId, demoMode, loadKey]);

  // the design fitted to the plan version on screen (walls renumbered by a geometry edit keep their finishes)
  const fitted = useMemo(() => (plan ? reconcile(doc, plan) : { doc, stale: [], remapped: 0 }), [doc, plan]);

  // ------------------------------------------------------------ save
  const save = useCallback(async () => {
    if (demoMode || saving.current || !latest.current.dirty) return;
    saving.current = true;
    latest.current.dirty = false;
    setSaveState("saving");
    const { doc: d, designVersion: base, planVersion: pv } = latest.current;
    try {
      const r = await api.saveDesign(planId, base, pv, d);
      setDesignVersion(r.design_version);
      latest.current.designVersion = r.design_version;
      setSaveState(latest.current.dirty ? "unsaved" : "saved");
      setSaveError(null);
    } catch (e) {
      latest.current.dirty = true;
      if (e instanceof ApiError && e.status === 409) {
        setSaveState("conflict");
        setSaveError("This design was changed in another tab or on another device.");
      } else {
        setSaveState("failed");
        setSaveError(e instanceof ApiError ? e.message : "The design could not be saved.");
      }
    } finally {
      saving.current = false;
    }
    if (latest.current.dirty && !demoMode) {
      if (timer.current) clearTimeout(timer.current);
      timer.current = setTimeout(() => void save(), SAVE_DELAY_MS);
    }
  }, [planId, demoMode]);

  const schedule = useCallback(() => {
    latest.current.dirty = true;
    if (demoMode) return;
    setSaveState((s) => (s === "conflict" ? s : "unsaved"));
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => void save(), SAVE_DELAY_MS);
  }, [save, demoMode]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);

  // ------------------------------------------------------------ edits and history
  const commit = useCallback((next: DesignDocument, label: string) => {
    past.current = [...past.current, { doc: latest.current.doc, label }].slice(-HISTORY);
    future.current = [];
    latest.current.doc = next;
    setDoc(next);
    setLastLabel(label);
    setPreview(null);
    bump((n) => n + 1);
    schedule();
  }, [schedule]);

  const change = useCallback((fn: (d: DesignDocument) => DesignDocument, label: string) => {
    commit(fn(latest.current.doc), label);
  }, [commit]);

  const undo = useCallback(() => {
    const step = past.current.pop();
    if (!step) return;
    future.current.push({ doc: latest.current.doc, label: step.label });
    latest.current.doc = step.doc;
    setDoc(step.doc);
    setLastLabel(`Undid: ${step.label}`);
    setPreview(null);
    bump((n) => n + 1);
    schedule();
  }, [schedule]);

  const redo = useCallback(() => {
    const step = future.current.pop();
    if (!step) return;
    past.current.push({ doc: latest.current.doc, label: step.label });
    latest.current.doc = step.doc;
    setDoc(step.doc);
    setLastLabel(`Redid: ${step.label}`);
    bump((n) => n + 1);
    schedule();
  }, [schedule]);

  const commitPreview = useCallback((label: string) => {
    if (preview) commit(preview, label);
  }, [preview, commit]);

  return {
    shown: preview ?? fitted.doc,
    doc: fitted.doc,
    previewing: preview !== null,
    saveState,
    saveError,
    designVersion,
    stale: fitted.stale,
    canUndo: past.current.length > 0,
    canRedo: future.current.length > 0,
    change,
    undo,
    redo,
    lastLabel,
    preview: setPreview,
    commitPreview,
    reload: () => setLoadKey((k) => k + 1),
    saveNow: () => void save(),
  };
}
