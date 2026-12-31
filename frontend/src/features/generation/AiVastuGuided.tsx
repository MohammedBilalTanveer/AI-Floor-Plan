import { Compass, Sparkles, ThumbsUp, X } from "lucide-react";
import { useEffect, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { uid } from "../../lib/format";
import type { AnchorItem, AnchorSummary, LayoutStrategy, StrategyConflictCode, StrategyUplift, VastuRecommendation } from "../../lib/types";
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
/** How good an entrance's door is on the road side it must use, when the north-east cannot be reached from the road. */
export const FRONTAGE_TEXT: Record<NonNullable<AnchorItem["frontage_fallback"]>, string> = {
  frontage_preferred: "best road-side position (good pada)",
  frontage_acceptable: "acceptable road-side position",
  frontage_poor: "road-side position in an avoided zone",
};

const PADA_CLASS_TEXT: Record<NonNullable<AnchorItem["pada_class"]>, string> = {
  preferred: "approved pada", conditional: "conditional pada", neutral: "unlisted pada", avoid: "pada to avoid",
};
const SIDE_LABEL: Record<string, string> = { north: "North", south: "South", east: "East", west: "West" };

/** What an anchor badge says it aimed for and got: a zone, or for a facing-aware entrance its side's padas. */
export function anchorTarget(a: AnchorItem): { target: string; actual: string | null } {
  if (a.entrance_rule === "facing_padas" && a.side) {
    const side = SIDE_LABEL[a.side] ?? a.side;
    const approved = (a.approved_padas ?? []).join(", ");
    return {
      target: `${side} side, pada${(a.approved_padas ?? []).length > 1 ? "s" : ""} ${approved} of ${a.pada_count ?? 9} from ${ZONE_LABEL[a.pada_counted_from ?? ""] ?? a.pada_counted_from}`,
      actual: a.pada != null ? `pada ${a.pada}${a.pada_class ? ` (${PADA_CLASS_TEXT[a.pada_class]})` : ""}` : null,
    };
  }
  return { target: ZONE_LABEL[a.target] ?? a.target, actual: a.actual && a.actual !== a.target ? (ZONE_LABEL[a.actual] ?? a.actual) : null };
}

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
              {a.label}: {anchorTarget(a).target}
              {anchorTarget(a).actual ? ` → ${anchorTarget(a).actual}` : ""} ({STATUS_TEXT[a.status]})
              {a.inferred ? " · inferred" : ""}
              {a.frontage_fallback ? ` · ${FRONTAGE_TEXT[a.frontage_fallback]}` : ""}
            </Badge>
          </li>
        ))}
      </ul>
      {anchors.items.filter((a) => a.internal_threshold_zone).map((a) => (
        <p key={`threshold-${a.label}`} className="mt-1 text-2xs text-muted">
          {a.unit ? `${a.label}: inner` : "Inner"} threshold into {a.internal_threshold_into ?? "the home"} in the{" "}
          {ZONE_LABEL[a.internal_threshold_zone!] ?? a.internal_threshold_zone}. Shown for information; it is not the main entrance.
        </p>
      ))}
      {anchors.conflicts.length > 0 && <p className="mt-1 text-2xs text-muted">{anchors.conflicts[0]}</p>}
    </div>
  );
}

export const CONFLICT_TEXT: Record<StrategyConflictCode, string> = {
  ENTRANCE_TARGET_UNREACHABLE: "Entrance not reachable",
  ZONE_SMALLER_THAN_ROOM: "Zone smaller than the room",
  ROOM_GROUP_SPLIT: "Rooms that belong together",
  ADJACENCY_CONFLICT: "Adjacency conflict",
  AREA_CONFLICT: "Area conflict",
  PROVIDER_NOTE: "Adviser's note",
};

/** What the application (not the model) worked out about an anchor before planning: shown on its card. */
function feasibilityLabel(rec: VastuRecommendation, roomType: string): { text: string; tone: "ok" | "warn" | "neutral" } | null {
  const a = rec.brief?.feasibility?.anchors?.[roomType];
  if (!a) return null;
  if (!a.feasible) return { text: "not reachable from the road", tone: "neutral" };
  if (a.fits_inside_zone === false) return { text: "zone smaller than the room: as much as fits", tone: "warn" };
  return { text: "feasible", tone: "ok" };
}

