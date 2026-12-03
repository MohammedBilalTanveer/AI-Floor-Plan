import { Compass, Sparkles, ThumbsUp, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { uid } from "../../lib/format";
import type { AnchorItem, AnchorSummary, LayoutStrategy, VastuRecommendation } from "../../lib/types";
import { Alert, Badge, Button, cx } from "../../components/ui";

export const ZONE_LABEL: Record<string, string> = {
  N: "North", S: "South", E: "East", W: "West", NE: "North-east", NW: "North-west", SE: "South-east", SW: "South-west", C: "Centre",
};
const ANCHOR_LABEL: Record<AnchorSummary["label"], string> = {
  exact_anchor_match: "Exact Vastu anchor match",
  anchor_compromise: "Vastu anchor compromise",
  best_feasible: "Best feasible layout",
  functional_alternative: "Functional alternative",
};
const STATUS_TONE: Record<AnchorItem["status"], "ok" | "warn" | "bad" | "neutral"> = {
  exact: "ok", compromise: "warn", not_met: "bad", infeasible: "neutral", not_evaluated: "neutral",
};
const STATUS_TEXT: Record<AnchorItem["status"], string> = {
  exact: "exact", compromise: "compromise", not_met: "not met", infeasible: "not reachable", not_evaluated: "not graded",
};
const pretty = (t: string) => t.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());

/** The three critical anchors of an option, each with its target and where it actually is. */
export function AnchorStrip({ anchors }: { anchors: AnchorSummary }) {
  return (
    <div aria-label="Critical Vastu anchors" className="rounded-md border border-line bg-paper p-2">
      <p className="mb-1 flex items-center gap-1.5 text-2xs font-medium uppercase tracking-wide text-muted">
        <Compass className="h-3 w-3" /> {ANCHOR_LABEL[anchors.label]} · {anchors.met} of {anchors.total} exact
      </p>
      <ul className="flex flex-wrap gap-1.5">
        {anchors.items.map((a) => (
          <li key={`${a.anchor}-${a.level ?? 0}-${a.label}`} title={a.reason ?? undefined}>
            <Badge tone={STATUS_TONE[a.status]}>
              {a.label}: {ZONE_LABEL[a.target] ?? a.target}
              {a.actual && a.actual !== a.target ? ` → ${ZONE_LABEL[a.actual] ?? a.actual}` : ""} ({STATUS_TEXT[a.status]})
              {a.inferred ? " · inferred" : ""}
            </Badge>
          </li>
        ))}
      </ul>
      {anchors.conflicts.length > 0 && <p className="mt-1 text-2xs text-muted">{anchors.conflicts[0]}</p>}
    </div>
  );
}

/** Review cards of a recommended strategy: what the engine will be asked to aim for, before anything is planned. */
export function StrategyReview({ rec }: { rec: VastuRecommendation }) {
  const s: LayoutStrategy = rec.strategy;
  return (
    <div className="space-y-3" aria-label="Recommended strategy">
      <p className="text-sm">{s.summary}</p>
      <p className="text-2xs text-muted">
        Recommended by {rec.provider === "rules" ? "Planwright's built-in Vastu rules" : `${rec.provider}${rec.model ? ` (${rec.model})` : ""}`}
        {" "}· zones only; the engine draws the plan and checks it.
      </p>
      {rec.fallback && <Alert tone="info" title="Using the built-in rules">The AI model was not used ({rec.fallback}).</Alert>}
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-md border border-line p-2">
          <p className="text-xs font-medium">Main entrance → {ZONE_LABEL[s.entrance.target_zone]}</p>
          {s.entrance.reason && <p className="text-2xs text-muted">{s.entrance.reason}</p>}
        </div>
        {s.zones.map((z) => (
          <div key={`${z.room_type}-${z.level}`} className="rounded-md border border-line p-2">
            <p className="flex items-center justify-between gap-2 text-xs font-medium">
              <span>{z.room_name ?? pretty(z.room_type)} → {ZONE_LABEL[z.target_zone]}</span>
              {z.priority === "critical" && <Badge tone="accent">critical</Badge>}
            </p>
            {z.secondary_zones.length > 0 && <p className="text-2xs text-muted">or {z.secondary_zones.map((x) => ZONE_LABEL[x]).join(", ")}</p>}
            {z.reason && <p className="text-2xs text-muted">{z.reason}</p>}
          </div>
        ))}
      </div>
      {s.conflicts.length > 0 && (
        <Alert tone="warn" title="Conflicts">
          <ul className="list-disc pl-4">{s.conflicts.map((c, i) => <li key={i}>{c.description} {c.resolution}</li>)}</ul>
        </Alert>
      )}
      {rec.notes.length > 0 && (
        <ul className="list-disc pl-4 text-2xs text-muted">{rec.notes.map((n, i) => <li key={i}>{n}</li>)}</ul>
      )}
      {s.adjacencies.length > 0 && (
        <p className="text-2xs text-muted">
          Adjacencies (advisory): {s.adjacencies.map((a) => `${pretty(a.a)} ${a.relation} ${a.b.replace(/_/g, " ")}`).join("; ")}
        </p>
      )}
    </div>
  );
}

