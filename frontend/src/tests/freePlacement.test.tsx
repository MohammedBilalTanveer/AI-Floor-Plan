import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ComparePage } from "../features/generation/ComparePage";
import { GenerationStatusPage } from "../features/generation/GenerationStatusPage";
import { api, ApiError } from "../lib/api";
import type { CandidateSummary, Job } from "../lib/types";

function cand(over: Partial<CandidateSummary> = {}): CandidateSummary {
  return {
    plan_id: "p1", version: 1, label: "Option A", rank: 1, valid: true, validation_counts: {}, highlights: [], compromises: [],
    family: "front-band", group: "main",
    score: { total: 88, components: [] },
    vastu: { enabled: true, score: 90, met: 8, partly_met: 1, not_met: 0, total: 9, gaps: [] },
    floors: [{ level: 0, name: "Ground Floor", rooms: [] }],
    ...over,
  } as unknown as CandidateSummary;
}

function job(over: Partial<Job> & { result: Job["result"] }): Job {
  return { id: "j1", project_id: "proj", state: "completed", created_at: "", updated_at: "", stages: [], error: null, ...over };
}

let current: Job;
vi.mock("../lib/useJob", () => ({ useJob: () => ({ job: current, error: null, terminal: current.state !== "generating_candidates" }) }));
vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, freePlacement: vi.fn(), cancelJob: vi.fn() } };
});

function renderStatus() {
  render(
    <MemoryRouter initialEntries={["/jobs/j1"]}>
      <Routes>
        <Route path="/jobs/j1" element={<GenerationStatusPage />} />
        <Route path="/jobs/j2" element={<p>follow-up job page</p>} />
        <Route path="/jobs/j1/compare" element={<ComparePage />} />
      </Routes>
    </MemoryRouter>,
  );
}

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.freePlacement).mockResolvedValue({ job_id: "j2", state: "queued" });
});

describe("the free-placement button", () => {
  it("is offered under the options of an ordinary generation and starts a follow-up job", async () => {
    current = job({ result: { candidates: [cand()] } });
    renderStatus();
    expect(screen.getByRole("heading", { name: "1 plan that fits" })).toBeInTheDocument();
    expect(screen.queryByText("Free placement (experimental)", { selector: "span" })).toBeNull(); // no badge on a normal plan
    const button = screen.getByRole("button", { name: "Explore free-placement layouts (experimental)" });
    expect(button).toHaveAttribute("title", expect.stringContaining("not claimed to be better"));
    fireEvent.click(button);
    await waitFor(() => expect(screen.getByText("follow-up job page")).toBeInTheDocument());
    expect(api.freePlacement).toHaveBeenCalledWith("j1", expect.any(String));
  });

  it("says in words when the server refuses a second run", async () => {
    current = job({ result: { candidates: [cand()] } });
    vi.mocked(api.freePlacement).mockRejectedValue(new ApiError("RATE_LIMITED", "A free-placement run is already in progress for you.", 429));
    renderStatus();
    fireEvent.click(screen.getByRole("button", { name: /Explore free-placement layouts/ }));
    expect(await screen.findByText("A free-placement run is already in progress for you.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Explore free-placement layouts/ })).not.toBeDisabled();
  });
});

describe("a free-placement job", () => {
  const free = cand({ plan_id: "pf", label: "Option A", family: "free-place" });

  it("marks every option with the experimental badge and offers no second button", () => {
    current = job({ result: { mode: "free_place", candidates: [free], free_place: { seconds: 21, limit_seconds: 30, found: 1, note: "Experimental: graded like every plan." } } });
    renderStatus();
    expect(screen.getByRole("heading", { name: "1 free-placement layout" })).toBeInTheDocument();
    expect(screen.getAllByText("Free placement (experimental)").length).toBeGreaterThanOrEqual(2); // notice title + card badge
    expect(screen.getByText(/Experimental: graded like every plan/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Explore free-placement layouts/ })).toBeNull();
  });

  it("ends with a plain message, not an error, when no layout was found", () => {
    current = job({ result: { mode: "free_place", candidates: [], message: "No valid free-placement layout found for this brief.", free_place: { seconds: 12, limit_seconds: 30, found: 0 } } });
    renderStatus();
    expect(screen.getByText("No valid free-placement layout found for this brief.")).toBeInTheDocument();
    expect(screen.queryByText(/went wrong/i)).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("badges the option in the compare view too", () => {
    current = job({ result: { mode: "free_place", candidates: [free] } });
    render(
      <MemoryRouter initialEntries={["/jobs/j1/compare"]}>
        <Routes><Route path="/jobs/:jobId/compare" element={<ComparePage />} /></Routes>
      </MemoryRouter>,
    );
    expect(screen.getByText("Free placement (experimental)")).toBeInTheDocument();
  });
});

describe("a narrow house the usual search could not plan", () => {
  it("says what was relaxed above the options, and keeps the free-placement button", () => {
    current = job({ result: {
      candidates: [cand({ plan_id: "pn", family: "free-place", compromises: ["Placed freely: stairs beside a narrow passage, rooms at code-minimum sizes"] })],
      narrow_free: { note: "Placed freely, because the usual layout patterns find no arrangement on this narrow plot.", seconds: 20, kitchen_closed: false },
    } });
    renderStatus();
    expect(screen.getByText("Placed freely on this narrow plot")).toBeInTheDocument();
    expect(screen.getByText(/usual layout patterns find no arrangement/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Explore free-placement layouts/ })).toBeInTheDocument();
  });

  it("shows nothing of the kind for an ordinary generation", () => {
    current = job({ result: { candidates: [cand()] } });
    renderStatus();
    expect(screen.queryByText("Placed freely on this narrow plot")).toBeNull();
  });
});
