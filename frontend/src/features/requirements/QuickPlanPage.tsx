import { CircleAlert, CircleHelp, RotateCcw, SlidersHorizontal } from "lucide-react";
import { BasementOptions } from "./BasementOptions";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { api, ApiError } from "../../lib/api";
import { plotArea, ROOM_LABELS, uid } from "../../lib/format";
import {
  clearDraft, EACH_FLAT, emptyRequirements, floorName, isIrregular, loadDraft, matchPreset, outlineArea, PRESETS, presetsFor,
  roomsText, saveDraft, syncFloors, validatePlot,
} from "../../lib/requirements";
import type { Direction, RequirementsInput, RequirementsValidation } from "../../lib/types";
import { Alert, Button, buttonCls, cx, Field, NumberInput, Segmented, Select, SEVERITY_META, Badge, Toggle, useToast } from "../../components/ui";
import { HelpProvider, InfoButton, useHelp } from "../../components/help/Help";
import {
  apartmentCore, applyHouseType, DOUBLE_HEIGHT_TYPES, FLATS_PER_FLOOR, HOUSE_TYPES, isParkingBasement, isStiltGround, LIFT_FROM_FLOORS, MAX_APARTMENT_FLOORS,
  MAX_FLOORS, roomFloors, typeForFloors,
} from "../../lib/houseTypes";
import type { HouseType } from "../../lib/types";
import { ComingSoonNotice } from "./ComingSoonNotice";
import { HELP_GROUPS, HELP_TOPICS } from "./helpContent";
import { PromptPanel } from "./PromptPanel";
import {
  FloorsReference, PictureReference, PlotReference, RoomsReference, SHOW_FORM_PICTURES, StreetReference, TypeReference, VastuReference,
} from "./references";
import type { Patch } from "./Steps";

const DIRS: { value: Direction; label: string }[] = [
  { value: "north", label: "North" }, { value: "east", label: "East" }, { value: "south", label: "South" }, { value: "west", label: "West" },
];
type ParkingChoice = "yes" | "fits" | "no";

/** A fresh draft with the defaults most people want, marked as defaults so a description can replace them. */
function quickDefaults(req: RequirementsInput): RequirementsInput {
  const out = structuredClone(req);
  if (!out.plot.unit) {
    out.plot.unit = "ft";
    out.provenance["plot.unit"] = "default";
  }
  return out;
}

/** The request as sent: floors in sync, road on the facing side, and "use the whole plot" when setbacks are unknown. */
export function quickBody(req: RequirementsInput): RequirementsInput {
  const body: RequirementsInput = { ...req, floors: roomFloors(req) };
  const homeB = req.units?.find((x) => x.id === "b");
  if (req.building.house_type === "twin" && homeB) {
    // a twin whose homes differ: home A has the floors above, home B its own (same number of floors)
    body.units = [{ id: "a", floors: body.floors }, { ...homeB, floors: syncFloors(homeB.floors, req.building.floors ?? 1) }];
  } else {
    delete body.units;
  }
  const facing = req.plot.facing;
  body.plot = { ...req.plot, road_sides: req.plot.road_sides.length ? req.plot.road_sides : facing ? [facing] : [] };
  if (!req.plot.setbacks_known) body.confirmed_assumptions = [...new Set([...req.confirmed_assumptions, "provisional_footprint"])];
  return body;
}

function HelpIndexButton() {
  const help = useHelp();
  return (
    <Button variant="ghost" size="sm" icon={<CircleHelp className="h-3.5 w-3.5" />} onClick={() => help?.open("quick-plan")}>
      How this works
    </Button>
  );
}

/** What an apartment building gets: flats in all, and the core its height calls for. */
function ApartmentHint({ req }: { req: RequirementsInput }) {
  const storeys = req.building.floors ?? 1;
  const n = req.building.units_per_floor ?? 4;
  const { lifts, stairs } = apartmentCore(storeys, n, req.building.lift);
  const core = [lifts ? `${lifts} lift${lifts > 1 ? "s" : ""}` : "no lift", `${stairs} staircase${stairs > 1 ? "s (one is the fire escape)" : ""}`];
  return (
    <p className="field-hint">
      {n} flats on each of the {storeys - 1} floor{storeys > 2 ? "s" : ""} above the stilt parking ({n * (storeys - 1)} flats), all with the
      rooms you choose below. One typical floor plan is drawn for every floor, with {core.join(" and ")}. A concept: fire approval,
      FAR, structure and parking counts are not checked.
    </p>
  );
}

