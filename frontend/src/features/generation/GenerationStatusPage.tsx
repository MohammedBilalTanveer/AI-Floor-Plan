import { ArrowRight, Check, CircleSlash, Columns3, Loader2, PencilLine, TriangleAlert } from "lucide-react";
import { VastuGaps } from "../../components/validation/VastuGaps";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { STAGE_LABELS, uid } from "../../lib/format";
import { saveDraft } from "../../lib/requirements";
import type { CandidateSummary, Infeasibility, Job, PlanAlternative } from "../../lib/types";
import { PlanThumb } from "../../components/floor-plan/PlanViewer";
import { Alert, Badge, Button, buttonCls, Card, cx, EmptyState, Skeleton } from "../../components/ui";
import { useJob } from "../../lib/useJob";
import { FreePlacementBadge, FreePlacementButton, FreePlacementNotice, NarrowFreeNotice, isFreePlacement } from "./FreePlacement";
import { AiVastuGuidedPanel, AnchorStrip, StrategyComparisonPanel } from "./AiVastuGuided";

const PIPELINE = ["validating_requirements", "generating_candidates", "validating_candidates", "scoring", "rendering"];

type StageRow = { name: string; state: "done" | "running" | "todo"; seconds?: number; info?: Record<string, unknown> };

/**
 * One row per pipeline stage. The job log can visit a stage more than once (a retry goes back to generating after
 * scoring), so the stage being worked on is the latest entry: it spins, and the stages after it are open again.
 */
export function stageRows(stages: Job["stages"], terminal: boolean): StageRow[] {
  const last = stages[stages.length - 1];
  let current = !terminal && last?.status === "running" ? PIPELINE.indexOf(last.name) : -1;
  if (!terminal && current < 0) {
    // between two stages: the next one not yet done is the one in progress
    current = PIPELINE.findIndex((name) => !stages.some((s) => s.name === name && s.status === "done"));
  }
  return PIPELINE.map((name, i) => {
    const entries = stages.filter((s) => s.name === name);
    const seconds = entries.reduce<number | undefined>((t, s) => (s.seconds == null ? t : (t ?? 0) + s.seconds), undefined);
    const info = entries[entries.length - 1]?.info;
    const state = i === current ? "running"
      : (current < 0 || i < current) && entries.some((s) => s.status === "done") ? "done" : "todo";
    return { name, state, seconds: state === "done" ? seconds : undefined, info };
  });
}

export function GenerationStatusPage() {
  const { jobId } = useParams();
  const { job, error, terminal } = useJob(jobId);
  const [cancelling, setCancelling] = useState(false);
  const recId = useSearchParams()[0].get("rec");  // (a job started from an accepted AI-guided Vastu strategy)

  if (error && !job) {
    return <Page><EmptyState title="Can't load this generation" action={<Link className={buttonCls("secondary")} to="/new">Back to requirements</Link>}>{error.message}</EmptyState></Page>;
  }
  if (!job) return <Page><Skeleton className="h-64" /></Page>;

  return (
    <Page>
      <div className="grid gap-6 lg:h-full lg:min-h-0 lg:grid-cols-[320px_minmax(0,1fr)] lg:grid-rows-[minmax(0,1fr)]">
        <Card className="h-fit max-h-full overflow-y-auto p-5">
          <p className="eyebrow">Generation</p>
          <h1 className="mt-1 font-display text-2xl">{headline(job)}</h1>
          <ol className="mt-5 space-y-3">
            {stageRows(job.stages, terminal).map(({ name, state, seconds, info }) => {
              const running = state === "running";
              const done = state === "done";
              return (
                <li key={name} className="flex items-start gap-3">
                  <span className={cx("mt-0.5 flex h-5 w-5 items-center justify-center rounded-full border",
                    done ? "border-accent bg-accent text-white" : running ? "border-accent text-accent" : "border-line text-transparent")}>
                    {done ? <Check className="h-3 w-3" /> : running ? <Loader2 className="h-3 w-3 animate-spin" /> : null}
                  </span>
                  <div className="text-label">
                    <p className={cx(done || running ? "text-ink" : "text-muted")}>{STAGE_LABELS[name]}</p>
                    <p className="text-xs text-muted">
                      {[
                        seconds != null && `${seconds.toFixed(1)} s`,
                        running && info?.retry != null && `trying again: ${String(info.retry)}`,
                        running && info?.floor != null && `floor ${String(info.floor)}`,
                        running && info?.retry_without != null && `retrying without ${String(info.retry_without)}`,
                        running && info?.checking_fix != null && `trying: ${String(info.checking_fix)}`,
                        name === "rendering" && info?.candidates != null && `${String(info.candidates)} options`,
                      ].filter(Boolean).join(" · ")}
                    </p>
                  </div>
                </li>
              );
            })}
          </ol>
          {!terminal && (
            <Button className="mt-6 w-full" variant="secondary" loading={cancelling}
              onClick={async () => { setCancelling(true); await api.cancelJob(job.id).catch(() => undefined); }}>
              Cancel
            </Button>
          )}
          {error && <p className="mt-3 text-xs text-warn">Connection issue, retrying… ({error.message})</p>}
        </Card>
        <div className="space-y-4 lg:min-h-0 lg:overflow-y-auto lg:overscroll-contain lg:pr-2">
          {job.result?.mode === "free_place" && (
            <FreePlacementNotice running={!terminal} found={job.result.free_place?.found} seconds={job.result.free_place?.seconds}
              note={job.result.free_place?.note} />
          )}
          {recId && <StrategyComparisonPanel recId={recId} ready={job.state === "completed"} />}
          {body(job)}
        </div>
      </div>
    </Page>
  );
}

