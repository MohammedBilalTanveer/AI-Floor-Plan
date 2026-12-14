// The design reaches the outputs: the GLB export carries the chosen finishes and the edited furniture; a photo shows
// the scene as designed but leaves out the character and the editing aids; the plan's own drawings never see it.

import * as THREE from "three";
import { GLTFLoader } from "three/examples/jsm/loaders/GLTFLoader.js";
import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo.json";
import { buildModel } from "../features/viewer3d/build";
import { editFurniture, emptyDesign, setSlot } from "../features/viewer3d/design/document";
import { applyFurniture, piecesOf } from "../features/viewer3d/design/furnishing";
import { MaterialLibrary } from "../features/viewer3d/design/library";
import { mergeResolved, MergeCache } from "../features/viewer3d/design/merge";
import { makeResolver } from "../features/viewer3d/design/resolve";
import { disposeScene, exportGlb, exportScene } from "../features/viewer3d/exportGlb";
import { hideForPhoto, NO_PHOTO } from "../features/viewer3d/Photo";
import type { BuildingPlan } from "../lib/types";

const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);
const bedItem = [...piecesOf(model.parts, 0).keys()].find((id) => /^bed\d*@/.test(id))!;

/** The export of a design, as the viewer makes it: furniture applied, finishes resolved, their materials made. */
async function exportOf(doc: ReturnType<typeof emptyDesign>) {
  const edited = applyFurniture(model, plan, doc);
  const resolve = makeResolver(doc, plan, edited);
  const library = new MaterialLibrary("plaster");
  const cache = new MergeCache();
  const merged = mergeResolved(edited, edited.parts, resolve, cache);
  for (const id of merged.materials) library.get(id);
  const scene = exportScene(edited, library.all(), () => true, resolve);
  const gltf = await new GLTFLoader().parseAsync(await exportGlb(scene), "");
  disposeScene(scene);
  cache.dispose();
  library.dispose();
  const names: string[] = [];
  const materials = new Set<string>();
  gltf.scene.traverse((o) => {
    names.push(o.name);
    const m = (o as THREE.Mesh).material as THREE.Material | THREE.Material[] | undefined;
    for (const x of m ? (Array.isArray(m) ? m : [m]) : []) materials.add(x.name);
  });
  return { names, materials };
}

describe("the GLB export follows the design", () => {
  it("uses the chosen outside paint, and drops a removed piece of furniture", async () => {
    const plain = await exportOf(emptyDesign());
    expect(plain.materials.has("paint-sage")).toBe(false);
    const bedNodes = (names: string[]) => names.filter((n) => /_(BedBase|Mattress)$/.test(n)).length;
    expect(bedNodes(plain.names)).toBeGreaterThan(0);

    let doc = setSlot(emptyDesign(), { kind: "building" }, "exteriorWall", "paint-sage");
    doc = editFurniture(doc, "L0", bedItem, { removed: true });
    const designed = await exportOf(doc);
    expect(designed.materials.has("paint-sage")).toBe(true);
    expect(bedNodes(designed.names)).toBeLessThan(bedNodes(plain.names));
  }, 30000);
});

describe("a photo", () => {
  it("leaves out the character and the editing aids, and puts them back afterwards", () => {
    const scene = new THREE.Scene();
    const wallMaterial = new THREE.MeshStandardMaterial({ name: "paint-sage" });
    const wall = new THREE.Mesh(new THREE.BoxGeometry(), wallMaterial);
    const character = new THREE.Group();
    character.userData[NO_PHOTO] = true;
    const outline = new THREE.Group();
    outline.userData = { [NO_PHOTO]: true, highlight: true };
    scene.add(wall, character, outline);
    const hidden = hideForPhoto(scene);
    expect(hidden).toEqual([character, outline]);
    expect(wall.visible).toBe(true);
    expect((wall.material as THREE.Material).name).toBe("paint-sage"); // the design's finish, untouched
    for (const o of hidden) o.visible = true;
    expect(character.visible).toBe(true);
  });
});

describe("the plan's drawings", () => {
  it("never carry the design: the design lives beside the plan, not in it", () => {
    const doc = setSlot(emptyDesign(), { kind: "building" }, "exteriorWall", "paint-sage");
    const before = JSON.stringify(plan);
    applyFurniture(model, plan, editFurniture(doc, "L0", bedItem, { dx: 200 }));
    makeResolver(doc, plan, model);
    expect(JSON.stringify(plan)).toBe(before);
    expect(JSON.stringify(plan)).not.toContain("paint-sage");
  });
});