/** The opt-in panel under a finished generation: recommend, review, accept (a follow-up job) or dismiss. */
export function AiVastuGuidedPanel({ jobId }: { jobId: string }) {
  const nav = useNavigate();
  const [rec, setRec] = useState<VastuRecommendation | null>(null);
  const [busy, setBusy] = useState<"recommend" | "accept" | null>(null);
  const [failed, setFailed] = useState<string | null>(null);
  const recommend = async () => {
    setBusy("recommend");
    setFailed(null);
    try {
      setRec(await api.vastuRecommend(jobId));
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : "Could not get a recommendation.");
    } finally {
      setBusy(null);
    }
  };
  const accept = async () => {
    if (!rec) return;
    setBusy("accept");
    setFailed(null);
    try {
      const job = await api.vastuGuided(jobId, rec.id, uid());
      nav(`/jobs/${job.job_id}?rec=${rec.id}`);
    } catch (e) {
      setFailed(e instanceof ApiError ? e.message : "Could not start the guided generation.");
      setBusy(null);
    }
  };
  const dismiss = async () => {
    if (!rec) return;
    try { await api.vastuReject(rec.id); } catch { /* dismissing is local first */ }
    setRec(null);
  };
  return (
    <section aria-label="AI-guided Vastu placement" className="rounded-lg border border-dashed border-line bg-surface p-4">
      <h3 className="flex items-center gap-2 text-sm font-medium"><Sparkles className="h-4 w-4 text-accent" /> AI-guided Vastu placement</h3>
      {!rec && (
        <>
          <p className="mt-1 max-w-2xl text-xs text-muted">
            Get a Vastu placement strategy for this brief: the main entrance in the north-east, the kitchen in the south-east and
            the master bedroom in the south-west first, then every other room. You review it; nothing is planned until you accept.
            The plan itself is always drawn and checked by Planwright's engine, never by the AI.
          </p>
          <Button className="mt-3" size="sm" variant="secondary" loading={busy === "recommend"} onClick={recommend}>
            Recommend a Vastu strategy
          </Button>
        </>
      )}
      {rec && (
        <div className="mt-3 space-y-3">
          <StrategyReview rec={rec} />
          <div className="flex gap-2">
            <Button size="sm" loading={busy === "accept"} onClick={accept}>Accept and generate</Button>
            <Button size="sm" variant="ghost" onClick={dismiss}><X className="h-4 w-4" /> Dismiss</Button>
          </div>
        </div>
      )}
      {failed && <p role="alert" className="mt-2 text-xs text-bad">{failed}</p>}
    </section>
  );
}

const CMP_TONE = { followed: "ok", secondary: "warn", not_followed: "bad", missing: "neutral" } as const;

