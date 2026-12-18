import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import { buildModel } from "../features/viewer3d/build";
import { partsOfSelection, selectionOf } from "../features/viewer3d/identity";
import { mergeParts, partAt } from "../features/viewer3d/mesh";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const ground = plan.floors.find((f) => f.level === 0)!;

describe("every 3D part knows the plan entity it belongs to", () => {
  it("gives every part an identity", () => {
    const missing = model.parts.filter((p) => !p.ref);
    expect(missing).toEqual([]);
  });

  it("tells a wall from the inside face of an outside wall, by the room it faces", () => {
    const wall = ground.walls.find((w) => w.kind === "exterior")!;
    const pieces = model.parts.filter((p) => p.ref?.kind === "wall" && p.ref.id === wall.id && p.storey === 0);
    expect(pieces.some((p) => p.ref!.component === "body")).toBe(true);
    const lining = pieces.find((p) => p.ref!.component === "inside")!;
    expect(lining).toBeTruthy();
    expect(wall.rooms).toContain(lining.ref!.roomId);
  });

  it("splits a door into its leaf, frame and handle, and a window into its glass and frame", () => {
    const door = ground.openings.find((o) => o.kind === "door")!;
    const parts = model.parts.filter((p) => p.ref?.kind === "opening" && p.ref.id === door.id && p.storey === 0);
    expect(new Set(parts.map((p) => p.ref!.component))).toEqual(new Set(["leaf", "frame", "handle"]));
    const win = plan.floors.flatMap((f) => f.openings).find((o) => o.kind === "window")!;
    const wp = model.parts.filter((p) => p.ref?.kind === "opening" && p.ref.id === win.id);
    expect(wp.map((p) => p.ref!.component)).toContain("glass");
    expect(wp.map((p) => p.ref!.component)).toContain("frame");
  });

  it("names a room's floor and ceiling by the room", () => {
    const living = ground.rooms.find((r) => r.type === "living")!;
    const floor = model.parts.find((p) => p.layer === "floor" && p.ref?.kind === "floor" && p.ref.id === living.id)!;
    expect(floor.ref!.roomId).toBe(living.id);
    expect(model.parts.some((p) => p.ref?.kind === "ceiling" && p.ref.id === living.id)).toBe(true);
  });

  it("groups a bed's pieces into one movable item, and keeps a kitchen counter as a fixture", () => {
    const bedParts = model.parts.filter((p) => p.ref?.kind === "furniture" && p.ref.id.startsWith("bed1@") && p.roomId === "f0_bed1");
    expect(bedParts.length).toBeGreaterThan(1);
    expect(new Set(bedParts.map((p) => p.ref!.id)).size).toBe(1);
    expect(bedParts.every((p) => p.ref!.movable)).toBe(true);
    const kitchen = model.parts.filter((p) => p.ref?.id.startsWith("kitchen1@"));
    expect(kitchen.length).toBeGreaterThan(0);
    expect(kitchen.every((p) => p.ref!.kind === "fixture" && !p.ref!.movable)).toBe(true);
  });

  it("keeps the two bedside tables of a bed as two items", () => {
    const ids = new Set(model.parts.filter((p) => p.ref?.id.startsWith("bedside") && p.storey === 0 && p.roomId === "f0_bed1").map((p) => p.ref!.id));
    expect(ids.size).toBeGreaterThanOrEqual(2);
  });
});

describe("a click on a merged mesh resolves to the object, not just the room", () => {
  it("maps a triangle of the merged walls back to its wall", () => {
    const merged = mergeParts(model.parts.filter((p) => !p.model));
    const walls = merged.find((m) => m.layer === "ext_wall" && m.storey === 0 && m.material === "plaster_exterior")!;
    // the first triangle of each part in the merged mesh
    const firstTri = new Map<number, number>();
    walls.triPart.forEach((part, tri) => { if (!firstTri.has(part)) firstTri.set(part, tri); });
    let structure = 0;
    for (const [k, tri] of firstTri) {
      const part = partAt(walls, tri)!;
      expect(part).toBe(walls.parts[k]);
      const sel = selectionOf(model, plan, part, 0);
      expect(sel.level).toBe(0);
      // the columns, beams and infill walls round the parking under the first floor share the outside walls' paint
      // (and mesh)
      const kind = (["col", "beam", "infill"] as const).find((k) => part.id.startsWith(`s0:${k}:`));
      if (kind) {
        const expected = { col: ["columns", "Columns"], beam: ["beams", "Beams"], infill: ["parkingWalls", "Parking walls"] }[kind];
        expect(sel).toMatchObject({ kind: "facade", id: expected[0], label: expected[1] });
        structure += 1;
        continue;
      }
      expect(sel.kind).toBe("wall");
      expect(ground.walls.some((w) => w.id === sel.id)).toBe(true);
    }
    expect(structure).toBeLessThan(firstTri.size); // the mesh is still mostly the walls themselves
  });

  it("selects a door's leaf as that door, and finds every piece of it again", () => {
    const leaf = model.parts.find((p) => p.ref?.kind === "opening" && p.ref.component === "leaf" && p.storey === 0)!;
    const sel = selectionOf(model, plan, leaf, 0);
    expect(sel).toMatchObject({ kind: "opening", id: leaf.ref!.id, component: "leaf", storey: 0, level: 0 });
    expect(sel.label).toMatch(/Door|door/);
    const all = partsOfSelection(model, sel);
    expect(all.map((p) => p.ref!.component)).toEqual(expect.arrayContaining(["leaf", "frame", "handle"]));
    expect(partsOfSelection(model, sel, false).every((p) => p.ref!.component === "leaf")).toBe(true);
  });

  it("knows which storey of a repeated typical floor was clicked", () => {
    const apt = apartment.plan as unknown as BuildingPlan;
    const m = buildModel(apt);
    const typical = m.storeys.filter((s) => s.level === 1);
    expect(typical.length).toBe(3);
    const floor = m.parts.find((p) => p.ref?.kind === "floor" && p.storey === 1)!;
    const sel = selectionOf(m, apt, floor, 3);
    expect(sel.storey).toBe(3);
    expect(sel.level).toBe(1);
    // the pieces come from the source storey, drawn on storey 3 by the viewer
    expect(partsOfSelection(m, sel).every((p) => p.storey === 1)).toBe(true);
  });
});
