import { describe, expect, it } from "vitest";
import apartment from "../fixtures/apartment.json";
import demo from "../fixtures/demo.json";
import { buildModel } from "../features/viewer3d/build";
import { isValidToken, LEGACY_THEME, paintToken, SLOT_BY_ID, THEMES, TOKEN_BY_ID, tokenOf } from "../features/viewer3d/design/catalog";
import {
  applyTheme, emptyDesign, objectKey, reconcile, resetAll, resetScope, sanitizeDesign, setObject, setSlot, targetOf, wallFingerprint,
} from "../features/viewer3d/design/document";
import { MaterialLibrary } from "../features/viewer3d/design/library";
import { MergeCache, mergeResolved } from "../features/viewer3d/design/merge";
import { makeResolver, slotOf } from "../features/viewer3d/design/resolve";
import type { Part } from "../features/viewer3d/model";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const g = plan.floors.find((f) => f.level === 0)!;
const bed1 = g.rooms.find((r) => r.id === "f0_bed1")!;
const living = g.rooms.find((r) => r.type === "living")!;
const floorOf = (roomId: string, storey = 0) => model.parts.find((p) => p.ref?.kind === "floor" && p.ref.id === roomId && p.storey === storey)!;
const extWall = model.parts.find((p) => p.ref?.kind === "wall" && p.ref.component === "body" && p.material === "plaster_exterior" && p.storey === 0)!;
const otherExtWall = model.parts.find((p) => p.ref?.kind === "wall" && p.ref.component === "body" && p.material === "plaster_exterior" && p.storey === 0
  && p.ref.id !== extWall.ref!.id)!;

describe("the finish catalogue", () => {
  it("has themes that only use real finishes and real slots, and keeps the five original styles", () => {
    expect(THEMES.length).toBeGreaterThanOrEqual(12);
    for (const t of THEMES) {
      for (const [slot, token] of Object.entries(t.finishes)) {
        expect(SLOT_BY_ID.has(slot as never), `${t.id}: ${slot}`).toBe(true);
        expect(TOKEN_BY_ID.has(token!), `${t.id}: ${token}`).toBe(true);
      }
    }
    expect(Object.keys(LEGACY_THEME).sort()).toEqual(["brick", "concrete", "plaster", "traditional", "warm"]);
  });

  it("accepts catalogue ids and custom paints, and refuses URLs, paths and unknown ids", () => {
    expect(isValidToken("wood-oak")).toBe(true);
    expect(isValidToken(paintToken("#A1B2C3", "satin"))).toBe(true);
    for (const bad of ["https://evil.example/t.png", "../../etc/passwd", "wood-oak<script>", "paint:#12345", "paint:red", "", null, 3]) {
      expect(isValidToken(bad)).toBe(false);
    }
    expect(tokenOf("paint:#a1b2c3:gloss")!.roughness).toBeLessThan(0.5);
  });
});

describe("which surface a finish slot covers", () => {
  it("gives a bedroom floor the bedroom slot, an outside wall the exterior slot, a door leaf the door slot", () => {
    expect(slotOf(floorOf(bed1.id), "bedroom")).toBe("bedroomFloor");
    expect(slotOf(floorOf(living.id), "living")).toBe("livingFloor");
    expect(slotOf(extWall, undefined)).toBe("exteriorWall");
    const leaf = model.parts.find((p) => p.ref?.kind === "opening" && p.ref.component === "leaf")!;
    expect(slotOf(leaf, undefined, "door")).toBe("internalDoor");
    expect(slotOf(leaf, undefined, "main_door")).toBe("mainDoor");
  });
});

