import { ArrowLeft, ArrowRight, Check, CircleHelp, RotateCcw, Zap } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { uid } from "../../lib/format";
import { clearDraft, emptyRequirements, loadDraft, matchPreset, saveDraft, validatePlot } from "../../lib/requirements";
import type { RequirementsInput, RequirementsValidation } from "../../lib/types";
import { Alert, Button, buttonCls, cx, Field, Input, useToast } from "../../components/ui";
import { HelpProvider, InfoButton, useHelp } from "../../components/help/Help";
import { apartmentCore, HOUSE_TYPES, isParkingBasement, isStiltGround, MAX_FLOORS, roomFloors } from "../../lib/houseTypes";
import { ComingSoonNotice } from "./ComingSoonNotice";
import { HELP_GROUPS, HELP_TOPICS } from "./helpContent";
import { PromptPanel } from "./PromptPanel";
import {
  FloorsReference, PictureReference, PlotReference, PreviewFrame, RoomsReference, SHOW_FORM_PICTURES, StreetReference, TypeReference, VastuReference,
} from "./references";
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

/** The full five-step form ("Advanced"). Shares its draft with the one-page Quick plan. */
export function CreatePlanPage() {
  const nav = useNavigate();
  const toast = useToast();
  const [params] = useSearchParams();
  const [req, setReq] = useState<RequirementsInput>(() => loadDraft() ?? emptyRequirements());
  const [step, setStep] = useState(() => Math.min(4, Math.max(0, Number(params.get("step")) || 0)));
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
  const kind = req.building.house_type ?? "independent";
  const stepValid = [
    Object.keys(plotErrors).length === 0,
    !!req.building.floors,
    roomFloors(req).every((f) => f.rooms.length > 0 || isStiltGround(req, f.level) || isParkingBasement(req, f.level)),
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
        const body = { ...req, floors: roomFloors(req) };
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

  const applyParsed = (next: RequirementsInput) => {
    const out: RequirementsInput = structuredClone(next);
    if (out.building.floors) out.floors = roomFloors(out);
    setReq(out);
    idemKey.current = uid();
  };

  // the pictures of the step being answered, drawn from the answers as they change
  const pictures: React.ReactNode[] = [
    <><PlotReference plot={req.plot} /><StreetReference plot={req.plot} /></>,
    <>
      <TypeReference kind={kind} label={HOUSE_TYPES[kind].label} />
      <FloorsReference storeys={req.building.floors ?? 1} kind={kind} basement={!!req.building.basement && kind !== "apartment"}
        lift={kind === "apartment" ? apartmentCore(req.building.floors ?? 1, req.building.units_per_floor ?? 4, req.building.lift).lifts > 0 : !!req.building.lift} />
    </>,
    <>
      <RoomsReference preset={matchPreset(roomFloors(req).find((f) => f.level === level)?.rooms ?? [])} />
      {roomFloors(req).some((f) => f.rooms.some((r) => r.double_height)) && (
        <PictureReference name="double-height" title="Double-height living" alt="Example double-height living room seen from inside"
          caption="The hall is open to the floor above, with a tall ceiling." />
      )}
    </>,
    <VastuReference facing={req.plot.facing} enabled={req.preferences.vastu_enabled} />,
    <><PlotReference plot={req.plot} /><TypeReference kind={kind} label={HOUSE_TYPES[kind].label} /></>,
  ];

  const generate = async () => {
    if (submitting || validation?.status !== "ok") return;
    setSubmitting(true);
    try {
      const body = { ...req, floors: roomFloors(req) };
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
          <p className="eyebrow">New concept plan · Advanced (5 steps)</p>
          <h1 className="mt-1 font-display text-3xl tracking-tight">Tell us about your home</h1>
        </div>
        <div className="flex items-center gap-1">
          <Link to="/new" className={buttonCls("ghost", "sm")}><Zap className="h-3.5 w-3.5" /> Quick plan</Link>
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
          <ComingSoonNotice req={req} patch={patch} className="mb-6" />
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
          {step === 1 && <BuildingStep req={req} patch={patch} maxFloors={MAX_FLOORS} />}
          {step === 2 && <RoomsStep req={req} patch={patch} level={Math.min(level, (req.building.floors ?? 1) - 1)} setLevel={setLevel} />}
          {step === 3 && <PreferencesStep req={req} patch={patch} />}
          {/* on narrow screens the step's pictures follow its controls */}
          {step < 4 && SHOW_FORM_PICTURES && <div className="mt-6 max-w-sm space-y-3 lg:hidden">{pictures[step]}</div>}
          {step === 4 && (
            <ReviewStep req={{ ...req, floors: roomFloors(req) }} validation={validation}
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
        <aside className="space-y-4 lg:sticky lg:top-24 lg:max-h-[calc(100vh-7rem)] lg:self-start lg:overflow-y-auto lg:pb-2">
          <PromptPanel req={req} onApply={applyParsed} />
          {SHOW_FORM_PICTURES && (
            <div className="hidden lg:block"><PreviewFrame subtitle={`Step ${step + 1} · ${STEPS[step]}`}>{pictures[step]}</PreviewFrame></div>
          )}
          <p className="px-1 text-xs leading-relaxed text-muted">
            Drafts are kept in this browser only. Nothing is generated until you press “Generate plans”.
          </p>
        </aside>
      </div>
      </HelpProvider>
    </div>
  );
}
