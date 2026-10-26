import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { ToastProvider } from "../components/ui";
import { QuickPlanPage } from "../features/requirements/QuickPlanPage";
import { FloorsReference, PlotSketch, SHOW_FORM_PICTURES } from "../features/requirements/references";
import { api } from "../lib/api";
import { emptyRequirements, PRESETS, saveDraft } from "../lib/requirements";

vi.mock("../lib/api", async (importOriginal) => {
  const mod = await importOriginal<typeof import("../lib/api")>();
  return { ...mod, api: { ...mod.api, capabilities: vi.fn() } };
});

beforeEach(() => {
  vi.mocked(api.capabilities).mockResolvedValue({ llm: { chain: [] } } as never);
  const d = emptyRequirements();
  d.plot = { ...d.plot, width: 30, length: 40, unit: "ft", facing: "east", road_sides: ["east"] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  saveDraft(d);
});

function renderQuick() {
  return render(<ToastProvider><MemoryRouter><QuickPlanPage /></MemoryRouter></ToastProvider>);
}

describe("plot sketch", () => {
  it("draws the plot as entered, north up, with its road", () => {
    const plot = { ...emptyRequirements().plot, width: 30, length: 40, unit: "ft" as const, facing: "west" as const, road_sides: ["west" as const] };
    render(<PlotSketch plot={plot} />);
    expect(screen.getByRole("img", { name: "Plot: 30 ft along the road, 40 ft deep, road on the west" })).toBeInTheDocument();
    expect(screen.getByText("ROAD · 30 ft frontage")).toBeInTheDocument();
  });

  it("draws an irregular plot from its corners", () => {
    const plot = { ...emptyRequirements().plot, unit: "ft" as const, shape: "irregular" as const, facing: "south" as const,
      road_sides: ["south" as const], outline: [[0, 0], [40, 0], [40, 35], [25, 35], [25, 60], [0, 60]] as [number, number][] };
    const { container } = render(<PlotSketch plot={plot} />);
    const shape = [...container.querySelectorAll("polygon")].find((p) => p.getAttribute("points")!.split(" ").length === 6);
    expect(shape).toBeTruthy();
    expect(screen.getByRole("img", { name: /40 ft along the road, 60 ft deep/ })).toBeInTheDocument();
  });

  it("shows the floors with the basement below ground and many floors folded", () => {
    render(<FloorsReference storeys={12} kind="apartment" basement={false} lift />);
    expect(screen.getByText(/G \+ 11: 12 storeys, about 36 m tall/)).toBeInTheDocument();
    expect(screen.getByText("floors 1–11")).toBeInTheDocument();
  });
});

// the form pictures are switched off for now (SHOW_FORM_PICTURES); this runs again when they are back
describe.skipIf(!SHOW_FORM_PICTURES)("Quick plan preview", () => {
  it("pictures the answer being given beside the form, and follows the answers", () => {
    renderQuick();
    const preview = screen.getByRole("region", { name: "Preview" });
    const shown = () => within(preview).getByRole("tabpanel");
    // the plot first, drawn from what was entered
    expect(within(shown()).getByRole("img", { name: "Plot: 30 ft along the road, 40 ft deep, road on the east" })).toBeInTheDocument();

    // answering the road side shows the street, and follows the answer
    const road = screen.getByRole("radiogroup", { name: "Road side" });
    fireEvent.pointerDown(road);
    expect(within(shown()).getByText(/The road is on the east: the main door \(orange\) opens from it/)).toBeInTheDocument();
    fireEvent.click(within(road).getByRole("radio", { name: "North" }));
    expect(within(shown()).getByText(/The road is on the north/)).toBeInTheDocument();
    expect(road.closest("section")).toHaveAttribute("aria-current", "step");

    // the type: outside first, inside on request, for the type chosen
    const type = screen.getByRole("combobox", { name: "Type of house" });
    fireEvent.pointerDown(type);
    expect(within(shown()).getByRole("img", { name: /Example independent house, seen from the road/ })).toHaveAttribute("src", "/reference/independent-outside.jpg");
    fireEvent.change(type, { target: { value: "apartment" } });
    fireEvent.click(within(shown()).getByRole("radio", { name: "Inside" }));
    expect(within(shown()).getByRole("img", { name: /Example apartment building, cut open/ })).toHaveAttribute("src", "/reference/apartment-inside.jpg");

    // the rooms picture matches the layout chosen
    fireEvent.pointerDown(screen.getAllByRole("radiogroup", { name: /rooms$/ })[0]);
    expect(within(shown()).getByRole("img", { name: /Example 2BHK layout/ })).toHaveAttribute("src", "/reference/rooms-2bhk.jpg");

    // Vastu: the zones are always explained, and say whether they are being followed
    const vastu = screen.getByRole("switch", { name: "Follow Vastu where possible" });
    fireEvent.pointerDown(vastu);
    expect(within(shown()).getByRole("img", { name: /Vastu grid/ })).toBeInTheDocument();
    expect(within(shown()).getByText(/Vastu is off/)).toBeInTheDocument();
    fireEvent.click(vastu);
    expect(within(shown()).getByText(/Rooms are placed in these zones/)).toBeInTheDocument();

    // and any picture can be looked at directly
    fireEvent.click(within(preview).getByRole("tab", { name: "Parking" }));
    expect(within(shown()).getByRole("img", { name: /parked|stilt parking/i })).toBeInTheDocument();
  });
});
