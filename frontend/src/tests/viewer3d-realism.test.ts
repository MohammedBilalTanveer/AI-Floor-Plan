import fs from "node:fs";
import path from "node:path";
import * as THREE from "three";
import type { GLTF } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import diningHouse from "../fixtures/dining_house.json";
import demo from "../fixtures/demo.json";
import { MODEL_META, type ModelKey, modelSize, placeModel, SKY_META, TEXTURE_META } from "../features/viewer3d/assets";
import { buildModel } from "../features/viewer3d/build";
import { fitModel } from "../features/viewer3d/furniture";
import { disposeMaterials, makeMaterials } from "../features/viewer3d/materials";
import { mergeParts, partAt, partsGeometry } from "../features/viewer3d/mesh";
import { frameOf, type Part, toScene } from "../features/viewer3d/model";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const f = frameOf(plan);
const PUBLIC = path.resolve(__dirname, "../../public");
const furniture = model.parts.filter((p) => p.layer === "furniture");
const inRoom = (type: string) => {
  const ids = new Set(plan.floors.flatMap((fl) => fl.rooms.filter((r) => r.type === type).map((r) => r.id)));
  return furniture.filter((p) => p.roomId && ids.has(p.roomId));
};

describe("photo-real assets", () => {
  it("has every model, texture set and sky the viewer names, with what is needed to place them", () => {
    for (const m of Object.values(MODEL_META)) {
      expect(fs.existsSync(path.join(PUBLIC, m.file))).toBe(true);
      m.max.forEach((v, i) => expect(v).toBeGreaterThan(m.min[i]));
    }
    for (const t of Object.values(TEXTURE_META)) {
      for (const file of Object.values(t.maps)) expect(fs.existsSync(path.join(PUBLIC, file!))).toBe(true);
      expect(t.size[0]).toBeGreaterThan(0.1);
      expect(t.mean.every((v) => v > 0 && v <= 1)).toBe(true);
    }
    for (const s of Object.values(SKY_META)) {
      expect(fs.existsSync(path.join(PUBLIC, s.hdr))).toBe(true);
      expect(fs.existsSync(path.join(PUBLIC, s.background))).toBe(true);
      expect(Math.hypot(...s.sun)).toBeCloseTo(1, 2);
      expect(s.sun[1]).toBeGreaterThan(0); // the sun is above the horizon
    }
  });

  it("credits every third-party asset in the licence file", () => {
    const licences = fs.readFileSync(path.join(PUBLIC, "3d/LICENSES.md"), "utf8");
    expect(licences).toMatch(/CC0/);
    const sources = [...Object.values(MODEL_META), ...Object.values(TEXTURE_META), ...Object.values(SKY_META)]
      .map((e) => e.source).filter((s) => s !== "generated");
    const polyHaven = sources.filter((s) => !s.startsWith("blender:"));
    for (const s of polyHaven) expect(licences).toContain(`https://polyhaven.com/a/${s}`);
    // fixtures modelled for the project in Blender: each one is listed as original work, and is built by the script
    const script = fs.readFileSync(path.join(PUBLIC, "..", "blender", "fixtures.py"), "utf8");
    const blender = Object.entries(MODEL_META).filter(([, e]) => e.source.startsWith("blender:"));
    expect(blender.length).toBeGreaterThanOrEqual(7);
    for (const [key] of blender) {
      expect(licences).toMatch(new RegExp(`\\| models \\| ${key} \\| modelled for Planwright in Blender`));
      expect(script).toContain(`"${key}": ${key},`);
    }
    // the walkthrough character
    expect(licences).toContain("https://kenney.nl/assets/mini-characters");
  });
});

