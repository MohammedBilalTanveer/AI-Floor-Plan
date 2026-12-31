import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { AiVastuGuidedPanel, AnchorStrip, StrategyComparisonPanel } from "../features/generation/AiVastuGuided";
import { api } from "../lib/api";
import type { AnchorSummary, VastuRecommendation } from "../lib/types";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, vastuRecommend: vi.fn(), vastuGuided: vi.fn(), vastuReject: vi.fn(),
    vastuRecommendation: vi.fn(), vastuFeedback: vi.fn(), vastuBaseline: vi.fn() } };
});

const REC: VastuRecommendation = {
  id: "r1", job_id: "j1", project_id: null, status: "proposed", provider: "rules", model: null, prompt_version: "v",
  strategy: {
    strategy_version: "1.0", summary: "Anchors first.", confidence: 0.7,
    entrance: { target_zone: "NE", reason: "Critical anchor." },
    zones: [{ room_type: "kitchen", level: 0, target_zone: "SE", secondary_zones: ["NW"], avoid_zones: [], priority: "critical", reason: "" },
      { room_type: "bedroom", level: 0, target_zone: "W", secondary_zones: [], avoid_zones: [], priority: "medium", reason: "" }],
    areas: [], adjacencies: [], alternatives: [],
    conflicts: [{ description: "The road does not reach the north-east.", affected: ["main_entrance"], resolution: "Best reachable zone." }],
  },
  notes: [], fallback: "openai: not configured", guided_job_id: null, feedback: null, created_at: "", updated_at: "",
};

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.vastuRecommend).mockResolvedValue(REC);
  vi.mocked(api.vastuGuided).mockResolvedValue({ job_id: "j2", state: "queued", recommendation_id: "r1" });
});

