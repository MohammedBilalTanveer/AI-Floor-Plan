import { ArrowLeft, Check, X } from "lucide-react";
import { useState } from "react";
import { Link, useParams } from "react-router-dom";
import { ZONE_NAMES } from "../../lib/format";
import { useJob } from "../../lib/useJob";
import { PlanThumb } from "../../components/floor-plan/PlanViewer";
import { Badge, buttonCls, cx, EmptyState, Segmented, Skeleton } from "../../components/ui";
import { FreePlacementBadge, FREE_PLACEMENT_HELP, isFreePlacement } from "./FreePlacement";

export function ComparePage() {
  const { jobId } = useParams();
  const { job, error } = useJob(jobId);
  const [level, setLevel] = useState("0");
  if (error && !job) return <Wrap><EmptyState title="Can't load options">{error.message}</EmptyState></Wrap>;
  if (!job) return <Wrap><Skeleton className="h-96" /></Wrap>;
  const cands = job.result?.candidates ?? [];
  if (!cands.length) return <Wrap><EmptyState title="No options to compare" action={<Link className={buttonCls("secondary")} to={`/jobs/${jobId}`}>Back</Link>} /></Wrap>;
  const levels = cands[0].floors.map((f) => String(f.level));
  const compKeys = cands[0].score.components.map((c) => c.key);
  const roomRows = cands[0].floors.find((f) => String(f.level) === level)?.rooms ?? [];

  return (
    <Wrap>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <Link to={`/jobs/${jobId}`} className="inline-flex items-center gap-1 text-sm text-muted hover:text-ink"><ArrowLeft className="h-4 w-4" /> Back to results</Link>
          <h1 className="mt-2 font-display text-3xl tracking-tight">Compare options</h1>
          <p className="text-sm text-muted">Measured side by side. There is no single “AI accuracy” number — each criterion is shown separately.</p>
          {cands.some((c) => isFreePlacement(c.family)) && <p className="mt-1 max-w-2xl text-xs text-muted">{FREE_PLACEMENT_HELP}</p>}
        </div>
        {levels.length > 1 && (
          <Segmented ariaLabel="Floor" value={level} onChange={setLevel}
            options={levels.map((l) => ({ value: l, label: l === "0" ? "Ground" : `Floor ${l}` }))} />
        )}
      </div>
      <div className="overflow-x-auto rounded-xl border border-line bg-surface">
        <table className="w-full min-w-[760px] text-left text-label">
          <thead>
            <tr className="border-b border-line">
              <th className="w-48 p-3 align-bottom text-xs font-medium text-muted">Criterion</th>
              {cands.map((c) => (
                <th key={c.plan_id} className="p-3 align-top">
                  <div className="aspect-[1.2] rounded-lg border border-line bg-paper p-1">
                    {c.previews?.[level] && <PlanThumb svg={c.previews[level]} className="h-full w-full" />}
                  </div>
                  <div className="mt-2 flex items-center justify-between">
                    <span className="font-display text-base">{c.label}</span>
                    {isFreePlacement(c.family) && <FreePlacementBadge />}
                    <Link to={`/plans/${c.plan_id}?job=${jobId}`} className="text-xs font-medium text-accent hover:underline">Open</Link>
                  </div>
                </th>
              ))}
            </tr>
          </thead>
          <tbody className="divide-y divide-line">
            <Row label="Hard constraints">{cands.map((c) => <td key={c.plan_id} className="p-3">{c.valid ? <span className="inline-flex items-center gap-1 text-ok"><Check className="h-4 w-4" /> All pass</span> : <span className="inline-flex items-center gap-1 text-bad"><X className="h-4 w-4" /> Fails</span>}</td>)}</Row>
            <Row label="Warnings">{cands.map((c) => <td key={c.plan_id} className="p-3 tabular-nums">{c.validation_counts.warning ?? 0}</td>)}</Row>
            <Row label="Preference score">{cands.map((c) => <td key={c.plan_id} className="p-3 font-medium tabular-nums">{Math.round(c.score.total)}</td>)}</Row>
            {cands.every((c) => c.layout) && (
              <>
                <Row label="Usable area in the rooms asked for" sub>{cands.map((c) => <td key={c.plan_id} className="p-3 tabular-nums">{Math.round(c.layout!.efficiency * 100)}%</td>)}</Row>
                <Row label="Passages and lobbies (share of usable area)" sub>{cands.map((c) => <td key={c.plan_id} className="p-3 tabular-nums" title={`${c.layout!.passage_length_m.toFixed(1)} m of passage in all`}>{Math.round(c.layout!.circulation_ratio * 100)}%</td>)}</Row>
              </>
            )}
            {cands.some((c) => c.ranking?.length) && (
              <Row label="Why this order">{cands.map((c) => <td key={c.plan_id} className="p-3 align-top text-xs text-muted">{c.ranking?.slice(0, 2).join(" ")}</td>)}</Row>
            )}
            {compKeys.map((k) => (
              <Row key={k} label={cands[0].score.components.find((x) => x.key === k)!.label} sub>
                {cands.map((c) => {
                  const comp = c.score.components.find((x) => x.key === k);
                  const best = Math.max(...cands.map((x) => x.score.components.find((y) => y.key === k)?.score ?? 0));
                  return <td key={c.plan_id} className={cx("p-3 tabular-nums", comp && comp.score === best && "font-medium text-accent-ink")} title={comp?.explanation}>{comp ? Math.round(comp.score) : "—"}</td>;
                })}
              </Row>
            ))}
            {cands[0].vastu.enabled && (
              <Row label="Vastu outcomes">{cands.map((c) => <td key={c.plan_id} className="p-3"><Badge tone="ok">{c.vastu.met} met</Badge> <Badge tone="warn">{c.vastu.partly_met} partly</Badge> <Badge tone="bad">{c.vastu.not_met} not</Badge></td>)}</Row>
            )}
            <tr className="bg-sunken/60"><td colSpan={cands.length + 1} className="px-3 py-2 section-label">Rooms (clear size · zone)</td></tr>
            {roomRows.map((r) => (
              <Row key={r.id} label={r.name} sub>
                {cands.map((c) => {
                  const x = c.floors.find((f) => String(f.level) === level)?.rooms.find((y) => y.id === r.id);
                  return <td key={c.plan_id} className="p-3">{x ? <><span className="tabular-nums">{x.size}</span><span className="block text-xs text-muted">{x.area} · {ZONE_NAMES[x.zone] ?? x.zone}</span></> : <span className="text-muted">—</span>}</td>;
                })}
              </Row>
            ))}
            <Row label="Known compromises">{cands.map((c) => <td key={c.plan_id} className="p-3 align-top text-xs text-muted">{c.compromises.length ? <ul className="space-y-1">{c.compromises.slice(0, 5).map((t) => <li key={t}>• {t}</li>)}</ul> : "None noted"}</td>)}</Row>
          </tbody>
        </table>
      </div>
    </Wrap>
  );
}

function Wrap({ children }: { children: React.ReactNode }) {
  return <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:py-10">{children}</div>;
}

function Row({ label, children, sub }: { label: string; children: React.ReactNode; sub?: boolean }) {
  return <tr><th scope="row" className={cx("p-3 align-top font-medium", sub ? "pl-6 text-muted" : "text-ink")}>{label}</th>{children}</tr>;
}