function Page({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:h-[calc(100dvh-65px)] lg:overflow-hidden lg:py-6">{children}</div>;
}

function headline(job: Job): string {
  const free = job.result?.mode === "free_place";
  switch (job.state) {
    case "completed": {
      const n = job.result?.candidates?.length ?? 0;
      if (free) return n === 0 ? "No free-placement layout found" : n === 1 ? "1 free-placement layout" : `${n} free-placement layouts`;
      return n === 1 ? "1 plan that fits" : `The ${n} best plans`;
    }
    case "needs_clarification": return "We need a few answers";
    case "failed": return job.error?.code === "NO_FEASIBLE_LAYOUT" ? "No valid layout found" : "Generation failed";
    case "cancelled": return "Cancelled";
    default: return free ? "Placing rooms freely…" : "Working on your plan…";
  }
}

function body(job: Job) {
  if (job.state === "completed" && job.result?.mode === "free_place" && !job.result.candidates?.length) {
    // a normal ending, not an error: the proposer found nothing for this brief
    return (
      <EmptyState title={job.result.message ?? "No valid free-placement layout found for this brief."}
        action={<Link to="/projects" className={buttonCls("secondary")}>Back to your plans</Link>}>
        Your own options from the usual search are unchanged.
      </EmptyState>
    );
  }
  if (job.state === "completed" && job.result?.candidates) {
    const cands = job.result.candidates.filter((c) => c.group !== "alternative");
    const alternatives = job.result.candidates.filter((c) => c.group === "alternative");
    return (
      <div className="space-y-4">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-2xl text-sm text-muted">
            We tried hundreds of arrangements and kept the best few that are clearly different from each other. Every
            plan passed all the hard checks (sizes, doors, stairs); the score ranks your preferences only.
          </p>
          <Link to={`/jobs/${job.id}/compare`} className={buttonCls("secondary", "sm")}><Columns3 className="h-4 w-4" /> Compare side by side</Link>
        </div>
        {job.result.narrow_free && job.result.mode !== "free_place" && <NarrowFreeNotice note={job.result.narrow_free.note} />}
        {job.result.dropped_rooms && job.result.dropped_rooms.length > 0 && (
          <Alert tone="warn" title="Some optional rooms didn't fit">{job.result.dropped_rooms.join("; ")}</Alert>
        )}
        <div className="grid gap-4 md:grid-cols-2">
          {cands.map((c, i) => <CandidateCard key={c.plan_id} c={c} jobId={job.id} primary={i === 0} />)}
        </div>
        {job.result.mode !== "free_place" && job.result.candidates.length > 0 && (
          <div className="grid gap-4 lg:grid-cols-2">
            <FreePlacementButton jobId={job.id} />
            <AiVastuGuidedPanel jobId={job.id} />
          </div>
        )}
        {job.result.vastu_alternatives_pending && (
          <p className="flex items-center gap-2 text-sm text-muted">
            <Loader2 className="h-4 w-4 animate-spin" /> Checking changes that could meet Vastu better…
          </p>
        )}
        {(job.result.vastu_alternatives ?? []).length > 0 && (
          <Alternatives items={job.result.vastu_alternatives ?? []} projectId={job.project_id}
            title="Changes that would meet Vastu better"
            intro="Each was tried on this plot: its best plan follows Vastu clearly better than the options above. Nothing changes unless you pick one." />
        )}
        {alternatives.length > 0 && (
          <section aria-label="Alternatives" className="space-y-3 pt-4">
            <div>
              <h2 className="font-display text-xl">Alternatives: Vastu not fully met</h2>
              <p className="max-w-2xl text-sm text-muted">
                Other layouts to compare. They break some Vastu placements (each card lists which); open one to see whether
                it works better as a home, for example a shorter walk to the stairs or less passage.
              </p>
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {alternatives.map((c) => <CandidateCard key={c.plan_id} c={c} jobId={job.id} />)}
            </div>
          </section>
        )}
      </div>
    );
  }
  if (job.state === "needs_clarification") {
    const v = job.result?.validation;
    return (
      <Card className="p-6">
        <Alert tone="warn" title="Generation paused until these are answered" />
        <ul className="mt-4 space-y-2 text-sm">
          {v?.questions.map((q) => <li key={q.id} className="flex gap-2"><TriangleAlert className="mt-0.5 h-4 w-4 text-warn" />{q.question}</li>)}
          {v?.findings.filter((f) => f.severity === "fail").map((f, i) => <li key={i} className="flex gap-2 text-bad"><CircleSlash className="mt-0.5 h-4 w-4" />{f.message}</li>)}
        </ul>
        <Link to="/new" className={buttonCls("primary", "md", "mt-6")}><PencilLine className="h-4 w-4" /> Answer in the form</Link>
      </Card>
    );
  }
  if (job.state === "failed" && job.error?.infeasibility) {
    return <InfeasibilityReport r={job.error.infeasibility} alternatives={job.error.alternatives ?? []} projectId={job.project_id} />;
  }
  if (job.state === "failed") {
    return <EmptyState title="Something went wrong" action={<Link to="/new" className={buttonCls("secondary")}>Back to requirements</Link>}>{job.error?.message}</EmptyState>;
  }
  if (job.state === "cancelled") {
    return <EmptyState title="Generation cancelled" action={<Link to="/new" className={buttonCls("secondary")}>Back to requirements</Link>} />;
  }
  return (
    <div className="grid gap-4 md:grid-cols-2">
      {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-72" />)}
    </div>
  );
}

function CandidateCard({ c, jobId, primary = false }: { c: CandidateSummary; jobId: string; primary?: boolean }) {
  const [level, setLevel] = useState("0");
  const levels = Object.keys(c.previews ?? {});
  return (
    <Card className="overflow-hidden">
      <div className="flex items-start justify-between gap-3 p-4">
        <div>
          <div className="flex items-center gap-2">
            <h3 className="font-display text-lg">{c.label}</h3>
            {c.rank === 1 && <Badge tone="accent">Top ranked</Badge>}
            {isFreePlacement(c.family) && <FreePlacementBadge />}
          </div>
          <p className="text-xs text-muted">{c.validation_counts.warning ?? 0} {(c.validation_counts.warning ?? 0) === 1 ? "warning" : "warnings"} · {c.vastu.enabled ? `Vastu: ${c.vastu.met} met · ${c.vastu.partly_met} partly met · ${c.vastu.not_met} not met` : "Vastu off"}</p>
        </div>
        <div className="text-right">
          <p className="font-display text-2xl leading-none tabular-nums">{Math.round(c.score.total)}</p>
          <p className="text-2xs text-muted">preference score</p>
        </div>
      </div>
      <div className="relative mx-4 aspect-[1.2] rounded-lg border border-line bg-paper p-1.5">
        {c.previews?.[level] && <PlanThumb svg={c.previews[level]} className="h-full w-full" />}
        {levels.length > 1 && (
          <div className="absolute right-2 top-2 flex gap-1">
            {levels.map((l) => (
              <button key={l} onClick={() => setLevel(l)} className={cx("rounded px-2 py-0.5 text-2xs font-medium",
                l === level ? "bg-ink text-white" : "bg-surface text-muted shadow-sm")}>{l === "0" ? "G" : `F${l}`}</button>
            ))}
          </div>
        )}
      </div>
      <div className="p-4">
        {c.highlights.length > 0 && <p className="text-xs text-muted">{c.highlights.join(" · ")}</p>}
        {c.vastu.enabled && c.vastu.anchors && <div className="mt-2"><AnchorStrip anchors={c.vastu.anchors} /></div>}
        {c.vastu.enabled && c.vastu.gaps && <div className="mt-2"><VastuGaps gaps={c.vastu.gaps} limit={3} /></div>}
        {c.compromises.length > 0 && (
          <p className="mt-1 line-clamp-2 text-xs text-warn">Trade-offs: {c.compromises.slice(0, 2).join("; ")}</p>
        )}
        <Link to={`/plans/${c.plan_id}?job=${jobId}`} className={buttonCls(primary ? "primary" : "secondary", "sm", "mt-4 w-full")}>
          Open in workspace <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </Card>
  );
}

/** Changes that were tested after the failure and do produce plans: one click generates with the change. */
function Alternatives({ items, projectId, title = "Changes that would work",
  intro = "Each was tried on this plot and gives valid plans. Nothing changes unless you pick one." }: {
  items: PlanAlternative[]; projectId: string | null; title?: string; intro?: string;
}) {
  const nav = useNavigate();
  const [busy, setBusy] = useState<string | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const apply = async (a: PlanAlternative) => {
    setBusy(a.key);
    setFailed(null);
    try {
      saveDraft(a.requirements); // "Adjust requirements" then opens the changed request
      const job = await api.generate(a.requirements, projectId, uid());
      nav(`/jobs/${job.job_id}`);
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : "Could not start generation.");
      setBusy(null);
    }
  };
  return (
    <section className="mt-6" aria-label={title}>
      <h3 className="text-sm font-medium">{title}</h3>
      <p className="mt-0.5 text-xs text-muted">{intro}</p>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2">
        {items.map((a) => (
          <li key={a.key} className="flex flex-col rounded-lg border border-line bg-surface p-3">
            <p className="text-sm font-medium">{a.title}</p>
            <p className="mt-0.5 text-xs text-muted">{a.detail}</p>
            <p className="mt-1 text-xs text-ok">
              {a.options} plan option{a.options === 1 ? "" : "s"} found
              {a.vastu_score != null && ` · Vastu ${Math.round(a.vastu_score)}${a.breaks != null ? `, ${a.breaks} key placement${a.breaks === 1 ? "" : "s"} missed` : ""}`}
            </p>
            {a.dropped_rooms.length > 0 && <p className="mt-0.5 text-xs text-warn">{a.dropped_rooms.join("; ")}</p>}
            <Button className="mt-3 w-full" size="sm" loading={busy === a.key} disabled={busy !== null} onClick={() => apply(a)}>
              Generate with this change
            </Button>
          </li>
        ))}
      </ul>
      {failed && <p className="mt-2 text-xs text-bad">{failed}</p>}
    </section>
  );
}

function InfeasibilityReport({ r, alternatives = [], projectId = null }: { r: Infeasibility; alternatives?: PlanAlternative[]; projectId?: string | null }) {
  return (
    <Card className="p-6">
      <Alert tone="bad" title={r.message}>
        No partial or invalid drawing is shown. The footprint is {(r.footprint.width_mm / 1000).toFixed(2)} × {(r.footprint.depth_mm / 1000).toFixed(2)} m ({r.footprint.area_m2} m²).
      </Alert>
      {alternatives.length > 0 && <Alternatives items={alternatives} projectId={projectId} />}
      <h3 className="mt-6 text-sm font-medium">What would help</h3>
      <ul className="mt-2 space-y-2 text-sm">
        {r.suggestions.map((s) => <li key={s} className="flex gap-2"><ArrowRight className="mt-0.5 h-4 w-4 shrink-0 text-accent" />{s}</li>)}
      </ul>
      <h3 className="mt-6 text-sm font-medium">Search details</h3>
      <div className="mt-2 overflow-x-auto">
        <table className="w-full text-left text-label">
          <thead className="text-xs text-muted"><tr><th className="py-1.5 pr-4 font-medium">Floor</th><th className="pr-4 font-medium">Rooms</th><th className="pr-4 font-medium">Min. room area</th><th className="pr-4 font-medium">Layouts tried</th><th className="font-medium">Main blockers</th></tr></thead>
          <tbody className="divide-y divide-line">
            {r.per_floor.map((f) => (
              <tr key={f.level}>
                <td className="py-2 pr-4">{f.name}</td><td className="pr-4">{f.rooms}</td>
                <td className="pr-4">{f.min_room_area_m2} / {f.footprint_m2} m²</td><td className="pr-4">{f.topologies_tried}</td>
                <td className="text-xs text-muted">{[...Object.entries(f.solver).filter(([k]) => k !== "OPTIMAL").map(([k, v]) => `${v} ${k.toLowerCase()}`),
                  ...Object.entries(f.rejected_by_validation).map(([k, v]) => `${v} × ${k}`), ...Object.keys(f.pruned)].join(", ") || "—"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <Link to="/new" className={buttonCls("primary", "md", "mt-6")}><PencilLine className="h-4 w-4" /> Adjust requirements</Link>
    </Card>
  );
}
