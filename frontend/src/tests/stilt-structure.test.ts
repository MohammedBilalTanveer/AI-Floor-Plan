// A slab over open space stands on columns: a stilt floor's parking (the floors above used to look afloat, held up by
// the stair core alone), parking under a floor, a terrace with a floor over it. Fixtures come from the engine.
import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import stilt from "../fixtures/stilt_house.json";
import { buildModel } from "../features/viewer3d/build";
import { selectionOf } from "../features/viewer3d/identity";
import { overlaps, type Part } from "../features/viewer3d/model";
import { BEAM_DEPTH, COLUMN_MM, DEEP_BEAM, MAX_SPAN_MM } from "../features/viewer3d/structure";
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

describe("a stilt parking closed in: walls at the back and sides, a large gate across the road front", () => {
  // the stilt house's road is to the east: the footprint's x1 side in the scene
  const model = buildModel(stiltPlan);
  const H = model.heights;
  const [x0, z0, x1, z1] = model.footprint;
  const of = (parts: Part[], k: string) => parts.filter((p) => p.storey === 0 && p.id.startsWith(`s0:${k}:`));
  const infill = of(model.parts, "infill");
  const gate = of(model.parts, "pgate");
  // standing along the road side (within the front beam's strip, which the gate stands in the middle of)
  const onRoad = (p: Part) => p.box.min[0] >= x1 - 0.3;
  const gateZ: [number, number] = [Math.min(...gate.map((p) => p.box.min[2])), Math.max(...gate.map((p) => p.box.max[2]))];

  it("walls in the back and both sides between the columns, up to the beam, and none on the road side", () => {
    expect(infill.length).toBeGreaterThan(0);
    expect(infill.some((w) => near(w.box.min[0], x0))).toBe(true); // the back (west)
    expect(infill.some((w) => near(w.box.min[2], z0))).toBe(true); // one side (north)
    expect(infill.some((w) => near(w.box.max[2], z1))).toBe(true); // the other (south), beside the stair core
    expect(infill.some(onRoad)).toBe(false);
    for (const w of infill) {
      expect(w.solid).toBe(true);
      expect(near(w.box.min[1], -H.plinth)).toBe(true);
      expect(near(w.box.max[1], H.storey - H.slab - BEAM_DEPTH)).toBe(true);
      expect(columnsOf(model.parts, 0).some((c) => overlaps(c.box, w.box, 0.005))).toBe(false); // the columns show
    }
  });

  it("puts a gate across the road front with no column in the way, under a deeper beam", () => {
    expect(gate.length).toBeGreaterThan(10); // rails, stiles and bars
    expect(gate.every(onRoad)).toBe(true);
    expect(gate.some((p) => p.solid)).toBe(false);
    expect(gateZ[1] - gateZ[0]).toBeGreaterThan(5); // the big parking's whole frontage, about 6.4 m
    expect(near(Math.min(...gate.map((p) => p.box.min[1])), -H.plinth)).toBe(true);
    expect(near(Math.max(...gate.map((p) => p.box.max[1])), -H.plinth + 2.1)).toBe(true);
    const front = columnsOf(model.parts, 0).filter(onRoad);
    for (const c of front) expect(c.box.max[2] <= gateZ[0] + 1e-6 || c.box.min[2] >= gateZ[1] - 1e-6).toBe(true);
    const cars = model.parts.filter((p) => p.storey === 0 && p.id.includes(":car:"));
    expect(gate.some((g) => cars.some((c) => overlaps(g.box, c.box)))).toBe(false);
    const deep = model.parts.filter((p) => p.id.startsWith("s0:beam:front"));
    expect(deep).toHaveLength(1);
    expect(near(deep[0].box.max[1] - deep[0].box.min[1], DEEP_BEAM)).toBe(true);
  });

  it("names them, paints the walls like the building and cuts both in a cutaway", () => {
    expect(selectionOf(model, stiltPlan, infill[0], 0).label).toBe("Parking walls");
    expect(selectionOf(model, stiltPlan, gate[0], 0).label).toBe("Parking gate");
    expect(slotOf(infill[0], undefined)).toBe("exteriorWall");
    const cut = buildModel(stiltPlan, { cut: { storey: 0, height: 1.2 } });
    for (const p of [...of(cut.parts, "infill"), ...of(cut.parts, "pgate")]) expect(p.box.max[1]).toBeLessThanOrEqual(1.2 + 1e-6);
  });

  it("leaves the gate to the compound wall when a front setback has one, still with no column in the opening", () => {
    // the plot 1.5 m wider on the road side: the site draws a compound wall with its own gate there
    const set = { ...stiltPlan, plot: { ...stiltPlan.plot, width_x_mm: stiltPlan.plot.width_x_mm + 1500 } };
    const m = buildModel(set);
    expect(of(m.parts, "pgate")).toHaveLength(0);
    expect(m.parts.some((p) => p.id.startsWith("site:gate:east"))).toBe(true);
    expect(of(m.parts, "infill").length).toBe(infill.length);
    expect(columnsOf(m.parts, 0).filter((c) => near(c.box.max[0], m.footprint[2]))).toHaveLength(1); // the corner only
  });
});
