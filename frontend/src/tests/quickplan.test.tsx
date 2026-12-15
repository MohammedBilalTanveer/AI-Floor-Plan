import { fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import { api } from "../lib/api";
import { emptyRequirements, matchPreset, PRESETS, restoreField } from "../lib/requirements";
import type { ParseResponse, RequirementsInput } from "../lib/types";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return {
    ...mod,
    api: { ...mod.api, capabilities: vi.fn(), parse: vi.fn(), validate: vi.fn(), createProject: vi.fn(), generate: vi.fn() },
  };
});
const mocked = vi.mocked(api);

function renderQuick() {
  return render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/new"]}>
        <Routes>
          <Route path="/new" element={<QuickPlanPage />} />
          <Route path="/jobs/:jobId" element={<p>job page</p>} />
        </Routes>
      </MemoryRouter>
    </ToastProvider>,
  );
}

const frontage = () => screen.getByLabelText("Frontage (along the road)") as HTMLInputElement;
const depth = () => screen.getByLabelText("Depth (away from the road)") as HTMLInputElement;

beforeEach(() => {
  vi.clearAllMocks();
  mocked.capabilities.mockResolvedValue({ llm: { chain: [] } } as never);
  mocked.validate.mockResolvedValue({ status: "ok", normalized: null, findings: [], questions: [], assumptions: [] });
  mocked.createProject.mockResolvedValue({ id: "p1" } as never);
  mocked.generate.mockResolvedValue({ job_id: "j1" } as never);
});

