import { fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import { api } from "../lib/api";
import { HOUSE_TYPES, notBuiltYet, typeForFloors } from "../lib/houseTypes";
import { emptyRequirements, PRESETS, saveDraft } from "../lib/requirements";
import type { RequirementsInput } from "../lib/types";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, capabilities: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(api.capabilities).mockResolvedValue({ llm: { chain: [] } } as never);
});

function draft(change: (d: RequirementsInput) => void): RequirementsInput {
  const d = emptyRequirements();
  d.plot = { ...d.plot, width: 30, length: 40, unit: "ft", facing: "east", road_sides: ["east"] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  change(d);
  return d;
}

function apply(req: RequirementsInput, id: string): RequirementsInput {
  const out = structuredClone(req);
  notBuiltYet(req).find((i) => i.id === id)!.fix!.apply(out);
  return out;
}

describe("house types not built yet", () => {
  it("lists nothing for the houses planned today", () => {
    expect(notBuiltYet(draft(() => {}))).toEqual([]);
    expect(notBuiltYet(draft((d) => { d.building.house_type = "duplex"; d.building.floors = 2; }))).toEqual([]);
  });

  it("offers a one-click way to plan without each missing feature", () => {
    // stilt, twin and basement are planned now
    expect(notBuiltYet(draft((d) => { d.building.house_type = "stilt"; d.floors[0].use = "parking"; }))).toEqual([]);
    expect(notBuiltYet(draft((d) => { d.building.house_type = "twin"; d.building.basement = true; }))).toEqual([]);
    // builder floors and apartment buildings are planned; several flats per floor make an apartment building
    expect(notBuiltYet(draft((d) => { d.building.house_type = "flats_per_floor"; d.building.floors = 3; }))).toEqual([]);
    const twoPerFloor = draft((d) => { d.building.house_type = "flats_per_floor"; d.building.units_per_floor = 2; });
    expect(notBuiltYet(twoPerFloor).map((i) => i.id)).toEqual(["units"]);
    const fixed = apply(twoPerFloor, "units");
    expect(fixed.building).toMatchObject({ house_type: "apartment", units_per_floor: 2 });
    expect(notBuiltYet(fixed)).toEqual([]);
    const tower = draft((d) => { d.building.house_type = "apartment"; d.building.units_per_floor = 4; d.building.floors = 31; });
    expect(notBuiltYet(tower)).toEqual([]);
    const tooTall = draft((d) => { d.building.house_type = "apartment"; d.building.floors = 45; });
    expect(apply(tooTall, "floors").building.floors).toBe(40);

    // G+5 with a lift is planned; G+6 is not yet
    expect(notBuiltYet(draft((d) => { d.building.floors = 6; d.building.lift = true; }))).toEqual([]);
    const tall = draft((d) => { d.building.floors = 7; d.building.lift = true; });
    expect(notBuiltYet(tall).map((i) => i.id)).toEqual(["floors"]);
    expect(apply(tall, "floors").building.floors).toBe(6);
  });

  it("plans double height (it is drawn now)", () => {
    const d = draft((x) => { x.floors[0].rooms = [{ ...x.floors[0].rooms[0], double_height: true }, ...x.floors[0].rooms.slice(1)]; });
    expect(notBuiltYet(d)).toEqual([]);
  });

  it("turns a duplex into an independent house when the floor count changes", () => {
    const d = draft((x) => { x.building.house_type = "duplex"; x.building.floors = 2; });
    expect(typeForFloors(d, 2)).toBe("duplex");
    expect(typeForFloors(d, 3)).toBe("independent");
  });
});

describe("Quick plan with a feature that is not built yet", () => {
  it("says so and plans without it in one click", () => {
    saveDraft(draft((d) => { d.building.stair_type = "external"; d.building.floors = 2; }));
    render(<ToastProvider><MemoryRouter><QuickPlanPage /></MemoryRouter></ToastProvider>);
    expect(screen.getByText("Outside staircase — coming soon")).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Use an inside staircase" }));
    expect(screen.queryByText("Outside staircase — coming soon")).not.toBeInTheDocument();
  });

  it("offers every house type", () => {
    expect(Object.values(HOUSE_TYPES).every((h) => h.available)).toBe(true);
  });
});
