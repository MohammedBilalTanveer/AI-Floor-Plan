import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import { buildModel } from "../features/viewer3d/build";
import { disposeScene, exportGlb, exportScene } from "../features/viewer3d/exportGlb";
import { disposeMaterials, makeMaterials } from "../features/viewer3d/materials";
import { type Box, frameOf, heightsOf, overlaps, rectBox, toScene } from "../features/viewer3d/model";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const H = heightsOf(plan);
const model = buildModel(plan);
const f = frameOf(plan);
// the walls themselves (the facade fins stand outside them, see facade.ts)
const walls = model.parts.filter((p) => (p.layer === "ext_wall" || p.layer === "int_wall") && p.solid && !p.name.includes("FacadeFin"));

function shrink(b: Box, m: number): Box {
  return { min: [b.min[0] + m, b.min[1] + m, b.min[2] + m], max: [b.max[0] - m, b.max[1] - m, b.max[2] - m] };
}

describe("plan → 3D: one coordinate convention", () => {
  it("puts the footprint centre at the origin, metres, north toward -Z", () => {
    const fp = plan.plot.footprint;
    expect(toScene(f, fp.x + fp.w / 2, fp.y + fp.h / 2)).toEqual([0, -0]);
    const [, zNorth] = toScene(f, 0, fp.y + fp.h);
    const [, zSouth] = toScene(f, 0, fp.y);
    expect(zNorth).toBeLessThan(zSouth);
    expect(model.footprint[2] - model.footprint[0]).toBeCloseTo(fp.w / 1000, 6);
    expect(model.footprint[3] - model.footprint[1]).toBeCloseTo(fp.h / 1000, 6);
  });

  it("stacks storeys by the plan's floor-to-floor height", () => {
    expect(model.storeys.map((s) => [s.storey, s.elevation])).toEqual([[0, 0], [1, H.storey]]);
    const upper = walls.filter((p) => p.storey === 1);
    expect(Math.min(...upper.map((p) => p.box.min[1]))).toBeCloseTo(H.storey, 6);
    expect(Math.max(...upper.map((p) => p.box.max[1]))).toBeCloseTo(H.storey + H.wall, 6);
  });
});

