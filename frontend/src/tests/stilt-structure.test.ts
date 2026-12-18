// A slab over open space stands on columns: a stilt floor's parking (the floors above used to look afloat, held up by
// the stair core alone), parking under a floor, a terrace with a floor over it. Fixtures come from the engine.
import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import stilt from "../fixtures/stilt_house.json";
import { buildModel } from "../features/viewer3d/build";
import { selectionOf } from "../features/viewer3d/identity";
import { overlaps, type Part } from "../features/viewer3d/model";
import { COLUMN_MM, MAX_SPAN_MM } from "../features/viewer3d/structure";
import { slotOf } from "../features/viewer3d/design/resolve";
import type { BuildingPlan } from "../lib/types";

const stiltPlan = stilt.plan as unknown as BuildingPlan;
const demoPlan = demo.candidate.plan as unknown as BuildingPlan;
const apartmentPlan = (apartment as unknown as { plan: BuildingPlan }).plan;

const columnsOf = (parts: Part[], storey: number) => parts.filter((p) => p.storey === storey && p.id.startsWith(`s${storey}:col:`));
const beamsOf = (parts: Part[], storey: number) => parts.filter((p) => p.storey === storey && p.id.startsWith(`s${storey}:beam:`));
const near = (a: number, b: number, tol = 0.01) => Math.abs(a - b) <= tol;

describe("columns under a slab over open space", () => {
  const model = buildModel(stiltPlan);
  const H = model.heights;
  const cols = columnsOf(model.parts, 0);
  const [x0, z0, x1, z1] = model.footprint;

  it("a stilt floor's parking has columns from the ground to the slab above, and beams under that slab", () => {
    expect(cols.length).toBeGreaterThanOrEqual(4);
    for (const c of cols) {
      expect(near(c.box.min[1], -H.plinth)).toBe(true); // standing on the parking's paving
      expect(near(c.box.max[1], H.storey - H.slab)).toBe(true); // up to the first floor's slab
      expect(c.solid).toBe(true); // a walker goes round it
    }
    const beams = beamsOf(model.parts, 0);
    expect(beams.length).toBeGreaterThan(0);
    for (const b of beams) expect(near(b.box.max[1], H.storey - H.slab)).toBe(true);
  });

  it("stands at every corner of the footprint the parking leaves open (the stair core's walls carry the other)", () => {
    const at = (x: number, z: number) => cols.some((c) => near(Math.min(Math.abs(c.box.min[0] - x), Math.abs(c.box.max[0] - x)), 0)
      && near(Math.min(Math.abs(c.box.min[2] - z), Math.abs(c.box.max[2] - z)), 0));
    // the stair lobby fills the road-side corner at plan y = 0 (scene z1); the parking reaches the other three
    expect([at(x0, z1), at(x0, z0), at(x1, z0)]).toEqual([true, true, true]);
  });

  it("keeps the beams short: supports no more than MAX_SPAN apart along each open side of the footprint", () => {
    // along the far side (scene z0), the columns' centres in order, with both corners
    const xs = cols.filter((c) => near(c.box.min[2], z0)).map((c) => (c.box.min[0] + c.box.max[0]) / 2).sort((a, b) => a - b);
    expect(xs.length).toBeGreaterThanOrEqual(3);
    for (let i = 1; i < xs.length; i++) expect(xs[i] - xs[i - 1]).toBeLessThanOrEqual((MAX_SPAN_MM + COLUMN_MM) / 1000);
  });

  it("never stands in a parked car or a wall", () => {
    const cars = model.parts.filter((p) => p.storey === 0 && p.id.includes(":car:"));
    const walls = model.parts.filter((p) => p.storey === 0 && (p.layer === "ext_wall" || p.layer === "int_wall") && !p.id.includes(":col:") && !p.id.includes(":beam:"));
    expect(cars.length).toBeGreaterThan(0);
    for (const c of cols) {
      expect(cars.some((car) => overlaps(c.box, car.box))).toBe(false);
      expect(walls.some((w) => overlaps(c.box, w.box, 0.005))).toBe(false);
    }
  });

  it("is named and painted like the building: Columns / Beams, the outside walls' finish", () => {
    const col = cols[0];
    const sel = selectionOf(model, stiltPlan, col, 0);
    expect(sel.label).toBe("Columns");
    expect(selectionOf(model, stiltPlan, beamsOf(model.parts, 0)[0], 0).label).toBe("Beams");
    expect(slotOf(col, undefined)).toBe("exteriorWall");
  });

  it("frames a covered terrace too, but nothing open to the sky", () => {
    // the stilt house's first-floor terrace has the second floor over it
    expect(columnsOf(model.parts, 1).length).toBeGreaterThan(0);
    // the demo's first-floor terrace is on the top floor, under the sky: no columns there; its parking is under the
    // first floor, so it gets them
    const d = buildModel(demoPlan);
    expect(columnsOf(d.parts, 1)).toHaveLength(0);
    expect(columnsOf(d.parts, 0).length).toBeGreaterThan(0);
  });

  it("stops at the cut in a cutaway, and an apartment's stilt parking gets columns as well", () => {
    const cut = buildModel(stiltPlan, { cut: { storey: 0, height: 1.2 } });
    for (const c of columnsOf(cut.parts, 0)) expect(c.box.max[1]).toBeLessThanOrEqual(1.2 + 1e-6);
    expect(beamsOf(cut.parts, 0)).toHaveLength(0);
    expect(columnsOf(buildModel(apartmentPlan).parts, 0).length).toBeGreaterThan(0);
  });
});
