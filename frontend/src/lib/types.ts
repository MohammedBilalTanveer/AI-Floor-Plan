// Typed API contracts (mirror backend Pydantic models).

export type Unit = "ft" | "m";
export type Direction = "north" | "south" | "east" | "west";
export type Priority = "high" | "medium" | "low";
export type Level3 = "low" | "medium" | "high";
export type ProvenanceSource = "user_form" | "parsed_prompt" | "parsed_rules" | "inferred" | "default" | "confirmed";

export const ROOM_TYPES = [
  "living", "dining", "kitchen", "bedroom", "bathroom", "staircase", "parking",
  "pooja", "utility", "study", "store", "family_lounge",
] as const;
export type RoomType = (typeof ROOM_TYPES)[number];

export interface Setbacks { front: number; rear: number; left: number; right: number }

export interface PlotInput {
  width: number | null;
  length: number | null;
  unit: Unit | null;
  shape: "rectangle";
  facing: Direction | null;
  road_sides: Direction[];
  stated_area: number | null;
  setbacks: Setbacks | null;
  setbacks_known: boolean;
}

export interface RoomRequirement {
  type: RoomType;
  count: number;
  attached_bathroom: boolean;
  is_master: boolean;
  target_area: number | null;
  min_width: number | null;
  priority: Priority;
  required: boolean;
  label: string | null;
}

export interface FloorRequirements { level: number; rooms: RoomRequirement[] }

export interface RequirementsInput {
  project_name: string | null;
  plot: PlotInput;
  building: { floors: number | null; building_type: "residential"; parking: boolean | null; parking_required: boolean };
  floors: FloorRequirements[];
  preferences: {
    vastu_enabled: boolean;
    vastu_profile: string;
    vastu_strength: "low" | "balanced" | "high";
    ventilation_priority: Level3;
    circulation_priority: Level3;
    privacy_priority: Level3;
  };
  provenance: Record<string, ProvenanceSource>;
  confirmed_assumptions: string[];
}

export type Severity = "pass" | "info" | "warning" | "fail" | "unverified";

export interface Finding {
  code: string;
  severity: Severity;
  category: string;
  message: string;
  object_ids: string[];
  level: number | null;
  suggestion: string | null;
}

export interface Assumption { id: string; message: string; field: string | null; requires_confirmation: boolean; confirmed: boolean }
export interface ClarificationQuestion { id: string; field: string; question: string; kind: "missing" | "conflict" | "confirm"; options: string[] | null }

export interface RequirementsValidation {
  status: "ok" | "needs_clarification" | "invalid";
  normalized: any | null;
  findings: Finding[];
  questions: ClarificationQuestion[];
  assumptions: Assumption[];
}

export interface FieldConflict { field: string; form_value: unknown; prompt_value: unknown }

export interface ParseResponse {
  provider: string;
  model: string | null;
  llm_status: "used" | "unavailable_fallback" | "disabled" | "invalid_output_fallback";
  parsed: Partial<RequirementsInput>;
  merged: RequirementsInput;
  extracted_fields: string[];
  filled_fields: string[];
  conflicts: FieldConflict[];
  notes: string[];
}

export interface Rect { x: number; y: number; w: number; h: number }

export interface RoomGeometry {
  id: string;
  type: string;
  name: string;
  level: number;
  rect: Rect;
  clear: Rect;
  clear_area_m2: number;
  attached_to: string | null;
  is_master: boolean;
  exterior_sides: Direction[];
  zone: string;
  is_open: boolean;
  provenance: "user" | "inferred";
  spec: { min_short_mm: number; min_long_mm: number; min_area_m2: number; target_area_m2: number; max_aspect: number; exterior: string; required: boolean; priority: Priority };
}

export interface FloorPlan {
  level: number;
  name: string;
  rooms: RoomGeometry[];
  walls: any[];
  openings: { id: string; kind: string; rooms: string[]; width: number }[];
  stair: any | null;
  access: { a: string; b: string; opening_id: string }[];
  entrance_room_id: string | null;
}

export interface BuildingPlan {
  id: string;
  title: string;
  created_at: string;
  plot: {
    width_x_mm: number; depth_y_mm: number; frontage_mm: number; depth_mm: number;
    road_side: Direction; facing: Direction; road_sides: Direction[]; footprint: Rect;
    setbacks_mm: Record<string, number> | null; footprint_provisional: boolean; original_unit: Unit;
  };
  wall_spec: { exterior_mm: number; interior_mm: number; floor_to_floor_mm: number };
  floors: FloorPlan[];
  display_unit: Unit;
  dimension_convention: string;
  generator: { name: string; version: string; family: string; mirrored: boolean; tree_signatures: Record<string, string> };
  assumptions: string[];
  rule_versions: Record<string, string>;
}