describe("walls and openings", () => {
  it("leaves a real gap in the wall at every door and window", () => {
    for (const fl of plan.floors) {
      const elev = fl.level * H.storey;
      const byId = new Map(fl.walls.map((w) => [w.id, w]));
      for (const o of fl.openings) {
        const w = byId.get(o.wall_id)!;
        const along = o.orientation === "h" ? o.center[0] : o.center[1];
        const win = o.kind === "window" || o.kind === "ventilator";
        const y0 = elev + (win ? (o.sill_mm ?? 900) / 1000 : 0) + 0.02;
        const y1 = elev + (o.head_mm ?? 2100) / 1000 - 0.02;
        const rect = o.orientation === "h"
          ? { x: along - o.width / 2 + 5, y: w.rect.y, w: o.width - 10, h: w.rect.h }
          : { x: w.rect.x, y: along - o.width / 2 + 5, w: w.rect.w, h: o.width - 10 };
        const gap = shrink(rectBox(f, rect, y0, y1), 0.001);
        const blocking = walls.filter((p) => p.storey === fl.level && overlaps(p.box, gap));
        expect(blocking.map((p) => p.name), `${fl.name} ${o.kind} ${o.id}`).toEqual([]);
      }
    }
  });

  it("frames and glazes every window, and gives every door a frame and a leaf", () => {
    const ops = plan.floors.flatMap((fl) => fl.openings.map((o) => ({ o, storey: fl.level })));
    for (const { o, storey } of ops) {
      const mine = model.parts.filter((p) => p.storey === storey && p.id.startsWith(`s${storey}:${o.id}:`));
      if (o.kind === "window" || o.kind === "ventilator") {
        expect(mine.filter((p) => p.layer === "glass")).toHaveLength(1);
        expect(mine.filter((p) => p.name.includes("Frame")).length).toBe(4);
      } else if (o.kind !== "opening") {
        expect(mine.some((p) => p.name.endsWith("_Leaf")), o.id).toBe(true);
        expect(mine.filter((p) => p.name.includes("Jamb"))).toHaveLength(2);
      }
    }
  });

  it("never doubles a wall where two walls meet (no flickering faces)", () => {
    for (let i = 0; i < walls.length; i++) {
      for (let j = i + 1; j < walls.length; j++) {
        if (walls[i].storey !== walls[j].storey) continue;
        expect(overlaps(walls[i].box, walls[j].box, 1e-4), `${walls[i].name} / ${walls[j].name}`).toBe(false);
      }
    }
  });

  it("cuts a storey's walls for the cutaway view and leaves the others whole", () => {
    const cut = buildModel(plan, { cut: { storey: 0, height: 1.2 } });
    const ground = cut.parts.filter((p) => p.storey === 0 && (p.layer === "ext_wall" || p.layer === "int_wall"));
    expect(Math.max(...ground.map((p) => p.box.max[1]))).toBeCloseTo(1.2, 6);
    // (the walls themselves: the facade's cladding and fins also run past the slab edge above them)
    const upper = cut.parts.filter((p) => p.storey === 1 && p.layer === "ext_wall" && p.name.includes("Wall"));
    expect(Math.max(...upper.map((p) => p.box.max[1]))).toBeCloseTo(H.storey + H.wall, 6);
  });

  it("shows the cut storey's stair flight only up to the cut, as a plan draws it", () => {
    const cut = buildModel(plan, { cut: { storey: 0, height: 1.2 } });
    const flight = (m: typeof cut) => m.parts.filter((p) => p.layer === "stair" && p.storey === 0);
    // the first treads stay; nothing of the flight starts above the cut (it stood over the cut walls)
    expect(flight(cut).length).toBeGreaterThan(0);
    expect(flight(cut).every((p) => p.box.min[1] < 1.2)).toBe(true);
    // uncut, the whole flight is there
    expect(flight(model).length).toBeGreaterThan(flight(cut).length);
  });
});

describe("stairs, slabs and roof", () => {
  const stair = plan.floors[0].stair!;
  const treads = model.parts.filter((p) => p.layer === "stair" && p.material === "stone_floor" && p.storey === 0);

  it("climbs exactly one storey in equal risers", () => {
    const tops = treads.map((p) => p.box.max[1]).sort((a, b) => a - b);
    expect(tops.length).toBe(2 * stair.treads_per_flight + 1);
    // riser heights are stored to 0.1 mm
    expect(tops[tops.length - 1]).toBeCloseTo(H.storey - stair.riser_mm / 1000, 2);
    expect(tops[tops.length - 1] + stair.riser_mm / 1000).toBeCloseTo(H.storey, 2);
    const steps = tops.slice(1).map((t, i) => t - tops[i]);
    for (const s of steps) expect(s).toBeCloseTo(stair.riser_mm / 1000, 6);
  });

  it("opens the floor above over the flights, and keeps the arrival strip", () => {
    const slab = model.parts.filter((p) => p.layer === "slab" && p.storey === 1);
    const flights = treads.filter((p) => !p.name.endsWith("Landing"));
    // nothing of the upper slab is over the highest treads (people walk up through the opening)
    const high = flights.filter((p) => p.box.max[1] > H.storey / 2);
    for (const t of high) {
      const column: Box = { min: [t.box.min[0] + 0.01, H.storey - H.slab, t.box.min[2] + 0.01], max: [t.box.max[0] - 0.01, H.storey, t.box.max[2] - 0.01] };
      expect(slab.some((s) => overlaps(s.box, column))).toBe(false);
    }
    const slabArea = slab.reduce((a, s) => a + (s.box.max[0] - s.box.min[0]) * (s.box.max[2] - s.box.min[2]), 0);
    const fpArea = (plan.plot.footprint.w * plan.plot.footprint.h) / 1e6;
    expect(slabArea).toBeLessThan(fpArea - 3);
    expect(slabArea).toBeGreaterThan(fpArea - 15);
  });

  it("roofs the top storey with a parapet", () => {
    const roof = model.parts.filter((p) => p.layer === "roof");
    expect(roof.some((p) => p.name.startsWith("Roof_Slab"))).toBe(true);
    // the parapet follows the roof's own edge: every piece stands on the roof slab (none floats over the terrace)
    const slabs = roof.filter((p) => p.name.startsWith("Roof_Slab"));
    const parapets = roof.filter((p) => p.name.startsWith("Roof_Parapet"));
    expect(parapets.length).toBeGreaterThanOrEqual(4);
    for (const p of parapets) {
      const [cx, cz] = [(p.box.min[0] + p.box.max[0]) / 2, (p.box.min[2] + p.box.max[2]) / 2];
      expect(slabs.some((s) => cx >= s.box.min[0] && cx <= s.box.max[0] && cz >= s.box.min[2] && cz <= s.box.max[2]), p.name).toBe(true);
    }
    expect(Math.min(...roof.map((p) => p.box.min[1]))).toBeCloseTo(H.storey + H.wall, 6);
  });
});

