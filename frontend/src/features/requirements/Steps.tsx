import { Car, Minus, Plus, Trash2 } from "lucide-react";
import { plotArea } from "../../lib/format";
import { floorName, PRESETS, room, syncFloors, type PlotErrors } from "../../lib/requirements";
import type { Direction, RequirementsInput, RoomRequirement, RoomType } from "../../lib/types";
import { ROOM_TYPES } from "../../lib/types";
import { ROOM_LABELS } from "../../lib/format";
import { Alert, Badge, Button, cx, Field, Input, NumberInput, Segmented, Select, Toggle } from "../../components/ui";
import { InfoButton } from "../../components/help/Help";

export type Patch = (fn: (draft: RequirementsInput) => void, touched?: string[]) => void;

const DIRS: { value: Direction; label: string }[] = [
  { value: "north", label: "North" }, { value: "east", label: "East" }, { value: "south", label: "South" }, { value: "west", label: "West" },
];

function Prov({ req, path }: { req: RequirementsInput; path: string }) {
  const p = req.provenance[path];
  if (p === "parsed_prompt") return <Badge tone="accent" className="ml-2">from your description</Badge>;
  if (p === "parsed_rules") return <Badge tone="warn" className="ml-2">filled by offline parser — check</Badge>;
  if (p === "inferred") return <Badge tone="warn" className="ml-2">inferred</Badge>;
  return null;
}