export interface VastuOutcome {
  rule_id: string; title: string; room_ids: string[]; level: number | null;
  outcome: "met" | "partly_met" | "not_met" | "not_evaluated";
  preferred_zones: string[]; acceptable_zones: string[]; actual_zone: string | null; weight: number; explanation: string;
}

export interface VastuReport {
  enabled: boolean; profile_id: string | null; profile_version: string | null; strength: string | null;
  score: number | null; outcomes: VastuOutcome[]; disclaimer: string;
}

export interface ScoreComponent { key: string; label: string; score: number; weight: number; explanation: string }
export interface CandidateScore { total: number; components: ScoreComponent[] }

export interface Candidate {
  id: string; rank: number; label: string; plan: BuildingPlan;
  validation: { valid: boolean; validator_version: string; checked_at: string; findings: Finding[] };
  vastu: VastuReport; score: CandidateScore; highlights: string[]; compromises: string[];
}

export interface CandidateSummary {
  plan_id: string; version: number; label: string; rank: number; score: CandidateScore; valid: boolean;
  validation_counts: Partial<Record<Severity, number>>;
  vastu: { enabled: boolean; score: number | null; met: number; partly_met: number; not_met: number; total: number };
  highlights: string[]; compromises: string[]; family: string;
  floors: { level: number; name: string; rooms: { id: string; name: string; type: string; zone: string; size: string; area: string; area_m2: number; target_area_m2: number }[] }[];
  previews?: Record<string, string>;
}

export type JobState =
  | "queued" | "parsing" | "validating_requirements" | "generating_candidates" | "validating_candidates"
  | "scoring" | "rendering" | "completed" | "needs_clarification" | "failed" | "cancelled";

export interface Job {
  id: string; project_id: string | null; state: JobState; created_at: string; updated_at: string;
  stages: { name: string; status: "running" | "done"; seconds?: number; info?: Record<string, unknown> }[];
  result: null | {
    candidates?: CandidateSummary[]; stats?: any; dropped_rooms?: string[]; assumptions?: Assumption[];
    requirements_findings?: Finding[]; validation?: RequirementsValidation;
  };
  error: null | { code: string; message: string; infeasibility?: Infeasibility };
}

export interface Infeasibility {
  code: string; message: string;
  footprint: { width_mm: number; depth_mm: number; area_m2: number };
  per_floor: { level: number; name: string; rooms: number; min_room_area_m2: number; footprint_m2: number; topologies_tried: number; pruned: Record<string, number>; solver: Record<string, number>; rejected_by_validation: Record<string, number> }[];
  suggestions: string[];
}

export interface PlanResponse {
  plan_id: string; version: number; project_id: string | null;
  versions: { version: number; created_at: string; note: string | null }[];
  candidate: Candidate; summary: CandidateSummary;
}

export interface Project {
  id: string; name: string; created_at: string; updated_at: string; status: string;
  requirements: RequirementsInput | null;
  summary: null | { plot: string; facing: string; floors: number; best_plan_id: string; best_score: number; candidates: number; last_job_id: string };
}

export interface Capabilities {
  version: string;
  llm: {
    provider: string; available: boolean; model: string | null; fallback: string;
    chain?: { name: string; available: boolean; external: boolean; model: string }[];
  };
  export_formats: { format: string; label: string; status: string; pages?: string[]; note?: string }[];
  max_floors: number;
  room_types: { type: string; label: string; min_area_m2: number; target_area_m2: number; min_width_mm: number }[];
  vastu_profiles: { id: string; version: string; title: string; rules: number }[];
  auth?: { providers: string[]; google_client_id: string | null; otp: boolean };
}

export interface User {
  id: string;
  name: string;
  email: string;
  avatar_url: string | null;
  providers: string[];
  email_verified: boolean;
  created_at: string;
}

export interface AuthResult { access_token: string; token_type: string; expires_in: number; user: User }

export type EditCommand =
  | { type: "rename_room"; level: number; room_id: string; name: string }
  | { type: "swap_rooms"; level: number; room_a: string; room_b: string }
  | { type: "move_wall"; level: number; room_id: string; side: Direction; delta_mm: number };