describe("rooms and furniture", () => {
  it("floors every room at its storey and reports it for labels and selection", () => {
    for (const fl of plan.floors) {
      for (const r of fl.rooms) {
        const info = model.rooms.find((x) => x.id === r.id && x.storey === fl.level)!;
        expect(info.floorY).toBeCloseTo(fl.level * H.storey, 6);
        // (upstairs, a staircase as long as its flights is all stair well: you arrive in its lobby)
        if (r.type === "staircase" && fl.level > 0) continue;
        expect(model.parts.some((p) => p.layer === "floor" && p.roomId === r.id && p.storey === fl.level)).toBe(true);
      }
    }
  });

  it("keeps furniture inside its room and out of the way of doors", () => {
    const furn = model.parts.filter((p) => p.layer === "furniture");
    expect(furn.length).toBeGreaterThan(20);
    for (const p of furn) {
      const info = model.rooms.find((x) => x.id === p.roomId && x.storey === p.storey)!;
      const [x0, z0, x1, z1] = info.area;
      if (info.type === "parking") continue;
      expect(p.box.min[0]).toBeGreaterThanOrEqual(x0 - 1e-6);
      expect(p.box.max[0]).toBeLessThanOrEqual(x1 + 1e-6);
      expect(p.box.min[2]).toBeGreaterThanOrEqual(z0 - 1e-6);
      expect(p.box.max[2]).toBeLessThanOrEqual(z1 + 1e-6);
    }
    expect(furn.some((p) => p.name.includes("Bed"))).toBe(true);
    expect(furn.some((p) => p.name.includes("Sofa"))).toBe(true);
    expect(furn.some((p) => p.name.includes("Counter"))).toBe(true);
    expect(buildModel(plan, { furniture: false }).parts.some((p) => p.layer === "furniture")).toBe(false);
  });

  it("names parts for the export", () => {
    const names = model.parts.map((p) => p.name);
    expect(names.some((n) => /^GroundFloor_ExteriorWall_\d+_\d+$/.test(n))).toBe(true);
    expect(names.some((n) => /^FirstFloor_Window_.+_Glass$/.test(n))).toBe(true);
    expect(names.some((n) => /_GroundFloor_Floor$/.test(n))).toBe(true);
    expect(new Set(model.parts.map((p) => p.id)).size).toBe(model.parts.length);
  });
});

