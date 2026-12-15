// The 3D design workspace: furniture editing (move, turn, scale, swap, remove, add), the room checks behind it,
// repeated floors kept linked or one storey on its own, where a finish comes from, which floors are shown, what can be
// dragged, and the workspace page (panel, presentation, undo / redo).

import { fireEvent, render, screen, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import { ToastProvider } from "../components/ui";
import { Plan3DPage } from "../features/editor/Plan3DPage";
import { buildModel } from "../features/viewer3d/build";
import { editFurniture, emptyDesign, setSlot } from "../features/viewer3d/design/document";
import {
  alternativesFor, applyFurniture, checkPlacement, editPiece, footprint, pieceParts, piecesOf, removedPieces, SCALE_RANGE,
} from "../features/viewer3d/design/furnishing";
import { slotValueAt } from "../features/viewer3d/design/resolve";
import { explodeLift, floorViewFor, visibleStoreys } from "../features/viewer3d/Scene";
import { dragOf } from "../features/viewer3d/workspace/DragOverlay";
import { moveWallCommand } from "../features/viewer3d/workspace/GeometryTools";
import { scopeOptions } from "../features/viewer3d/workspace/ScopePicker";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const pieces0 = piecesOf(model.parts, 0);
// a bed: the biggest movable piece in a bedroom, so moves have room to be tested
const [bedItem, bedParts] = [...pieces0.entries()].find(([id]) => /^bed\d*@f0_bed1$/.test(id))!;
const bedFp = footprint(bedParts).area;
const close = (a: number, b: number) => expect(a).toBeCloseTo(b, 3);

describe("editing one piece of furniture", () => {
  it("moves it east and north in plan millimetres (north is scene -z)", () => {
    const fp = footprint(editPiece(bedParts, { dx: 300, dy: 200 })).area;
    close(fp[0], bedFp[0] + 0.3);
    close(fp[1], bedFp[1] - 0.2);
  });

  it("a quarter turn swaps its width and depth about its centre", () => {
    const fp = footprint(editPiece(bedParts, { turns: 1 })).area;
    close(fp[2] - fp[0], bedFp[3] - bedFp[1]);
    close(fp[3] - fp[1], bedFp[2] - bedFp[0]);
    close((fp[0] + fp[2]) / 2, (bedFp[0] + bedFp[2]) / 2);
  });

  it("scales within safe limits only", () => {
    const fp = footprint(editPiece(bedParts, { scale: 1.2 })).area;
    close(fp[2] - fp[0], (bedFp[2] - bedFp[0]) * 1.2);
    expect(SCALE_RANGE).toEqual([0.75, 1.25]);
  });

  it("removing it leaves nothing; swapping keeps a model from the same family", () => {
    expect(editPiece(bedParts, { removed: true })).toEqual([]);
    expect(alternativesFor("sofa")).toContain("armchair");
    const sofa = [...pieces0.entries()].find(([, ps]) => ps.some((p) => p.model?.key === "sofa"));
    if (sofa) {
      const swapped = editPiece(sofa[1], { model: "armchair" });
      expect(swapped.some((p) => p.model?.key === "armchair")).toBe(true);
    }
  });
});

describe("the furnished model", () => {
  it("is the model itself when nothing is changed, and never changes the model it starts from", () => {
    expect(applyFurniture(model, plan, emptyDesign())).toBe(model);
    const before = JSON.stringify(model.parts.filter((p) => p.ref?.id === bedItem));
    const d = editFurniture(emptyDesign(), "L0", bedItem, { dx: 300 });
    const edited = applyFurniture(model, plan, d);
    expect(JSON.stringify(model.parts.filter((p) => p.ref?.id === bedItem))).toBe(before);
    close(footprint(pieceParts(edited, 0, bedItem)).area[0], bedFp[0] + 0.3);
  });

  it("a removed piece is gone and listed for restoring", () => {
    const d = editFurniture(emptyDesign(), "L0", bedItem, { removed: true });
    expect(pieceParts(applyFurniture(model, plan, d), 0, bedItem)).toEqual([]);
    expect(removedPieces(d)).toEqual([{ key: `L0|${bedItem}`, scope: "L0", item: bedItem }]);
  });

  it("an added piece is in its room and takes edits like any other", () => {
    const room = plan.floors[0].rooms.find((r) => r.id === "f0_liv1")!;
    const a = { id: "a1", level: 0, storey: null, room_id: room.id, model: "plant_large", x: room.clear.x + 600, y: room.clear.y + 600, turns: 0 };
    const d = { ...emptyDesign(), added: [a] };
    const placed = pieceParts(applyFurniture(model, plan, d), 0, "a1@f0_liv1");
    expect(placed.length).toBe(1);
    const moved = pieceParts(applyFurniture(model, plan, editFurniture(d, "L0", "a1@f0_liv1", { dx: 200 })), 0, "a1@f0_liv1");
    close(footprint(moved).area[0], footprint(placed).area[0] + 0.2);
  });
});

describe("checks before a piece is kept", () => {
  it("a small move inside the room is fine", () => {
    const d = editFurniture(emptyDesign(), "L0", bedItem, { dx: 50 });
    const edited = applyFurniture(model, plan, d);
    const reason = checkPlacement(edited, plan, 0, bedItem, bedParts);
    // a bed against a wall may already touch it; a nudge along it must not be refused for leaving the room
    expect(reason === null || !/outside/.test(reason)).toBe(true);
  });

  it("a move out of the room is refused with the reason", () => {
    const d = editFurniture(emptyDesign(), "L0", bedItem, { dx: 20000 });
    expect(checkPlacement(applyFurniture(model, plan, d), plan, 0, bedItem, bedParts)).toMatch(/outside/);
  });
});

describe("repeated floors", () => {
  const apt = apartment.plan as unknown as BuildingPlan;
  const m = buildModel(apt);
  const p1 = piecesOf(m.parts, 1);
  const [item] = [...p1.keys()];
  const at = (mm: ReturnType<typeof applyFurniture>, s: number) => footprint(pieceParts(mm, s, item)).area[0];

  it("a floor-wide furniture change reaches every storey of the floor", () => {
    const e = applyFurniture(m, apt, editFurniture(emptyDesign(), "L1", item, { dx: 100 }));
    const base = footprint(p1.get(item)!).area[0];
    for (const s of [1, 2, 3]) close(at(e, s), base + 0.1);
  });

  it("an 'only this storey' change leaves the other storeys alone, and keeps stairs and shafts where they are", () => {
    const e = applyFurniture(m, apt, editFurniture(emptyDesign(), "S2", item, { dx: 100 }));
    const base = footprint(p1.get(item)!).area[0];
    close(at(e, 2), base + 0.1);
    close(at(e, 1), base);
    close(at(e, 3), base);
    // storey 2 has parts of its own now, at its own height
    expect(e.storeys.find((s) => s.storey === 2)!.source).toBe(2);
    const stair = (mm: typeof m, s: number) => mm.parts.filter((p) => p.storey === s && p.ref?.kind === "stair").map((p) => [p.box.min[0], p.box.min[2]]);
    expect(stair(e, 2)).toEqual(stair(m, 1));
    expect(e.stairWalks.filter((w) => w.storey === 2).length).toBe(m.stairWalks.filter((w) => w.storey === 1).length);
  });

  it("offers this floor, all its storeys, or one storey alone", () => {
    const keys = scopeOptions({ model: m, storey: 2, level: 1, room: null } as never).map((o) => o.key);
    expect(keys).toEqual(expect.arrayContaining(["b", "f", "s"]));
  });
});

describe("where a finish comes from", () => {
  it("names the nearest scope that sets it", () => {
    let d = setSlot(emptyDesign(), { kind: "building" }, "bedroomFloor", "wood-oak");
    expect(slotValueAt(d, { kind: "room", level: 0, roomId: "f0_bed1" }, "bedroomFloor")).toEqual({ token: "wood-oak", source: "Whole building" });
    d = setSlot(d, { kind: "floor", level: 0 }, "bedroomFloor", "marble-white");
    expect(slotValueAt(d, { kind: "room", level: 0, roomId: "f0_bed1" }, "bedroomFloor").token).toBe("marble-white");
    d = setSlot(d, { kind: "room", level: 0, roomId: "f0_bed1" }, "bedroomFloor", "wood-walnut");
    expect(slotValueAt(d, { kind: "room", level: 0, roomId: "f0_bed1" }, "bedroomFloor")).toEqual({ token: "wood-walnut", source: "Set here" });
    expect(slotValueAt(emptyDesign(), { kind: "building" }, "bedroomFloor").token).toBeNull();
  });
});

describe("floors shown and drag rules", () => {
  it("all floors, up to the selected one, only the current one, or exploded apart", () => {
    expect([...visibleStoreys(model, "exterior", 0, "all")]).toEqual([0, 1]);
    expect([...visibleStoreys(model, "exterior", 0, "upto")]).toEqual([0]);
    expect([...visibleStoreys(model, "exterior", 1, "current")]).toEqual([1]);
    const lift = explodeLift(model, "explode", "exterior");
    expect(lift(1)).toBeGreaterThan(lift(0));
    expect(explodeLift(model, "explode", "walk")(1)).toBe(0);
  });

  it("the Top view is of one floor, whichever is chosen, on every floor; walking and Interior draw them all", () => {
    for (const chosen of ["all", "upto", "current", "explode"] as const) {
      expect(floorViewFor("top", chosen)).toBe("current");
      expect(floorViewFor("walk", chosen)).toBe("all");
      expect(floorViewFor("interior", chosen)).toBe("all");
      expect(floorViewFor("exterior", chosen)).toBe(chosen);
    }
    for (const s of model.storeys) expect([...visibleStoreys(model, "top", s.storey, floorViewFor("top", "all"))]).toEqual([s.storey]);
  });

  it("furniture moves anywhere, a door slides along its wall, an inside wall moves across, an outside wall does not", () => {
    const g = plan.floors[0];
    const door = g.openings.find((o) => o.kind === "door")!;
    const inside = g.walls.find((w) => w.kind === "interior")!;
    const outside = g.walls.find((w) => w.kind === "exterior")!;
    const sel = (kind: string, id: string) => ({ kind, id, level: 0, storey: 0, label: id } as never);
    expect(dragOf(plan, { ...(sel("furniture", bedItem) as object), movable: true } as never)).toEqual({ kind: "furniture", axis: null });
    expect(dragOf(plan, sel("opening", door.id))).toEqual({ kind: "opening", axis: door.orientation === "h" ? "x" : "z" });
    expect(dragOf(plan, sel("wall", inside.id))).toEqual({ kind: "wall", axis: inside.orientation === "h" ? "z" : "x" });
    expect(dragOf(plan, sel("wall", outside.id))).toBeNull();
    // the wall becomes a typed edit the server checks, not a mesh moved on screen
    const cmd = moveWallCommand(g, inside, 300);
    if (cmd) expect(cmd).toMatchObject({ type: "move_wall", level: 0 });
  });
});

describe("the workspace page", () => {
  const open = () => render(
    <ToastProvider>
      <MemoryRouter initialEntries={["/demo/3d?version=1"]}>
        <Routes><Route path="/demo/3d" element={<Plan3DPage demoMode />} /></Routes>
      </MemoryRouter>
    </ToastProvider>,
  );

  it("has the Themes, Interior, Exterior and Selected panels, and a theme previews before it is applied", { timeout: 30000 }, async () => {
    open();
    expect(await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 })).toBeInTheDocument();
    const tabs = screen.getByRole("tablist", { name: "Customise" });
    expect(within(tabs).getAllByRole("tab").map((t) => t.textContent)).toEqual(["Themes", "Interior", "Exterior", "Selected"]);
    const undo = screen.getByRole("button", { name: "Undo" });
    expect(undo).toBeDisabled();
    fireEvent.click(screen.getByText("Scandinavian light").closest("button")!);
    expect(screen.getByText(/Previewing/)).toBeInTheDocument();
    // a preview is not a change yet
    expect(undo).toBeDisabled();
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(undo).not.toBeDisabled();
    fireEvent.click(undo);
    expect(undo).toBeDisabled();
    expect(screen.getByRole("button", { name: "Redo" })).not.toBeDisabled();
  });

  it("switches between Standard and Realistic, as a change that can be undone", async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    const group = screen.getByRole("radiogroup", { name: "Presentation" });
    fireEvent.click(within(group).getByRole("radio", { name: "Realistic" }));
    expect(within(group).getByRole("radio", { name: "Realistic" })).toHaveAttribute("aria-checked", "true");
    fireEvent.keyDown(window, { key: "z", ctrlKey: true });
    expect(within(group).getByRole("radio", { name: "Standard" })).toHaveAttribute("aria-checked", "true");
  });

  it("lists rooms and their objects on the Selected panel when nothing is selected", async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    fireEvent.click(screen.getByRole("tab", { name: /Selected/ }));
    expect(screen.getAllByText(/Living|Bedroom/).length).toBeGreaterThan(0);
  });

  it("selecting an object opens its options, on the Selected tab, even where the panel is folded away", { timeout: 30000 }, async () => {
    open();
    await screen.findByText("3D needs WebGL", undefined, { timeout: 15000 });
    const panel = screen.getByRole("complementary", { name: "Customise" }).parentElement!;
    // folded away below the widest screens until it is asked for
    expect(panel.className).toMatch(/(^|\s)hidden(\s|$)/);
    // the Selected tab lists the rooms; pick a piece of furniture from the living room (the 3D view selects the same way)
    fireEvent.click(screen.getByRole("tab", { name: /Selected/ }));
    fireEvent.click(screen.getAllByRole("button", { name: /Living/ })[0]);
    fireEvent.click(screen.getAllByRole("button", { name: /^Sofa|^Armchair|^Coffee table/ })[0]);
    expect(screen.getByRole("tab", { name: /Selected/ })).toHaveAttribute("aria-selected", "true");
    expect(panel.className).not.toMatch(/(^|\s)hidden(\s|$)/);
    expect(screen.getByRole("region", { name: "Placement" })).toBeInTheDocument();
    // it folds away again, and the next selection opens it again
    fireEvent.click(screen.getByRole("button", { name: "Close the customise panel" }));
    expect(panel.className).toMatch(/(^|\s)hidden(\s|$)/);
    fireEvent.click(screen.getByRole("button", { name: "Clear the selection" }));
    fireEvent.click(screen.getAllByRole("button", { name: /^Sofa|^Armchair|^Coffee table/ })[0]);
    expect(panel.className).not.toMatch(/(^|\s)hidden(\s|$)/);
  });
});

