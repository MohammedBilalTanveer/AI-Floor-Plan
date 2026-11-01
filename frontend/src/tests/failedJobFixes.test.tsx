import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { GenerationStatusPage } from "../features/generation/GenerationStatusPage";
import { api } from "../lib/api";
import { emptyRequirements, loadDraft } from "../lib/requirements";
import type { Job } from "../lib/types";

const fixed = { ...emptyRequirements(), project_name: "Twin with one kitchen" };

const failed: Job = {
  id: "j1", project_id: "p1", state: "failed", created_at: "", updated_at: "", result: null,
  stages: [{ name: "generating_candidates", status: "done", seconds: 9 }],
  error: {
    code: "NO_FEASIBLE_LAYOUT", message: "No layout satisfied every hard constraint.",
    infeasibility: {
      code: "NO_FEASIBLE_LAYOUT", message: "No layout satisfied every hard constraint for this plot and room program.",
      footprint: { width_mm: 7620, depth_mm: 11582, area_m2: 88.3 }, per_floor: [],
      suggestions: ["The lift stands behind the staircase as one block about 2 m wide and 5.3 m deep."],
    },
    alternatives: [
      { key: "one_kitchen", title: "One kitchen, on the Ground Floor", detail: "Leaves out the kitchen on the First Floor and Second Floor.",
        options: 2, dropped_rooms: ["Car Parking (Ground Floor) was optional and did not fit"], requirements: fixed },
      { key: "no_lift", title: "No lift", detail: "The staircase only.", options: 2, dropped_rooms: [], requirements: emptyRequirements() },
    ],
  },
};

vi.mock("../lib/useJob", () => ({ useJob: () => ({ job: failed, error: null, terminal: true }) }));
vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, generate: vi.fn(), cancelJob: vi.fn() } };
});

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.generate).mockResolvedValue({ job_id: "j2", state: "queued" });
});

describe("a failed generation", () => {
  it("offers the tested changes that work, and one click generates with the change", async () => {
    render(
      <MemoryRouter initialEntries={["/jobs/j1"]}>
        <Routes>
          <Route path="/jobs/j1" element={<GenerationStatusPage />} />
          <Route path="/jobs/j2" element={<p>new job page</p>} />
        </Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Changes that would work")).toBeInTheDocument();
    expect(screen.getByText("One kitchen, on the Ground Floor")).toBeInTheDocument();
    expect(screen.getAllByText("2 plan options found")).toHaveLength(2);
    expect(screen.getByText(/Car Parking \(Ground Floor\) was optional/)).toBeInTheDocument();
    expect(screen.getByText(/The lift stands behind the staircase/)).toBeInTheDocument(); // the report is still there

    fireEvent.click(screen.getAllByRole("button", { name: /Generate with this change/ })[0]);
    await waitFor(() => expect(screen.getByText("new job page")).toBeInTheDocument());
    expect(api.generate).toHaveBeenCalledWith(fixed, "p1", expect.any(String));
    expect(loadDraft()?.project_name).toBe("Twin with one kitchen"); // the form now holds the changed request
  });
});