describe("a repeated typical floor (apartment building)", () => {
  const apt = apartment.plan as unknown as BuildingPlan;
  const AH = heightsOf(apt);
  const m = buildModel(apt);

  it("draws every storey from the typical floor's one set of parts", () => {
    expect(m.storeys.map((s) => [s.storey, s.source])).toEqual([[0, 0], [1, 1], [2, 1], [3, 1]]);
    expect(m.storeys.map((s) => s.elevation)).toEqual([0, AH.storey, 2 * AH.storey, 3 * AH.storey]);
    expect(m.parts.every((p) => p.storey <= 1 || p.layer === "roof")).toBe(true);
    expect(m.rooms.filter((r) => r.storey === 3)).toHaveLength(apt.floors[1].rooms.length);
    expect(m.bounds.max[1]).toBeCloseTo(4 * AH.storey + 0.9, 6);
  });

  it("knows which flat each room belongs to", () => {
    const units = new Set(m.rooms.filter((r) => r.storey === 2).map((r) => r.unit));
    expect(units).toEqual(new Set(["Flat 1", "Flat 2", "common"]));
  });

  it("cuts only the storey in focus, which then gets parts of its own", () => {
    const cut = buildModel(apt, { cut: { storey: 2, height: 1.2 } });
    expect(cut.storeys.find((s) => s.storey === 2)!.source).toBe(2);
    expect(cut.storeys.find((s) => s.storey === 3)!.source).toBe(1);
    const walls2 = cut.parts.filter((p) => p.storey === 2 && p.layer === "ext_wall");
    expect(Math.max(...walls2.map((p) => p.box.max[1]))).toBeCloseTo(2 * AH.storey + 1.2, 6);
  });
});

describe("GLB export", () => {
  it("writes a binary glTF that loads back with the parts' names, one group per storey", async () => {
    const materials = makeMaterials("plaster");
    const scene = exportScene(model, materials, (layer) => layer !== "furniture");
    const glb = await exportGlb(scene);
    expect(new TextDecoder().decode(new Uint8Array(glb, 0, 4))).toBe("glTF");
    const gltf = await new GLTFLoader().parseAsync(glb, "");
    const names: string[] = [];
    gltf.scene.traverse((o) => names.push(o.name));
    expect(names).toEqual(expect.arrayContaining(["GroundFloor", "FirstFloor", "Site_And_Roof"]));
    expect(names.some((n) => /^GroundFloor_ExteriorWall_\d+_\d+$/.test(n))).toBe(true);
    expect(names.some((n) => /^FirstFloor_Window_.+_Glass$/.test(n))).toBe(true);
    expect(names.some((n) => n.endsWith("_BedBase") || n.endsWith("_Mattress"))).toBe(false); // furniture was switched off
    disposeScene(scene);
    disposeMaterials(materials);
  });
});

describe("true size", () => {
  it("builds the house at the plan's own dimensions: footprint, rooms, floor heights and doors", () => {
    const [x0, z0, x1, z1] = model.footprint;
    expect((x1 - x0) * 1000).toBeCloseTo(plan.plot.footprint.w, 3);
    expect((z1 - z0) * 1000).toBeCloseTo(plan.plot.footprint.h, 3);
    for (const fl of plan.floors) {
      for (const r of fl.rooms) {
        const info = model.rooms.find((x) => x.id === r.id && x.storey === fl.level)!;
        expect((info.area[2] - info.area[0]) * 1000, r.name).toBeCloseTo(r.clear.w, 3);
        expect((info.area[3] - info.area[1]) * 1000, r.name).toBeCloseTo(r.clear.h, 3);
      }
    }
    expect(model.storeys.map((s) => s.elevation)).toEqual(plan.floors.map((fl) => fl.level * (plan.wall_spec.floor_to_floor_mm ?? 3000) / 1000));
    const leaf = model.parts.find((p) => p.name.includes("MainDoor") && p.name.endsWith("_Leaf"))!;
    // the leaf hangs 10 mm above the floor and stops under the 60 mm head of its frame
    expect(leaf.box.max[1] - leaf.box.min[1]).toBeCloseTo((plan.wall_spec.door_head_mm ?? 2100) / 1000 - 0.08, 3);
  });
});
