import { z } from "zod";
import { ROOM_LABELS } from "./format";
import type { Direction, FloorRequirements, ProvenanceSource, RequirementsInput, RoomRequirement, RoomType, VastuFocus } from "./types";

export function emptyRequirements(): RequirementsInput {
  return {
    project_name: null,
    plot: {
      width: null, length: null, unit: null, shape: "rectangle", facing: null, road_sides: [],
      stated_area: null, setbacks: null, setbacks_known: false,
    },
    building: { floors: 1, building_type: "residential", parking: null, parking_required: false },
    floors: [{ level: 0, rooms: [] }],
    preferences: {
      vastu_enabled: false, vastu_profile: "vastu-planwright-priority", vastu_strength: "balanced", vastu_focus: [],
      ventilation_priority: "medium", circulation_priority: "medium", privacy_priority: "medium",
    },
    provenance: { "building.floors": "default" },
    confirmed_assumptions: [],
  };
}

export function room(type: RoomType, extra: Partial<RoomRequirement> = {}): RoomRequirement {
  return {
    type, count: 1, attached_bathroom: false, is_master: false, target_area: null, min_width: null,
    priority: "medium", required: true, label: null, ...extra,
  };
}

export const PRESETS: Record<string, { label: string; rooms: RoomRequirement[] }> = {
  "1bhk": { label: "1BHK", rooms: [room("living"), room("kitchen"), room("bedroom"), room("bathroom")] },
  "2bhk": {
    label: "2BHK",
    rooms: [room("living"), room("dining"), room("kitchen"), room("bedroom", { is_master: true, attached_bathroom: true }),
      room("bedroom"), room("bathroom")],
  },
  "3bhk": {
    label: "3BHK",
    rooms: [room("living"), room("dining"), room("kitchen"), room("bedroom", { is_master: true, attached_bathroom: true }),
      room("bedroom", { count: 2 }), room("bathroom")],
  },
  base_store: { label: "Store", rooms: [room("store")] },
  base_theatre: {
    label: "Home theatre + store",
    rooms: [room("family_lounge", { label: "Home Theatre" }), room("store"), room("bathroom")],
  },
  upper1: {
    label: "1 bedroom + lounge",
    rooms: [room("family_lounge"), room("bedroom", { is_master: true, attached_bathroom: true })],
  },
  upper2: {
    label: "2 bedrooms + lounge",
    rooms: [room("family_lounge"), room("bedroom", { count: 2, attached_bathroom: true })],
  },
};

/** Presets offered for a floor: full homes on the ground floor, bedroom floors only above it. */
export function presetsFor(level: number): string[] {
  if (level < 0) return ["base_store", "base_theatre"];
  return level === 0 ? ["1bhk", "2bhk", "3bhk"] : ["upper1", "upper2", "1bhk", "2bhk", "3bhk"];
}

/** The preset a floor's rooms match exactly, if any. */
export function matchPreset(rooms: RoomRequirement[]): string | null {
  const sig = (rs: RoomRequirement[]) =>
    JSON.stringify(rs.map((r) => [r.type, r.count, r.attached_bathroom, r.is_master, r.required]).sort());
  const s = sig(rooms);
  return Object.keys(PRESETS).find((k) => sig(PRESETS[k].rooms) === s) ?? null;
}

/** "Living room, Kitchen, 2 Bedrooms (attached bath), Bathroom" */
export function roomsText(rooms: Partial<RoomRequirement>[]): string {
  return rooms.map((r) => {
    const n = r.count ?? 1;
    const name = ROOM_LABELS[r.type ?? ""] ?? r.type;
    return `${n > 1 ? `${n} ${name}s` : name}${r.attached_bathroom ? " (attached bath)" : ""}${r.double_height ? " (double height)" : ""}${r.open_kitchen ? " (open kitchen)" : ""}${r.required === false ? " (optional)" : ""}`;
  }).join(", ");
}

export function setPath(obj: any, path: string, value: unknown): void {
  const parts = path.split(".");
  let cur = obj;
  for (const p of parts.slice(0, -1)) cur = cur[p] ??= {};
  cur[parts[parts.length - 1]] = value;
}

/** Put one value back into the request (e.g. "keep mine" after Extract), labelled with where it came from. */
export function restoreField(req: RequirementsInput, field: string, value: unknown,
  source: ProvenanceSource = "user_form"): RequirementsInput {
  const out: RequirementsInput = structuredClone(req);
  const m = /^floors\.(-?\d+)\.rooms$/.exec(field);
  if (m) {
    const level = Number(m[1]);
    const rooms = ((value ?? []) as Partial<RoomRequirement>[]).map((r) => room(r.type as RoomType, r));
    const f = out.floors.find((x) => x.level === level);
    if (f) f.rooms = rooms;
    else out.floors = [...out.floors, { level, rooms }].sort((a, b) => a.level - b.level);
  } else setPath(out, field, structuredClone(value));
  if (field === "plot.setbacks") out.plot.setbacks_known = value != null;
  if (field === "plot.facing" && value && !out.plot.road_sides.includes(value as Direction)) out.plot.road_sides = [value as Direction];
  out.provenance[field] = source;
  return out;
}