describe("Quick plan", () => {
  it("generates from six answers, using the whole plot when setbacks are unknown", async () => {
    renderQuick();
    fireEvent.change(frontage(), { target: { value: "30" } });
    fireEvent.change(depth(), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("radio", { name: "East" }));
    fireEvent.click(screen.getByRole("radio", { name: "G + 1" }));
    // a new upper floor starts with a sensible layout
    const first = screen.getByRole("radiogroup", { name: "First floor rooms" });
    expect(within(first).getByRole("radio", { name: PRESETS.upper2.label })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Ground floor rooms" })).getByRole("radio", { name: "2BHK" }));
    fireEvent.click(screen.getByRole("radio", { name: "If it fits" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));

    expect(await screen.findByText("job page")).toBeInTheDocument();
    const body = mocked.validate.mock.calls[0][0];
    expect(body.plot).toMatchObject({ width: 30, length: 40, unit: "ft", facing: "east", road_sides: ["east"] });
    expect(body.building).toMatchObject({ floors: 2, parking: true, parking_required: false });
    expect(body.floors.map((f) => f.rooms.length)).toEqual([PRESETS["2bhk"].rooms.length, PRESETS.upper2.rooms.length]);
    expect(body.confirmed_assumptions).toContain("provisional_footprint");
    expect(mocked.generate).toHaveBeenCalledWith(body, "p1", expect.any(String));
  });

  it("points at missing answers instead of calling the server", () => {
    renderQuick();
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(screen.getByText("A few answers are missing")).toBeInTheDocument();
    expect(screen.getByText("Choose the rooms for this floor")).toBeInTheDocument();
    expect(mocked.validate).not.toHaveBeenCalled();
  });

  it("shows the server's questions in plain words", async () => {
    mocked.validate.mockResolvedValue({
      status: "needs_clarification", normalized: null, findings: [], assumptions: [],
      questions: [{ id: "q1", field: "floors.1.rooms", kind: "missing", question: "Which rooms do you want on the First Floor?", options: null }],
    });
    renderQuick();
    fireEvent.change(frontage(), { target: { value: "30" } });
    fireEvent.change(depth(), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("radio", { name: "North" }));
    fireEvent.click(screen.getByRole("radio", { name: "1BHK" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(await screen.findByText("Which rooms do you want on the First Floor?")).toBeInTheDocument();
    expect(mocked.generate).not.toHaveBeenCalled();
  });
});

describe("Extract requirements", () => {
  function parsed(): ParseResponse {
    const merged: RequirementsInput = emptyRequirements();
    merged.plot = { ...merged.plot, width: 30, length: 40, unit: "ft", facing: "east", road_sides: ["east"] };
    merged.building.floors = 2;
    merged.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }, { level: 1, rooms: PRESETS.upper2.rooms }];
    for (const f of ["plot.width", "plot.length", "plot.facing", "building.floors", "floors.0.rooms", "floors.1.rooms"]) {
      merged.provenance[f] = "parsed_prompt";
    }
    return {
      provider: "rules", model: null, llm_status: "disabled", parsed: {}, merged, conflicts: [], notes: [], filled_fields: [],
      extracted_fields: ["plot.width", "plot.length", "plot.unit", "plot.facing", "building.floors", "floors.0.rooms", "floors.1.rooms"],
      overridden: [{ field: "plot.length", form_value: 50, prompt_value: 40 }],
    };
  }

  it("fills the form straight away and lets you keep a value you typed", async () => {
    mocked.parse.mockResolvedValue(parsed());
    renderQuick();
    fireEvent.change(depth(), { target: { value: "50" } });
    fireEvent.change(screen.getByLabelText("Describe your house"), { target: { value: "30x40 east facing G+1 2bhk" } });
    fireEvent.click(screen.getByRole("button", { name: /Extract requirements/ }));

    expect(await screen.findByText("Filled in the form")).toBeInTheDocument();
    expect(mocked.parse.mock.calls[0][0]).toBe("30x40 east facing G+1 2bhk");
    expect(frontage().value).toBe("30");
    expect(depth().value).toBe("40");
    expect(screen.getByRole("radio", { name: "East" })).toHaveAttribute("aria-checked", "true");
    expect(within(screen.getByRole("radiogroup", { name: "Ground floor rooms" })).getByRole("radio", { name: "2BHK" }))
      .toHaveAttribute("aria-checked", "true");
    expect(screen.getByText("30 × 40 ft")).toBeInTheDocument();

    fireEvent.click(screen.getByRole("button", { name: /Keep mine/ }));
    await waitFor(() => expect(depth().value).toBe("50"));
    expect(screen.getByRole("button", { name: /Use description/ })).toBeInTheDocument();
  });
});

describe("requirement helpers", () => {
  it("restores a typed value and recognises presets", () => {
    const req = emptyRequirements();
    const out = restoreField(req, "floors.1.rooms", [{ type: "bedroom", count: 2 }]);
    expect(out.floors.find((f) => f.level === 1)!.rooms[0]).toMatchObject({ type: "bedroom", count: 2, required: true });
    expect(out.provenance["floors.1.rooms"]).toBe("user_form");
    const faced = restoreField(req, "plot.facing", "west");
    expect(faced.plot.road_sides).toEqual(["west"]);
    expect(matchPreset(PRESETS["3bhk"].rooms)).toBe("3bhk");
    expect(matchPreset([PRESETS["3bhk"].rooms[0]])).toBeNull();
  });

  it("lets a twin house's two homes have different rooms, sent as two programs", async () => {
    renderQuick();
    fireEvent.change(frontage(), { target: { value: "50" } });
    fireEvent.change(depth(), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("radio", { name: "North" }));
    fireEvent.change(screen.getByLabelText("Type of house"), { target: { value: "twin" } });
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Ground floor rooms" })).getByRole("radio", { name: "2BHK" }));
    fireEvent.click(screen.getByRole("radio", { name: "Different rooms for each home" }));
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Home B · Ground floor rooms" })).getByRole("radio", { name: "1BHK" }));
    expect(screen.getByRole("radiogroup", { name: "Home A · Ground floor rooms" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "No" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(await screen.findByText("job page")).toBeInTheDocument();
    const body: RequirementsInput = mocked.validate.mock.calls[0][0];
    expect(body.units?.map((x) => x.id)).toEqual(["a", "b"]);
    expect(matchPreset(body.units![0].floors[0].rooms)).toBe("2bhk");
    expect(matchPreset(body.units![1].floors[0].rooms)).toBe("1bhk");
    expect(body.units![0].floors).toEqual(body.floors);
  });

  it("sends no separate homes when both are the same, or the house is not a twin", async () => {
    renderQuick();
    fireEvent.change(frontage(), { target: { value: "50" } });
    fireEvent.change(depth(), { target: { value: "40" } });
    fireEvent.click(screen.getByRole("radio", { name: "North" }));
    fireEvent.change(screen.getByLabelText("Type of house"), { target: { value: "twin" } });
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Ground floor rooms" })).getByRole("radio", { name: "2BHK" }));
    fireEvent.click(screen.getByRole("radio", { name: "Different rooms for each home" }));
    fireEvent.click(screen.getByRole("radio", { name: "Same rooms in both homes" }));
    fireEvent.click(screen.getByRole("radio", { name: "No" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(await screen.findByText("job page")).toBeInTheDocument();
    expect(mocked.validate.mock.calls[0][0].units).toBeUndefined();
  });

  it("gives each separate flat its own card, copies the flat below only when asked, and keeps floors you take away", async () => {
    renderQuick();
    fireEvent.change(frontage(), { target: { value: "30" } });
    fireEvent.change(depth(), { target: { value: "50" } });
    fireEvent.click(screen.getByRole("radio", { name: "North" }));
    fireEvent.change(screen.getByLabelText("Type of house"), { target: { value: "flats_per_floor" } });
    fireEvent.click(screen.getByRole("radio", { name: "G + 2" }));
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Ground floor flat rooms" })).getByRole("radio", { name: "2BHK" }));
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "First floor flat rooms" })).getByRole("radio", { name: "1BHK" }));
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Second floor flat rooms" })).getByRole("radio", { name: "3BHK" }));
    // fewer floors, then more again: the second floor's flat comes back as it was
    fireEvent.click(screen.getByRole("radio", { name: "G + 1" }));
    expect(screen.queryByRole("radiogroup", { name: "Second floor flat rooms" })).toBeNull();
    fireEvent.click(screen.getByRole("radio", { name: "G + 2" }));
    expect(within(screen.getByRole("radiogroup", { name: "Second floor flat rooms" })).getByRole("radio", { name: "3BHK" }))
      .toHaveAttribute("aria-checked", "true");
    // the first floor copies the ground floor only on request, and says so
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "First floor flat rooms" })).getByRole("radio", { name: "Same as ground floor" }));
    fireEvent.click(screen.getByRole("radio", { name: "No" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(await screen.findByText("job page")).toBeInTheDocument();
    const body: RequirementsInput = mocked.validate.mock.calls[0][0];
    expect(body.floors.map((f) => [f.level, matchPreset(f.rooms), f.same_as ?? null])).toEqual([
      [0, "2bhk", null], [1, "2bhk", 0], [2, "3bhk", null]]);
  });
});
