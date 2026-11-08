import { CircleAlert } from "lucide-react";
import { ROOM_LABELS } from "../../lib/format";
import { HOUSE_TYPES, isParkingBasement } from "../../lib/houseTypes";
import { floorName, VASTU_FOCUS, VASTU_MODES } from "../../lib/requirements";
import type { RequirementsInput, RequirementsValidation } from "../../lib/types";
import { Alert, Badge, SEVERITY_META, Skeleton, cx } from "../../components/ui";

export function stepForField(field: string): number {
  if (field.startsWith("plot")) return 0;
  if (field.startsWith("building")) return 1;
  if (field.startsWith("floors")) return 2;
  if (field.startsWith("preferences")) return 3;
  return 4;
}

export function ReviewStep({ req, validation, loading, error, goto, toggleAssumption }: {
  req: RequirementsInput;
  validation: RequirementsValidation | null;
  loading: boolean;
  error: string | null;
  goto: (step: number) => void;
  toggleAssumption: (id: string, on: boolean) => void;
}) {
  const p = req.plot;
  const prov = req.provenance;
  const tag = (path: string) =>
    prov[path] === "parsed_prompt" ? <Badge tone="accent">from description</Badge>
      : prov[path] === "parsed_rules" ? <Badge tone="warn">offline parser</Badge>
      : prov[path] === "inferred" ? <Badge tone="warn">inferred</Badge> : null;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 md:grid-cols-2">
        <Summary title="Plot" onEdit={() => goto(0)}>
          <Row k="Size">{p.width && p.length ? `${p.width} × ${p.length} ${p.unit ?? "(unit?)"}` : <Missing />} {tag("plot.width")}</Row>
          <Row k="Road / facing">{p.facing ?? <Missing />} {tag("plot.facing")}</Row>
          <Row k="Setbacks">{p.setbacks_known && p.setbacks ? `F ${p.setbacks.front} · R ${p.setbacks.rear} · L ${p.setbacks.left} · R ${p.setbacks.right} ${p.unit ?? ""}` : "Unknown — provisional footprint"}</Row>
        </Summary>
        <Summary title="Building & preferences" onEdit={() => goto(1)}>
          <Row k="Type">{HOUSE_TYPES[req.building.house_type ?? "independent"].label}</Row>
          <Row k="Floors">{req.building.floors ?? <Missing />}{req.building.lift ? " · with lift" : ""}</Row>
          <Row k="Parking">{req.building.parking ? (req.building.parking_required ? "Required" : "If it fits") : "No"}</Row>
          <Row k="Vastu">{req.preferences.vastu_enabled ? `Yes (${VASTU_MODES[req.preferences.vastu_strength].label})` : "No"}</Row>
          {req.preferences.vastu_enabled && (req.preferences.vastu_focus ?? []).length > 0 && (
            <Row k="Vastu priorities">{VASTU_FOCUS.filter((f) => req.preferences.vastu_focus?.includes(f.value)).map((f) => f.label).join(", ")}</Row>
          )}
        </Summary>
      </div>
      <Summary title="Rooms" onEdit={() => goto(2)}>
        {req.floors.map((f) => (
          <Row key={f.level} k={floorName(f.level)}>
            {f.rooms.length ? f.rooms.map((r) => `${r.count}× ${ROOM_LABELS[r.type]}${r.attached_bathroom ? " (+bath)" : ""}${r.required ? "" : " (optional)"}`).join(", ") : isParkingBasement(req, f.level) ? "Parking only" : <Missing />}
            {" "}{tag(`floors.${f.level}.rooms`)}
          </Row>
        ))}
      </Summary>

      <section aria-live="polite">
        <h3 className="mb-2 text-sm font-semibold">Server check</h3>
        {error ? (
          <Alert tone="bad" title="Can't validate right now">{error}</Alert>
        ) : loading && !validation ? (
          <div className="space-y-2"><Skeleton className="h-10" /><Skeleton className="h-10" /></div>
        ) : validation ? (
          <div className={cx("space-y-3", loading && "opacity-60")}>
            {validation.status === "ok" ? (
              <Alert tone="ok" title="Ready to generate">All essentials are present and consistent.</Alert>
            ) : (
              <Alert tone={validation.status === "invalid" ? "bad" : "warn"}
                title={validation.status === "invalid" ? "Some inputs can't work as entered" : "A few things need your answer"} />
            )}
            {validation.questions.length > 0 && (
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
                {validation.questions.map((q) => (
                  <li key={q.id} className="flex items-start justify-between gap-3 p-3 text-[13px]">
                    <div className="flex gap-2.5">
                      <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
                      <span>{q.question}</span>
                    </div>
                    {q.kind === "confirm" ? (
                      <label className="flex shrink-0 items-center gap-1.5 text-xs font-medium">
                        <input type="checkbox" className="accent-[rgb(15_118_110)]"
                          checked={req.confirmed_assumptions.includes(q.id.replace("confirm:", ""))}
                          onChange={(e) => toggleAssumption(q.id.replace("confirm:", ""), e.target.checked)} />
                        I understand
                      </label>
                    ) : (
                      <button className="shrink-0 text-xs font-medium text-accent hover:underline" onClick={() => goto(stepForField(q.field))}>Fix</button>
                    )}
                  </li>
                ))}
              </ul>
            )}
            {validation.assumptions.filter((a) => !a.requires_confirmation || a.confirmed).length > 0 && (
              <div>
                <p className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted">Assumptions (shown on the plan report)</p>
                <ul className="space-y-1.5 text-[13px]">
                  {validation.assumptions.filter((a) => !a.requires_confirmation || a.confirmed).map((a) => (
                    <li key={a.id} className="flex gap-2"><Badge tone="accent">{a.confirmed ? "confirmed" : "assumed"}</Badge><span>{a.message}</span></li>
                  ))}
                </ul>
              </div>
            )}
            {validation.findings.length > 0 && (
              <ul className="space-y-1.5 text-[13px]">
                {validation.findings.map((f, i) => {
                  const m = SEVERITY_META[f.severity];
                  return <li key={i} className="flex gap-2"><Badge tone={m.tone}>{m.label}</Badge><span>{f.message}{f.suggestion && <span className="text-muted"> — {f.suggestion}</span>}</span></li>;
                })}
              </ul>
            )}
          </div>
        ) : null}
      </section>
    </div>
  );
}

function Summary({ title, onEdit, children }: { title: string; onEdit: () => void; children: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-line bg-surface p-4">
      <div className="mb-2 flex items-center justify-between">
        <h3 className="text-sm font-semibold">{title}</h3>
        <button className="text-xs font-medium text-accent hover:underline" onClick={onEdit}>Edit</button>
      </div>
      <dl className="space-y-1.5 text-[13px]">{children}</dl>
    </div>
  );
}

function Row({ k, children }: { k: string; children: React.ReactNode }) {
  return <div className="grid grid-cols-[110px_1fr] gap-2"><dt className="text-muted">{k}</dt><dd className="flex flex-wrap items-center gap-1.5">{children}</dd></div>;
}

function Missing() {
  return <span className="font-medium text-warn">missing</span>;
}
