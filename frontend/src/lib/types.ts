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

export type HouseType = "independent" | "duplex" | "triplex" | "stilt" | "flats_per_floor" | "twin" | "apartment";
export type FloorUse = "home" | "parking" | "flat";

export interface PlotInput {
  width: number | null;
  length: number | null;
  unit: Unit | null;
  shape: "rectangle" | "irregular";
  /** irregular plots: corner points in the plot unit (x along the road, y away from it) */
  outline?: [number, number][] | null;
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
  double_height?: boolean;
  /** a kitchen: an open kitchen, a counter in the floor's living room (no room of its own) */
  open_kitchen?: boolean;
}

/** level 0 = ground, -1 = basement; ``same_as`` repeats the rooms of another level */
export interface FloorRequirements { level: number; rooms: RoomRequirement[]; use?: FloorUse; same_as?: number | null }

/** One home of a twin house whose homes differ: its own rooms, floor by floor (A is the floors of the brief). */
export interface DwellingProgram {
  id: "a" | "b"; label?: string | null; floors: FloorRequirements[];
  /** this home's share of the frontage, %; unset: the planner tries an even split and one in proportion to the rooms */
  share_pct?: number | null;
}
export interface RequirementsInput {
  project_name: string | null;
  /** twin houses only: the two homes' own rooms, when they differ */
  units?: DwellingProgram[];
  plot: PlotInput;
  building: {
    floors: number | null; building_type: "residential"; parking: boolean | null; parking_required: boolean;
    house_type?: HouseType; units_per_floor?: number | null; stair_type?: "internal" | "external";
    /** corner plots: a side door on the other road (null/undefined = yes) */
    side_entrance?: boolean | null;
    lift?: boolean | null; basement?: boolean;
    /** below ground (a real basement), or at ground level (the ground floor holds the parking or stores, the home
     * starts on the first floor, as in a stilt house) */
    basement_level?: "below" | "ground";
    /** what the basement is for */
    basement_use?: "parking" | "storage";
  };
  floors: FloorRequirements[];
  preferences: {
    vastu_enabled: boolean;
    vastu_profile: string;
    vastu_strength: "low" | "balanced" | "high";
    /** the Vastu placements that matter most to the user (their rules count double) */
    vastu_focus?: VastuFocus[];
    /** a south or west road: keep a walkway along the east (or north) side so the main door can stand in the north-east */
    side_path_entrance?: boolean;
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
  /** values you had typed that the description replaced (form_value = yours) */
  overridden?: FieldConflict[];
  notes: string[];
}

export interface Rect { x: number; y: number; w: number; h: number }

export interface RoomGeometry {
  counter?: { rect: Rect; side: string } | null;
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
  /** dwelling the room belongs to when a floor holds several homes; null = the one home */
  unit?: string | null;
}

/** A wall's solid material (world mm): ``rect`` is exactly what the 2D sheet draws and what the 3D model extrudes. */
export interface WallSegment {
  id: string;
  kind: "exterior" | "interior" | "party" | "retaining" | "corridor";
  orientation: "h" | "v";
  /** y of a horizontal wall's reference line, x of a vertical one */
  line: number;
  start: number;
  end: number;
  thickness: number;
  rect: Rect;
  rooms: string[];
  exterior_direction: Direction | null;
}

export interface Opening {
  id: string;
  kind: "main_door" | "side_door" | "door" | "opening" | "window" | "ventilator";
  wall_id: string;
  orientation: "h" | "v";
  rooms: string[];
  /** on the wall's reference line (world mm) */
  center: [number, number];
  width: number;
  swing_room?: string | null;
  hinge?: "start" | "end" | null;
  /** +1: the leaf swings toward +y (horizontal wall) / +x (vertical wall) */
  swing_sign?: -1 | 1 | null;
  sill_mm?: number | null;
  head_mm?: number | null;
}

/** A dog-leg stair in its clear well: flight 1 rises from ``start_end`` on ``first_flight_side``, turns on the
 * landing at the far end, and flight 2 comes back on the other side. */
export interface StairGeometry {
  room_id: string;
  rect: Rect;
  axis: "x" | "y";
  flight_width: number;
  landing_depth: number;
  risers: number;
  riser_mm: number;
  tread_mm: number;
  treads_per_flight: number;
  start_end: "low" | "high";
  first_flight_side: "low" | "high";
  connects: number[];
  goes_up: boolean;
  goes_down: boolean;
}

export interface FloorPlan {
  level: number;
  name: string;
  rooms: RoomGeometry[];
  walls: WallSegment[];
  openings: Opening[];
  stair: StairGeometry | null;
  extra_stairs?: StairGeometry[];
  access: { a: string; b: string; opening_id: string }[];
  entrance_room_id: string | null;
  /** identical storeys this sheet stands for (an apartment's typical floor) */
  repeats?: number;
  /** a car lift's platform (basement parking): in the ground-floor parking and the same place in the basement */
  car_lift?: Rect | null;
}

/** Area statement of an apartment building (concept figures) */
export interface ApartmentSummary {
  storeys: number; typical_floors: number; flats_per_floor: number; total_flats: number; lifts: number; stairs: number;
  plate_m2: number; common_m2: number; total_carpet_m2: number; efficiency: number;
  flats: { unit: string; row: "front" | "rear" | "side"; carpet_m2: number; bedrooms: number }[];
}

export interface BuildingPlan {
  /** duplex, triplex, ... ("independent" for a plain house) */
  house_type?: string;
  id: string;
  title: string;
  created_at: string;
  plot: {
    width_x_mm: number; depth_y_mm: number; frontage_mm: number; depth_mm: number;
    road_side: Direction; facing: Direction; road_sides: Direction[]; footprint: Rect;
    setbacks_mm: Record<string, number> | null; footprint_provisional: boolean; original_unit: Unit;
    /** irregular plots: the corners (world mm) */
    outline_mm?: [number, number][] | null;
  };
  wall_spec: {
    exterior_mm: number; interior_mm: number; party_mm?: number; floor_to_floor_mm: number;
    /** newer plans; older ones fall back to 150 / 2100 / 450 mm */
    slab_mm?: number; door_head_mm?: number; plinth_mm?: number;
  };
  floors: FloorPlan[];
  display_unit: Unit;
  dimension_convention: string;
  generator: { name: string; version: string; family: string; mirrored: boolean; tree_signatures: Record<string, string> };
  assumptions: string[];
  rule_versions: Record<string, string>;
  apartment?: ApartmentSummary | null;
}

export interface VastuOutcome {
  rule_id: string; title: string; room_ids: string[]; level: number | null;
  outcome: "met" | "partly_met" | "not_met" | "not_evaluated";
  preferred_zones: string[]; acceptable_zones: string[]; actual_zone: string | null; weight: number; explanation: string;
  /** 0..1 credit, % of the room inside its preferred zones, and the room's name (newer plans) */
  credit?: number | null; share_pct?: number | null; room_name?: string | null;
  /** zones Vastu advises against for this room (newer plans) */
  avoid_zones?: string[];
  /** a key room not fully in its preferred zone: what stands there instead */
  why_not?: string | null;
}

export interface VastuReport {
  enabled: boolean; profile_id: string | null; profile_version: string | null; strength: string | null;
  score: number | null; outcomes: VastuOutcome[]; disclaimer: string;
  /** two key rooms wanting the same corner: which one has it */
  conflicts?: string[];
  /** every placement not met, then every one partly met, in words */
  gaps?: VastuGap[];
}

/** A Vastu placement the plan does not meet, or only partly meets. */
export interface VastuGap { outcome: "not_met" | "partly_met"; title: string; text: string }

export interface ScoreComponent { key: string; label: string; score: number; weight: number; explanation: string }
export interface CandidateScore {
  total: number; components: ScoreComponent[];
  /** how well the building works, before preferences (Vastu) */
  functional?: number | null; preference?: number | null;
  /** points taken off for major deficiencies, and what they are */
  penalty?: number; deficiencies?: string[];
}

export interface LayoutAreas {
  level: number; name: string; gross_m2: number; net_m2: number; open_m2: number; walls_m2: number;
  habitable_m2: number; service_m2: number; circulation_m2: number; core_m2: number;
  required_m2: number; residual_m2: number; required_efficiency: number; circulation_ratio: number;
}
export interface PassageInfo {
  room_id: string; name: string; level: number; kind: "passage" | "lobby"; length_m: number; width_m: number; area_m2: number;
  connections: number; rooms_served: number; purpose: string; justified: number; allowed_m2: number; unjustified_m2: number;
}
export interface LayoutMetrics {
  floors: LayoutAreas[]; total: LayoutAreas;
  circulation: {
    passage_area_m2: number; passage_length_m: number; passage_ratio: number; unjustified_m2: number; unjustified_ratio: number;
    redundant_segments: number; dead_ends: number; average_depth: number; max_depth: number; segments: PassageInfo[];
  };
  proportion_quality: number; usability: number;
  entrance?: { room_type: string | null; via_lobby: boolean; lobby_area_m2: number; doors_to_stair: number | null; score: number } | null;
  deficiencies: { code: string; severity: "major" | "minor"; message: string; level: number | null }[];
  apartment: boolean;
}

export interface Candidate {
  id: string; rank: number; label: string; plan: BuildingPlan;
  validation: { valid: boolean; validator_version: string; checked_at: string; findings: Finding[] };
  vastu: VastuReport; score: CandidateScore; highlights: string[]; compromises: string[];
  /** usable-area, circulation, usability, entrance and staircase measurements; absent on plans saved before they existed */
  metrics?: LayoutMetrics | null;
  /** why this option sits where it does among the options shown */
  ranking?: string[];
  /** why the layout is as it is (door, stairs, each passage and what it serves, area), from measurements */
  trace?: string[];
}

export interface CandidateSummary {
  plan_id: string; version: number; label: string; rank: number; score: CandidateScore; valid: boolean;
  validation_counts: Partial<Record<Severity, number>>;
  vastu: { enabled: boolean; score: number | null; met: number; partly_met: number; not_met: number; total: number; gaps?: VastuGap[];
    /** the three critical anchors (vastu-planwright-priority): main entrance NE, kitchen SE, master bedroom SW */
    anchors?: AnchorSummary | null };
  highlights: string[]; compromises: string[]; family: string;
  ranking?: string[];
  /** "alternative": shown apart, a better layout that breaks more Vastu placements than the main options */
  group?: "main" | "alternative";
  layout?: { efficiency: number; circulation_ratio: number; passage_length_m: number; unjustified_m2: number; usability: number; major: number };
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
    /** changes tested after the plans were made that meet Vastu clearly better (checked in the background) */
    vastu_alternatives?: PlanAlternative[]; vastu_alternatives_pending?: boolean;
    /** "free_place": the experimental free-placement run (a follow-up of another generation, same requirements) */
    mode?: "free_place";
    /** plain-language ending of a free-placement run that found no layout ("No valid free-placement layout found ...") */
    message?: string;
    free_place?: { seconds: number; limit_seconds: number; found: number; note?: string };
    /** a narrow house of separate homes the usual search could not plan, placed freely: what was relaxed, in words */
    narrow_free?: { note: string; seconds: number; kitchen_closed: boolean };
  };
  error: null | { code: string; message: string; infeasibility?: Infeasibility; alternatives?: PlanAlternative[] };
}