/** Zod schema for the plot step (client-side checks; the server re-validates everything). */
export const plotSchema = z
  .object({
    width: z.number({ invalid_type_error: "Enter the frontage" }).positive("Must be positive").max(2000),
    length: z.number({ invalid_type_error: "Enter the depth" }).positive("Must be positive").max(2000),
    unit: z.enum(["ft", "m"], { invalid_type_error: "Choose a unit" }),
    facing: z.enum(["north", "south", "east", "west"], { invalid_type_error: "Choose the road / facing side" }),
    stated_area: z.number().positive().nullable(),
    setbacks_known: z.boolean(),
    setbacks: z.object({ front: z.number().min(0), rear: z.number().min(0), left: z.number().min(0), right: z.number().min(0) }).nullable(),
  })
  .superRefine((p, ctx) => {
    if (p.stated_area && Math.abs(p.width * p.length - p.stated_area) / p.stated_area > 0.02) {
      ctx.addIssue({
        code: z.ZodIssueCode.custom, path: ["stated_area"],
        message: `${p.width} × ${p.length} = ${(p.width * p.length).toLocaleString()} does not match the stated area`,
      });
    }
    if (p.setbacks) {
      const fw = p.width - p.setbacks.left - p.setbacks.right;
      const fd = p.length - p.setbacks.front - p.setbacks.rear;
      if (fw <= 0 || fd <= 0) ctx.addIssue({ code: z.ZodIssueCode.custom, path: ["setbacks"], message: "Setbacks leave no buildable area" });
    }
  });

export type PlotErrors = Partial<Record<"width" | "length" | "unit" | "facing" | "stated_area" | "setbacks" | "outline", string>>;

export function isIrregular(req: RequirementsInput): boolean {
  return req.plot.shape === "irregular" || !!req.plot.outline;
}

/** Area of a corner-point outline (shoelace), in the plot unit squared. */
export function outlineArea(pts: [number, number][]): number {
  let a = 0;
  for (let i = 0; i < pts.length; i++) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    a += x1 * y2 - x2 * y1;
  }
  return Math.abs(a) / 2;
}

export function validatePlot(req: RequirementsInput): PlotErrors {
  if (isIrregular(req)) {
    // the corner points give the size; the server fits the house inside them
    const out: PlotErrors = {};
    if (!req.plot.unit) out.unit = "Choose a unit";
    if (!req.plot.facing) out.facing = "Choose the road / facing side";
    if ((req.plot.outline?.length ?? 0) < 3 || outlineArea(req.plot.outline ?? []) <= 0) out.outline = "Enter at least three corners that enclose an area";
    return out;
  }
  const r = plotSchema.safeParse({
    width: req.plot.width ?? undefined, length: req.plot.length ?? undefined, unit: req.plot.unit ?? undefined,
    facing: req.plot.facing ?? undefined, stated_area: req.plot.stated_area, setbacks_known: req.plot.setbacks_known,
    setbacks: req.plot.setbacks,
  });
  if (r.success) return {};
  const out: PlotErrors = {};
  for (const issue of r.error.issues) {
    const k = issue.path[0] as keyof PlotErrors;
    if (!out[k]) out[k] = issue.message.startsWith("Required") || issue.message.startsWith("Expected") ? fallbackMsg(k) : issue.message;
  }
  return out;
}

function fallbackMsg(k: string): string {
  return { width: "Enter the frontage", length: "Enter the depth", unit: "Choose a unit", facing: "Choose the road / facing side" }[k] ?? "Required";
}

/** Keep floor entries in sync with the floor count. */
export function syncFloors(floors: FloorRequirements[], count: number): FloorRequirements[] {
  const out: FloorRequirements[] = floors.filter((f) => f.level < 0); // a basement stays until it is turned off
  for (let l = 0; l < count; l++) out.push(floors.find((f) => f.level === l) ?? { level: l, rooms: [] });
  return out;
}

/** for an apartment building, level 1 is the one flat every flat is planned from */
export const EACH_FLAT = "Each flat";

export function floorName(level: number): string {
  if (level < 0) return "Basement";
  return ["Ground floor", "First floor", "Second floor", "Third floor", "Fourth floor", "Fifth floor"][level] ?? `Floor ${level}`;
}

const DRAFT_KEY = "planwright.draft.v1";

export function loadDraft(): RequirementsInput | null {
  try {
    const raw = localStorage.getItem(DRAFT_KEY);
    return raw ? (JSON.parse(raw) as RequirementsInput) : null;
  } catch {
    return null;
  }
}

export function saveDraft(req: RequirementsInput): void {
  try {
    localStorage.setItem(DRAFT_KEY, JSON.stringify(req));
  } catch {
    /* storage unavailable: drafts are a convenience only */
  }
}

export function clearDraft(): void {
  try {
    localStorage.removeItem(DRAFT_KEY);
  } catch {
    /* ignore */
  }
}

/** Vastu strength as the modes users choose between (the stored value stays low / balanced / high). */
/** Vastu placements a user can mark as most important to them, in the order shown. */
export const VASTU_FOCUS: { value: VastuFocus; label: string }[] = [
  { value: "main_entrance", label: "Main entrance" }, { value: "kitchen", label: "Kitchen" },
  { value: "master_bedroom", label: "Master bedroom" }, { value: "staircase", label: "Staircase" },
  { value: "pooja", label: "Pooja room" }, { value: "living", label: "Living room" },
];

export const VASTU_MODES: Record<"low" | "balanced" | "high", { label: string; hint: string }> = {
  low: { label: "Flexible", hint: "Vastu is one part of the ranking; how well the layout works comes first." },
  balanced: { label: "Balanced", hint: "Plans breaking the fewest key Vastu placements come first, the better layout leading among them. A clearly better layout that breaks more is shown apart, with each compromise explained." },
  high: { label: "Strict", hint: "As Balanced, but Vastu weighs more: among the plans breaking the fewest key placements, the closest Vastu fit leads, and rooms are also sized towards their zones. A clearly better layout that breaks more is shown apart." },
};