/** The parts of the form the preview can picture, in order. */
type Part = "plot" | "road" | "type" | "rooms" | "parking" | "vastu";
const PARTS: { key: Part; label: string }[] = [
  { key: "plot", label: "Plot" }, { key: "road", label: "Road" }, { key: "type", label: "Type & floors" },
  { key: "rooms", label: "Rooms" }, { key: "parking", label: "Parking" }, { key: "vastu", label: "Vastu" },
];
const DWELL_MS = 350; // resting the pointer on a section this long previews it

function Section({ n, title, info, children, part, active, onActivate, preview }: {
  n: number; title: string; info?: string; children: React.ReactNode;
  /** which picture this section shows in the preview, and whether it is the one shown now */
  part: Part; active: boolean; onActivate: (p: Part) => void;
  /** the picture, under the controls on screens too narrow for the preview column */
  preview?: React.ReactNode;
}) {
  const dwell = useRef<number | undefined>(undefined);
  return (
    <section data-part={part} aria-current={active ? "step" : undefined}
      onFocusCapture={() => onActivate(part)} onPointerDownCapture={() => onActivate(part)}
      onMouseEnter={() => { dwell.current = window.setTimeout(() => onActivate(part), DWELL_MS); }}
      onMouseLeave={() => window.clearTimeout(dwell.current)}
      className="border-b border-line py-6 first:pt-0 last:border-0">
      <h2 className="mb-4 flex items-center gap-2.5 text-md font-medium text-ink">
        <span className={cx("flex h-6 w-6 items-center justify-center rounded-full text-xs tabular-nums transition-colors",
          active ? "bg-accent text-white" : "bg-sunken text-muted")}>{n}</span>
        <span>{title}</span>
        {info && <InfoButton topic={info} />}
        {active && SHOW_FORM_PICTURES && <span className="ml-auto hidden text-2xs font-normal text-muted lg:inline">shown in the preview →</span>}
      </h2>
      {children}
      {active && preview && SHOW_FORM_PICTURES && <div className="mt-4 max-w-sm lg:hidden">{preview}</div>}
    </section>
  );
}

/** The picture beside the form: whichever part the user is answering, drawn from the answers as they change. */
function PreviewCard({ active, onPick, children }: { active: Part; onPick: (p: Part) => void; children: React.ReactNode }) {
  return (
    <section aria-label="Preview" className="card p-4">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-label font-medium">How it will look</h2>
        <span className="text-2xs text-muted">follows your answers</span>
      </div>
      <div className="mt-2 flex flex-wrap gap-1" role="tablist" aria-label="Preview of">
        {PARTS.map((p) => (
          <button key={p.key} type="button" role="tab" aria-selected={active === p.key} onClick={() => onPick(p.key)}
            className={cx("rounded-full border px-2.5 py-0.5 text-2xs font-medium transition-colors",
              active === p.key ? "border-accent bg-accent text-white" : "border-line text-muted hover:text-ink")}>
            {p.label}
          </button>
        ))}
      </div>
      <div role="tabpanel" aria-label={PARTS.find((p) => p.key === active)!.label} aria-live="polite" className="mt-3 space-y-3">
        {children}
      </div>
    </section>
  );
}