describe("resolving finishes: narrower scopes win", () => {
  it("leaves the original look when the design is empty", () => {
    const r = makeResolver(emptyDesign(), plan, model);
    expect(model.parts.every((p) => r(p, p.storey) === p.material)).toBe(true);
  });

  it("applies a theme to the whole building, then a floor theme only to that floor, then a room only to that room", () => {
    let d = applyTheme(emptyDesign(), "luxury-neutral", { kind: "building" });
    let r = makeResolver(d, plan, model);
    expect(r(floorOf(living.id), 0)).toBe("marble-white");
    expect(r(floorOf(bed1.id), 0)).toBe("wood-walnut");
    d = applyTheme(d, "earthy-terracotta", { kind: "floor", level: 1 });
    r = makeResolver(d, plan, model);
    const upperLounge = model.parts.find((p) => p.ref?.kind === "floor" && p.storey === 1 && p.ref.id === "f1_lounge1")!;
    expect(r(upperLounge, 1)).toBe("terracotta-tile");
    expect(r(floorOf(living.id), 0)).toBe("marble-white"); // the ground floor keeps the building theme
    d = setSlot(d, { kind: "room", level: 0, roomId: bed1.id }, "bedroomFloor", "wood-oak");
    r = makeResolver(d, plan, model);
    expect(r(floorOf(bed1.id), 0)).toBe("wood-oak");
    expect(r(floorOf("f0_bed2"), 0)).toBe("wood-walnut");
  });

  it("changes one wall without changing the others, and keeps it when a broad theme is applied later", () => {
    let d = setObject(emptyDesign(), "L0", targetOf(extWall.ref!, extWall.material), "brick-red",
      { fp: wallFingerprint(g.walls.find((w) => w.id === extWall.ref!.id)!) });
    d = applyTheme(d, "scandinavian-light", { kind: "building" });
    const r = makeResolver(d, plan, model);
    expect(r(extWall, 0)).toBe("brick-red");
    expect(r(otherExtWall, 0)).toBe("ext-white");
    // "replace all custom finishes" clears it too
    const replaced = applyTheme(d, "scandinavian-light", { kind: "building" }, true);
    expect(makeResolver(replaced, plan, model)(extWall, 0)).toBe("ext-white");
  });

  it("goes back to the parent when an object or a scope is reset", () => {
    let d = applyTheme(emptyDesign(), "modern", { kind: "building" });
    const target = targetOf(floorOf(bed1.id).ref!, "wood_floor_light");
    d = setObject(d, "L0", target, "marble-nero");
    expect(makeResolver(d, plan, model)(floorOf(bed1.id), 0)).toBe("marble-nero");
    d = setObject(d, "L0", target, null);
    expect(makeResolver(d, plan, model)(floorOf(bed1.id), 0)).toBe("wood-laminate-light");
    d = setSlot(d, { kind: "floor", level: 0 }, "bedroomFloor", "wood-teak");
    d = resetScope(d, { kind: "floor", level: 0 });
    expect(makeResolver(d, plan, model)(floorOf(bed1.id), 0)).toBe("wood-laminate-light");
    expect(makeResolver(resetAll(d), plan, model)(floorOf(bed1.id), 0)).toBe("wood_floor_light");
  });

  it("keeps the texture scale and turn of one object as its own material id", () => {
    const d = setObject(emptyDesign(), "L0", targetOf(floorOf(bed1.id).ref!, "wood_floor_light"), "wood-oak", { uv_scale: 2, uv_rotation: 90 });
    expect(makeResolver(d, plan, model)(floorOf(bed1.id), 0)).toBe("wood-oak~2~90");
  });
});

describe("repeated floors: linked by default, one storey on its own when asked", () => {
  const apt = apartment.plan as unknown as BuildingPlan;
  const m = buildModel(apt);
  const aFloor = m.parts.find((p) => p.ref?.kind === "floor" && p.storey === 1 && p.layer === "floor")!;

  it("a floor finish reaches every storey that repeats it", () => {
    const d = setSlot(emptyDesign(), { kind: "floor", level: 1 }, slotOf(aFloor, apt.floors[1].rooms.find((x) => x.id === aFloor.ref!.id)!.type)!, "marble-white");
    const r = makeResolver(d, apt, m);
    expect([1, 2, 3].map((s) => r(aFloor, s))).toEqual(["marble-white", "marble-white", "marble-white"]);
  });

  it("an 'only this storey' finish changes that storey alone", () => {
    const slot = slotOf(aFloor, apt.floors[1].rooms.find((x) => x.id === aFloor.ref!.id)!.type)!;
    const d = setSlot(emptyDesign(), { kind: "floor", level: 1, storey: 2 }, slot, "wood-walnut");
    const r = makeResolver(d, apt, m);
    expect(r(aFloor, 2)).toBe("wood-walnut");
    expect(r(aFloor, 1)).toBe(aFloor.material);
    expect(r(aFloor, 3)).toBe(aFloor.material);
  });

  it("repeated storeys with the same finishes share merged geometry; a storey of its own gets its own", () => {
    const cache = new MergeCache();
    const same = mergeResolved(m, m.parts, makeResolver(emptyDesign(), apt, m), cache);
    const g1 = same.byStorey.get(1)!.map((x) => x.geometry);
    const g3 = same.byStorey.get(3)!.map((x) => x.geometry);
    expect(g3).toEqual(g1);
    const slot = slotOf(aFloor, apt.floors[1].rooms.find((x) => x.id === aFloor.ref!.id)!.type)!;
    const own = mergeResolved(m, m.parts, makeResolver(setSlot(emptyDesign(), { kind: "floor", level: 1, storey: 3 }, slot, "wood-walnut"), apt, m), cache);
    expect(own.byStorey.get(3)!.map((x) => x.material)).toContain("wood-walnut");
    expect(own.byStorey.get(1)!.map((x) => x.material)).not.toContain("wood-walnut");
    cache.dispose();
  });
});

