import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import { api } from "../lib/api";
import { emptyRequirements, floorName, loadDraft, PRESETS, saveDraft, syncFloors } from "../lib/requirements";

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
  d.plot = { ...d.plot, width: 30, length: 50, unit: "ft", facing: "east", road_sides: ["east"] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  saveDraft(d);
});

function renderQuick() {
  return render(<ToastProvider><MemoryRouter><QuickPlanPage /></MemoryRouter></ToastProvider>);
}

describe("stilt, twin and basement on the Quick plan", () => {
  it("a stilt house has a parking ground floor with nothing to choose, and can be generated", async () => {
    renderQuick();
    fireEvent.change(screen.getByRole("combobox", { name: "Type of house" }), { target: { value: "stilt" } });
    expect(loadDraft()!.building).toMatchObject({ house_type: "stilt", floors: 2 });
    expect(screen.getByText("Ground floor · parking")).toBeInTheDocument();
    expect(screen.queryByRole("radiogroup", { name: "Ground floor rooms" })).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByRole("radiogroup", { name: "First floor rooms" })).getByRole("radio", { name: "2BHK" }));
    fireEvent.click(screen.getByRole("button", { name: /Generate plans/ }));
    expect(await screen.findByText("Ground floor · parking")).toBeInTheDocument();
    await vi.waitFor(() => expect(api.validate).toHaveBeenCalled());
  });

  it("a twin house says the rooms are for one home", () => {
    renderQuick();
    fireEvent.change(screen.getByRole("combobox", { name: "Type of house" }), { target: { value: "twin" } });
    expect(screen.getByText(/The rooms below are for one home/)).toBeInTheDocument();
  });

  it("a basement adds its own row with basement layouts, and goes away when turned off", () => {
    renderQuick();
    fireEvent.click(screen.getByRole("switch", { name: "Basement" }));
    const draft = loadDraft()!;
    expect(draft.building.basement).toBe(true);
    expect(draft.floors.find((f) => f.level === -1)!.rooms).toEqual(PRESETS.base_store.rooms);
    const row = screen.getByRole("radiogroup", { name: "Basement rooms" });
    fireEvent.click(within(row).getByRole("radio", { name: PRESETS.base_theatre.label }));
    expect(loadDraft()!.floors.find((f) => f.level === -1)!.rooms).toHaveLength(3);
    fireEvent.click(screen.getByRole("switch", { name: "Basement" }));
    expect(loadDraft()!.floors.some((f) => f.level < 0)).toBe(false);
  });

  it("keeps the basement when the floor count changes", () => {
    const floors = syncFloors([{ level: -1, rooms: [] }, { level: 0, rooms: [] }], 3);
    expect(floors.map((f) => f.level)).toEqual([-1, 0, 1, 2]);
    expect(floorName(-1)).toBe("Basement");
  });
});

describe("builder floors and double height on the Quick plan", () => {
  it("builder floors need at least two floors and explain the common lobby", () => {
    renderQuick();
    fireEvent.change(screen.getByRole("combobox", { name: "Type of house" }), { target: { value: "flats_per_floor" } });
    expect(loadDraft()!.building).toMatchObject({ house_type: "flats_per_floor", floors: 2 });
    expect(screen.getByText(/front door off a common lobby/)).toBeInTheDocument();
  });

  it("offers a double-height living room when there is a floor above", () => {
    renderQuick();
    expect(screen.queryByLabelText(/Double-height living room/)).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "G + 1" }));
    fireEvent.click(screen.getByLabelText(/Double-height living room/));
    expect(loadDraft()!.floors[0].rooms.find((r) => r.type === "living")!.double_height).toBe(true);
    expect(screen.getByText(/Living room \(double height\)/)).toBeInTheDocument();
  });
});

describe("open kitchen on the Quick plan", () => {
  it("offers an open kitchen on a floor with a kitchen and a living room, and says so in the room list", () => {
    renderQuick();
    fireEvent.click(screen.getByLabelText(/Open kitchen \(a counter in the living room/));
    const kitchen = loadDraft()!.floors[0].rooms.find((r) => r.type === "kitchen")!;
    expect(kitchen.open_kitchen).toBe(true);
    expect(screen.getByText(/Kitchen \(open kitchen\)/)).toBeInTheDocument();
  });
});