/** One page, six answers: plot, road side, floors, rooms per floor, parking, Vastu. The five-step form is "Advanced". */
export function QuickPlanPage() {
  const nav = useNavigate();
  const toast = useToast();
  const [req, setReq] = useState<RequirementsInput>(() => quickDefaults(loadDraft() ?? emptyRequirements()));
  const [showErrors, setShowErrors] = useState(false);
  const [problems, setProblems] = useState<RequirementsValidation | null>(null);
  const [submitting, setSubmitting] = useState(false);
  const [active, setActive] = useState<Part>("plot");
  const idemKey = useRef<string>(uid());

  useEffect(() => saveDraft(req), [req]);

  const patch: Patch = useCallback((fn, touched = []) => {
    setReq((prev) => {
      const next: RequirementsInput = structuredClone(prev);
      fn(next);
      for (const t of touched) next.provenance[t] = "user_form";
      return next;
    });
    setProblems(null);
    idemKey.current = uid(); // a changed request is a new submission
  }, []);

  const applyParsed = (next: RequirementsInput) => {
    const out = quickDefaults(next);
    if (out.building.floors) out.floors = roomFloors(out);
    setReq(out);
    setProblems(null);
    idemKey.current = uid();
  };

  const floorsCount = req.building.floors ?? 1;
  const floors = roomFloors(req);
  const plotErrors = useMemo(() => validatePlot(req), [req]);
  const errors = showErrors ? plotErrors : {};
  const kind = req.building.house_type ?? "independent";
  // a twin house whose homes differ: home B's own floors (home A's are the floors above)
  const homeB = kind === "twin" ? req.units?.find((x) => x.id === "b") : undefined;
  const homeBFloors = homeB ? syncFloors(homeB.floors, floorsCount).filter((f) => f.level >= 0) : [];
  const emptyFloors = [...floors, ...homeBFloors].filter((f) => f.rooms.length === 0 && !isStiltGround(req, f.level) && !isParkingBasement(req, f.level));
  const u = req.plot.unit ?? "ft";
  const area = plotArea(req.plot.width, req.plot.length, req.plot.unit);
  const sb = req.plot.setbacks ?? { front: 0, rear: 0, left: 0, right: 0 };
  const parking: ParkingChoice | null = req.building.parking == null ? null
    : !req.building.parking ? "no" : req.building.parking_required ? "yes" : "fits";

  const setFloors = (n: number) => patch((d) => {
    d.building.house_type = typeForFloors(d, n);
    d.building.floors = n;
    // floors above the new count keep their rooms in the draft (not sent), so raising the count again restores them
    d.floors = [...syncFloors(d.floors, n), ...d.floors.filter((f) => f.level >= n)];
    for (const f of d.floors) {
      if (f.level > 0 && f.rooms.length === 0) {
        // a sensible start for a new upper floor; shown straight away and easy to change
        f.rooms = PRESETS.upper2.rooms.map((r) => ({ ...r }));
        d.provenance[`floors.${f.level}.rooms`] = "default";
      }
    }
  }, ["building.floors"]);

  /** an explicit copy of the floor below: its rooms are shown here, and the copy is recorded (same_as) */
  const sameAsBelow = (level: number) => patch((d) => {
    d.floors = roomFloors(d);
    const below = d.floors.find((f) => f.level === level - 1)!;
    const f = d.floors.find((x) => x.level === level)!;
    f.rooms = below.rooms.map((r) => ({ ...r }));
    f.same_as = level - 1;
  }, [`floors.${level}.rooms`]);

  const setPreset = (level: number, key: string) => patch((d) => {
    d.floors = roomFloors(d);
    const f = d.floors.find((x) => x.level === level)!;
    f.rooms = PRESETS[key].rooms.map((r) => ({ ...r }));
    delete f.same_as; // its own rooms now, not a copy
  }, [`floors.${level}.rooms`]);

  /** twin houses: both homes with the same rooms (mirror image or repeat), or each with its own */
  const setTwinHomes = (different: boolean) => patch((d) => {
    if (!different) {
      delete d.units;
      return;
    }
    const copy = roomFloors(d).filter((f) => f.level >= 0).map((f) => ({ ...f, rooms: f.rooms.map((r) => ({ ...r })) }));
    d.units = [{ id: "a", floors: [] }, { id: "b", floors: copy }];
  }, ["units"]);

  const setHomeBPreset = (level: number, key: string) => patch((d) => {
    const b = d.units?.find((x) => x.id === "b");
    if (!b) return;
    b.floors = syncFloors(b.floors, d.building.floors ?? 1);
    b.floors.find((f) => f.level === level)!.rooms = PRESETS[key].rooms.map((r) => ({ ...r }));
  }, [`units.1.floors.${level}.rooms`]);

  // what the preview shows for each part of the form
  const firstRooms = floors.find((f) => !isStiltGround(req, f.level) && f.level >= 0)?.rooms ?? [];
  const stiltLike = kind === "apartment" || kind === "stilt";
  const pictures: Record<Part, React.ReactNode> = {
    plot: <PlotReference plot={req.plot} />,
    road: <StreetReference plot={req.plot} />,
    type: <>
      <TypeReference kind={kind} label={HOUSE_TYPES[kind].label} />
      <FloorsReference storeys={floorsCount} kind={kind} basement={!!req.building.basement && kind !== "apartment"}
        lift={kind === "apartment" ? apartmentCore(floorsCount, req.building.units_per_floor ?? 4, req.building.lift).lifts > 0 : !!req.building.lift} />
      {req.building.basement && kind !== "apartment" && (
        <PictureReference name="basement" title="Basement example" alt="Example basement with a home theatre and stores, cut open"
          caption="Below ground, reached by the same staircase; no windows." />
      )}
    </>,
    rooms: <>
      <RoomsReference preset={matchPreset(firstRooms)} />
      {floors.some((f) => f.rooms.some((r) => r.double_height)) && (
        <PictureReference name="double-height" title="Double-height living" alt="Example double-height living room seen from inside"
          caption="The hall is open to the floor above, with a tall ceiling." />
      )}
    </>,
    parking: <PictureReference name={stiltLike ? "stilt-outside" : "parking"} title="Parking example"
      alt={stiltLike ? "Example building on open stilt parking" : "Example house with a car parked on the ground floor by the road"}
      caption={stiltLike ? "Stilt parking: the ground floor is open for cars." : parking === "no" ? "No parking: the ground floor is all home." : "A car space on the road side of the ground floor."} />,
    vastu: <VastuReference facing={req.plot.facing} enabled={req.preferences.vastu_enabled} />,
  };
  const section = (part: Part) => ({ part, active: active === part, onActivate: setActive, preview: pictures[part] });

  const generate = async () => {
    if (submitting) return;
    if (Object.keys(plotErrors).length || emptyFloors.length) {
      setShowErrors(true);
      return;
    }
    setSubmitting(true);
    setProblems(null);
    try {
      const body = quickBody(req);
      const check = await api.validate(body);
      if (check.status !== "ok") {
        setProblems(check);
        setSubmitting(false);
        return;
      }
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
          <p className="eyebrow">New concept plan · Quick</p>
          <h1 className="mt-1 font-display text-2xl tracking-tight sm:text-3xl">Plan your home on one page</h1>
          <p className="mt-2 max-w-xl text-sm text-muted">Answer six questions, or describe your home in a sentence and press Extract</p>
        </div>
        <div className="flex flex-wrap items-center gap-1">
          <Link to="/new/advanced" className={buttonCls("ghost", "sm")}><SlidersHorizontal className="h-3.5 w-3.5" /> Advanced (5 steps)</Link>
          <HelpIndexButton />
          <Button variant="ghost" size="sm" icon={<RotateCcw className="h-3.5 w-3.5" />}
            onClick={() => { clearDraft(); setReq(quickDefaults(emptyRequirements())); setShowErrors(false); setProblems(null); }}>Start over</Button>
        </div>
      </div>

      <div className="grid gap-6 lg:grid-cols-[1fr_380px]">
        <div className="card p-5 sm:p-7">
          <ComingSoonNotice req={req} patch={patch} className="mb-5" />
          <Section n={1} title="Plot size" info="plot-size" {...section("plot")}>
            {isIrregular(req) ? (
              <div className="rounded-xl border border-line bg-sunken/40 p-3.5 text-sm">
                <p className="font-medium text-ink">
                  Irregular plot · {req.plot.outline?.length ?? 0} corners
                  {outlineArea(req.plot.outline ?? []) > 0 && <> · {outlineArea(req.plot.outline ?? []).toLocaleString(undefined, { maximumFractionDigits: 0 })} {u}²</>}
                </p>
                <p className="mt-0.5 text-xs text-muted">The house is planned in the largest rectangle that fits inside it.</p>
                {errors.outline && <p className="mt-1 text-xs font-medium text-bad" role="alert">{errors.outline}</p>}
                <Link to="/new/advanced?step=0" className="mt-2 inline-block text-xs font-medium text-accent hover:underline">Edit the corner points</Link>
              </div>
            ) : (
            <div className="grid gap-4 sm:grid-cols-[auto_1fr_1fr] sm:items-start">
              <Field label="Units" error={errors.unit}>
                <Segmented ariaLabel="Units" value={req.plot.unit} onChange={(v) => patch((d) => { d.plot.unit = v; }, ["plot.unit"])}
                  options={[{ value: "ft", label: "Feet" }, { value: "m", label: "Metres" }]} />
              </Field>
              <Field label="Frontage (along the road)" htmlFor="q-width" error={errors.width}>
                <NumberInput id="q-width" value={req.plot.width} suffix={u} invalid={!!errors.width} placeholder="e.g. 30"
                  onChange={(v) => patch((d) => { d.plot.width = v; }, ["plot.width"])} />
              </Field>
              <Field label="Depth (away from the road)" htmlFor="q-length" error={errors.length}>
                <NumberInput id="q-length" value={req.plot.length} suffix={u} invalid={!!errors.length} placeholder="e.g. 40"
                  onChange={(v) => patch((d) => { d.plot.length = v; }, ["plot.length"])} />
              </Field>
            </div>
            )}
            {!isIrregular(req) && area && <p className="mt-2 text-sm text-muted">Plot area: <b className="font-medium text-ink">{area}</b></p>}
            {!isIrregular(req) && (
              <p className="mt-2 text-xs text-muted">
                Not a rectangle? <Link to="/new/advanced?step=0" className="font-medium text-accent hover:underline">Enter its corner points</Link>.
              </p>
            )}
          </Section>

          <Section n={2} title="Which side is the road?" info="facing" {...section("road")}>
            <Segmented ariaLabel="Road side" value={req.plot.facing} options={DIRS}
              onChange={(v) => patch((d) => { d.plot.facing = v; if (!d.plot.road_sides.includes(v)) d.plot.road_sides = [v]; }, ["plot.facing", "plot.road_sides"])} />
            {errors.facing
              ? <p className="mt-1 text-xs font-medium text-bad" role="alert">{errors.facing}</p>
              : <p className="field-hint">The main entrance is planned on this side.</p>}
            {req.plot.facing && (
              <div className="mt-3 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                <span>Corner plot? Also a road on:</span>
                {DIRS.filter((d) => d.value !== req.plot.facing).map((d) => {
                  const on = req.plot.road_sides.includes(d.value);
                  return (
                    <button key={d.value} type="button" aria-pressed={on}
                      onClick={() => patch((x) => {
                        const rest = x.plot.road_sides.filter((s) => s !== d.value);
                        x.plot.road_sides = on ? rest : [...new Set([x.plot.facing!, ...rest, d.value])];
                      }, ["plot.road_sides"])}
                      className={cx("rounded-full border px-2.5 py-0.5 font-medium",
                        on ? "border-accent bg-accent-soft text-accent-ink" : "border-line text-muted hover:text-ink")}>
                      {d.label}
                    </button>
                  );
                })}
              </div>
            )}
            {req.plot.road_sides.length > 1 && (
              <div className="mt-3">
                <Toggle label="Side door on the other road" info="road-sides" checked={req.building.side_entrance === true}
                  description="A second door from the side road, into a hall, kitchen or passage that meets it."
                  onChange={(v) => patch((d) => { d.building.side_entrance = v; }, ["building.side_entrance"])} />
              </div>
            )}
          </Section>

          <Section n={3} title="Type and floors" info="floors" {...section("type")}>
            <div className="mb-4 max-w-sm">
              <Field label="Type of house" info="building-type">
                <Select aria-label="Type of house" value={kind}
                  onChange={(e) => patch((d) => applyHouseType(d, e.target.value as HouseType),
                    ["building.house_type", "building.floors", "building.units_per_floor"])}>
                  {Object.entries(HOUSE_TYPES).map(([k, v]) => (
                    <option key={k} value={k} disabled={!v.available}>{v.label}{v.available ? "" : " (coming soon)"}</option>
                  ))}
                </Select>
              </Field>
            </div>
            {kind === "apartment" ? (
              <div className="grid gap-4 sm:grid-cols-[auto_1fr] sm:items-start">
                <Field label="Floors of flats" htmlFor="q-apt-floors" hint={`Above the stilt parking: G + ${floorsCount - 1}`}>
                  <NumberInput id="q-apt-floors" value={floorsCount - 1} suffix="floors" className="w-32"
                    onChange={(v) => patch((d) => { d.building.floors = Math.min(MAX_APARTMENT_FLOORS - 1, Math.max(1, Math.round(v ?? 1))) + 1; }, ["building.floors"])} />
                </Field>
                <Field label="Flats on each floor">
                  <Segmented ariaLabel="Flats on each floor" value={String(req.building.units_per_floor ?? 4)}
                    onChange={(v) => patch((d) => { d.building.units_per_floor = Number(v); }, ["building.units_per_floor"])}
                    options={FLATS_PER_FLOOR.map((n) => ({ value: String(n), label: String(n) }))} />
                </Field>
              </div>
            ) : (
              <Segmented ariaLabel="Number of floors" value={String(floorsCount)} onChange={(v) => setFloors(Number(v))}
                options={Array.from({ length: MAX_FLOORS }, (_, i) => ({ value: String(i + 1), label: i === 0 ? "Ground only" : `G + ${i}` }))} />
            )}
            {kind === "stilt" && <p className="field-hint">The ground floor is the open parking floor; the home starts on the first floor.</p>}
            {kind === "twin" && (
              <div className="mt-3 space-y-2">
                <Segmented ariaLabel="Rooms of the two homes" value={homeB ? "different" : "same"}
                  onChange={(v) => setTwinHomes(v === "different")}
                  options={[{ value: "same", label: "Same rooms in both homes" }, { value: "different", label: "Different rooms for each home" }]} />
                <p className="field-hint">
                  {homeB
                    ? "Two homes side by side, each with the rooms you choose below (for example a 2BHK beside a 1BHK). Each gets its own entrance from the road; the frontage is split evenly or in proportion to the rooms, whichever plans better."
                    : "Two homes side by side. The rooms below are for one home; the other is its mirror image or a repeat."}
                </p>
              </div>
            )}
            {kind === "flats_per_floor" && <p className="field-hint">Each floor is its own flat, with a front door off a common lobby by the stairs. Choose each flat's rooms below.</p>}
            {kind === "apartment" && <ApartmentHint req={req} />}
            {(kind === "apartment" ? floorsCount < 5 : floorsCount >= LIFT_FROM_FLOORS) && (
              <div className="mt-4">
                <Toggle label="Lift" info="lift" checked={!!req.building.lift}
                  description="A small home lift beside the staircase, stopping at every floor (about 1.5 × 1.5 m inside)."
                  onChange={(v) => patch((d) => { d.building.lift = v; }, ["building.lift"])} />
              </div>
            )}
            {kind !== "apartment" && <div className="mt-4">
              <Toggle label="Basement" info="basement" checked={!!req.building.basement}
                description="A parking or storage floor: below ground, or at ground level with your home on the floors above."
                onChange={(v) => patch((d) => {
                  d.building.basement = v;
                  d.floors = v ? [{ level: -1, rooms: PRESETS.base_store.rooms.map((r) => ({ ...r })) }, ...d.floors.filter((f) => f.level >= 0)]
                    : d.floors.filter((f) => f.level >= 0);
                }, ["building.basement", "floors.-1.rooms"])} />
              <BasementOptions req={req} patch={patch} />
            </div>}
          </Section>

          <Section n={4} title="Rooms on each floor" info="presets" {...section("rooms")}>
            <div className="space-y-3">
              {floors.map((f) => {
                if (isParkingBasement(req, f.level) && f.rooms.length === 0) {
                  return (
                    <div key={f.level} className="rounded-xl border border-line bg-sunken/40 p-3.5">
                      <p className="text-sm font-medium">Basement · parking only</p>
                      <p className="mt-1 text-xs text-muted">
                        Kept for cars, with the staircase{req.building.lift ? " and lift" : ""}. Nothing to choose here; pick
                        "Parking + store" above to add a store beside the cars.
                      </p>
                    </div>
                  );
                }
                if (isStiltGround(req, f.level)) {
                  return (
                    <div key={f.level} className="rounded-xl border border-line bg-sunken/40 p-3.5">
                      <p className="text-sm font-medium">Ground floor · parking</p>
                      <p className="mt-1 text-xs text-muted">
                        {kind === "apartment"
                          ? "Stilt parking for the building, with the entrance lobby, staircases and lifts. Nothing to choose here."
                          : `Open car parking with an entrance lobby and the staircase${req.building.lift ? " and lift" : ""}. Nothing to choose here.`}
                      </p>
                    </div>
                  );
                }
                const current = matchPreset(f.rooms);
                const missing = showErrors && f.rooms.length === 0;
                const hall = f.rooms.findIndex((r) => DOUBLE_HEIGHT_TYPES.includes(r.type));
                const kitchen = f.rooms.findIndex((r) => r.type === "kitchen");
                const canDouble = hall >= 0 && f.level >= 0 && f.level < floorsCount - 1 && kind !== "flats_per_floor" && kind !== "apartment";
                const label = kind === "apartment" ? EACH_FLAT : homeB && f.level >= 0 ? `Home A · ${floorName(f.level)}`
                  : kind === "flats_per_floor" && f.level >= 0 ? `${floorName(f.level)} flat` : floorName(f.level);
                const below = floors.find((x) => x.level === f.level - 1);
                // separate flats may copy the flat below from the first floor up; a home's upper floors from the second
                const copyFrom = kind === "flats_per_floor" ? 1 : 2;
                const same = f.level >= copyFrom && !!below && below.rooms.length > 0 &&
                  JSON.stringify(below.rooms) === JSON.stringify(f.rooms);
                return (
                  <div key={f.level} className={cx("rounded-xl border p-3.5", missing ? "border-bad/50" : "border-line")}>
                    <p className="text-sm font-medium">{label}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5" role="radiogroup" aria-label={`${label} rooms`}>
                      {(kind === "apartment" ? ["1bhk", "2bhk", "3bhk"] : presetsFor(f.level)).map((k) => (
                        <button key={k} type="button" role="radio" aria-checked={current === k} onClick={() => setPreset(f.level, k)}
                          className={cx("rounded-full border px-3 py-1 text-label font-medium transition-colors",
                            current === k ? "border-accent bg-accent text-white" : "border-line bg-surface text-muted hover:text-ink")}>
                          {PRESETS[k].label}
                        </button>
                      ))}
                      {f.level >= copyFrom && below && below.rooms.length > 0 && !isStiltGround(req, below.level) && (
                        <button type="button" role="radio" aria-checked={same} onClick={() => sameAsBelow(f.level)}
                          className={cx("rounded-full border px-3 py-1 text-label font-medium transition-colors",
                            same ? "border-accent bg-accent text-white" : "border-line bg-surface text-muted hover:text-ink")}>
                          Same as {floorName(f.level - 1).toLowerCase()}
                        </button>
                      )}
                      {f.rooms.length > 0 && !current && !same && (
                        <span className="rounded-full border border-accent bg-accent-soft px-3 py-1 text-label font-medium text-accent-ink">Your own mix</span>
                      )}
                    </div>
                    <p className={cx("mt-2 text-xs", missing ? "font-medium text-bad" : "text-muted")}>
                      {f.rooms.length ? roomsText(f.rooms) : missing ? "Choose the rooms for this floor" : "Pick one of the layouts above"}
                    </p>
                    {canDouble && (
                      <label className="mt-2 flex items-center gap-1.5 text-xs text-muted">
                        <input type="checkbox" className="accent-accent" checked={!!f.rooms[hall].double_height}
                          onChange={(e) => patch((d) => {
                            d.floors = roomFloors(d);
                            d.floors.find((x) => x.level === f.level)!.rooms[hall].double_height = e.target.checked;
                          }, [`floors.${f.level}.rooms`])} />
                        Double-height {(ROOM_LABELS[f.rooms[hall].type] ?? "hall").toLowerCase()} (open to the floor above)
                      </label>
                    )}
                    {kitchen >= 0 && hall >= 0 && !f.rooms.some((r) => r.type === "utility") && (
                      <label className="mt-2 flex items-center gap-1.5 text-xs text-muted">
                        <input type="checkbox" className="accent-accent" checked={!!f.rooms[kitchen].open_kitchen}
                          onChange={(e) => patch((d) => {
                            d.floors = roomFloors(d);
                            d.floors.find((x) => x.level === f.level)!.rooms[kitchen].open_kitchen = e.target.checked;
                          }, [`floors.${f.level}.rooms`])} />
                        Open kitchen (a counter in the {(ROOM_LABELS[f.rooms[hall].type] ?? "hall").toLowerCase()}, no separate kitchen room)
                      </label>
                    )}
                  </div>
                );
              })}
              {homeBFloors.map((f) => {
                const label = `Home B · ${floorName(f.level)}`;
                const current = matchPreset(f.rooms);
                const missing = showErrors && f.rooms.length === 0;
                return (
                  <div key={`b-${f.level}`} className={cx("rounded-xl border p-3.5", missing ? "border-bad/50" : "border-line")}>
                    <p className="text-sm font-medium">{label}</p>
                    <div className="mt-2 flex flex-wrap gap-1.5" role="radiogroup" aria-label={`${label} rooms`}>
                      {presetsFor(f.level).map((k) => (
                        <button key={k} type="button" role="radio" aria-checked={current === k} onClick={() => setHomeBPreset(f.level, k)}
                          className={cx("rounded-full border px-3 py-1 text-label font-medium transition-colors",
                            current === k ? "border-accent bg-accent text-white" : "border-line bg-surface text-muted hover:text-ink")}>
                          {PRESETS[k].label}
                        </button>
                      ))}
                    </div>
                    <p className={cx("mt-2 text-xs", missing ? "font-medium text-bad" : "text-muted")}>
                      {f.rooms.length ? roomsText(f.rooms) : missing ? "Choose the rooms for this floor" : "Pick one of the layouts above"}
                    </p>
                  </div>
                );
              })}
              <p className="text-xs text-muted">
                {kind === "apartment" && "The corridor, staircases and lifts are added automatically; every flat gets these rooms. "}
                {kind !== "apartment" && floorsCount > 1 && (kind === "duplex" || kind === "triplex" || kind === "twin"
                  ? "A staircase is added automatically inside the home, in the same place on every floor. "
                  : kind === "flats_per_floor" ? "The staircase is added automatically in the common lobby, in the same place on every floor. "
                    : "The staircase is added automatically outside the home, in a lobby of its own with its own entrance, in the same place on every floor. ")}
                {kind !== "apartment" && floorsCount > 2 && "Floors with the same rooms get the same layout, so walls and bathrooms line up. "}
                <Link to="/new/advanced?step=2" className="font-medium text-accent hover:underline">Edit rooms in detail</Link>
                {" "}to add a pooja room, study or store, or set room sizes.
              </p>
            </div>
          </Section>

          <Section n={5} title="Car parking" info="parking" {...section("parking")}>
            {kind === "apartment" ? (
              <p className="text-xs text-muted">The whole ground floor is stilt parking for the building (bays are indicative; turning and columns are not checked).</p>
            ) : (<>
              <Segmented<ParkingChoice> ariaLabel="Car parking" value={parking}
                onChange={(v) => patch((d) => { d.building.parking = v !== "no"; d.building.parking_required = v === "yes"; }, ["building.parking", "building.parking_required"])}
                options={[{ value: "yes", label: "Yes, must have" }, { value: "fits", label: "If it fits" }, { value: "no", label: "No" }]} />
              <p className="mt-2 text-xs text-muted">Parking is always on the ground floor, on the road side (about 9 × 16½ ft / 2.7 × 5 m).</p>
            </>)}
          </Section>

          <Section n={6} title="Vastu" info="vastu" {...section("vastu")}>
            <Toggle label="Follow Vastu where possible" checked={req.preferences.vastu_enabled}
              description="Rooms are placed in their preferred directions when the plot allows; every size and access rule still comes first."
              onChange={(v) => patch((d) => { d.preferences.vastu_enabled = v; }, ["preferences.vastu_enabled"])} />
          </Section>

          <details className="group rounded-xl border border-line bg-sunken/40 p-4" open={req.plot.setbacks_known || undefined}
            onFocusCapture={() => setActive("plot")} onPointerDownCapture={() => setActive("plot")}>
            <summary className="cursor-pointer list-none text-sm font-medium text-ink">
              More options: setbacks
              <span className="ml-2 text-xs font-normal text-muted">
                {req.plot.setbacks_known ? "Using your setbacks" : "Not set — the whole plot is used for now"}
              </span>
            </summary>
            <div className="mt-4 space-y-4">
              <Toggle label="I know the required setbacks" info="setbacks" checked={req.plot.setbacks_known}
                description="Open space your local rules require around the house. If you don't know them yet, the whole plot is used as a provisional footprint and the plan says so."
                onChange={(v) => patch((d) => { d.plot.setbacks_known = v; d.plot.setbacks = v ? (d.plot.setbacks ?? { front: 0, rear: 0, left: 0, right: 0 }) : null; }, ["plot.setbacks"])} />
              {req.plot.setbacks_known && (
                <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
                  {(["front", "rear", "left", "right"] as const).map((k) => (
                    <Field key={k} label={`${k[0].toUpperCase()}${k.slice(1)}${k === "front" ? " (road)" : ""}`}>
                      <NumberInput value={sb[k]} suffix={u} onChange={(v) => patch((d) => { d.plot.setbacks = { ...sb, [k]: v ?? 0 }; }, ["plot.setbacks"])} />
                    </Field>
                  ))}
                  {errors.setbacks && <p className="col-span-full text-xs font-medium text-bad">{errors.setbacks}</p>}
                </div>
              )}
            </div>
          </details>

          {showErrors && (Object.keys(plotErrors).length > 0 || emptyFloors.length > 0) && (
            <div className="mt-5"><Alert tone="warn" title="A few answers are missing">Fill in the highlighted items above.</Alert></div>
          )}
          {problems && (
            <div className="mt-5 space-y-2" aria-live="polite">
              <Alert tone={problems.status === "invalid" ? "bad" : "warn"}
                title={problems.status === "invalid" ? "This can't work as entered" : "Before we can draw"} />
              <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
                {problems.questions.map((q) => (
                  <li key={q.id} className="flex gap-2.5 p-3 text-label">
                    <CircleAlert className="mt-0.5 h-4 w-4 shrink-0 text-warn" aria-hidden />
                    <span>{q.question}</span>
                  </li>
                ))}
                {problems.findings.filter((f) => f.severity === "fail").map((f, i) => (
                  <li key={i} className="flex gap-2 p-3 text-label">
                    <Badge tone={SEVERITY_META[f.severity].tone}>{SEVERITY_META[f.severity].label}</Badge>
                    <span>{f.message}{f.suggestion && <span className="text-muted"> — {f.suggestion}</span>}</span>
                  </li>
                ))}
              </ul>
              <p className="text-xs text-muted">
                Change the answers above, or <Link to="/new/advanced?step=4" className="font-medium text-accent hover:underline">open the detailed review</Link>.
              </p>
            </div>
          )}

          <div className="mt-6 flex flex-wrap items-center justify-between gap-3 border-t border-line pt-5">
            <p className="max-w-sm text-xs text-muted">You get the <b className="font-medium text-ink">3–4 best plans</b>, each checked for room sizes, doors, access and stairs.</p>
            <Button size="lg" loading={submitting} onClick={generate} className="w-full sm:w-auto">Generate plans</Button>
          </div>
        </div>

        <aside className="order-first space-y-4 lg:order-none lg:sticky lg:top-24 lg:max-h-[calc(100vh-7rem)] lg:self-start lg:overflow-y-auto lg:pb-2">
          <PromptPanel req={req} onApply={applyParsed} />
          {SHOW_FORM_PICTURES && (
            <div className="hidden lg:block">
              <PreviewCard active={active} onPick={setActive}>{pictures[active]}</PreviewCard>
            </div>
          )}
          <p className="px-1 text-xs leading-relaxed text-muted">
            Drafts are kept in this browser only, and shared with the Advanced form. Nothing is generated until you press “Generate plans”.
          </p>
        </aside>
      </div>
      </HelpProvider>
    </div>
  );
}