describe("a finish change re-merges only what it touches", () => {
  it("rebuilds one or two groups for one wall's new finish, not the building", () => {
    const cache = new MergeCache();
    const r0 = makeResolver(emptyDesign(), plan, model);
    mergeResolved(model, model.parts, r0, cache);
    const all = cache.built;
    const d = setObject(emptyDesign(), "L0", targetOf(extWall.ref!, extWall.material), "brick-red");
    const after = mergeResolved(model, model.parts, makeResolver(d, plan, model), cache);
    // the outside-wall group of that storey (without the wall) and the new brick group
    expect(cache.built).toBeLessThanOrEqual(2);
    expect(all).toBeGreaterThan(20);
    expect(after.materials.has("brick-red")).toBe(true);
    cache.dispose();
  });

  it("makes a material only for finishes in use and frees it again", () => {
    const lib = new MaterialLibrary("plaster");
    const m = lib.get("wood-oak~2~90");
    expect(m.name).toBe("wood-oak~2~90");
    expect(lib.get("wood-oak~2~90")).toBe(m);
    expect(lib.get("no-such-finish")).toBe(lib.base.plaster_interior);
    lib.prune(new Set());
    expect(Object.keys(lib.all())).not.toContain("wood-oak~2~90");
    lib.dispose();
  });
});

describe("loading a design and fitting it to a new plan version", () => {
  it("drops anything unknown or malformed", () => {
    const d = sanitizeDesign({
      theme: "luxury-neutral", building: { slots: { exteriorWall: "brick-red", nonsense: "x", interiorWall: "https://x/y.png" } },
      objects: { "L0|wall:L0-W1": { token: "brick-red" }, "L0|wall:L0-W2": { token: "../x" }, "bad key with spaces": { token: "brick-red" } },
      furniture: { "L0|bed1@f0_bed1": { dx: 300, turns: 5, model: "../../hack" } },
      views: [{ id: "v1", name: "Front", mode: "exterior", storey: 0, position: [1, 2, 3], target: [0, 0, 0] }, { id: "v2" }],
    });
    expect(d.theme).toBe("luxury-neutral");
    expect(d.building.slots).toEqual({ exteriorWall: "brick-red" });
    expect(Object.keys(d.objects)).toEqual(["L0|wall:L0-W1"]);
    expect(d.furniture["L0|bed1@f0_bed1"]).toEqual({ dx: 300 });
    expect(d.views.map((v) => v.id)).toEqual(["v1"]);
    expect(sanitizeDesign("garbage")).toEqual(emptyDesign());
  });

  it("follows a wall to its new id after a geometry edit, and marks a finish stale when its wall is gone", () => {
    const wall = g.walls.find((w) => w.kind === "interior" && w.rooms.length === 2)!;
    const d = setObject(emptyDesign(), "L0", `wall:${wall.id}`, "paint-sage", { fp: wallFingerprint(wall) });
    // the same wall renumbered by a rebuild
    const renumbered = JSON.parse(JSON.stringify(plan)) as BuildingPlan;
    renumbered.floors[0].walls = renumbered.floors[0].walls.map((w) => (w.id === wall.id ? { ...w, id: "L0-W999" } : w));
    const moved = reconcile(d, renumbered);
    expect(moved.remapped).toBe(1);
    expect(moved.doc.objects[objectKey("L0", "wall:L0-W999")]?.token).toBe("paint-sage");
    // the wall removed: kept as stale, never attached to another wall
    const gone = JSON.parse(JSON.stringify(plan)) as BuildingPlan;
    gone.floors[0].walls = gone.floors[0].walls.filter((w) => w.id !== wall.id);
    const r = reconcile(d, gone);
    expect(r.stale).toEqual([`L0|wall:${wall.id}`]);
    expect(r.remapped).toBe(0);
  });

  it("does not draw a wall finish on a different wall that took its id", () => {
    const wall = g.walls.find((w) => w.kind === "interior" && w.rooms.length === 2)!;
    const target = `wall:${wall.id}`;
    const d = setObject(emptyDesign(), "L0", target, "paint-navy", { fp: "v|interior|someone,else" });
    const part = model.parts.find((p) => p.ref?.kind === "wall" && p.ref.id === wall.id && p.storey === 0) as Part;
    expect(makeResolver(d, plan, model)(part, 0)).not.toBe("paint-navy");
  });
});
