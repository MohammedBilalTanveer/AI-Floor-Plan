import { ArrowLeft, ArrowRight, Check, CircleHelp, RotateCcw } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { uid } from "../../lib/format";
import { clearDraft, emptyRequirements, loadDraft, saveDraft, syncFloors, validatePlot } from "../../lib/requirements";
import type { FieldConflict, RequirementsInput, RequirementsValidation } from "../../lib/types";
import { Alert, Button, cx, Field, Input, useToast } from "../../components/ui";
import { HelpProvider, InfoButton, useHelp } from "../../components/help/Help";
import { HELP_GROUPS, HELP_TOPICS } from "./helpContent";
import { PromptPanel } from "./PromptPanel";
import { ReviewStep } from "./ReviewStep";
import { BuildingStep, PlotStep, PreferencesStep, RoomsStep, type Patch } from "./Steps";

const STEPS = ["Plot", "Building", "Rooms", "Preferences", "Review"];
const STEP_TOPICS = ["step-plot", "step-building", "step-rooms", "step-preferences", "step-review"];

function HelpIndexButton() {
  const help = useHelp();
  return (
    <Button variant="ghost" size="sm" icon={<CircleHelp className="h-3.5 w-3.5" />} onClick={() => help?.open("overview")}>
      How this works
    </Button>
  );
}

function setPath(obj: any, path: string, value: unknown) {
  const parts = path.split(".");
  let cur = obj;
  for (const p of parts.slice(0, -1)) cur = cur[p] ??= {};
  cur[parts[parts.length - 1]] = value;
}

