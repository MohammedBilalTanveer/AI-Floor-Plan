import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import { api } from "../lib/api";
import { apartmentCore, applyHouseType, roomFloors } from "../lib/houseTypes";
import { emptyRequirements, loadDraft, PRESETS, saveDraft } from "../lib/requirements";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, capabilities: vi.fn(), validate: vi.fn(), createProject: vi.fn(), generate: vi.fn() } };
});

beforeEach(() => {
  vi.clearAllMocks();
  vi.mocked(api.capabilities).mockResolvedValue({ llm: { chain: [] } } as never);
  vi.mocked(api.validate).mockResolvedValue({ status: "ok", normalized: null, findings: [], questions: [], assumptions: [] });
  vi.mocked(api.createProject).mockResolvedValue({ id: "p1" } as never);
  vi.mocked(api.generate).mockResolvedValue({ job_id: "j1" } as never);
  const d = emptyRequirements();
  d.plot = { ...d.plot, width: 60, length: 80, unit: "ft", facing: "east", road_sides: ["east"] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  saveDraft(d);
});

function renderQuick() {
  return render(<ToastProvider><MemoryRouter><QuickPlanPage /></MemoryRouter></ToastProvider>);
}

describe("apartment buildings on the Quick plan", () => {
  it("asks for floors, flats per floor and one flat's rooms, and sends the stilt floor and that flat", async () => {
    renderQuick();
    fireEvent.change(screen.getByRole("combobox", { name: "Type of house" }), { target: { value: "apartment" } });
    expect(loadDraft()!.building).toMatchObject({ house_type: "apartment", floors: 5, units_per_floor: 4 });
    expect(screen.getByText(/4 flats on each of the 4 floors above the stilt parking \(16 flats\)/)).toBeInTheDocument();
    expect(screen.getByText(/1 lift and 1 staircase/)).toBeInTheDocument();
    expect(screen.queryByRole("switch", { name: "Basement" })).not.toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "Car parking" })).not.toBeInTheDocument();

    fireEvent.click(within(screen.getByRole("radiogroup", { name: "Flats on each floor" })).getByRole("radio", { name: "6" }));
    fireEvent.change(screen.getByLabelText("Floors of flats"), { target: { value: "9" } });
    expect(loadDraft()!.building).toMatchObject({ floors: 10, units_per_floor: 6 });
    expect(screen.getByText(/2 lifts and 2 staircases \(one is the fire escape\)/)).toBeInTheDocument();

    // the stilt floor has nothing to choose; the flat row starts as 2BHK
    expect(screen.getByText("Ground floor · parking")).toBeInTheDocument();
    const flat = screen.getByRole("radiogroup", { name: "Each flat rooms" });
    expect(within(flat).queryByRole("radio", { name: "1 bedroom + lounge" })).not.toBeInTheDocument();
    fireEvent.click(within(flat).getByRole("radio", { name: "3BHK" }));

    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    await vi.waitFor(() => expect(api.validate).toHaveBeenCalled());
    const body = vi.mocked(api.validate).mock.calls[0][0];
    expect(body.floors.map((f) => [f.level, f.rooms.length])).toEqual([[0, 0], [1, PRESETS["3bhk"].rooms.length]]);
  });

  it("goes back within a house's floors when the type changes back", () => {
    const d = emptyRequirements();
    d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
    applyHouseType(d, "apartment");
    d.building.floors = 20;
    applyHouseType(d, "independent");
    expect(d.building).toMatchObject({ house_type: "independent", floors: 6, units_per_floor: null });
  });
});

describe("apartment helpers", () => {
  it("plans every flat from one flat's rooms, wherever they were described", () => {
    const d = emptyRequirements();
    d.building.house_type = "apartment";
    d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
    expect(roomFloors(d)).toEqual([{ level: 0, rooms: [] }, { level: 1, rooms: PRESETS["2bhk"].rooms }]);
  });

  it("sizes the core like the planner: a fire stair above 15 m, lifts from G+4", () => {
    expect(apartmentCore(4, 4, null)).toEqual({ lifts: 0, stairs: 1 });
    expect(apartmentCore(4, 4, true)).toEqual({ lifts: 1, stairs: 1 });
    expect(apartmentCore(5, 4, false)).toEqual({ lifts: 1, stairs: 1 });
    expect(apartmentCore(10, 6, null)).toEqual({ lifts: 2, stairs: 2 });
    expect(apartmentCore(31, 4, null)).toEqual({ lifts: 3, stairs: 2 });
  });
});