/** Review cards of a recommended strategy: what the engine will be asked to aim for, before anything is planned. */
export function StrategyReview({ rec }: { rec: VastuRecommendation }) {
  const s: LayoutStrategy = rec.strategy;
  const entrance = feasibilityLabel(rec, "main_entrance");
  return (
    <div className="space-y-3" aria-label="Recommended strategy">
      <p className="text-sm">{s.summary}</p>
      <p className="text-2xs text-muted">
        Recommended by {rec.provider === "rules" ? "Planwright's built-in Vastu rules" : `${rec.provider}${rec.model ? ` (${rec.model})` : ""}`}
        {" "}· zones only; the AI recommends a strategy, Planwright's engine draws the plan and checks it.
        {rec.brief && <> Profile {rec.brief.profile}{rec.brief.profile_version ? ` v${rec.brief.profile_version}` : ""}: a configurable
          design preference, not a regulation.</>}
      </p>
      {rec.fallback && <Alert tone="info" title="Using the built-in rules">The AI model was not used ({rec.fallback}).</Alert>}
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-md border border-line p-2">
          <p className="flex items-center justify-between gap-2 text-xs font-medium">
            <span>Main entrance → {ZONE_LABEL[s.entrance.target_zone]}</span>
            {entrance && <Badge tone={entrance.tone}>{entrance.text}</Badge>}
          </p>
          {s.entrance.reason && <p className="text-2xs text-muted">{s.entrance.reason}</p>}
        </div>
        {s.zones.map((z) => {
          const f = z.priority === "critical" ? feasibilityLabel(rec, z.room_type) : null;
          return (
            <div key={`${z.room_type}-${z.level}`} className="rounded-md border border-line p-2">
              <p className="flex items-center justify-between gap-2 text-xs font-medium">
                <span>{z.room_name ?? pretty(z.room_type)} → {ZONE_LABEL[z.target_zone]}</span>
                <span className="flex gap-1">
                  {z.priority === "critical" && <Badge tone="accent">critical</Badge>}
                  {f && <Badge tone={f.tone}>{f.text}</Badge>}
                </span>
              </p>
              <p className="text-2xs text-muted">
                Exact target {ZONE_LABEL[z.target_zone]}{z.secondary_zones.length > 0 ? `; second choice ${z.secondary_zones.map((x) => ZONE_LABEL[x]).join(", ")}` : ""}
                {z.level ? ` · floor ${z.level}` : ""}
              </p>
              {z.reason && <p className="text-2xs text-muted">{z.reason}</p>}
            </div>
          );
        })}
      </div>
      {s.conflicts.length > 0 && (
        <Alert tone="warn" title="Known conflicts, before planning">
          <ul className="list-disc pl-4">{s.conflicts.map((c, i) => (
            <li key={i}>{c.code && c.code !== "PROVIDER_NOTE" && <strong>{CONFLICT_TEXT[c.code]}: </strong>}{c.description} {c.resolution}</li>
          ))}</ul>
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
const UPLIFT_TONE = { improved: "ok", tied: "neutral", mixed: "warn", worsened: "bad" } as const;
const UPLIFT_TEXT = { improved: "Improved", tied: "No difference", mixed: "Mixed", worsened: "Worse" } as const;
const signed = (n: number, digits = 1) => `${n > 0 ? "+" : ""}${n.toFixed(digits)}`;
const floorName = (level?: number) => (level == null ? "" : level === 0 ? "Ground" : level < 0 ? "Basement" : `Floor ${level}`);

/** The guided plan against the normal generation of the same brief: improved only when it measurably is. */
export function UpliftSummary({ uplift }: { uplift: StrategyUplift }) {
  const d = uplift.delta;
  return (
    <div aria-label="Compared with normal generation" className="mt-3 rounded-md border border-line bg-paper p-2 text-xs">
      <p className="flex items-center gap-2 font-medium">
        Compared with normal generation <Badge tone={UPLIFT_TONE[uplift.verdict]}>{UPLIFT_TEXT[uplift.verdict]}</Badge>
      </p>
      <p className="mt-1 text-2xs text-muted">
        Critical anchors {uplift.guided.anchors_met ?? "—"} vs {uplift.baseline.anchors_met ?? "—"} ({signed(d.anchors_met, 0)}) ·
        Vastu {uplift.guided.vastu_score ?? "—"} vs {uplift.baseline.vastu_score ?? "—"} ({signed(d.vastu_score)}) ·
        functional {uplift.guided.functional.toFixed(1)} vs {uplift.baseline.functional.toFixed(1)} ({signed(d.functional)})
      </p>
      <p className="text-2xs text-muted">Same brief, profile, strength and search time; only the strategy differs. {uplift.explanation}.</p>
    </div>
  );
}

/** On a guided job's page: recommended against actual on its first option, and a rating. */
export function StrategyComparisonPanel({ recId, ready }: { recId: string; ready: boolean }) {
  const [rec, setRec] = useState<VastuRecommendation | null>(null);
  const [rated, setRated] = useState<number | null>(null);
  const [comparing, setComparing] = useState(false);
  useEffect(() => {
    if (!ready) return;
    let live = true;
    api.vastuRecommendation(recId).then((r) => { if (live) { setRec(r); setRated(r.feedback?.rating ?? null); } }).catch(() => {});
    return () => { live = false; };
  }, [recId, ready]);
  // the normal generation runs as its own job: ask again until it has a plan (or stopped without one)
  const waiting = !!rec?.baseline_job_id && !rec.uplift && !["failed", "cancelled", "completed"].includes(rec.baseline_job_state ?? "");
  useEffect(() => {
    if (!waiting) return;
    const t = setTimeout(() => { api.vastuRecommendation(recId).then(setRec).catch(() => {}); }, 4000);
    return () => clearTimeout(t);
  }, [waiting, rec, recId]);
  const cmp = rec?.comparison;
  if (!rec || !cmp) return null;
  const compareWithNormal = async () => {
    setComparing(true);
    try {
      await api.vastuBaseline(recId, uid());
      setRec(await api.vastuRecommendation(recId));
    } catch { /* the comparison is optional */ } finally { setComparing(false); }
  };
  const floors = cmp.by_floor ?? [];
  const several = floors.length > 1;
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
      <p className="mt-1 text-2xs text-muted">
        Followed means the room lies mostly in the recommended zone with at least {cmp.threshold_pct ?? 50}% of it there (or as much
        as a room of its size can have), measured in its own home's Vastu grid.
      </p>
      {several && (
        <ul aria-label="By floor and home" className="mt-2 flex flex-wrap gap-1.5">
          {floors.map((g) => (
            <li key={`${g.level}-${g.unit ?? ""}`}><Badge tone={g.followed === g.total ? "ok" : "neutral"}>
              {floorName(g.level)}{g.unit ? ` · ${g.unit}` : ""}: {g.followed} of {g.total} followed
            </Badge></li>
          ))}
        </ul>
      )}
      <table className="mt-2 w-full text-xs">
        <thead><tr className="text-left text-muted"><th>Room</th>{several && <th>Floor</th>}<th>Recommended</th><th>Actual</th><th>Result</th></tr></thead>
        <tbody>
          {cmp.rooms.map((r, i) => (
            <tr key={r.room_id ?? `${r.room_type}-${i}`} className="border-t border-line">
              <td className="py-1">{r.room_names[0] ?? pretty(r.room_type)}{r.room_names.length > 1 ? ` (+${r.room_names.length - 1})` : ""}
                {r.measured_on === "worktop" && <span className="text-2xs text-muted"> (worktop)</span>}</td>
              {several && <td>{floorName(r.level)}{r.unit ? ` · ${r.unit}` : ""}</td>}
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
      {rec.uplift ? <UpliftSummary uplift={rec.uplift} /> : rec.baseline_job_id ? (
        <p className="mt-3 text-2xs text-muted">
          {waiting ? "Planning the same brief without the strategy, to compare…" : "The normal generation found no plan to compare with."}
        </p>
      ) : (
        <Button className="mt-3" size="sm" variant="secondary" loading={comparing} onClick={compareWithNormal}>
          Compare with normal generation
        </Button>
      )}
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