// ------------------------------------------------------------------ Plot
export function PlotStep({ req, patch, errors }: { req: RequirementsInput; patch: Patch; errors: PlotErrors }) {
  const u = req.plot.unit ?? "unit";
  const area = plotArea(req.plot.width, req.plot.length, req.plot.unit);
  const sb = req.plot.setbacks ?? { front: 0, rear: 0, left: 0, right: 0 };
  return (
    <div className="space-y-7">
      <div className="grid gap-5 sm:grid-cols-2">
        <Field label="Units" info="units" error={errors.unit}>
          <Segmented ariaLabel="Units" value={req.plot.unit} onChange={(v) => patch((d) => { d.plot.unit = v; }, ["plot.unit"])}
            options={[{ value: "ft", label: "Feet" }, { value: "m", label: "Metres" }]} />
        </Field>
        <Field label="Plot shape" info="plot-shape" hint="Rectangular plots are supported in this version.">
          <Input value="Rectangle" disabled />
        </Field>
        <Field label="Frontage (width along the road)" info="plot-size" htmlFor="plot-width" error={errors.width}>
          <NumberInput id="plot-width" value={req.plot.width} suffix={u} invalid={!!errors.width}
            onChange={(v) => patch((d) => { d.plot.width = v; }, ["plot.width"])} placeholder="e.g. 30" />
        </Field>
        <Field label="Depth (length away from the road)" info="plot-size" htmlFor="plot-length" error={errors.length}>
          <NumberInput id="plot-length" value={req.plot.length} suffix={u} invalid={!!errors.length}
            onChange={(v) => patch((d) => { d.plot.length = v; }, ["plot.length"])} placeholder="e.g. 40" />
        </Field>
      </div>
      {area && <p className="-mt-3 text-sm text-muted">Calculated plot area: <b className="font-medium text-ink">{area}</b></p>}

      <Field label="Road side / plot facing" info="facing" error={errors.facing}
        hint="The main entrance and frontage are planned on this side. North is assumed to be true north.">
        <div className="flex flex-wrap items-center gap-3">
          <Segmented ariaLabel="Road side" value={req.plot.facing}
            onChange={(v) => patch((d) => { d.plot.facing = v; if (!d.plot.road_sides.includes(v)) d.plot.road_sides = [v]; }, ["plot.facing", "plot.road_sides"])}
            options={DIRS} />
          <Prov req={req} path="plot.facing" />
        </div>
      </Field>

      <Field label="Other road sides" info="road-sides" optional hint="For corner plots. Recorded for reference; access is planned from the facing side.">
        <div className="flex flex-wrap gap-2">
          {DIRS.filter((d) => d.value !== req.plot.facing).map((d) => {
            const on = req.plot.road_sides.includes(d.value);
            return (
              <button key={d.value} type="button" aria-pressed={on}
                onClick={() => patch((x) => { x.plot.road_sides = on ? x.plot.road_sides.filter((s) => s !== d.value) : [...x.plot.road_sides, d.value]; }, ["plot.road_sides"])}
                className={cx("rounded-md border px-3 py-1.5 text-sm", on ? "border-accent bg-accent-soft text-accent-ink" : "border-line text-muted hover:text-ink")}>
                {d.label}
              </button>
            );
          })}
        </div>
      </Field>

      <Field label="Stated plot area" info="stated-area" optional error={errors.stated_area}
        hint="If your documents state an area, enter it so mismatches with the dimensions are caught.">
        <NumberInput value={req.plot.stated_area} suffix={`${u}²`} onChange={(v) => patch((d) => { d.plot.stated_area = v; }, ["plot.stated_area"])} />
      </Field>

      <div className="rounded-xl border border-line bg-sunken/50 p-4">
        <Toggle label="I know the required setbacks" info="setbacks" checked={req.plot.setbacks_known}
          description="Setbacks come from local rules. If unknown, the whole plot is used as a provisional footprint and flagged."
          onChange={(v) => patch((d) => { d.plot.setbacks_known = v; d.plot.setbacks = v ? (d.plot.setbacks ?? { front: 0, rear: 0, left: 0, right: 0 }) : null; }, ["plot.setbacks"])} />
        {req.plot.setbacks_known && (
          <div className="mt-4 grid grid-cols-2 gap-3 sm:grid-cols-4">
            {(["front", "rear", "left", "right"] as const).map((k) => (
              <Field key={k} label={`${k[0].toUpperCase()}${k.slice(1)}${k === "front" ? " (road)" : ""}`}>
                <NumberInput value={sb[k]} suffix={u} onChange={(v) => patch((d) => { d.plot.setbacks = { ...sb, [k]: v ?? 0 }; }, ["plot.setbacks"])} />
              </Field>
            ))}
            {errors.setbacks && <p className="col-span-full text-xs font-medium text-bad">{errors.setbacks}</p>}
            <p className="col-span-full text-xs text-muted">Left and right are as seen standing on the road, facing the plot.</p>
          </div>
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Building
export function BuildingStep({ req, patch, maxFloors }: { req: RequirementsInput; patch: Patch; maxFloors: number }) {
  const floors = req.building.floors ?? 1;
  return (
    <div className="space-y-7">
      <Field label="Number of floors" info="floors" hint={floors > 1 ? "An internal dog-leg staircase is placed at the same position on every floor." : undefined}>
        <Segmented ariaLabel="Number of floors" value={String(floors)}
          onChange={(v) => patch((d) => { d.building.floors = Number(v); d.floors = syncFloors(d.floors, Number(v)); }, ["building.floors"])}
          options={Array.from({ length: maxFloors }, (_, i) => ({ value: String(i + 1), label: i === 0 ? "Ground only" : `G + ${i}` }))} />
      </Field>
      <Field label="Building type" info="building-type"><Input value="Residential (independent house)" disabled /></Field>
      <div className="space-y-4 rounded-xl border border-line p-4">
        <div className="flex items-center gap-2 text-sm font-semibold"><Car className="h-4 w-4 text-accent" /> Parking</div>
        <Toggle label="Car parking on the ground floor" info="parking" checked={!!req.building.parking}
          description="Needs about 2.7 × 5.0 m on the road side." onChange={(v) => patch((d) => { d.building.parking = v; }, ["building.parking"])} />
        {req.building.parking && (
          <Toggle label="Only if it fits" info="parking-if-fits" checked={!req.building.parking_required}
            description="If the plot is too tight, parking is dropped and the trade-off is reported."
            onChange={(v) => patch((d) => { d.building.parking_required = !v; }, ["building.parking_required"])} />
        )}
      </div>
    </div>
  );
}

// ------------------------------------------------------------------ Rooms
const ADDABLE: RoomType[] = ROOM_TYPES.filter((t) => t !== "parking" && t !== "staircase") as RoomType[];

export function RoomsStep({ req, patch, level, setLevel }: { req: RequirementsInput; patch: Patch; level: number; setLevel: (l: number) => void }) {
  const floors = syncFloors(req.floors, req.building.floors ?? 1);
  const fl = floors.find((f) => f.level === level) ?? floors[0];
  const unit = req.plot.unit ?? "ft";
  const path = `floors.${fl.level}.rooms`;
  const setRooms = (fn: (rooms: RoomRequirement[]) => RoomRequirement[]) =>
    patch((d) => {
      d.floors = syncFloors(d.floors, d.building.floors ?? 1);
      const f = d.floors.find((x) => x.level === fl.level)!;
      f.rooms = fn(f.rooms.map((r) => ({ ...r })));
    }, [path]);

  return (
    <div className="space-y-5">
      {floors.length > 1 && (
        <Segmented ariaLabel="Floor" value={String(fl.level)} onChange={(v) => setLevel(Number(v))}
          options={floors.map((f) => ({ value: String(f.level), label: `${floorName(f.level)} (${f.rooms.reduce((n, r) => n + r.count, 0)})` }))} />
      )}
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1.5 text-xs font-medium text-muted">Quick start <InfoButton topic="presets" />:</span>
        {Object.entries(PRESETS).filter(([k]) => (fl.level === 0 ? k !== "upper2" : true)).map(([k, p]) => (
          <Button key={k} size="sm" variant="secondary" onClick={() => setRooms(() => p.rooms.map((r) => ({ ...r })))}>{p.label}</Button>
        ))}
        <Prov req={req} path={path} />
      </div>

      <RoomOptionsGuide />
      {fl.rooms.length === 0 ? (
        <Alert title={`No rooms on the ${floorName(fl.level).toLowerCase()} yet`}>Use a quick-start preset or add rooms below.</Alert>
      ) : (
        <ul className="divide-y divide-line rounded-xl border border-line bg-surface">
          {fl.rooms.map((r, i) => (
            <li key={i} className="grid gap-3 p-3.5 sm:grid-cols-[1.3fr_auto_1fr_auto] sm:items-center">
              <Select aria-label="Room type" value={r.type} onChange={(e) => setRooms((rs) => { rs[i].type = e.target.value as RoomType; return rs; })}>
                {ADDABLE.map((t) => <option key={t} value={t}>{ROOM_LABELS[t]}</option>)}
              </Select>
              <div className="flex items-center gap-1" aria-label="Count">
                <button className="rounded-md border border-line p-1.5 text-muted hover:text-ink disabled:opacity-40" aria-label="Fewer"
                  disabled={r.count <= 1} onClick={() => setRooms((rs) => { rs[i].count = Math.max(1, rs[i].count - 1); return rs; })}><Minus className="h-3.5 w-3.5" /></button>
                <span className="w-7 text-center text-sm tabular-nums">{r.count}</span>
                <button className="rounded-md border border-line p-1.5 text-muted hover:text-ink disabled:opacity-40" aria-label="More"
                  disabled={r.count >= 8} onClick={() => setRooms((rs) => { rs[i].count = Math.min(8, rs[i].count + 1); return rs; })}><Plus className="h-3.5 w-3.5" /></button>
              </div>
              <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-[13px]">
                {r.type === "bedroom" && (
                  <>
                    <label className="flex items-center gap-1.5"><input type="checkbox" className="accent-[rgb(15_118_110)]" checked={r.attached_bathroom}
                      onChange={(e) => setRooms((rs) => { rs[i].attached_bathroom = e.target.checked; return rs; })} /> Attached bath</label>
                    <label className="flex items-center gap-1.5"><input type="checkbox" className="accent-[rgb(15_118_110)]" checked={r.is_master}
                      onChange={(e) => setRooms((rs) => { rs.forEach((x, j) => { if (x.type === "bedroom") x.is_master = j === i && e.target.checked; }); return rs; })} /> Master</label>
                  </>
                )}
                <label className="flex items-center gap-1.5"><input type="checkbox" className="accent-[rgb(15_118_110)]" checked={!r.required}
                  onChange={(e) => setRooms((rs) => { rs[i].required = !e.target.checked; return rs; })} /> Optional</label>
                <div className="flex items-center gap-1.5">
                  <span className="text-muted">Target</span>
                  <NumberInput aria-label="Target area" className="h-8 w-24 text-[13px]" value={r.target_area} suffix={`${unit}²`}
                    onChange={(v) => setRooms((rs) => { rs[i].target_area = v; return rs; })} placeholder="auto" />
                </div>
                <Select aria-label="Priority" className="h-8 w-28 text-[13px]" value={r.priority}
                  onChange={(e) => setRooms((rs) => { rs[i].priority = e.target.value as RoomRequirement["priority"]; return rs; })}>
                  <option value="high">High priority</option><option value="medium">Medium</option><option value="low">Low</option>
                </Select>
              </div>
              <button className="justify-self-end rounded-md p-2 text-muted hover:bg-bad/10 hover:text-bad" aria-label={`Remove ${ROOM_LABELS[r.type]}`}
                onClick={() => setRooms((rs) => rs.filter((_, j) => j !== i))}><Trash2 className="h-4 w-4" /></button>
            </li>
          ))}
        </ul>
      )}
      <div className="flex flex-wrap gap-2">
        {(["bedroom", "bathroom", "kitchen", "living", "dining", "pooja", "study", "utility", "store", "family_lounge"] as RoomType[]).map((t) => (
          <Button key={t} size="sm" variant="ghost" icon={<Plus className="h-3.5 w-3.5" />} className="border border-dashed border-line"
            onClick={() => setRooms((rs) => [...rs, room(t)])}>{ROOM_LABELS[t]}</Button>
        ))}
      </div>
      <p className="text-xs text-muted">
        Common bathrooms are separate entries; tick “Attached bath” on a bedroom for an en-suite. Target areas are optional —
        design defaults are used otherwise. {(req.building.floors ?? 1) > 1 && "The staircase is added automatically."}
        {fl.level === 0 && req.building.parking && " Parking is set in the Building step."}
      </p>
    </div>
  );
}

/** One line of "i" chips explaining the per-room options, instead of repeating buttons on every row. */
function RoomOptionsGuide() {
  const items: [string, string][] = [["Room types", "room-types"], ["Attached bath", "attached-bath"], ["Master", "master"],
    ["Optional", "optional-room"], ["Target area", "target-area"], ["Priority", "priority"]];
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1.5 rounded-lg bg-sunken/60 px-3 py-2 text-xs text-muted">
      <span className="font-medium">What do these mean?</span>
      {items.map(([label, topic]) => (
        <span key={topic} className="inline-flex items-center gap-1">{label} <InfoButton topic={topic} /></span>
      ))}
    </div>
  );
}

// ------------------------------------------------------------------ Preferences
export function PreferencesStep({ req, patch }: { req: RequirementsInput; patch: Patch }) {
  const p = req.preferences;
  const lvl = (k: "ventilation_priority" | "circulation_priority" | "privacy_priority", label: string, desc: string, info: string) => (
    <Field label={label} hint={desc} info={info}>
      <Segmented ariaLabel={label} size="sm" value={p[k]} onChange={(v) => patch((d) => { d.preferences[k] = v; }, [`preferences.${k}`])}
        options={[{ value: "low", label: "Low" }, { value: "medium", label: "Medium" }, { value: "high", label: "High" }]} />
    </Field>
  );
  return (
    <div className="space-y-7">
      <div className="rounded-xl border border-line p-4">
        <Toggle label="Apply Vastu preferences" info="vastu" checked={p.vastu_enabled}
          description="Scored as a soft preference using a 3×3 directional grid. It never overrides hard constraints."
          onChange={(v) => patch((d) => { d.preferences.vastu_enabled = v; }, ["preferences.vastu_enabled"])} />
        {p.vastu_enabled && (
          <div className="mt-4 grid gap-4 sm:grid-cols-2">
            <Field label="Rule profile"><Select value={p.vastu_profile} onChange={(e) => patch((d) => { d.preferences.vastu_profile = e.target.value; })}>
              <option value="vastu-common">Common residential preferences (v1)</option></Select></Field>
            <Field label="Preference strength" info="vastu-strength">
              <Segmented ariaLabel="Vastu strength" size="sm" value={p.vastu_strength}
                onChange={(v) => patch((d) => { d.preferences.vastu_strength = v; }, ["preferences.vastu_strength"])}
                options={[{ value: "low", label: "Low" }, { value: "balanced", label: "Balanced" }, { value: "high", label: "High" }]} />
            </Field>
          </div>
        )}
      </div>
      <div className="grid gap-6 sm:grid-cols-3">
        {lvl("ventilation_priority", "Daylight & ventilation", "Rewards windows on two sides.", "ventilation")}
        {lvl("circulation_priority", "Circulation efficiency", "Penalises corridor area and long routes.", "circulation")}
        {lvl("privacy_priority", "Privacy", "Penalises bedrooms opening onto the living room.", "privacy")}
      </div>
    </div>
  );
}
