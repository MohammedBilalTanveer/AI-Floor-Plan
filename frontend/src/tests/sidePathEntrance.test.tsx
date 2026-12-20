import { fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { PreferencesStep, type Patch } from "../features/requirements/Steps";
import { emptyRequirements, PRESETS } from "../lib/requirements";
import type { RequirementsInput } from "../lib/types";

function brief(facing: "north" | "south" | "east" | "west", change: (d: RequirementsInput) => void = () => {}) {
  const d = emptyRequirements();
  d.plot = { ...d.plot, width: 35, length: 45, unit: "ft", facing, road_sides: [facing] };
  d.floors = [{ level: 0, rooms: PRESETS["2bhk"].rooms }];
  d.preferences.vastu_enabled = true;
  change(d);
  return d;
}

let latest: RequirementsInput | null = null;

function Harness({ start }: { start: RequirementsInput }) {
  const [req, setReq] = useState(start);
  const patch: Patch = (fn) => setReq((prev) => { const next = structuredClone(prev); fn(next); latest = next; return next; });
  return <PreferencesStep req={req} patch={patch} />;
}

describe("walkway to a north-east door", () => {
  it("is offered on a south road (east walkway) and sets the preference", () => {
    render(<Harness start={brief("south")} />);
    const toggle = screen.getByRole("switch", { name: /Walkway to a north-east door \(east side\)/ });
    expect(toggle).toHaveAttribute("aria-checked", "false");
    fireEvent.click(toggle);
    expect(latest?.preferences.side_path_entrance).toBe(true);
  });

  it("uses the north side on a west road", () => {
    render(<Harness start={brief("west")} />);
    expect(screen.getByRole("switch", { name: /Walkway to a north-east door \(north side\)/ })).toBeInTheDocument();
  });

  it("is not offered where the road already reaches the north-east, or for twins", () => {
    const { unmount } = render(<Harness start={brief("north")} />);
    expect(screen.queryByRole("switch", { name: /Walkway to a north-east door/ })).not.toBeInTheDocument();
    unmount();
    render(<Harness start={brief("south", (d) => { d.building.house_type = "twin"; })} />);
    expect(screen.queryByRole("switch", { name: /Walkway to a north-east door/ })).not.toBeInTheDocument();
  });
});
