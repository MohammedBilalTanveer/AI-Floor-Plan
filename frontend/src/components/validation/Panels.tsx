import { ChevronDown } from "lucide-react";
import { VASTU_MODES } from "../../lib/requirements";
import { VastuGaps } from "./VastuGaps";
import { useState } from "react";
import { ZONE_NAMES } from "../../lib/format";
import type { CandidateScore, Finding, LayoutMetrics, Severity, VastuReport } from "../../lib/types";
import { Badge, cx, SEVERITY_META } from "../ui";

const ORDER: { sev: Severity; title: string }[] = [
  { sev: "fail", title: "Failed hard constraints" },
  { sev: "warning", title: "Warnings" },
  { sev: "unverified", title: "Not verified" },
  { sev: "info", title: "Assumptions & notes" },
  { sev: "pass", title: "Passed checks" },
];

export function ValidationPanel({ findings, valid, onFocus, assumptions = [] }: {
  findings: Finding[]; valid: boolean; onFocus?: (ids: string[], level: number | null) => void; assumptions?: string[];
}) {
  return (
    <div className="space-y-4">
      <div className={cx("rounded-lg border p-3 text-sm", valid ? "border-ok/30 bg-ok/5" : "border-bad/30 bg-bad/5")}>
        <p className={cx("font-semibold", valid ? "text-ok" : "text-bad")}>
          {valid ? "All hard constraints pass" : "Hard constraints failed"}
        </p>
        <p className="mt-0.5 text-xs text-muted">
          Concept-level geometry checks only. This is not regulatory approval or structural certification.
        </p>
      </div>
      {ORDER.map(({ sev, title }) => {
        const items = findings.filter((f) => f.severity === sev);
        if (!items.length && !(sev === "info" && assumptions.length)) return null;
        return (
          <Group key={sev} title={title} count={items.length + (sev === "info" ? assumptions.length : 0)} sev={sev} defaultOpen={sev !== "pass"}>
            {items.map((f, i) => {
              const { Icon } = SEVERITY_META[f.severity];
              return (
                <li key={`${f.code}-${i}`} className="flex gap-2.5 py-2">
                  <Icon className={cx("mt-0.5 h-4 w-4 shrink-0", toneText(f.severity))} aria-hidden />
                  <div className="min-w-0 text-[13px]">
                    <p className="text-ink">{f.message}</p>
                    {f.suggestion && <p className="mt-0.5 text-xs text-muted">Next step: {f.suggestion}</p>}
                    <div className="mt-1 flex flex-wrap gap-1.5">
                      <Badge>{f.code}</Badge>
                      {f.object_ids.length > 0 && onFocus && (
                        <button className="text-xs font-medium text-accent hover:underline" onClick={() => onFocus(f.object_ids, f.level)}>
                          Show on plan
                        </button>
                      )}
                    </div>
                  </div>
                </li>
              );
            })}
            {sev === "info" && assumptions.map((a) => (
              <li key={a} className="py-2 text-[13px] text-ink"><Badge tone="accent" className="mr-2">Assumption</Badge>{a}</li>
            ))}
          </Group>
        );
      })}
    </div>
  );
}

function toneText(sev: Severity) {
  return { fail: "text-bad", warning: "text-warn", pass: "text-ok", unverified: "text-unverified", info: "text-muted" }[sev];
}