describe("Realistic presentation", () => {
  it("polishes stone, tile, metal and glass, leaves matte paint alone, and switches back exactly", async () => {
    const THREE = await import("three");
    const { applyRealism, POLISH, weakDevice } = await import("../features/viewer3d/realism");
    const granite = new THREE.MeshStandardMaterial({ roughness: 0.2, envMapIntensity: 1.3 });
    granite.name = "counter_stone";
    const paint = new THREE.MeshStandardMaterial({ roughness: 0.9, envMapIntensity: 1 });
    paint.name = "plaster_interior";
    const tex = new THREE.Texture();
    tex.anisotropy = 1;
    paint.map = tex;
    const ms = { counter_stone: granite, plaster_interior: paint };
    applyRealism(ms, true, 16);
    expect(granite.envMapIntensity).toBeCloseTo(1.3 * POLISH.envMapIntensity);
    expect(granite.roughness).toBeCloseTo(0.2 * POLISH.roughness);
    expect(paint.roughness).toBe(0.9);
    expect(tex.anisotropy).toBe(16);
    // applying it twice does not polish twice
    applyRealism(ms, true, 16);
    expect(granite.roughness).toBeCloseTo(0.2 * POLISH.roughness);
    applyRealism(ms, false);
    expect([granite.envMapIntensity, granite.roughness, tex.anisotropy]).toEqual([1.3, 0.2, 1]);
    expect(weakDevice({ hardwareConcurrency: 4 })).toBe(true);
    expect(weakDevice({ hardwareConcurrency: 12, deviceMemory: 16 })).toBe(false);
  });
});