function renderPanel() {
  render(
    <MemoryRouter initialEntries={["/jobs/j1"]}>
      <Routes>
        <Route path="/jobs/j1" element={<AiVastuGuidedPanel jobId="j1" />} />
        <Route path="/jobs/j2" element={<p>guided job page</p>} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("AI-guided Vastu placement", () => {
  it("recommends, shows review cards and conflicts, and starts a guided job only on accept", async () => {
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Recommend a Vastu strategy" }));
    expect(await screen.findByText("Kitchen → South-east")).toBeInTheDocument();
    expect(screen.getByText("Main entrance → North-east")).toBeInTheDocument();
    expect(screen.getByText(/does not reach the north-east/)).toBeInTheDocument();
    expect(screen.getByText(/The AI model was not used/)).toBeInTheDocument();
    expect(api.vastuGuided).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole("button", { name: "Accept and generate" }));
    await waitFor(() => expect(screen.getByText("guided job page")).toBeInTheDocument());
    expect(api.vastuGuided).toHaveBeenCalledWith("j1", "r1", expect.any(String));
  });

  it("dismissing never generates", async () => {
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Recommend a Vastu strategy" }));
    fireEvent.click(await screen.findByRole("button", { name: /Dismiss/ }));
    expect(api.vastuReject).toHaveBeenCalledWith("r1");
    expect(api.vastuGuided).not.toHaveBeenCalled();
  });

  it("shows each anchor's target, actual zone and status", () => {
    const a: AnchorSummary = {
      label: "best_feasible", met: 2, total: 3, feasible: 2, ranking_active: true, conflicts: ["West-facing plot."],
      items: [
        { anchor: "main_entrance", label: "Main entrance", target: "NE", actual: "NW", status: "infeasible" },
        { anchor: "kitchen", label: "Kitchen", target: "SE", actual: "SE", status: "exact", share_pct: 90 },
        { anchor: "master_bedroom", label: "Master Bedroom", target: "SW", actual: "SW", status: "exact", inferred: true },
      ],
    };
    render(<AnchorStrip anchors={a} />);
    expect(screen.getByText(/Best feasible layout · 2 of 3 exact/)).toBeInTheDocument();
    expect(screen.getByText(/Main entrance: North-east → North-west \(not reachable\)/)).toBeInTheDocument();
    expect(screen.getByText(/Kitchen: South-east \(exact\)/)).toBeInTheDocument();
    expect(screen.getByText(/inferred/)).toBeInTheDocument();
  });

  it("shows a south-road entrance's frontage grade, its inner threshold and each home's own entrance", () => {
    const a: AnchorSummary = {
      label: "best_feasible", met: 2, total: 4, feasible: 3, ranking_active: true, conflicts: [],
      items: [
        { anchor: "main_entrance", label: "Home A entrance", target: "NE", actual: "S", status: "infeasible", unit: "A",
          frontage_fallback: "frontage_preferred", internal_threshold_zone: "C", internal_threshold_into: "Dining" },
        { anchor: "main_entrance", label: "Home B entrance", target: "NE", actual: "S", status: "infeasible", unit: "B",
          frontage_fallback: "frontage_poor" },
        { anchor: "kitchen", label: "Kitchen", target: "SE", actual: "SE", status: "exact" },
      ],
    };
    render(<AnchorStrip anchors={a} />);
    expect(screen.getByText(/Home A entrance: North-east → South \(not reachable\) · best road-side position \(good pada\)/)).toBeInTheDocument();
    expect(screen.getByText(/Home B entrance: .* road-side position in an avoided zone/)).toBeInTheDocument();
    expect(screen.getByText(/Home A entrance: inner threshold into Dining in the Centre\. .*not the main entrance/)).toBeInTheDocument();
  });

  it("shows a facing-aware entrance by its side's approved padas, not the north-east", () => {
    const a: AnchorSummary = {
      label: "exact_anchor_match", met: 3, total: 3, feasible: 3, ranking_active: true, conflicts: [],
      items: [
        { anchor: "main_entrance", label: "Main entrance", target: "S4", actual: "S", status: "exact",
          entrance_rule: "facing_padas", side: "south", pada: 4, pada_count: 9, pada_counted_from: "SE",
          pada_class: "preferred", approved_padas: [4], door_padas: [4], door_within_approved: true, in_ne_zone: false },
        { anchor: "main_entrance", label: "Home B entrance", target: "W3,4,5,6", actual: "SW", status: "compromise", unit: "B",
          entrance_rule: "facing_padas", side: "west", pada: 2, pada_count: 9, pada_counted_from: "NW",
          pada_class: "conditional", approved_padas: [3, 4, 5, 6] },
      ],
    };
    render(<AnchorStrip anchors={a} />);
    expect(screen.getByText(/Main entrance: South side, pada 4 of 9 from South-east → pada 4 \(approved pada\) \(exact\)/)).toBeInTheDocument();
    expect(screen.getByText(/Home B entrance: West side, padas 3, 4, 5, 6 of 9 from North-west → pada 2 \(conditional pada\) \(compromise\)/)).toBeInTheDocument();
    expect(screen.queryByText(/North-east/)).not.toBeInTheDocument();
  });

  it("compares recommended against actual and takes a rating", async () => {
    vi.mocked(api.vastuRecommendation).mockResolvedValue({
      ...REC, status: "accepted", guided_job_id: "j2", guided_job_state: "completed",
      comparison: {
        plan_id: "p", version: 1, followed: 1, total: 2, vastu_score: 88, validation_valid: true, adjacencies: [],
        entrance: { recommended: "NE", actual: "NE", status: "exact", reason: null },
        rooms: [
          { room_type: "kitchen", recommended: "SE", actual: "SE", status: "followed", priority: "critical", room_names: ["Kitchen"], target_share_pct: 92 },
          { room_type: "bedroom", recommended: "W", actual: "NW", status: "not_followed", priority: "medium", room_names: ["Bedroom 2"] },
        ],
      },
    });
    render(<StrategyComparisonPanel recId="r1" ready />);
    expect(await screen.findByText(/1 of 2 room placements in the recommended zone/)).toBeInTheDocument();
    expect(screen.getByText("not followed")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "4" }));
    expect(api.vastuFeedback).toHaveBeenCalledWith("r1", 4);
  });

  it("labels each anchor with what the application found feasible, and conflicts by kind, before planning", async () => {
    vi.mocked(api.vastuRecommend).mockResolvedValue({
      ...REC,
      strategy: { ...REC.strategy, conflicts: [{ code: "ENTRANCE_TARGET_UNREACHABLE", description: "No road reaches the north-east.",
        affected: ["main_entrance"], resolution: "Best reachable zone." }] },
      brief: { profile: "vastu-planwright-priority", profile_version: "1.1.0", entrance_reachable_zones: ["NW", "W", "SW"],
        feasibility: { footprint_basis: "buildable", anchors: {
          main_entrance: { target: "NE", feasible: false },
          kitchen: { target: "SE", feasible: true, fits_inside_zone: false } } } },
    });
    renderPanel();
    fireEvent.click(screen.getByRole("button", { name: "Recommend a Vastu strategy" }));
    expect(await screen.findByText("not reachable from the road")).toBeInTheDocument();
    expect(screen.getByText(/zone smaller than the room/)).toBeInTheDocument();
    expect(screen.getByText(/Entrance not reachable:/)).toBeInTheDocument();
    expect(screen.getByText(/Profile vastu-planwright-priority v1.1.0/)).toBeInTheDocument();
    expect(screen.getByText(/Exact target South-east; second choice North-west/)).toBeInTheDocument();
  });

  it("shows each floor's rooms apart and compares with the normal generation on request", async () => {
    const accepted: VastuRecommendation = {
      ...REC, status: "accepted", guided_job_id: "j2", guided_job_state: "completed",
      comparison: {
        plan_id: "p", version: 1, followed: 1, total: 2, vastu_score: 88, validation_valid: true, adjacencies: [], threshold_pct: 50,
        entrance: { recommended: "NE", actual: "NE", status: "exact", reason: null },
        by_floor: [{ level: 0, unit: null, followed: 1, secondary: 0, total: 1 }, { level: 1, unit: null, followed: 0, secondary: 0, total: 1 }],
        rooms: [
          { room_type: "kitchen", room_id: "f0_kit1", level: 0, recommended: "SE", actual: "SE", status: "followed", priority: "critical",
            room_names: ["Kitchen"], target_share_pct: 92, required_share_pct: 50 },
          { room_type: "bedroom", room_id: "f1_bed1", level: 1, recommended: "W", actual: "NW", status: "not_followed", priority: "medium",
            room_names: ["Bedroom 2"], target_share_pct: 20, required_share_pct: 50 },
        ],
      },
    };
    vi.mocked(api.vastuRecommendation).mockResolvedValueOnce(accepted).mockResolvedValue({
      ...accepted, baseline_job_id: "j3", baseline_job_state: "completed",
      uplift: { plan_id: "q", verdict: "tied", credited: false, explanation: "practically the same result",
        delta: { anchors_met: 0, vastu_score: 0.4, functional: -0.2 },
        guided: { valid: true, vastu_score: 88, anchors_met: 3, anchors_total: 3, anchors_missed: 0, functional: 80, major_flaws: 0, unjustified_circulation_m2: 0, total: 85 },
        baseline: { valid: true, vastu_score: 87.6, anchors_met: 3, anchors_total: 3, anchors_missed: 0, functional: 80.2, major_flaws: 0, unjustified_circulation_m2: 0, total: 85 } },
    });
    vi.mocked(api.vastuBaseline).mockResolvedValue({ job_id: "j3", recommendation_id: "r1" });
    render(<StrategyComparisonPanel recId="r1" ready />);
    expect(await screen.findByText("Ground: 1 of 1 followed")).toBeInTheDocument();
    expect(screen.getByText("Floor 1: 0 of 1 followed")).toBeInTheDocument();
    expect(screen.getByText(/at least 50% of it there/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Compare with normal generation" }));
    expect(await screen.findByText("No difference")).toBeInTheDocument();
    expect(api.vastuBaseline).toHaveBeenCalledWith("r1", expect.any(String));
    expect(screen.getByText(/only the strategy differs/)).toBeInTheDocument();
  });
});