describe("fitting a furniture model into its place", () => {
  const [w, h, d] = modelSize("sofa").map((v) => v * 1000);

  it("stretches up to its limit to fill a larger place, back against the wall, at its own height", () => {
    const region = { x0: 0, y0: 0, x1: w * 2, y1: d * 2 };
    const fit = fitModel(region, "N", "sofa", [1.3, 1.1]);
    expect(fit.r.x1 - fit.r.x0).toBeCloseTo(w * 1.3, 3);
    expect(fit.r.y1 - fit.r.y0).toBeCloseTo(d * 1.1, 3);
    expect(fit.r.y0).toBe(0); // facing north: its back is on the south side
    expect((fit.r.x0 + fit.r.x1) / 2).toBeCloseTo(w, 3);
    expect(fit.h).toBeCloseTo(h / 1000, 6);
  });

  it("shrinks evenly into a smaller place, and turns its width along a side wall", () => {
    const fit = fitModel({ x0: 0, y0: 0, x1: d, y1: w / 2 }, "E", "sofa");
    expect(fit.r.y1 - fit.r.y0).toBeCloseTo(w / 2, 3);
    expect((fit.r.x1 - fit.r.x0) / (fit.r.y1 - fit.r.y0)).toBeCloseTo(d / w, 3);
    expect(fit.h).toBeCloseTo(h / 2000, 6);
    expect(fit.r.x0).toBe(0); // facing east: its back is on the west side
  });

  it("draws a model exactly filling its part's box, however it is turned", () => {
    const key: ModelKey = "bookshelf";
    const { min, max } = MODEL_META[key];
    // a stand-in model: one box spanning the real model's bounds
    const mesh = new THREE.Mesh(new THREE.BoxGeometry(max[0] - min[0], max[1] - min[1], max[2] - min[2]));
    mesh.position.set((min[0] + max[0]) / 2, (min[1] + max[1]) / 2, (min[2] + max[2]) / 2);
    const scene = new THREE.Group();
    scene.add(mesh);
    for (const yaw of [0, Math.PI / 2, Math.PI, -Math.PI / 2]) {
      const part = { id: "t", name: "T", layer: "furniture", material: "wood_furniture", storey: 0,
        box: { min: [1, 0.5, 2], max: [2.2, 2.1, 2.4] }, model: { key, yaw } } as Part;
      const placed = placeModel(part, { scene } as unknown as GLTF);
      placed.updateMatrixWorld(true);
      const b = new THREE.Box3().setFromObject(placed);
      b.min.toArray().forEach((v, i) => expect(v).toBeCloseTo(part.box.min[i], 6));
      b.max.toArray().forEach((v, i) => expect(v).toBeCloseTo(part.box.max[i], 6));
    }
  });
});

describe("furnished rooms", () => {
  it("puts real furniture models in the living room, bedrooms and dining, turned square to the walls", () => {
    const models = furniture.filter((p) => p.model);
    expect(models.length).toBeGreaterThan(10);
    for (const p of models) expect(Math.abs(Math.sin(p.model!.yaw * 2))).toBeLessThan(1e-9);
    const keys = [...new Set(models.map((p) => p.model!.key))];
    expect(keys).toEqual(expect.arrayContaining(["sofa", "coffee_table", "bedside", "fan"]));
    // dining chairs round a table in a dining room with the space for one (the demo's dining is a hall with five
    // doors, kept clear to walk through)
    const dining = buildModel(diningHouse.plan as unknown as BuildingPlan).parts.filter((p) => p.model);
    expect(dining.map((p) => p.model!.key)).toContain("dining_chair");
  });

  it("makes the beds, fits out the kitchen and the bathrooms", () => {
    const names = (type: string) => inRoom(type).map((p) => p.name).join(" ");
    expect(names("bedroom")).toMatch(/Mattress.*Duvet.*Pillow/s);
    expect(names("bedroom")).toMatch(/WardrobeShutter/);
    expect(names("kitchen")).toMatch(/CounterTop/);
    expect(names("kitchen")).toMatch(/Sink/);
    expect(names("kitchen")).toMatch(/Hob/);
    expect(names("bathroom")).toMatch(/Wc/);
    expect(names("bathroom")).toMatch(/Basin/);
  });

  it("hangs fans and lamps from the ceiling, clear of heads", () => {
    const hung = furniture.filter((p) => p.model && (p.model.key === "fan" || p.model.key === "pendant"));
    expect(hung.length).toBeGreaterThan(0);
    for (const p of hung) {
      const room = model.rooms.find((r) => r.id === p.roomId && r.storey === p.storey)!;
      expect(p.box.max[1]).toBeCloseTo(room.ceilingY - 0.025, 6);
      expect(p.box.min[1] - room.floorY).toBeGreaterThan(1.8);
    }
  });

  it("keeps models out of the cutaway's cut: what would poke through it stays a cut box", () => {
    const cut = buildModel(plan, { cut: { storey: 0, height: 1.2 } });
    for (const p of cut.parts.filter((x) => x.layer === "furniture" && x.storey === 0)) {
      expect(p.box.max[1]).toBeLessThanOrEqual(1.2 + 1e-6);
    }
    expect(cut.parts.some((x) => x.storey === 0 && x.model?.key === "fan")).toBe(false);
  });
});