/** On a guided job's page: recommended against actual on its first option, and a rating. */
export function StrategyComparisonPanel({ recId, ready }: { recId: string; ready: boolean }) {
  const [rec, setRec] = useState<VastuRecommendation | null>(null);
  const [rated, setRated] = useState<number | null>(null);
  useEffect(() => {
    if (!ready) return;
    let live = true;
    api.vastuRecommendation(recId).then((r) => { if (live) { setRec(r); setRated(r.feedback?.rating ?? null); } }).catch(() => {});
    return () => { live = false; };
  }, [recId, ready]);
  const cmp = rec?.comparison;
  if (!rec || !cmp) return null;
  const rate = async (n: number) => {
    setRated(n);
    try { await api.vastuFeedback(recId, n); } catch { /* a rating is a bonus */ }
  };
  return (
    <section aria-label="Recommended against actual" className="rounded-lg border border-line bg-surface p-4">
      <h3 className="flex items-center gap-2 text-sm font-medium"><Compass className="h-4 w-4" /> Recommended vs actual (Option A)</h3>
      <p className="mt-1 text-xs text-muted">
        {cmp.followed} of {cmp.total} room placements in the recommended zone
        {cmp.secondary ? `, ${cmp.secondary} in a second-choice zone` : ""} · main entrance: recommended {ZONE_LABEL[cmp.entrance.recommended]},
        actual {cmp.entrance.actual ? ZONE_LABEL[cmp.entrance.actual] ?? cmp.entrance.actual : "—"} ({STATUS_TEXT[cmp.entrance.status]})
        {cmp.vastu_score != null ? ` · Vastu ${Math.round(cmp.vastu_score)}` : ""}{cmp.validation_valid ? "" : " · has validation issues"}
      </p>
      {cmp.entrance.reason && cmp.entrance.status !== "exact" && <p className="text-2xs text-muted">{cmp.entrance.reason}</p>}
      <table className="mt-2 w-full text-xs">
        <thead><tr className="text-left text-muted"><th>Room</th><th>Recommended</th><th>Actual</th><th>Result</th></tr></thead>
        <tbody>
          {cmp.rooms.map((r) => (
            <tr key={r.room_type} className="border-t border-line">
              <td className="py-1">{r.room_names[0] ?? pretty(r.room_type)}{r.room_names.length > 1 ? ` (+${r.room_names.length - 1})` : ""}</td>
              <td>{ZONE_LABEL[r.recommended]}</td>
              <td>{Array.isArray(r.actual) ? r.actual.map((a) => ZONE_LABEL[a] ?? a).join(", ") : r.actual ? ZONE_LABEL[r.actual] ?? r.actual : "—"}
                {r.target_share_pct != null ? ` · ${r.target_share_pct}% in target` : ""}</td>
              <td><Badge tone={CMP_TONE[r.status]}>{r.status.replace("_", " ")}</Badge>
                {r.vastu_grade && <span className="ml-1 text-2xs text-muted" title="The plan's own Vastu grade counts the share in every preferred zone">
                  Vastu: {(Array.isArray(r.vastu_grade) ? r.vastu_grade : [r.vastu_grade]).map((g) => g.replace("_", " ")).join(" / ")}</span>}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {cmp.adjacencies.length > 0 && <p className="mt-2 text-2xs text-muted">Adjacencies were advisory; check them on the drawing.</p>}
      <div className="mt-3 flex items-center gap-1 text-xs" aria-label="Rate this recommendation">
        <ThumbsUp className="h-3.5 w-3.5 text-muted" /> Was the strategy useful?
        {[1, 2, 3, 4, 5].map((n) => (
          <button key={n} onClick={() => rate(n)} aria-pressed={rated === n}
            className={cx("rounded px-1.5", rated === n ? "bg-ink text-white" : "text-muted hover:bg-paper")}>{n}</button>
        ))}
      </div>
    </section>
  );
}
