import { z } from "zod";
import type { FloorRequirements, RequirementsInput, RoomRequirement, RoomType } from "./types";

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
      vastu_enabled: false, vastu_profile: "vastu-common", vastu_strength: "balanced",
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
  upper2: {
    label: "Upper floor: 2 bedrooms",
    rooms: [room("family_lounge"), room("bedroom", { count: 2, attached_bathroom: true })],
  },
};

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

export type PlotErrors = Partial<Record<"width" | "length" | "unit" | "facing" | "stated_area" | "setbacks", string>>;

export function validatePlot(req: RequirementsInput): PlotErrors {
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
  const out: FloorRequirements[] = [];
  for (let l = 0; l < count; l++) out.push(floors.find((f) => f.level === l) ?? { level: l, rooms: [] });
  return out;
}

export function floorName(level: number): string {
  return ["Ground floor", "First floor", "Second floor", "Third floor"][level] ?? `Floor ${level}`;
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