/** A change to the request that was tested after a failed generation and produces plans. */
export interface PlanAlternative {
  key: string; title: string; detail: string; options: number; dropped_rooms: string[]; requirements: RequirementsInput;
  /** for a Vastu suggestion: its first plan's Vastu score and strict breaks */
  vastu_score?: number; breaks?: number;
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

export type AnchorStatus = "exact" | "compromise" | "not_met" | "infeasible" | "not_evaluated";
export type AnchorLabel = "exact_anchor_match" | "anchor_compromise" | "best_feasible" | "functional_alternative";
export interface AnchorItem {
  anchor: "main_entrance" | "kitchen" | "master_bedroom";
  label: string; target: string; actual: string | null; status: AnchorStatus; reason?: string | null;
  share_pct?: number; level?: number; inferred?: boolean;
  /** Unreachable entrance target: how good the door's position is on the frontage it must use. */
  frontage_fallback?: "frontage_preferred" | "frontage_acceptable" | "frontage_poor";
  /** Inner threshold from an entrance foyer or lobby; reported only, never the main entrance. */
  internal_threshold_zone?: string; internal_threshold_into?: string;
  /** A home's own entrance (twin homes, flats). */
  unit?: string;
  /** Facing-aware entrance rule: the door's pada on its own road side (counted from that side's own corner). */
  entrance_rule?: "facing_padas";
  side?: string | null; pada?: number | null; pada_count?: number | null; pada_counted_from?: string | null;
  pada_class?: "preferred" | "conditional" | "neutral" | "avoid" | null;
  approved_padas?: number[]; door_padas?: number[]; door_within_approved?: boolean | null; in_ne_zone?: boolean | null;
}
export interface AnchorSummary {
  label: AnchorLabel; met: number; total: number; feasible: number; ranking_active: boolean;
  items: AnchorItem[]; conflicts: string[];
}

/** AI-guided Vastu placement: a strategy names zones only (never coordinates or drawings). */
export type VastuZone = "NW" | "N" | "NE" | "W" | "C" | "E" | "SW" | "S" | "SE";
export interface LayoutStrategy {
  strategy_version: string;
  summary: string;
  entrance: { target_zone: VastuZone; side?: string | null; reason: string };
  zones: { room_type: string; room_name?: string | null; level: number; target_zone: VastuZone; secondary_zones: VastuZone[];
    avoid_zones: VastuZone[]; priority: "critical" | "high" | "medium" | "low"; reason: string }[];
  areas: { room_type: string; target_m2: number; reason: string }[];
  adjacencies: { a: string; b: string; relation: "adjacent" | "near" | "apart"; reason: string }[];
  conflicts: { code?: StrategyConflictCode | null; description: string; affected: string[]; resolution: string }[];
  alternatives: { title: string; detail: string }[];
  confidence: number;
}
export type StrategyConflictCode = "ENTRANCE_TARGET_UNREACHABLE" | "ZONE_SMALLER_THAN_ROOM" | "ROOM_GROUP_SPLIT"
  | "ADJACENCY_CONFLICT" | "AREA_CONFLICT" | "PROVIDER_NOTE";
/** What the application computed about the brief before asking the model (never the model's own geometry). */
export interface StrategyFeasibility {
  footprint_basis: "buildable" | "plot";
  footprint_m?: { width: number; depth: number };
  zone?: { width_m: number; depth_m: number; area_m2: number };
  anchors?: Record<string, { target: VastuZone; feasible: boolean; fits_inside_zone?: boolean; min_area_m2?: number; code?: string }>;
  conflicts?: { code: string; detail: string }[];
  unsupported?: string[];
}
export interface StrategyBrief {
  profile: string; profile_version?: string | null;
  entrance_reachable_zones: VastuZone[];
  feasibility?: StrategyFeasibility;
}
export interface VastuRecommendation {
  id: string; job_id: string; project_id: string | null;
  status: "proposed" | "accepted" | "rejected";
  provider: string; model: string | null; prompt_version: string | null;
  strategy: LayoutStrategy; notes: string[]; fallback: string | null;
  guided_job_id: string | null; baseline_job_id?: string | null;
  feedback: { rating?: number | null; comment?: string | null; useful?: boolean | null; reason?: string | null } | null;
  created_at: string; updated_at: string;
  /** only on the answer that created the recommendation */
  brief?: StrategyBrief;
  comparison?: StrategyComparison | null; guided_job_state?: string | null;
  baseline_job_state?: string | null; uplift?: StrategyUplift | null;
}
export interface PlanMeasures {
  valid: boolean; vastu_score: number | null; anchors_met: number | null; anchors_total: number | null;
  anchors_missed: number | null; functional: number; major_flaws: number; unjustified_circulation_m2: number | null;
  total: number;
}
/** The guided plan against the normal generation of the same brief (same profile, strength and budget). */
export interface StrategyUplift {
  plan_id: string;
  verdict: "improved" | "tied" | "mixed" | "worsened"; credited: boolean; explanation: string;
  delta: { anchors_met: number; vastu_score: number; functional: number };
  guided: PlanMeasures; baseline: PlanMeasures;
}
export interface StrategyComparison {
  plan_id: string; version: number;
  rooms: { room_type: string; room_id?: string | null; level?: number; unit?: string | null;
    recommended: VastuZone; secondary?: VastuZone[]; actual: string | string[] | null;
    target_share_pct?: number; required_share_pct?: number; measured_on?: "room" | "worktop";
    status: "followed" | "secondary" | "not_followed" | "missing"; priority: string;
    room_names: string[]; vastu_grade?: string | string[] | null }[];
  entrance: { recommended: VastuZone; actual: string | null; status: AnchorStatus; reason: string | null };
  followed: number; secondary?: number; total: number;
  by_floor?: { level: number; unit: string | null; followed: number; secondary: number; total: number }[];
  threshold_pct?: number; profile?: { id: string; version: string | null };
  adjacencies: { a: string; b: string; relation: string; status: "advisory" }[];
  vastu_score: number | null; validation_valid: boolean;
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
  | { type: "move_wall"; level: number; room_id: string; side: "north" | "south" | "east" | "west"; delta_mm: number }
  /** a door or window slid along its wall (+x on a horizontal wall, +y on a vertical one) */
  | { type: "move_opening"; level: number; opening_id: string; delta_mm: number }
  | { type: "resize_opening"; level: number; opening_id: string; width_mm: number }
  /** a door's leaf turned to open into the other room ("swing") or hinged on the other jamb ("hinge") */
  | { type: "flip_opening"; level: number; opening_id: string; what: "swing" | "hinge" }
  /** a room moved whole: its opposite walls move together and the rooms beside it adjust */
  | { type: "move_room"; level: number; room_id: string; dx_mm: number; dy_mm: number };

export type VastuFocus = "main_entrance" | "kitchen" | "master_bedroom" | "staircase" | "pooja" | "living";

/** GET / PUT /plans/{id}/design: the design document (shape in features/viewer3d/design/document.ts) and its version */
export interface DesignResponse {
  plan_id: string;
  /** 0: no design saved yet */
  design_version: number;
  /** the plan version the design was last saved against */
  plan_version: number;
  design: unknown | null;
  updated_at: string | null;
}