describe("Realistic indoors", () => {
  it("photographs the room the camera stands in, at eye height and clear of its walls; outside a room, none", async () => {
    const { probeSpot, probeDue, PROBE_MOVE } = await import("../features/viewer3d/RoomProbe");
    const living = model.rooms.find((r) => r.storey === 0 && r.type === "living")!;
    const [x0, z0, x1, z1] = living.area;
    const spot = probeSpot(model, 0, x0 + 0.05, (z0 + z1) / 2)!;
    expect(spot.room).toBe(living.id);
    expect(spot.x).toBeGreaterThanOrEqual(x0 + 0.4 - 1e-9); // pulled in from the wall
    expect(spot.y).toBeCloseTo(1.5, 5);
    expect(probeSpot(model, 0, x1 + 50, z1 + 50)).toBeNull();
    // taken again in another room, after a move of a few metres, or when the room's look changes; not otherwise
    const last = { x: spot.x, z: spot.z, room: spot.room, key: "a" };
    expect(probeDue(last, { x: spot.x + 0.5, z: spot.z, room: spot.room }, "a")).toBe(false);
    expect(probeDue(last, { x: spot.x + PROBE_MOVE + 0.1, z: spot.z, room: spot.room }, "a")).toBe(true);
    expect(probeDue(last, { x: spot.x, z: spot.z, room: "other" }, "a")).toBe(true);
    expect(probeDue(last, { x: spot.x, z: spot.z, room: spot.room }, "b")).toBe(true);
  });

  it("mirrors a polished floor, sharper the glossier it is; a matte one not at all", async () => {
    const THREE = await import("three");
    const { mirrorOf, mirrorFloors } = await import("../features/viewer3d/FloorMirror");
    const glossy = mirrorOf(0.1)!;
    const honed = mirrorOf(0.5)!;
    expect(glossy.strength).toBeGreaterThan(honed.strength);
    expect(glossy.blur).toBeLessThan(honed.blur);
    expect(mirrorOf(0.8)).toBeNull();
    const living = model.rooms.find((r) => r.storey === 0 && r.type === "living")!;
    const tile = new THREE.MeshStandardMaterial({ roughness: 0.15 });
    tile.name = "tile_large";
    const carpet = new THREE.MeshStandardMaterial({ roughness: 0.15 });
    carpet.name = "rug_wool";
    const floors = mirrorFloors(model, 0, living.id, { tile_large: tile, rug_wool: carpet }, () => "tile_large");
    expect(floors.length).toBeGreaterThan(0);
    expect(floors.every((f) => f.part.roomId === living.id && f.part.layer === "floor")).toBe(true);
    expect(mirrorFloors(model, 0, living.id, { tile_large: tile, rug_wool: carpet }, () => "rug_wool")).toEqual([]);
    expect(mirrorFloors(model, 0, null, { tile_large: tile }, () => "tile_large")).toEqual([]);
  });
});

