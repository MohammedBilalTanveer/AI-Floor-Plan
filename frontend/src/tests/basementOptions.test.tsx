import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { BasementOptions } from "../features/requirements/BasementOptions";
import type { RequirementsInput } from "../lib/types";

function req(basement: boolean, extra: Partial<RequirementsInput["building"]> = {}): RequirementsInput {
  return {
    plot: { width: 30, length: 40, unit: "ft", facing: "east", road_sides: ["east"] },
    building: { floors: 2, building_type: "residential", parking: null, parking_required: false, basement, ...extra },
    floors: [], preferences: { vastu_enabled: false },
  } as unknown as RequirementsInput;
}

describe("BasementOptions", () => {
  it("asks nothing until the basement is switched on", () => {
    const { container } = render(<BasementOptions req={req(false)} patch={() => {}} />);
    expect(container).toBeEmptyDOMElement();
  });

  it("asks where the basement is and what it is for, below ground storage by default", () => {
    render(<BasementOptions req={req(true)} patch={() => {}} />);
    expect(screen.getByText("Where is the basement?")).toBeInTheDocument();
    expect(screen.getByText("Used for")).toBeInTheDocument();
    expect(screen.getByText(/Stores below ground/)).toBeInTheDocument();
  });

  it("explains parking at ground level as the stilt floor with the home above", () => {
    render(<BasementOptions req={req(true, { basement_level: "ground", basement_use: "parking" })} patch={() => {}} />);
    expect(screen.getByText(/your floors start on the first floor/)).toBeInTheDocument();
  });

  it("records the choice", () => {
    const draft = req(true);
    render(<BasementOptions req={draft} patch={(fn) => fn(draft)} />);
    fireEvent.click(screen.getByRole("radio", { name: "Parking only" }));
    expect(draft.building.basement_use).toBe("parking");
  });

  it("parking only empties the basement's rooms; parking + store keeps one store", () => {
    const draft = req(true);
    draft.floors = [{ level: -1, rooms: [{ type: "store", count: 1 }] }] as unknown as RequirementsInput["floors"];
    const { rerender } = render(<BasementOptions req={draft} patch={(fn) => fn(draft)} />);
    fireEvent.click(screen.getByRole("radio", { name: "Parking only" }));
    expect(draft.floors.find((f) => f.level === -1)!.rooms).toEqual([]);
    rerender(<BasementOptions req={{ ...draft }} patch={(fn) => fn(draft)} />);
    expect(screen.getByRole("radio", { name: "Parking only" })).toHaveAttribute("aria-checked", "true");
    fireEvent.click(screen.getByRole("radio", { name: "Parking + store" }));
    expect(draft.building.basement_use).toBe("parking");
    expect(draft.floors.find((f) => f.level === -1)!.rooms.map((r) => r.type)).toEqual(["store"]);
  });
});
