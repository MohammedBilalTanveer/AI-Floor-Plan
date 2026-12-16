// The detailed (2k) texture tier, the Street view, the theme pictures and the finish swatches.

import fs from "node:fs";
import path from "node:path";
import { fireEvent, render, screen } from "@testing-library/react";
import * as THREE from "three";
import { describe, expect, it } from "vitest";
import demo from "../fixtures/demo.json";
import { MODEL_META, TEXTURE_META, type TextureKey } from "../features/viewer3d/assets";
import { buildModel } from "../features/viewer3d/build";
import { THEMES, tokenOf, TOKENS } from "../features/viewer3d/design/catalog";
import { originalFinishes } from "../features/viewer3d/design/resolve";
import { baseSpec, materialFromSpec, setTextureDetail } from "../features/viewer3d/materials";
import { EYE, FOV, framing, sideVectors } from "../features/viewer3d/navigation";
import { applyRealism } from "../features/viewer3d/realism";
import { Swatch, swatchStyle } from "../features/viewer3d/workspace/Swatches";
import { ThemePicture } from "../features/viewer3d/workspace/ThemePicture";
import { livePicture, pictureUrl } from "../features/viewer3d/workspace/themePictures";
import { frontModels, frontPieces, pictureFinishes, roomModels, roomPieces } from "../features/viewer3d/workspace/themeScene";
import type { BuildingPlan } from "../lib/types";

const PUBLIC = path.join(__dirname, "..", "..", "public");
const plan = demo.candidate.plan as unknown as BuildingPlan;
const model = buildModel(plan);

