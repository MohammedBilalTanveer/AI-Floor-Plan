import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ScorePanel } from "../components/validation/Panels";
import type { CandidateScore, LayoutAreas, LayoutMetrics } from "../lib/types";

const areas: LayoutAreas = {
  level: -99, name: "All floors", gross_m2: 120, net_m2: 90, open_m2: 10, walls_m2: 20, habitable_m2: 55, service_m2: 17,
  circulation_m2: 11, core_m2: 7, required_m2: 72, residual_m2: 4, required_efficiency: 0.8, circulation_ratio: 0.122,
};

const metrics: LayoutMetrics = {
  floors: [areas], total: areas, proportion_quality: 70, usability: 88, apartment: false, entrance: null,
  circulation: {
    passage_area_m2: 9, passage_length_m: 9, passage_ratio: 0.1, unjustified_m2: 2.1, unjustified_ratio: 0.02, redundant_segments: 1,
    dead_ends: 0, average_depth: 2, max_depth: 3,
    segments: [
      { room_id: "a", name: "Passage", level: 1, kind: "passage", length_m: 6.2, width_m: 1, area_m2: 6.2, connections: 4, rooms_served: 1,
        purpose: "single destination", justified: 0.25, allowed_m2: 2.8, unjustified_m2: 4.9 },
      { room_id: "b", name: "Lobby", level: 0, kind: "lobby", length_m: 2, width_m: 1.5, area_m2: 3, connections: 2, rooms_served: 2,
        purpose: "entrance", justified: 0.7, allowed_m2: 5, unjustified_m2: 0.3 },
    ],
  },
  deficiencies: [{ code: "PASSAGE_SERVES_ONE_ROOM", severity: "major", message: "Passage (6.2 m²) serves a single room.", level: 1 }],
};

const score: CandidateScore = {
  total: 71, functional: 79, preference: 55, penalty: 8, deficiencies: ["Passage (6.2 m²) serves a single room."],
  components: [{ key: "circulation", label: "Circulation efficiency", score: 80, weight: 0.15, explanation: "Short routes." }],
};

describe("score panel", () => {
  it("shows the stages, why the option ranks where it does, where the area goes and the passages that take too much", () => {
    render(<ScorePanel score={score} metrics={metrics}
      ranking={["Highest overall score of the options shown (71/100).", "Ahead of Option B mainly on circulation efficiency (+9)."]} />);
    expect(screen.getByText(/Functional quality 79\/100 · preferences \(Vastu\) 55\/100 · −8 for Passage/)).toBeInTheDocument();
    expect(screen.getByText("Why this layout")).toBeInTheDocument();
    expect(screen.getByText(/Highest overall score/)).toBeInTheDocument();
    expect(screen.getByText(/80% of the usable area is in the rooms asked for/)).toBeInTheDocument();
    expect(screen.getByRole("img", { name: /Rooms you asked for 72 square metres/ })).toBeInTheDocument();
    // only the passage that takes noticeably more than it needs is listed, with what it serves and why
    expect(screen.getByText(/Passage · 6\.2 × 1\.0 m · serves 1 room \(single destination\) — 4\.9 m² more than it needs/)).toBeInTheDocument();
    expect(screen.queryByText(/Lobby · 2\.0/)).not.toBeInTheDocument();
    expect(screen.getByText(/Major: Passage \(6\.2 m²\) serves a single room\./)).toBeInTheDocument();
    expect(screen.getByText("Circulation efficiency")).toBeInTheDocument();
  });

  it("still renders a plan saved before the measurements existed", () => {
    render(<ScorePanel score={{ total: 64, components: score.components }} />);
    expect(screen.getByText("Preference score")).toBeInTheDocument();
    expect(screen.queryByText("Why this layout")).not.toBeInTheDocument();
    expect(screen.queryByText(/Functional quality/)).not.toBeInTheDocument();
  });
});
