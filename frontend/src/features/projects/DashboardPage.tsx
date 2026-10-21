import { FolderOpen, MoreHorizontal, Pencil, Plus, ServerOff, Trash2 } from "lucide-react";
import { useCallback, useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { relativeTime } from "../../lib/format";
import type { Project } from "../../lib/types";
import { Badge, Button, buttonCls, Dialog, EmptyState, Input, Skeleton, useToast } from "../../components/ui";

export function DashboardPage() {
  const toast = useToast();
  const [projects, setProjects] = useState<Project[] | null>(null);
  const [error, setError] = useState<ApiError | null>(null);
  const [renaming, setRenaming] = useState<Project | null>(null);
  const [deleting, setDeleting] = useState<Project | null>(null);
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [menu, setMenu] = useState<string | null>(null);

  const load = useCallback(() => {
    api.projects().then((p) => { setProjects(p); setError(null); })
      .catch((e) => setError(e instanceof ApiError ? e : new ApiError("UNKNOWN", "Failed to load", 0)));
  }, []);
  useEffect(load, [load]);

  const rename = async () => {
    if (!renaming) return;
    setBusy(true);
    try {
      await api.renameProject(renaming.id, name.trim());
      setRenaming(null);
      load();
    } catch (e) {
      toast({ tone: "bad", text: e instanceof ApiError ? e.message : "Rename failed" });
    } finally {
      setBusy(false);
    }
  };
  const remove = async () => {
    if (!deleting) return;
    setBusy(true);
    try {
      await api.deleteProject(deleting.id);
      toast({ tone: "ok", text: `Deleted “${deleting.name}”` });
      setDeleting(null);
      load();
    } catch (e) {
      toast({ tone: "bad", text: e instanceof ApiError ? e.message : "Delete failed" });
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:py-10">
      <div className="mb-8 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">Projects</p>
          <h1 className="mt-1 font-display text-3xl tracking-tight">Your floor plans</h1>
          <p className="mt-1 text-sm text-muted">Projects, plan versions and exports are stored by the planning service you are connected to.</p>
        </div>
        <Link to="/new" className={buttonCls("primary")}><Plus className="h-4 w-4" /> Create plan</Link>
      </div>

      {error ? (
        <EmptyState icon={<ServerOff className="h-8 w-8" />} title="Planning service not reachable"
          action={<div className="flex gap-2"><Button variant="secondary" onClick={load}>Retry</Button><Link to="/demo" className={buttonCls("ghost")}>Open demo plan</Link></div>}>
          {error.message} Saved projects live on the backend, so they can't be listed while it is offline.
        </EmptyState>
      ) : projects == null ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-40" />)}</div>
      ) : projects.length === 0 ? (
        <EmptyState icon={<FolderOpen className="h-8 w-8" />} title="No projects yet"
          action={<Link to="/new" className={buttonCls("primary")}>Create your first plan</Link>}>
          Describe your plot and rooms to generate dimensioned concept layouts.
        </EmptyState>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {projects.map((p) => {
            const jobId = p.summary?.last_job_id;
            const href = jobId ? `/jobs/${jobId}` : "/new";
            const best = p.summary?.best_plan_id ? `/plans/${p.summary.best_plan_id}?job=${jobId}` : null;
            return (
              <li key={p.id} className="card group relative flex flex-col p-5 transition-shadow hover:shadow-pop">
                <div className="flex items-start justify-between gap-2">
                  {/* the ::after overlay makes the whole card open the project */}
                  <Link to={href} className="min-w-0 font-display text-lg leading-snug after:absolute after:inset-0 after:rounded-xl after:content-[''] group-hover:text-accent">{p.name}</Link>
                  <div className="relative z-10">
                    <button className="rounded-md p-1 text-muted hover:bg-sunken hover:text-ink" aria-label={`Actions for ${p.name}`}
                      aria-expanded={menu === p.id} onClick={() => setMenu(menu === p.id ? null : p.id)}><MoreHorizontal className="h-4 w-4" /></button>
                    {menu === p.id && (
                      <div className="absolute right-0 z-10 mt-1 w-36 rounded-lg border border-line bg-surface py-1 shadow-pop" onMouseLeave={() => setMenu(null)}>
                        <button className="flex w-full items-center gap-2 px-3 py-1.5 text-sm hover:bg-sunken" onClick={() => { setRenaming(p); setName(p.name); setMenu(null); }}><Pencil className="h-3.5 w-3.5" /> Rename</button>
                        <button className="flex w-full items-center gap-2 px-3 py-1.5 text-sm text-bad hover:bg-bad/5" onClick={() => { setDeleting(p); setMenu(null); }}><Trash2 className="h-3.5 w-3.5" /> Delete</button>
                      </div>
                    )}
                  </div>
                </div>
                <dl className="mt-3 grid grid-cols-2 gap-2 text-[13px]">
                  <div><dt className="text-xs text-muted">Plot</dt><dd>{p.summary?.plot ?? (p.requirements?.plot.width ? `${p.requirements.plot.width} × ${p.requirements.plot.length} ${p.requirements.plot.unit ?? ""}` : "—")}</dd></div>
                  <div><dt className="text-xs text-muted">Facing</dt><dd className="capitalize">{p.summary?.facing ?? p.requirements?.plot.facing ?? "—"}</dd></div>
                  <div><dt className="text-xs text-muted">Floors</dt><dd>{p.summary?.floors ?? p.requirements?.building.floors ?? "—"}</dd></div>
                  <div><dt className="text-xs text-muted">Options</dt><dd>{p.summary?.candidates ?? "—"}</dd></div>
                </dl>
                <div className="mt-auto flex items-center justify-between pt-4 text-xs text-muted">
                  <span>Edited {relativeTime(p.updated_at)}</span>
                  <Badge tone={p.status === "generated" ? "ok" : "neutral"}>{p.status === "generated" ? "Generated" : "Draft"}</Badge>
                </div>
                <div className="relative z-10 mt-4 flex gap-2 border-t border-line pt-4">
                  {jobId ? (
                    <>
                      <Link to={href} className={buttonCls("secondary", "sm", "flex-1")}>View options</Link>
                      {best && <Link to={best} className={buttonCls("primary", "sm", "flex-1")}>Open best plan</Link>}
                    </>
                  ) : (
                    <Link to="/new" className={buttonCls("secondary", "sm", "flex-1")}>Continue in the form</Link>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}

      <Dialog open={!!renaming} onClose={() => setRenaming(null)} title="Rename project"
        footer={<><Button variant="secondary" onClick={() => setRenaming(null)}>Cancel</Button><Button loading={busy} disabled={!name.trim()} onClick={rename}>Save</Button></>}>
        <Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} aria-label="Project name" autoFocus />
      </Dialog>
      <Dialog open={!!deleting} onClose={() => setDeleting(null)} title="Delete project?"
        footer={<><Button variant="secondary" onClick={() => setDeleting(null)}>Cancel</Button><Button variant="danger" loading={busy} onClick={remove}>Delete permanently</Button></>}>
        <p className="text-sm text-muted">“{deleting?.name}” and all of its plan versions will be removed from the server. This can't be undone.</p>
      </Dialog>
    </div>
  );
}
