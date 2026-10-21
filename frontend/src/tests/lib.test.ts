import { describe, expect, it } from "vitest";
import { formatArea, formatLength, plotArea } from "../lib/format";
import { emptyRequirements, syncFloors, validatePlot } from "../lib/requirements";

describe("format", () => {
  it("formats feet-inches to the nearest half inch", () => {
    expect(formatLength(3048, "ft")).toBe(`10'-0"`);
    expect(formatLength(3187.7, "ft")).toBe(`10'-5½"`);
    expect(formatLength(3050, "m")).toBe("3.05 m");
  });
  it("formats areas in the user's unit", () => {
    expect(formatArea(10, "m")).toBe("10.0 m²");
    expect(formatArea(10, "ft")).toBe("108 sq ft");
    expect(plotArea(30, 40, "ft")).toContain("1,200 sq ft");
  });
});

describe("plot form validation", () => {
  it("requires essentials with friendly messages", () => {
    const e = validatePlot(emptyRequirements());
    expect(e.width).toBe("Enter the frontage");
    expect(e.unit).toBe("Choose a unit");
    expect(e.facing).toBe("Choose the road / facing side");
  });

  it("flags stated area that does not match the dimensions", () => {
    const r = emptyRequirements();
    r.plot = { ...r.plot, width: 30, length: 40, unit: "ft", facing: "east", stated_area: 1500 };
    expect(validatePlot(r).stated_area).toMatch(/does not match/);
    r.plot.stated_area = 1200;
    expect(validatePlot(r)).toEqual({});
  });

  it("rejects setbacks that leave no buildable area", () => {
    const r = emptyRequirements();
    r.plot = { ...r.plot, width: 30, length: 40, unit: "ft", facing: "east", setbacks_known: true, setbacks: { front: 20, rear: 25, left: 1, right: 1 } };
    expect(validatePlot(r).setbacks).toBeDefined();
  });

  it("keeps one floor entry per storey", () => {
    expect(syncFloors([{ level: 0, rooms: [] }], 3).map((f) => f.level)).toEqual([0, 1, 2]);
    expect(syncFloors([{ level: 0, rooms: [] }, { level: 1, rooms: [] }], 1)).toHaveLength(1);
  });
});
