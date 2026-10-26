import { fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { OutlineEditor } from "../features/requirements/OutlineEditor";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import type { Patch } from "../features/requirements/Steps";
import { api } from "../lib/api";
import { emptyRequirements, loadDraft, outlineArea, PRESETS, saveDraft, validatePlot } from "../lib/requirements";
import type { RequirementsInput } from "../lib/types";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, capabilities: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(api.capabilities).mockResolvedValue({ llm: { chain: [] } } as never);
});

function base(change: (d: RequirementsInput) => void = () => {}): RequirementsInput {
  const d = emptyRequirements();
  d.plot = { ...d.plot, width: 30, length: 50, unit: "ft", facing: "east", road_sides: ["east"] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  change(d);
  return d;
}

function renderQuick() {
  return render(<ToastProvider><MemoryRouter><QuickPlanPage /></MemoryRouter></ToastProvider>);
}

describe("taller houses on the Quick plan", () => {
  it("offers G+5, a lift from G+2, and 'same as the floor below'", () => {
    saveDraft(base());
    renderQuick();
    expect(screen.queryByRole("switch", { name: "Lift" })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole("radio", { name: "G + 3" }));
    fireEvent.click(screen.getByRole("switch", { name: "Lift" }));
    expect(loadDraft()!.building).toMatchObject({ floors: 4, lift: true });
    expect(screen.getByRole("radio", { name: "G + 5" })).toBeInTheDocument();

    const third = screen.getByRole("radiogroup", { name: "Third floor rooms" });
    fireEvent.click(within(third).getByRole("radio", { name: PRESETS.upper1.label }));
    fireEvent.click(within(third).getByRole("radio", { name: "Same as second floor" }));
    const draft = loadDraft()!;
    expect(draft.floors.find((f) => f.level === 3)!.rooms).toEqual(draft.floors.find((f) => f.level === 2)!.rooms);
    expect(within(third).getByRole("radio", { name: "Same as second floor" })).toHaveAttribute("aria-checked", "true");
  });
});

describe("corner plots on the Quick plan", () => {
  it("adds a second road and a side-door switch that is off by default (one entrance)", () => {
    saveDraft(base());
    renderQuick();
    fireEvent.click(screen.getByRole("button", { name: "North", pressed: false }));
    expect(loadDraft()!.plot.road_sides).toEqual(["east", "north"]);
    const side = screen.getByRole("switch", { name: "Side door on the other road" });
    expect(side).toHaveAttribute("aria-checked", "false");
    fireEvent.click(side);
    expect(loadDraft()!.building.side_entrance).toBe(true);
  });
});

describe("irregular plots", () => {
  it("are checked from their corner points instead of width and depth", () => {
    const odd = base((d) => { d.plot.shape = "irregular"; d.plot.width = null; d.plot.length = null; d.plot.outline = [[0, 0], [40, 0]]; });
    expect(validatePlot(odd)).toEqual({ outline: expect.any(String) });
    odd.plot.outline = [[0, 0], [40, 0], [40, 35], [25, 35], [25, 60], [0, 60]];
    expect(validatePlot(odd)).toEqual({});
    expect(outlineArea(odd.plot.outline)).toBe(40 * 35 + 25 * 25);
  });

  it("can be edited corner by corner with a live preview", () => {
    function Harness() {
      const [req, setReq] = useState(base((d) => { d.plot.shape = "irregular"; d.plot.outline = [[0, 0], [30, 0], [30, 50], [0, 50]]; }));
      const patch: Patch = (fn) => setReq((prev) => { const next = structuredClone(prev); fn(next); return next; });
      return <OutlineEditor req={req} patch={patch} />;
    }
    render(<Harness />);
    expect(screen.getByRole("img", { name: "Plot outline with 4 corners" })).toBeInTheDocument();
    expect(screen.getByText("1,500 ft²")).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText("Corner 3 across"), { target: { value: "40" } });
    expect(screen.getByText("1,750 ft²")).toBeInTheDocument();  // trapezoid 30 / 40 x 50
    fireEvent.click(screen.getByRole("button", { name: "Add corner" }));
    expect(screen.getByRole("img", { name: "Plot outline with 5 corners" })).toBeInTheDocument();
    fireEvent.click(screen.getByRole("button", { name: "Remove corner 5" }));
    expect(screen.getAllByRole("button", { name: /Remove corner/ })).toHaveLength(4);
  });

  it("show a summary on the Quick plan with a link to the corner points", () => {
    saveDraft(base((d) => { d.plot.shape = "irregular"; d.plot.outline = [[0, 0], [40, 0], [40, 35], [25, 35], [25, 60], [0, 60]]; }));
    renderQuick();
    expect(screen.getByText(/Irregular plot · 6 corners/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Edit the corner points" })).toHaveAttribute("href", "/new/advanced?step=0");
    expect(screen.queryByLabelText("Frontage (along the road)")).not.toBeInTheDocument();
  });
});
