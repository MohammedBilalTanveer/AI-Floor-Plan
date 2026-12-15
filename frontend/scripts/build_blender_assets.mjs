// Builds the 3D view's own fixtures in Blender and the walkthrough character, and adds them to the asset manifest.
//
//   fixtures  -> blender/fixtures.py run in Blender (background, factory settings) -> raw GLB per fixture
//               -> glTF-Transform: dedup, flatten, join, weld, prune, meshopt  -> public/3d/models/<key>.glb
//   character -> Kenney Mini Characters (CC0) GLB with its external texture -> texture embedded (WebP), only the
//               idle / walk / sprint clips kept, meshopt -> public/3d/characters/walker.glb
//
// Writes each fixture's size to src/features/viewer3d/assets.json (source "blender:<key>"), the character's to its
// "characters" group, and rewrites public/3d/LICENSES.md.
//
//   npm run assets:blender                 every fixture and the character
//   npm run assets:blender -- wc hob       only those fixtures
//
// BLENDER   path to blender(.exe)          default: ../_tools/blender-4.2.23-windows-x64/blender.exe beside the repo
// KENNEY    folder of the Mini Characters pack ("Models/GLB format" inside it)
// CHARACTER which character of the pack    default: character-male-a
import { execFileSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, flatten, getBounds, join, meshopt, prune, textureCompress, weld } from "@gltf-transform/functions";
import { MeshoptEncoder } from "meshoptimizer";
import sharp from "sharp";
import { licenses } from "./asset_licenses.mjs";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const REPO = path.resolve(ROOT, "..");
const OUT = path.join(ROOT, "public", "3d");
const MANIFEST = path.join(ROOT, "src", "features", "viewer3d", "assets.json");
const TOOLS = path.resolve(REPO, "..", "_tools");
const BLENDER = process.env.BLENDER ?? path.join(TOOLS, "blender-4.2.23-windows-x64", process.platform === "win32" ? "blender.exe" : "blender");
const KENNEY = process.env.KENNEY ?? path.join(TOOLS, "kenney", "x");
const CHARACTER = process.env.CHARACTER ?? "character-male-a";
const FIXTURES = ["wc", "basin", "hob", "kitchen_sink", "split_ac", "geyser", "fridge", "door_internal", "door_main"];
const CLIPS = ["idle", "walk", "sprint"];

const round = (v) => Math.round(v * 1e4) / 1e4;
const io = () => new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ "meshopt.encoder": MeshoptEncoder });

async function fixtures(keys, tmp) {
  if (!fs.existsSync(BLENDER)) throw new Error(`Blender not found at ${BLENDER} (set BLENDER)`);
  const raw = path.join(tmp, "raw");
  const log = execFileSync(BLENDER, ["--background", "--factory-startup", "--python", path.join(ROOT, "blender", "fixtures.py"), "--", raw, ...keys],
    { encoding: "utf8", stdio: ["ignore", "pipe", "pipe"], maxBuffer: 64 << 20 });
  const tris = Object.fromEntries([...log.matchAll(/^FIXTURE (\S+) .* triangles=(\d+)$/gm)].map((m) => [m[1], Number(m[2])]));
  // a door's slab, to fit it to the leaf's box without squashing the handles that stand proud of it
  const fit = Object.fromEntries([...log.matchAll(/^FIT (\S+) (.+)$/gm)].map((m) => {
    const v = m[2].trim().split(/\s+/).map(Number);
    return [m[1], { min: v.slice(0, 3).map(round), max: v.slice(3, 6).map(round) }];
  }));
  const out = {};
  for (const key of keys) {
    const file = path.join(raw, `${key}.glb`);
    if (!fs.existsSync(file)) throw new Error(`Blender wrote no ${key}.glb:\n${log.slice(-2000)}`);
    const doc = await io().read(file);
    await doc.transform(dedup(), flatten(), join(), weld(), prune());
    const { min, max } = getBounds(doc.getRoot().getDefaultScene());
    if (Math.abs(min[1]) > 0.002) throw new Error(`${key}: its base is at y=${min[1]}, not on the floor`);
    await doc.transform(meshopt({ encoder: MeshoptEncoder, level: "medium" }));
    const dest = path.join(OUT, "models", `${key}.glb`);
    await io().write(dest, doc);
    out[key] = { source: `blender:${key}`, file: `/3d/models/${key}.glb`, min: min.map(round), max: max.map(round),
      bytes: fs.statSync(dest).size, triangles: tris[key] ?? null, ...(fit[key] ? { fit: fit[key] } : {}) };
  }
  return out;
}

async function character() {
  const src = path.join(KENNEY, "Models", "GLB format", `${CHARACTER}.glb`);
  if (!fs.existsSync(src)) throw new Error(`Kenney character not found at ${src} (set KENNEY)`);
  const doc = await io().read(src);
  // only the clips the walkthrough plays
  for (const a of doc.getRoot().listAnimations()) if (!CLIPS.includes(a.getName())) a.dispose();
  await doc.transform(prune(), dedup(), textureCompress({ encoder: sharp, targetFormat: "webp", quality: 90 }));
  const { min, max } = getBounds(doc.getRoot().getDefaultScene());
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: "medium" }));
  const dest = path.join(OUT, "characters", "walker.glb");
  fs.mkdirSync(path.dirname(dest), { recursive: true });
  await io().write(dest, doc);
  const clips = doc.getRoot().listAnimations().map((a) => a.getName());
  for (const c of CLIPS) if (!clips.includes(c)) throw new Error(`${CHARACTER} has no "${c}" clip`);
  return { walker: { source: `kenney:${CHARACTER}`, file: "/3d/characters/walker.glb", min: min.map(round), max: max.map(round),
    clips, bytes: fs.statSync(dest).size } };
}

async function main() {
  await MeshoptEncoder.ready;
  const asked = process.argv.slice(2);
  const keys = asked.length ? asked.filter((k) => FIXTURES.includes(k)) : FIXTURES;
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "planwright-blender-"));
  const manifest = JSON.parse(fs.readFileSync(MANIFEST, "utf8"));
  try {
    if (keys.length) Object.assign(manifest.models, await fixtures(keys, tmp));
    if (!asked.length || asked.includes("character")) manifest.characters = await character();
  } finally {
    fs.rmSync(tmp, { recursive: true, force: true });
  }
  manifest.models = Object.fromEntries(Object.entries(manifest.models).sort(([a], [b]) => a.localeCompare(b)));
  fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 2) + "\n");
  fs.writeFileSync(path.join(OUT, "LICENSES.md"), licenses(manifest));
  // the backend checks design documents against the model ids: keep its copy in step
  execFileSync(process.execPath, [path.join(ROOT, "scripts", "sync_design_catalog.mjs")], { cwd: ROOT, stdio: "inherit" });
  for (const k of keys) console.log(`models/${k}`, `${(manifest.models[k].bytes / 1024).toFixed(0)} KB`, `${manifest.models[k].triangles} tris`);
  if (manifest.characters) console.log("characters/walker", `${(manifest.characters.walker.bytes / 1024).toFixed(0)} KB`, manifest.characters.walker.clips.join(","));
}

main().catch((e) => { console.error(e.message); process.exitCode = 1; });