describe("finishes and the garden", () => {
  it("tiles the bathroom walls to 2.1 m and runs a skirting elsewhere, never across a doorway", () => {
    const tiles = model.parts.filter((p) => p.name.includes("_Tiles_"));
    const skirting = model.parts.filter((p) => p.name.includes("_Skirting_"));
    expect(tiles.length).toBeGreaterThan(0);
    expect(skirting.length).toBeGreaterThan(0);
    for (const p of tiles) expect(p.box.max[1] - p.box.min[1]).toBeCloseTo(2.1, 6);
    for (const p of skirting) expect(p.box.max[1] - p.box.min[1]).toBeCloseTo(0.1, 6);
    const ground = plan.floors.find((x) => x.level === 0)!;
    for (const o of ground.openings.filter((x) => x.kind !== "window" && x.kind !== "ventilator")) {
      const w = ground.walls.find((x) => x.id === o.wall_id)!;
      const half = (w.orientation === "h" ? w.rect.h : w.rect.w) / 2 + 10;
      for (const s of [-1, 1]) {
        const [x, y] = w.orientation === "h" ? [o.center[0], o.center[1] + s * half] : [o.center[0] + s * half, o.center[1]];
        const [X, Z] = toScene(f, x, y);
        const across = [...tiles, ...skirting].filter((p) => p.storey === 0 && X > p.box.min[0] && X < p.box.max[0] && Z > p.box.min[2] && Z < p.box.max[2]);
        expect(across).toEqual([]);
      }
    }
  });

  it("plants only in the open ground: never on the house, and street trees beyond the plot", () => {
    const fp = model.footprint;
    const green = model.parts.filter((p) => /_(Tree|Shrub|Hedge|StreetTree)_/.test(p.name));
    for (const p of green) {
      const onHouse = p.box.min[0] < fp[2] && p.box.max[0] > fp[0] && p.box.min[2] < fp[3] && p.box.max[2] > fp[1];
      // canopies may spread over the house a little; trunks and shrubs never stand on it
      if (/Trunk|Shrub|Hedge/.test(p.name)) expect(onHouse).toBe(false);
    }
    const [px0, pz1] = toScene(f, 0, 0);
    const [px1, pz0] = toScene(f, plan.plot.width_x_mm, plan.plot.depth_y_mm);
    for (const p of green.filter((x) => x.name.includes("StreetTree") && x.name.includes("Trunk"))) {
      const inside = p.box.min[0] > px0 && p.box.max[0] < px1 && p.box.min[2] > pz0 && p.box.max[2] < pz1;
      expect(inside).toBe(false);
    }
  });
});

describe("shapes and materials", () => {
  it("draws rounded boxes, cylinders and blobs inside their boxes, and still picks the part that was hit", () => {
    const parts = [
      { id: "a", box: { min: [0, 0, 0], max: [1, 1, 1] } },
      { id: "b", box: { min: [2, 0, 0], max: [3, 0.5, 2] }, shape: { kind: "round", radius: 0.1 } },
      { id: "c", box: { min: [4, 0, 0], max: [4.5, 2, 0.5] }, shape: { kind: "cyl", axis: "y" } },
      { id: "d", box: { min: [6, 0, 0], max: [8, 1.5, 2] }, shape: { kind: "blob", seed: 3 } },
    ] as Part[];
    const { geometry, triPart } = partsGeometry(parts);
    const pos = geometry.getAttribute("position");
    const index = geometry.getIndex()!;
    for (let t = 0; t < triPart.length; t++) {
      const b = parts[triPart[t]].box;
      for (let k = 0; k < 3; k++) {
        const v = index.getX(t * 3 + k);
        expect(pos.getX(v)).toBeGreaterThanOrEqual(b.min[0] - 1e-5);
        expect(pos.getX(v)).toBeLessThanOrEqual(b.max[0] + 1e-5);
        expect(pos.getY(v)).toBeLessThanOrEqual(b.max[1] + 1e-5);
      }
    }
    const merged = mergeParts(parts.map((p) => ({ ...p, layer: "furniture", material: "linen", storey: 0, name: p.id })) as Part[])[0];
    const last = merged.triPart.length - 1;
    expect(partAt(merged, last)?.id).toBe("d");
    expect(partAt(merged, 0)?.id).toBe("a");
  });

  it("makes every material, keeping plain colours where textures cannot load (tests, failed downloads)", () => {
    const ms = makeMaterials("plaster");
    for (const key of ["plaster_exterior", "tile_large", "tile_wall", "curtain", "leaf", "mirror", "steel", "field"] as const) {
      expect(ms[key]).toBeInstanceOf(THREE.MeshStandardMaterial);
      expect(ms[key].map).toBeNull();
    }
    expect(ms.tile_large.color.getHexString()).not.toBe("ffffff");
    disposeMaterials(ms);
  });
});