describe("Realistic doors", () => {
  it("draws every door leaf as a Blender door, handle at its free edge, fitted to the leaf without squashing it", async () => {
    const THREE = await import("three");
    const { withDoorModels, yawToward } = await import("../features/viewer3d/doors");
    const { MODEL_META } = await import("../features/viewer3d/assets");
    for (const [dx, dz] of [[1, 0], [-1, 0], [0, 1], [0, -1]]) {
      const v = new THREE.Vector3(1, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), yawToward(dx, dz));
      expect(v.x).toBeCloseTo(dx, 6);
      expect(v.z).toBeCloseTo(dz, 6);
    }
    const leaves = model.parts.filter((p) => p.layer === "door" && p.label === "Leaf");
    expect(leaves.length).toBeGreaterThan(1);
    const drawn = withDoorModels(model);
    expect(drawn.parts.some((p) => p.layer === "door" && p.label === "Handle")).toBe(false);
    const centre = (b: { min: number[]; max: number[] }) => new THREE.Vector3((b.min[0] + b.max[0]) / 2, 0, (b.min[2] + b.max[2]) / 2);
    for (const leaf of leaves) {
      const now = drawn.parts.find((p) => p.id === leaf.id)!;
      expect(now.model?.key).toBe(leaf.name.includes("_MainDoor_") ? "door_main" : "door_internal");
      // the model's handle edge (+x) points at where the handle was
      const handle = model.parts.find((p) => p.label === "Handle" && p.id.startsWith(leaf.id.slice(0, leaf.id.lastIndexOf(":") + 1)))!;
      const toHandle = centre(handle.box).sub(centre(leaf.box));
      const edge = new THREE.Vector3(1, 0, 0).applyAxisAngle(new THREE.Vector3(0, 1, 0), now.model!.yaw);
      expect(edge.dot(toHandle)).toBeGreaterThan(0);
      // fitted by the slab: the leaf's thickness is the slab's, near enough (the handles keep their size)
      const fit = MODEL_META[now.model!.key].fit!;
      const thick = Math.min(leaf.box.max[0] - leaf.box.min[0], leaf.box.max[2] - leaf.box.min[2]);
      expect(thick / (fit.max[2] - fit.min[2])).toBeGreaterThan(0.6);
      expect(thick / (fit.max[2] - fit.min[2])).toBeLessThan(1.6);
      // still the same door: same id, room, plan reference and box, so picking and finishes are unchanged
      expect(now.ref).toEqual(leaf.ref);
      expect(now.box).toEqual(leaf.box);
    }
    expect(model.parts.some((p) => p.model?.key === "door_main" || p.model?.key === "door_internal")).toBe(false); // the model itself is untouched
  });

  it("gives a door model the door's finish, keeps its metal, and takes a new finish later", async () => {
    const THREE = await import("three");
    const { dressDoor, DOOR_WOOD } = await import("../features/viewer3d/doors");
    const wood = new THREE.MeshStandardMaterial();
    wood.name = DOOR_WOOD;
    const metal = new THREE.MeshStandardMaterial();
    metal.name = "Brass";
    const group = new THREE.Group();
    const slab = new THREE.Mesh(new THREE.BoxGeometry(), wood);
    const lever = new THREE.Mesh(new THREE.BoxGeometry(), metal);
    group.add(slab, lever);
    const teak = new THREE.MeshStandardMaterial();
    const white = new THREE.MeshStandardMaterial();
    dressDoor(group, teak);
    expect(slab.material).toBe(teak);
    expect(lever.material).toBe(metal);
    dressDoor(group, white);
    expect(slab.material).toBe(white);
    expect(lever.material).toBe(metal);
  });
});