export function CreatePlanPage() {
  const nav = useNavigate();
  const toast = useToast();
  const [req, setReq] = useState<RequirementsInput>(() => loadDraft() ?? emptyRequirements());
  const [step, setStep] = useState(0);
  const [level, setLevel] = useState(0);
  const [showErrors, setShowErrors] = useState(false);
  const [validation, setValidation] = useState<RequirementsValidation | null>(null);
  const [vLoading, setVLoading] = useState(false);
  const [vError, setVError] = useState<string | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const idemKey = useRef<string>(uid());

  useEffect(() => saveDraft(req), [req]);

  const patch: Patch = useCallback((fn, touched = []) => {
    setReq((prev) => {
      const next: RequirementsInput = structuredClone(prev);
      fn(next);
      for (const t of touched) next.provenance[t] = "user_form";
      return next;
    });
    idemKey.current = uid(); // a changed request is a new submission
  }, []);

  const plotErrors = useMemo(() => validatePlot(req), [req]);
  const stepValid = [
    Object.keys(plotErrors).length === 0,
    !!req.building.floors,
    syncFloors(req.floors, req.building.floors ?? 1).every((f) => f.rooms.length > 0),
    true,
    validation?.status === "ok",
  ];

  // live server validation on the review step (debounced, cancellable)
  useEffect(() => {
    if (step !== 4) return;
    const ctrl = new AbortController();
    const t = setTimeout(async () => {
      setVLoading(true);
      setVError(null);
      try {
        const body = { ...req, floors: syncFloors(req.floors, req.building.floors ?? 1) };
        setValidation(await api.validate(body, ctrl.signal));
      } catch (e) {
        if ((e as Error).name !== "AbortError") setVError(e instanceof ApiError ? e.message : "Validation failed.");
      } finally {
        setVLoading(false);
      }
    }, 350);
    return () => {
      clearTimeout(t);
      ctrl.abort();
    };
  }, [req, step]);

  const next = () => {
    if (!stepValid[step]) {
      setShowErrors(true);
      return;
    }
    setShowErrors(false);
    setStep((s) => Math.min(4, s + 1));
  };

  const applyParsed = (merged: RequirementsInput, choice: Record<string, "form" | "prompt">, conflicts: FieldConflict[]) => {
    const out: RequirementsInput = structuredClone(merged);
    for (const c of conflicts) {
      if (choice[c.field] === "prompt") {
        if (c.field.startsWith("floors.")) {
          const lvl = Number(c.field.split(".")[1]);
          const f = out.floors.find((x) => x.level === lvl);
          if (f) f.rooms = (c.prompt_value as any[]).map((r) => ({ count: 1, attached_bathroom: false, is_master: false, target_area: null, min_width: null, priority: "medium", required: true, label: null, ...r }));
        } else setPath(out, c.field, c.prompt_value);
      }
      out.provenance[c.field] = "confirmed";
    }
    if (out.building.floors) out.floors = syncFloors(out.floors, out.building.floors);
    setReq(out);
    idemKey.current = uid();
  };

  const generate = async () => {
    if (submitting || validation?.status !== "ok") return;
    setSubmitting(true);
    try {
      const body = { ...req, floors: syncFloors(req.floors, req.building.floors ?? 1) };
      const name = req.project_name?.trim() || `${req.plot.width}×${req.plot.length} ${req.plot.unit} ${req.plot.facing}-facing house`;
      let projectId: string | null = null;
      try {
        projectId = (await api.createProject(name, body)).id;
      } catch {
        projectId = null; // generation still works without a saved project
      }
      const job = await api.generate(body, projectId, idemKey.current);
      nav(`/jobs/${job.job_id}`);
    } catch (e) {
      toast({ tone: "bad", text: e instanceof ApiError ? e.message : "Could not start generation." });
      setSubmitting(false);
    }
  };

  return (
    <div className="mx-auto max-w-7xl px-4 py-8 sm:px-6 lg:py-10">
      <HelpProvider topics={HELP_TOPICS} groups={HELP_GROUPS}>
      <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
        <div>
          <p className="eyebrow">New concept plan</p>
          <h1 className="mt-1 font-display text-3xl tracking-tight">Tell us about your home</h1>
        </div>
        <div className="flex items-center gap-1">
          <HelpIndexButton />
          <Button variant="ghost" size="sm" icon={<RotateCcw className="h-3.5 w-3.5" />}
            onClick={() => { clearDraft(); setReq(emptyRequirements()); setStep(0); setValidation(null); }}>Start over</Button>
        </div>
      </div>

      <ol className="mb-8 flex flex-wrap gap-2" aria-label="Steps">
        {STEPS.map((s, i) => (
          <li key={s}>
            <button onClick={() => (i <= step || stepValid.slice(0, i).every(Boolean)) && setStep(i)}
              aria-current={i === step ? "step" : undefined}
              className={cx("flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-[13px] font-medium transition-colors",
                i === step ? "border-accent bg-accent text-white" : i < step ? "border-accent/30 bg-accent-soft text-accent-ink" : "border-line bg-surface text-muted")}>
              <span className={cx("flex h-5 w-5 items-center justify-center rounded-full text-[11px]", i === step ? "bg-white/20" : "bg-surface")}>
                {i < step && stepValid[i] ? <Check className="h-3 w-3" /> : i + 1}
              </span>
              {s}
            </button>
          </li>
        ))}
      </ol>

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <section className="card p-5 sm:p-7">
          <div className="mb-6 flex items-center gap-2">
            <h2 className="font-display text-xl">{["Your plot", "The building", "Rooms per floor", "Design preferences", "Review & generate"][step]}</h2>
            <InfoButton topic={STEP_TOPICS[step]} />
          </div>
          {step === 0 && (
            <div className="space-y-6">
              <Field label="Project name" info="project-name" optional>
                <Input value={req.project_name ?? ""} maxLength={80} placeholder="e.g. Family home, Whitefield"
                  onChange={(e) => patch((d) => { d.project_name = e.target.value || null; })} />
              </Field>
              <PlotStep req={req} patch={patch} errors={showErrors ? plotErrors : {}} />
            </div>
          )}
          {step === 1 && <BuildingStep req={req} patch={patch} maxFloors={3} />}
          {step === 2 && <RoomsStep req={req} patch={patch} level={Math.min(level, (req.building.floors ?? 1) - 1)} setLevel={setLevel} />}
          {step === 3 && <PreferencesStep req={req} patch={patch} />}
          {step === 4 && (
            <ReviewStep req={{ ...req, floors: syncFloors(req.floors, req.building.floors ?? 1) }} validation={validation}
              loading={vLoading} error={vError} goto={setStep}
              toggleAssumption={(id, on) => patch((d) => {
                d.confirmed_assumptions = on ? [...new Set([...d.confirmed_assumptions, id])] : d.confirmed_assumptions.filter((x) => x !== id);
              })} />
          )}
          {showErrors && !stepValid[step] && step === 2 && (
            <div className="mt-4"><Alert tone="warn" title="Add at least one room to every floor" /></div>
          )}
          <div className="mt-8 flex items-center justify-between border-t border-line pt-5">
            <Button variant="secondary" icon={<ArrowLeft className="h-4 w-4" />} disabled={step === 0} onClick={() => setStep((s) => s - 1)}>Back</Button>
            {step < 4 ? (
              <Button onClick={next}>Continue <ArrowRight className="h-4 w-4" /></Button>
            ) : (
              <Button onClick={generate} loading={submitting} disabled={validation?.status !== "ok" || vLoading}>
                Generate plans
              </Button>
            )}
          </div>
        </section>
        <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
          <PromptPanel req={req} onApply={applyParsed} />
          <p className="px-1 text-xs leading-relaxed text-muted">
            Drafts are kept in this browser only. Nothing is generated until you press “Generate plans”.
          </p>
        </aside>
      </div>
      </HelpProvider>
    </div>
  );
}