describe("the detailed texture tier", () => {
  it("has a 2k colour, relief and roughness map (and an occlusion map) on disk for every texture set", () => {
    const keys = Object.keys(TEXTURE_META) as TextureKey[];
    expect(keys.length).toBeGreaterThan(10);
    for (const key of keys) {
      const hd = TEXTURE_META[key].hd;
      expect(hd, key).toBeDefined();
      for (const map of ["diff", "nor", "rough"] as const) {
        const file = hd![map];
        expect(file, `${key} ${map}`).toMatch(/^\/?3d\/textures\/hd\/.+\.webp$/);
        const full = path.join(PUBLIC, file!.replace(/^\//, ""));
        expect(fs.existsSync(full), full).toBe(true);
        // larger than the standard map it replaces
        const std = TEXTURE_META[key].maps[map];
        if (std) expect(fs.statSync(full).size, `${key} ${map}`).toBeGreaterThan(fs.statSync(path.join(PUBLIC, std.replace(/^\//, ""))).size);
      }
      if (hd!.ao) expect(fs.existsSync(path.join(PUBLIC, hd!.ao.replace(/^\//, "")))).toBe(true);
    }
  });

  it("swaps a material to its detailed maps (with occlusion) and back, at the asked filtering", () => {
    const m = materialFromSpec("tile", { color: "#ffffff", roughness: 0.4, tex: "vitrified" as TextureKey });
    const st = m.userData.tex as { std: Record<string, THREE.Texture>; fine: Record<string, THREE.Texture>; fineAsked: boolean };
    const std = { diff: new THREE.Texture(), nor: new THREE.Texture(), rough: new THREE.Texture() };
    const fine = { diff: new THREE.Texture(), nor: new THREE.Texture(), rough: new THREE.Texture(), ao: new THREE.Texture() };
    Object.assign(st.std, std);
    Object.assign(st.fine, fine);

    setTextureDetail(m, false, 8);
    expect([m.map, m.normalMap, m.roughnessMap, m.aoMap]).toEqual([std.diff, std.nor, std.rough, null]);

    setTextureDetail(m, true, 16);
    expect(st.fineAsked).toBe(true);
    expect([m.map, m.normalMap, m.roughnessMap, m.aoMap]).toEqual([fine.diff, fine.nor, fine.rough, fine.ao]);
    expect(m.map!.anisotropy).toBe(16);

    setTextureDetail(m, false, 8);
    expect([m.map, m.aoMap]).toEqual([std.diff, null]);
    expect(m.map!.anisotropy).toBe(8);
  });

  it("uses the detailed tier in Realistic mode only where the device is not stepped down", () => {
    const m = materialFromSpec("tile", { color: "#ffffff", roughness: 0.4, tex: "vitrified" as TextureKey });
    const st = m.userData.tex as { std: Record<string, THREE.Texture>; fine: Record<string, THREE.Texture> };
    st.std.diff = new THREE.Texture();
    st.fine.diff = new THREE.Texture();
    applyRealism({ tile: m }, true, 16, true);
    expect(m.map).toBe(st.fine.diff);
    applyRealism({ tile: m }, false);
    expect(m.map).toBe(st.std.diff);
    applyRealism({ tile: m }, true, 16, false);
    expect(m.map).toBe(st.std.diff);
    applyRealism({ tile: m }, false);
  });
});

describe("the street view", () => {
  const fr = framing(model, plan, "exterior", 0, null, "street");
  const road = sideVectors(plan.plot.road_side).front;
  const [px0, pz0, px1, pz1] = model.plot;
  const ground = -model.heights.plinth;

  it("stands across the road at eye height, a little to one side, looking at the house", () => {
    expect(fr.position.y).toBeCloseTo(ground + EYE, 5);
    // beyond the plot's road edge
    const edge = road[0] > 0.5 ? px1 : road[0] < -0.5 ? -px0 : road[1] > 0.5 ? pz1 : -pz0;
    expect(fr.position.x * road[0] + fr.position.z * road[1]).toBeGreaterThan(edge + 5);
    // looking back toward the house, not straight on
    const d = new THREE.Vector3().subVectors(fr.target, fr.position).setY(0).normalize();
    const along = d.x * road[0] + d.z * road[1];
    expect(along).toBeLessThan(-0.85);
    expect(along).toBeGreaterThan(-0.999);
    // looking level: never up (the orbit camera cannot), barely down
    expect(fr.target.y).toBeLessThanOrEqual(fr.position.y);
    expect(fr.position.y - fr.target.y).toBeLessThan(0.5);
  });

  it("is far enough back for the whole house, roof included, to fit in the view", () => {
    const top = Math.max(...model.parts.filter((p) => p.layer === "roof" || p.layer === "ext_wall").map((p) => p.box.max[1]));
    const [fx0, fz0, fx1, fz1] = model.footprint;
    const face = road[0] > 0.5 ? fx1 : road[0] < -0.5 ? -fx0 : road[1] > 0.5 ? fz1 : -fz0;
    const away = fr.position.x * road[0] + fr.position.z * road[1] - face;
    const up = (Math.atan2(top - fr.position.y, away) * 180) / Math.PI;
    expect(up).toBeLessThan(FOV / 2);
  });
});

describe("the theme pictures", () => {
  it("draws each theme with its own finishes, on a room and on a house front", () => {
    const modern = THEMES.find((t) => t.id === "modern") ?? THEMES[0];
    const other = THEMES.find((t) => t.id !== modern.id && t.finishes.livingFloor && t.finishes.livingFloor !== modern.finishes.livingFloor)!;
    const room = roomPieces();
    const floorAt = room.findIndex((p) => p.slot === "livingFloor");
    expect(pictureFinishes(modern.id, "room")[floorAt]).toBe(modern.finishes.livingFloor ?? room[floorAt].fallback);
    expect(pictureFinishes(other.id, "room")[floorAt]).toBe(other.finishes.livingFloor);
    // every finish drawn is a catalogue finish or a base material the viewer has
    for (const t of THEMES) {
      for (const kind of ["room", "front"] as const) {
        for (const id of pictureFinishes(t.id, kind)) expect(tokenOf(id) ?? baseSpec(id as never), `${t.id} ${kind} ${id}`).toBeTruthy();
      }
    }
    const front = frontPieces();
    expect(front.some((p) => p.slot === "exteriorWall")).toBe(true);
    expect(front.some((p) => p.slot === "mainDoor")).toBe(true);
    expect(room.some((p) => p.slot === "featureWall")).toBe(true);
  });

  it("dresses the real furniture models in the theme's fabric and cabinetry", () => {
    for (const m of [...roomModels(), ...frontModels()]) expect(MODEL_META[m.key], m.key).toBeTruthy();
    const room = roomModels();
    expect(room.find((m) => m.key === "sofa")?.slot).toBe("sofaFabric");
    expect(room.find((m) => m.key === "coffee_table")?.slot).toBe("cabinetry");
  });

  it("has a path-traced picture of every theme, on a room and on a house front, on disk", () => {
    for (const t of THEMES) {
      for (const kind of ["room", "front"] as const) {
        const url = pictureUrl(t.id, kind);
        expect(url).toBe(`/3d/themes/${t.id}-${kind}.webp`);
        const file = path.join(PUBLIC, url);
        expect(fs.existsSync(file), file).toBe(true);
        // a real picture, not a placeholder
        expect(fs.statSync(file).size, file).toBeGreaterThan(15_000);
      }
    }
  });

  it("shows the picture, and where it fails and WebGL cannot draw either, the theme's swatches", async () => {
    await expect(livePicture(THEMES[0].id, "room")).resolves.toBeNull();
    const { container } = render(<ThemePicture themeId={THEMES[0].id} name={THEMES[0].name} />);
    const img = screen.getByRole("img", { name: `${THEMES[0].name}: a living room in this theme` });
    expect(img).toHaveAttribute("src", pictureUrl(THEMES[0].id, "room"));
    expect(img).toHaveAttribute("loading", "lazy");
    fireEvent.error(img);
    expect(await screen.findByRole("img", { name: `${THEMES[0].name}: its finishes` })).toBeInTheDocument();
    expect(container.querySelector("img")).toBeNull();
  });
});

describe("the finish swatches", () => {
  it("show the material's own photo: as it is for natural scans, tinted by the colour for paints and tiles", () => {
    const scan = TOKENS.find((t) => t.tex && !t.plain && !TEXTURE_META[t.tex].tint && !t.texColor)!;
    const s1 = swatchStyle(scan, 36);
    expect(String(s1.backgroundImage)).toContain(TEXTURE_META[scan.tex!].maps.diff);
    expect(s1.backgroundBlendMode).toBeUndefined();

    const tinted = TOKENS.find((t) => t.tex && !t.plain && TEXTURE_META[t.tex].tint)!;
    const s2 = swatchStyle(tinted, 36);
    expect(s2.backgroundColor).toBe(tinted.color);
    expect(s2.backgroundBlendMode).toBe("overlay");

    const paint = TOKENS.find((t) => !t.tex)!;
    const s3 = swatchStyle(paint, 36);
    expect(s3.backgroundImage).toBeUndefined();
    expect(s3.backgroundColor).toBe(paint.color);
  });

  it("show a surface's original material where no finish is chosen", () => {
    const originals = originalFinishes(plan, model);
    expect(originals.get("interiorWall")).toBeDefined();
    expect(originals.get("livingFloor")).toBeDefined();
    expect(originals.get("exteriorWall")).toBeDefined();
    const key = originals.get("livingFloor")!;
    const { container } = render(<Swatch id={null} original={key} />);
    const el = container.querySelector("span") as HTMLElement;
    const spec = baseSpec(key)!;
    if (spec.tex && !spec.plain) expect(el.style.backgroundImage).toContain(TEXTURE_META[spec.tex].maps.diff);
    else expect(el.style.backgroundColor).not.toBe("");
    // with neither, the empty pattern
    const none = render(<Swatch id={null} />).container.querySelector("span") as HTMLElement;
    expect(none.style.background).toContain("repeating-linear-gradient");
  });
});