describe("furniture models in the finish the design gives them", () => {
  it("swaps the model's main material for the finish, keeps its relief and its other parts, and comes back exactly", async () => {
    const THREE = await import("three");
    const { dressFurniture, dressedMaterial, MODEL_TEXTURE_REPEAT } = await import("../features/viewer3d/furnitureFinish");
    const pillow = new THREE.MeshStandardMaterial({ normalMap: new THREE.Texture() });
    pillow.name = "modern_arm_chair_01_pillow";
    const legs = new THREE.MeshStandardMaterial();
    legs.name = "modern_arm_chair_01_legs";
    const chair = new THREE.Group();
    const seat = new THREE.Mesh(new THREE.BoxGeometry(), pillow);
    const leg = new THREE.Mesh(new THREE.BoxGeometry(), legs);
    chair.add(seat, leg);
    const rust = new THREE.MeshStandardMaterial({ color: "#c2622f", roughness: 0.9, map: new THREE.Texture() });
    expect(dressFurniture(chair, rust)).toBe(1);
    const worn = seat.material as InstanceType<typeof THREE.MeshStandardMaterial>;
    expect(worn).not.toBe(pillow);
    expect(worn.color.getHexString()).toBe("c2622f");
    expect(worn.roughness).toBeCloseTo(0.9);
    expect(worn.normalMap).toBe(pillow.normalMap); // the folds of the cushion stay
    expect(worn.map?.repeat.x).toBe(MODEL_TEXTURE_REPEAT);
    expect(leg.material).toBe(legs); // the legs keep their own wood
    // one material per pair, shared by every chair in that fabric
    expect(dressedMaterial(pillow, rust)).toBe(worn);
    // a new finish later, then none: its own look back
    const navy = new THREE.MeshStandardMaterial({ color: "#1f2a44" });
    dressFurniture(chair, navy);
    expect((seat.material as InstanceType<typeof THREE.MeshStandardMaterial>).color.getHexString()).toBe("1f2a44");
    expect(dressFurniture(chair, undefined)).toBe(0);
    expect(seat.material).toBe(pillow);
  });

  it("names only materials the furniture models really have", async () => {
    const { readFileSync, readdirSync } = await import("node:fs");
    const { join } = await import("node:path");
    const { DRESSED_MATERIALS } = await import("../features/viewer3d/furnitureFinish");
    const dir = join(__dirname, "..", "..", "public", "3d", "models");
    const names = new Set<string>();
    for (const f of readdirSync(dir).filter((x) => x.endsWith(".glb"))) {
      const b = readFileSync(join(dir, f));
      const json = JSON.parse(b.subarray(20, 20 + b.readUInt32LE(12)).toString("utf8")) as { materials?: { name?: string }[] };
      for (const m of json.materials ?? []) if (m.name) names.add(m.name);
    }
    for (const n of DRESSED_MATERIALS) expect(names, n).toContain(n);
  });
});