function Group({ title, count, sev, children, defaultOpen }: { title: string; count: number; sev: Severity; children: React.ReactNode; defaultOpen: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  return (
    <section>
      <button className="flex w-full items-center justify-between py-1 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <span className="text-[13px] font-semibold text-ink">{title}</span>
        <span className="flex items-center gap-2">
          <Badge tone={SEVERITY_META[sev].tone}>{count}</Badge>
          <ChevronDown className={cx("h-4 w-4 text-muted transition-transform", open && "rotate-180")} />
        </span>
      </button>
      {open && <ul className="divide-y divide-line">{children}</ul>}
    </section>
  );
}

const OUTCOME = {
  met: { label: "Met", tone: "ok" },
  partly_met: { label: "Partly met", tone: "warn" },
  not_met: { label: "Not met", tone: "bad" },
  not_evaluated: { label: "Not evaluated", tone: "neutral" },
} as const;

const FLOOR_TITLES = ["Ground floor", "First floor", "Second floor", "Third floor", "Fourth floor", "Fifth floor"];

/** Outcomes grouped as: whole house (entrance, stairs), then each floor. */
function vastuGroups(outcomes: VastuReport["outcomes"]): [string, VastuReport["outcomes"]][] {
  const groups = new Map<string, VastuReport["outcomes"]>();
  const whole = outcomes.filter((o) => o.level === null || o.rule_id === "V-ENTRANCE");
  if (whole.length) groups.set("Whole house", whole);
  for (const o of outcomes) {
    if (o.level === null || o.rule_id === "V-ENTRANCE") continue;
    const t = FLOOR_TITLES[o.level] ?? `Floor ${o.level}`;
    groups.set(t, [...(groups.get(t) ?? []), o]);
  }
  return [...groups.entries()];
}

export function VastuPanel({ report, onFocus }: { report: VastuReport; onFocus?: (ids: string[], level: number | null) => void }) {
  if (!report.enabled) {
    return <p className="text-sm text-muted">Vastu preferences were not selected for this plan.</p>;
  }
  return (
    <div className="space-y-3">
      <div className="flex items-center justify-between rounded-lg border border-line bg-sunken/60 p-3">
        <div>
          <p className="text-[13px] font-semibold">Profile {report.profile_id} v{report.profile_version}</p>
          <p className="text-xs text-muted">
            Mode: {VASTU_MODES[(report.strength ?? "balanced") as keyof typeof VASTU_MODES]?.label ?? report.strength}.{" "}
            {VASTU_MODES[(report.strength ?? "balanced") as keyof typeof VASTU_MODES]?.hint} Never overrides hard checks.
          </p>
        </div>
        {report.score != null && <span className="font-display text-2xl">{Math.round(report.score)}<span className="text-sm text-muted">/100</span></span>}
      </div>
      <p className="text-xs leading-relaxed text-muted">
        The house is split into nine zones (north-east, south-west, …). A room counts as <b className="font-medium text-ink">met</b> when
        most of it lies in its preferred zones. Turn on the Vastu grid in Layers to see the zones on the drawing.
      </p>
      {report.gaps && <VastuGaps gaps={report.gaps} />}
      {report.conflicts && report.conflicts.length > 0 && (
        <div className="rounded-lg border border-line bg-sunken/60 p-3">
          <p className="text-[13px] font-semibold">Competing corners</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-muted">
            {report.conflicts.map((c) => <li key={c}>{c}</li>)}
          </ul>
        </div>
      )}
      {vastuGroups(report.outcomes).map(([title, items]) => (
        <section key={title}>
          <h4 className="mt-1 text-[11px] font-semibold uppercase tracking-wide text-muted">{title}</h4>
          <ul className="divide-y divide-line">
            {items.map((o, i) => (
              <li key={`${o.rule_id}-${i}`} className="py-2.5">
                <div className="flex items-start justify-between gap-2">
                  <p className="text-[13px] font-medium text-ink">{o.title}</p>
                  <Badge tone={OUTCOME[o.outcome].tone}>{OUTCOME[o.outcome].label}</Badge>
                </div>
                <p className="mt-0.5 text-xs text-muted">
                  {o.actual_zone && <>Mostly in: <b className="font-medium text-ink">{ZONE_NAMES[o.actual_zone] ?? o.actual_zone}</b> · </>}
                  {o.preferred_zones.length > 0 && <>Preferred: {o.preferred_zones.map((z) => ZONE_NAMES[z] ?? z).join(", ")}</>}
                  {o.share_pct != null && o.preferred_zones.length > 0 && <> · {o.share_pct}% in a preferred zone</>}
                  {o.actual_zone && o.avoid_zones?.includes(o.actual_zone) && (
                    <> · <b className="font-medium text-bad">Vastu advises against the {ZONE_NAMES[o.actual_zone] ?? o.actual_zone}</b></>
                  )}
                  {o.outcome === "partly_met" && o.acceptable_zones.length > 0 && (
                    <> · Also fine: {o.acceptable_zones.map((z) => ZONE_NAMES[z] ?? z).join(", ")}</>
                  )}
                </p>
                {o.why_not && <p className="mt-0.5 text-xs text-muted">{o.why_not}</p>}
                {o.room_ids.length > 0 && onFocus && (
                  <button className="mt-1 text-xs font-medium text-accent hover:underline" onClick={() => onFocus(o.room_ids, o.level)}>Show on plan</button>
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      <p className="text-xs leading-relaxed text-muted">{report.disclaimer}</p>
    </div>
  );
}

const pct = (v: number) => `${Math.round(v * 100)}%`;

/** Where the usable floor area goes, which passages earn their space, and why this option ranks where it does. */
function LayoutAnalysis({ metrics, ranking }: { metrics?: LayoutMetrics | null; ranking?: string[] }) {
  if (!metrics && !ranking?.length) return null;
  const t = metrics?.total;
  const parts = t ? [
    { key: "Rooms you asked for", v: t.habitable_m2 + t.service_m2, cls: "bg-accent" },
    { key: "Passages and lobbies", v: t.circulation_m2, cls: "bg-warn" },
    { key: "Stairs and lift", v: t.core_m2, cls: "bg-ink/40" },
  ] : [];
  const flagged = metrics?.circulation.segments.filter((s) => s.unjustified_m2 >= 0.5) ?? [];
  return (
    <div className="space-y-4 rounded-lg border border-line bg-sunken/40 p-3">
      {!!ranking?.length && (
        <div>
          <p className="text-[13px] font-semibold">Why this layout</p>
          <ul className="mt-1 list-disc space-y-0.5 pl-4 text-xs text-muted">{ranking.map((r) => <li key={r}>{r}</li>)}</ul>
        </div>
      )}
      {t && (
        <div>
          <p className="text-[13px] font-semibold">Where the usable area goes</p>
          <div className="mt-2 flex h-2.5 overflow-hidden rounded-full bg-sunken" role="img"
            aria-label={parts.map((p) => `${p.key} ${p.v.toFixed(0)} square metres`).join(", ")}>
            {parts.map((p) => <div key={p.key} className={p.cls} style={{ width: `${(100 * p.v) / (t.net_m2 || 1)}%` }} />)}
          </div>
          <ul className="mt-1.5 flex flex-wrap gap-x-4 gap-y-0.5 text-xs text-muted">
            {parts.map((p) => <li key={p.key}><span className={cx("mr-1 inline-block h-2 w-2 rounded-full", p.cls)} />{p.key} {p.v.toFixed(0)} m² ({pct(p.v / (t.net_m2 || 1))})</li>)}
          </ul>
          <p className="mt-1 text-xs text-muted">
            {pct(t.required_efficiency)} of the usable area is in the rooms asked for. Walls take another {t.walls_m2.toFixed(0)} m².
            {metrics!.apartment ? " The shared corridor and core are part of an apartment building's design." : ""}
          </p>
        </div>
      )}
      {flagged.length > 0 && (
        <div>
          <p className="text-[13px] font-semibold">Passages that take more than they need</p>
          <ul className="mt-1 space-y-0.5 text-xs text-muted">
            {flagged.map((s) => (
              <li key={s.room_id}>{s.name} · {s.length_m.toFixed(1)} × {s.width_m.toFixed(1)} m · serves {s.rooms_served} room{s.rooms_served === 1 ? "" : "s"} ({s.purpose}) — {s.unjustified_m2.toFixed(1)} m² more than it needs</li>
            ))}
          </ul>
        </div>
      )}
      {!!metrics?.deficiencies.length && (
        <div>
          <p className="text-[13px] font-semibold">Things to know</p>
          <ul className="mt-1 space-y-0.5 text-xs">
            {metrics.deficiencies.map((d) => <li key={d.code + d.message} className={d.severity === "major" ? "text-warn" : "text-muted"}>{d.severity === "major" ? "Major: " : ""}{d.message}</li>)}
          </ul>
        </div>
      )}
    </div>
  );
}

export function ScorePanel({ score, metrics, ranking, trace }: {
  score: CandidateScore; metrics?: LayoutMetrics | null; ranking?: string[]; trace?: string[];
}) {
  return (
    <div className="space-y-3">
      <div className="flex items-baseline justify-between">
        <p className="text-[13px] font-semibold">Preference score</p>
        <p className="font-display text-2xl">{Math.round(score.total)}<span className="text-sm text-muted">/100</span></p>
      </div>
      {score.functional != null && (
        <p className="text-xs text-muted">
          Functional quality {Math.round(score.functional)}/100
          {score.preference != null ? ` · preferences (Vastu) ${Math.round(score.preference)}/100` : ""}
          {score.penalty ? ` · −${Math.round(score.penalty)} for ${score.deficiencies?.join("; ")}` : ""}
        </p>
      )}
      <LayoutAnalysis metrics={metrics} ranking={ranking} />
      {trace && trace.length > 0 && (
        <section>
          <h4 className="text-[11px] font-semibold uppercase tracking-wide text-muted">Why this layout</h4>
          <ul className="mt-1 list-disc space-y-1 pl-4 text-xs text-muted">
            {trace.map((t) => <li key={t}>{t}</li>)}
          </ul>
        </section>
      )}
      <p className="text-xs text-muted">Weighted soft-preference components. Only valid plans are scored; a high score never makes an invalid plan valid.</p>
      <ul className="space-y-3">
        {score.components.map((c) => (
          <li key={c.key}>
            <div className="flex justify-between text-[13px]">
              <span className="font-medium">{c.label}</span>
              <span className="tabular-nums text-muted">{Math.round(c.score)} · w {c.weight.toFixed(2)}</span>
            </div>
            <div className="mt-1 h-1.5 overflow-hidden rounded-full bg-sunken">
              <div className="h-full rounded-full bg-accent" style={{ width: `${Math.max(2, c.score)}%` }} />
            </div>
            <p className="mt-1 text-xs text-muted">{c.explanation}</p>
          </li>
        ))}
      </ul>
    </div>
  );
}