describe("the Top view camera", () => {
  it("starts straight down with north up, turns a quarter at a time and tilts without losing its turn", async () => {
    const THREE = await import("three");
    const { TOP, topCameraPosition } = await import("../features/viewer3d/CameraRigs");
    const target = new THREE.Vector3(5, 3, -4);
    const flat = topCameraPosition(target, TOP.flat, 0, 60).sub(target);
    // straight down, a hair to the south (+z), so north (-z) is at the top of the screen
    expect(flat.y).toBeCloseTo(60, 2);
    expect(flat.x).toBeCloseTo(0, 6);
    expect(flat.z).toBeGreaterThan(0);
    // a quarter turn swings that hair to the east or west, keeping the camera over the floor
    const turned = topCameraPosition(target, TOP.flat, Math.PI / 2, 60).sub(target);
    expect(Math.abs(turned.x)).toBeGreaterThan(0);
    expect(turned.z).toBeCloseTo(0, 6);
    // tilted: down at 55° from straight down, still from the side it was turned to
    const tilted = topCameraPosition(target, TOP.tilted, Math.PI / 2, 60).sub(target);
    expect(Math.acos(tilted.y / 60)).toBeCloseTo(TOP.tilted, 6);
    expect(Math.sign(tilted.x)).toBe(Math.sign(turned.x));
    expect(tilted.z).toBeCloseTo(0, 6);
    // zooms well in and out of the fitted plan, and never tilts down to the horizon
    expect(TOP.maxZoom).toBeGreaterThanOrEqual(8);
    expect(TOP.minZoom).toBeLessThan(1);
    expect(TOP.maxTilt).toBeLessThan(Math.PI / 2);
  });
});
