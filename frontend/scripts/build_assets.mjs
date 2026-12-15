// Downloads the 3D view's photo-real assets (all CC0, from Poly Haven) and compresses them for the web:
//   models   -> public/3d/models/<key>.glb   (meshopt geometry, WebP textures at 512 px)
//   textures -> public/3d/textures/<key>_{diff,nor,rough}.webp (photo-scanned PBR sets, plus a generated set
//               for plain vitrified floor tiles, which no scan shows without stains or a rustic pattern)
//   skies    -> public/3d/hdri/<key>.hdr (1k, lighting) + <key>_bg.webp (background picture)
// and writes what the viewer needs to place them (sizes, real-world tile sizes, sun directions) to
// src/features/viewer3d/assets.json, plus public/3d/LICENSES.md.
//
// npm run assets            build everything
// npm run assets -- sofa    rebuild only the keys given (the manifest keeps the others)
// npm run assets -- --hd    only the detailed texture tier for Realistic mode (textures/hd/<key>_{diff,nor,rough,ao}.webp,
//                           from Poly Haven's 2k scans: colour and relief at 2048 px, roughness and ambient occlusion at
//                           1024), added to each texture's manifest entry as "hd"; models, skies and the standard maps
//                           are left as they are. With keys, only those sets.
//
// Downloads land in a fresh temporary directory and are checked against Poly Haven's MD5 sums.
import { createHash } from "node:crypto";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";
import { NodeIO } from "@gltf-transform/core";
import { ALL_EXTENSIONS } from "@gltf-transform/extensions";
import { dedup, flatten, getBounds, join, meshopt, prune, simplify, textureCompress, weld } from "@gltf-transform/functions";
import { MeshoptEncoder, MeshoptSimplifier } from "meshoptimizer";
import sharp from "sharp";
import { licenses } from "./asset_licenses.mjs";
import { RGBELoader } from "three/examples/jsm/loaders/RGBELoader.js";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const OUT = path.join(ROOT, "public", "3d");
const MANIFEST = path.join(ROOT, "src", "features", "viewer3d", "assets.json");
const API = "https://api.polyhaven.com";

// key -> Poly Haven id; `simplify` keeps that share of the triangles for dense scans.
const MODELS = {
  sofa: { id: "Sofa_01" },
  armchair: { id: "modern_arm_chair_01" },
  coffee_table: { id: "modern_coffee_table_01" },
  dining_chair: { id: "dining_chair_02" },
  bedside: { id: "side_table_01" },
  console: { id: "modern_wooden_cabinet" },
  plant_large: { id: "potted_plant_02", simplify: 0.5 },
  plant_small: { id: "potted_plant_04", simplify: 0.5 },
  fan: { id: "ceiling_fan" },
  pendant: { id: "modern_ceiling_lamp_01" },
  frame: { id: "hanging_picture_frame_02" },
  cushions: { id: "throw_pillows_01" },
  vase: { id: "ceramic_vase_01" },
  bookshelf: { id: "wooden_display_shelves_01" },
  diya: { id: "brass_diya_lantern" },
  terrace_set: { id: "outdoor_table_chair_set_01" },
  planter: { id: "planter_box_01", simplify: 0.5 },
  aircon: { id: "exterior_aircon_unit", simplify: 0.5 },
};

// key -> Poly Haven id; `tint` sets keep only their pattern: the viewer divides the paint colour by the
// texture's mean colour, so a plaster scan takes any colour the user picks.
const TEXTURES = {
  plaster: { id: "plastered_wall_04", tint: true },
  vitrified: { generate: "tiles", size: 1.2, tile: 0.6 },
  bath_floor: { id: "anti_skid_tiles" },
  bath_wall: { id: "long_white_tiles" },
  laminate: { id: "laminate_floor_02" },
  granite_grey: { id: "granite_tile" },
  granite_dark: { id: "granite_tile_03" },
  terracotta: { id: "terracotta_floor_tiles" },
  pavers: { id: "concrete_pavers_02" },
  grass: { id: "leafy_grass" },
  asphalt: { id: "asphalt_02" },
  concrete: { id: "concrete_floor_02" },
  brick: { id: "red_brick_03" },
  teak: { id: "teak_veneer" },
  walnut: { id: "walnut_veneer" },
  oak: { id: "oak_veneer_01" },
  linen: { id: "rough_linen", tint: true },
  cotton: { id: "cotton_jersey", tint: true },
};

const SKIES = {
  day: { id: "kloofendal_48d_partly_cloudy_puresky" },
  evening: { id: "qwantani_dusk_2_puresky" },
};

const HD = process.argv.includes("--hd");
const only = new Set(process.argv.slice(2).filter((a) => !a.startsWith("--")));
const wanted = (key) => only.size === 0 || only.has(key);
const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "planwright-assets-"));

async function json(url) {
  const r = await fetch(url);
  if (!r.ok) throw new Error(`${url}: HTTP ${r.status}`);
  return r.json();
}

// Downloads one file listed by the API ({url, md5}) to dest, verifying its checksum.
async function download(entry, dest) {
  for (let attempt = 1; ; attempt++) {
    try {
      const r = await fetch(entry.url);
      if (!r.ok) throw new Error(`HTTP ${r.status}`);
      const buf = Buffer.from(await r.arrayBuffer());
      if (entry.md5 && createHash("md5").update(buf).digest("hex") !== entry.md5) throw new Error("checksum mismatch");
      fs.mkdirSync(path.dirname(dest), { recursive: true });
      fs.writeFileSync(dest, buf);
      return dest;
    } catch (e) {
      if (attempt >= 3) throw new Error(`${entry.url}: ${e.message}`);
    }
  }
}

// A relative path from the API, kept inside dir.
function inside(dir, rel) {
  const p = path.resolve(dir, rel);
  if (!p.startsWith(dir + path.sep)) throw new Error(`unsafe path in download list: ${rel}`);
  return p;
}

const round = (v, d = 3) => Math.round(v * 10 ** d) / 10 ** d;

async function buildModel(key, { id, simplify: ratio }) {
  const files = await json(`${API}/files/${id}`);
  const gltf = files.gltf["1k"].gltf;
  const dir = fs.mkdtempSync(path.join(tmp, `${key}-`));
  const main = await download(gltf, inside(dir, path.basename(new URL(gltf.url).pathname)));
  for (const [rel, entry] of Object.entries(gltf.include ?? {})) await download(entry, inside(dir, rel));

  const io = new NodeIO().registerExtensions(ALL_EXTENSIONS).registerDependencies({ "meshopt.encoder": MeshoptEncoder });
  const doc = await io.read(main);
  const steps = [dedup(), flatten(), join(), weld()];
  if (ratio) steps.push(simplify({ simplifier: MeshoptSimplifier, ratio, error: 0.001 }));
  steps.push(prune(), textureCompress({ encoder: sharp, targetFormat: "webp", resize: [512, 512], quality: 82 }));
  await doc.transform(...steps);
  const { min, max } = getBounds(doc.getRoot().getDefaultScene());
  await doc.transform(meshopt({ encoder: MeshoptEncoder, level: "medium" }));
  const out = path.join(OUT, "models", `${key}.glb`);
  fs.mkdirSync(path.dirname(out), { recursive: true });
  await io.write(out, doc);
  return { source: id, file: `/3d/models/${key}.glb`, min: min.map((v) => round(v)), max: max.map((v) => round(v)),
    bytes: fs.statSync(out).size };
}

// Mean colour of an sRGB image in linear light.
async function linearMean(file) {
  const { data, info } = await sharp(file).resize(64, 64, { fit: "fill" }).removeAlpha().raw().toBuffer({ resolveWithObject: true });
  const sum = [0, 0, 0];
  for (let i = 0; i < data.length; i += info.channels) {
    for (let c = 0; c < 3; c++) {
      const s = data[i + c] / 255;
      sum[c] += s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
    }
  }
  return sum.map((v) => round(v / (data.length / info.channels), 4));
}

// A generated tile set: square tiles with fine grout joints, faint veining and a few percent of shade between
// tiles; glossy tiles, rough grout. Tinted: the material gives the colour.
async function generateTiles(key, { size, tile }, hd = false) {
  const N = hd ? 2048 : 1024;
  const per = Math.round(size / tile);
  const tp = N / per;
  const grout = Math.max(2, Math.round((0.003 / size) * N));
  let seed = 7;
  const rand = () => ((seed = (seed * 16807) % 2147483647) - 1) / 2147483646;
  // smooth value noise for the veining, wrapping round the texture's edges
  const G = 16;
  const grid = Array.from({ length: G * G }, rand);
  const noise = (x, y, f) => {
    const gx = (x / N) * f;
    const gy = (y / N) * f;
    const [x0, y0] = [Math.floor(gx), Math.floor(gy)];
    const [tx, ty] = [gx - x0, gy - y0].map((t) => t * t * (3 - 2 * t));
    const at = (i, j) => grid[((j % f) * G + (i % f)) % (G * G)];
    const a = at(x0, y0) + (at(x0 + 1, y0) - at(x0, y0)) * tx;
    const b = at(x0, y0 + 1) + (at(x0 + 1, y0 + 1) - at(x0, y0 + 1)) * tx;
    return a + (b - a) * ty;
  };
  const shade = Array.from({ length: per * per }, () => (rand() - 0.5) * 0.03);
  const height = new Float32Array(N * N);
  const diff = Buffer.alloc(N * N * 3);
  const rough = Buffer.alloc(N * N);
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      const dx = Math.min(x % tp, tp - (x % tp));
      const dy = Math.min(y % tp, tp - (y % tp));
      const d = Math.min(dx, dy) - grout / 2;
      const h = Math.max(0, Math.min(1, d / 2.5));
      const i = y * N + x;
      height[i] = h;
      const vein = 0.6 * noise(x, y, 4) + 0.3 * noise(x, y, 8) + 0.1 * noise(x, y, 16);
      const t = shade[Math.floor(y / tp) * per + Math.floor(x / tp)] + (vein - 0.5) * 0.05;
      const v = h > 0 ? 0.86 + t : 0.62;
      diff[i * 3] = diff[i * 3 + 1] = diff[i * 3 + 2] = Math.round(Math.max(0, Math.min(1, v)) * 255);
      rough[i] = h > 0.5 ? 110 : 235;
    }
  }
  const nor = Buffer.alloc(N * N * 3);
  const H = (x, y) => height[((y + N) % N) * N + ((x + N) % N)];
  for (let y = 0; y < N; y++) {
    for (let x = 0; x < N; x++) {
      const [nx, ny] = [(H(x - 1, y) - H(x + 1, y)) * 1.5, (H(x, y + 1) - H(x, y - 1)) * 1.5];
      const l = Math.hypot(nx, ny, 1);
      const i = (y * N + x) * 3;
      nor[i] = Math.round(((nx / l) * 0.5 + 0.5) * 255);
      nor[i + 1] = Math.round(((ny / l) * 0.5 + 0.5) * 255);
      nor[i + 2] = Math.round(((1 / l) * 0.5 + 0.5) * 255);
    }
  }
  const dir = path.join(OUT, "textures", hd ? "hd" : "");
  fs.mkdirSync(dir, { recursive: true });
  const raw = (buf, ch) => sharp(buf, { raw: { width: N, height: N, channels: ch } });
  await raw(diff, 3).webp({ quality: 82 }).toFile(path.join(dir, `${key}_diff.webp`));
  await raw(nor, 3).resize(hd ? 2048 : 512, hd ? 2048 : 512).webp({ quality: 90 }).toFile(path.join(dir, `${key}_nor.webp`));
  await raw(rough, 1).resize(hd ? 1024 : 512, hd ? 1024 : 512).webp({ quality: 80 }).toFile(path.join(dir, `${key}_rough.webp`));
  if (hd) return Object.fromEntries(["diff", "nor", "rough"].map((m) => [m, `/3d/textures/hd/${key}_${m}.webp`]));
  const mean = await linearMean(path.join(dir, `${key}_diff.webp`));
  return { source: "generated", size: [size, size], maps: Object.fromEntries(["diff", "nor", "rough"].map((m) => [m, `/3d/textures/${key}_${m}.webp`])),
    mean, tint: true };
}

async function buildTexture(key, spec) {
  if (spec.generate) return generateTiles(key, spec);
  const { id, tint } = spec;
  const [files, info] = await Promise.all([json(`${API}/files/${id}`), json(`${API}/info/${id}`)]);
  const dir = fs.mkdtempSync(path.join(tmp, `${key}-`));
  const maps = {};
  const plan = [["diff", files.Diffuse, 1024, 80], ["nor", files.nor_gl, 512, 88], ["rough", files.Rough, 512, 80]];
  let mean;
  for (const [map, entry, size, quality] of plan) {
    if (!entry?.["1k"]?.jpg) continue;
    const src = await download(entry["1k"].jpg, inside(dir, `${map}.jpg`));
    if (map === "diff") mean = await linearMean(src);
    const out = path.join(OUT, "textures", `${key}_${map}.webp`);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    let img = sharp(src).resize(size, size, { fit: "fill" });
    if (map === "rough") img = img.greyscale();
    await img.webp({ quality }).toFile(out);
    maps[map] = `/3d/textures/${key}_${map}.webp`;
  }
  const [w, h] = info.dimensions ?? [2000, 2000];
  return { source: id, size: [round(w / 1000, 2), round(h / 1000, 2)], maps, mean, tint: !!tint };
}

// The detailed tier of a texture set (Realistic mode): Poly Haven's 2k scans, colour and relief at 2048 px,
// roughness and ambient occlusion at 1024. Returns the "hd" maps of its manifest entry.
async function buildTextureHd(key, spec) {
  if (spec.generate) return generateTiles(key, spec, true);
  const files = await json(`${API}/files/${spec.id}`);
  const dir = fs.mkdtempSync(path.join(tmp, `${key}-hd-`));
  const maps = {};
  const plan = [["diff", files.Diffuse, 2048, 80], ["nor", files.nor_gl, 2048, 84], ["rough", files.Rough, 1024, 78], ["ao", files.AO, 1024, 78]];
  for (const [map, entry, size, quality] of plan) {
    if (!entry?.["2k"]?.jpg) continue;
    const src = await download(entry["2k"].jpg, inside(dir, `${map}.jpg`));
    const out = path.join(OUT, "textures", "hd", `${key}_${map}.webp`);
    fs.mkdirSync(path.dirname(out), { recursive: true });
    let img = sharp(src).resize(size, size, { fit: "fill" });
    if (map === "rough" || map === "ao") img = img.greyscale();
    await img.webp({ quality }).toFile(out);
    maps[map] = `/3d/textures/hd/${key}_${map}.webp`;
  }
  return maps;
}

// The brightest pixel of an equirectangular HDR, as a direction in three.js' equirect convention.
function sunDirection(hdr) {
  const { data, width, height } = new RGBELoader().parse(hdr.buffer.slice(hdr.byteOffset, hdr.byteOffset + hdr.byteLength));
  let best = -1;
  let at = 0;
  // HalfFloat by default: decode with the loader's own type; compare raw luminance per pixel
  const get = (i) => (data instanceof Uint16Array ? halfToFloat(data[i]) : data[i]);
  for (let i = 0; i < width * height; i++) {
    const l = 0.2126 * get(i * 4) + 0.7152 * get(i * 4 + 1) + 0.0722 * get(i * 4 + 2);
    if (l > best) { best = l; at = i; }
  }
  const px = at % width;
  const py = Math.floor(at / width);
  // three's equirect lookup: u = atan(z, x) / 2pi + 0.5, v = asin(y) / pi + 0.5, with v = 1 on the top row
  const phi = ((px + 0.5) / width - 0.5) * 2 * Math.PI;
  const theta = (0.5 - (py + 0.5) / height) * Math.PI;
  return [Math.cos(theta) * Math.cos(phi), Math.sin(theta), Math.cos(theta) * Math.sin(phi)].map((v) => round(v, 4));
}

function halfToFloat(h) {
  const s = h & 0x8000 ? -1 : 1;
  const e = (h >> 10) & 0x1f;
  const f = h & 0x3ff;
  if (e === 0) return s * 2 ** -14 * (f / 1024);
  if (e === 31) return f ? NaN : s * Infinity;
  return s * 2 ** (e - 15) * (1 + f / 1024);
}

async function buildSky(key, { id }) {
  const files = await json(`${API}/files/${id}`);
  const dir = fs.mkdtempSync(path.join(tmp, `${key}-`));
  const hdrSrc = await download(files.hdri["1k"].hdr, inside(dir, "sky.hdr"));
  const out = path.join(OUT, "hdri", `${key}.hdr`);
  fs.mkdirSync(path.dirname(out), { recursive: true });
  fs.copyFileSync(hdrSrc, out);
  const jpg = await download(files.tonemapped, inside(dir, "tonemapped.jpg"));
  const bg = path.join(OUT, "hdri", `${key}_bg.webp`);
  sharp.cache(false);
  await sharp(jpg, { limitInputPixels: false }).resize(4096, 2048, { fit: "fill" }).webp({ quality: 78 }).toFile(bg);
  return { source: id, hdr: `/3d/hdri/${key}.hdr`, background: `/3d/hdri/${key}_bg.webp`, sun: sunDirection(fs.readFileSync(hdrSrc)) };
}

async function main() {
  await MeshoptEncoder.ready;
  await MeshoptSimplifier.ready;
  const manifest = fs.existsSync(MANIFEST) ? JSON.parse(fs.readFileSync(MANIFEST, "utf8")) : {};
  manifest.models ??= {};
  manifest.textures ??= {};
  manifest.skies ??= {};
  // sets dropped from the lists above leave the manifest
  for (const [group, list] of [["models", MODELS], ["textures", TEXTURES], ["skies", SKIES]]) {
    // (fixtures modelled in Blender belong to scripts/build_blender_assets.mjs and stay)
    for (const key of Object.keys(manifest[group])) {
      if (!(key in list) && !String(manifest[group][key].source).startsWith("blender:")) delete manifest[group][key];
    }
  }
  if (HD) {
    let failedHd = 0;
    for (const [key, spec] of Object.entries(TEXTURES).filter(([k]) => wanted(k))) {
      if (!manifest.textures[key]) { console.error(`textures/${key}: build the standard set first`); failedHd++; continue; }
      try {
        manifest.textures[key].hd = await buildTextureHd(key, spec);
        const bytes = Object.values(manifest.textures[key].hd).reduce((n, f) => n + fs.statSync(path.join(OUT, f.replace("/3d/", ""))).size, 0);
        console.log(`textures/${key} hd`, Object.keys(manifest.textures[key].hd).join(","), `${(bytes / 1024).toFixed(0)} KB`);
      } catch (e) {
        failedHd++;
        console.error(`textures/${key} hd FAILED: ${e.message}`);
      }
    }
    fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 2) + "\n");
    fs.rmSync(tmp, { recursive: true, force: true });
    if (failedHd) process.exitCode = 1;
    return;
  }
  const jobs = [
    ...Object.entries(MODELS).filter(([k]) => wanted(k)).map(([k, v]) => ["models", k, () => buildModel(k, v)]),
    ...Object.entries(TEXTURES).filter(([k]) => wanted(k)).map(([k, v]) => ["textures", k, () => buildTexture(k, v)]),
    ...Object.entries(SKIES).filter(([k]) => wanted(k)).map(([k, v]) => ["skies", k, () => buildSky(k, v)]),
  ];
  let failed = 0;
  for (const [group, key, run] of jobs) {
    try {
      const hd = group === "textures" ? manifest[group][key]?.hd : undefined;
      manifest[group][key] = await run();
      if (hd) manifest[group][key].hd = hd; // (the detailed tier is rebuilt with --hd only)
      const e = manifest[group][key];
      console.log(`${group}/${key}`, e.bytes ? `${(e.bytes / 1024).toFixed(0)} KB` : "ok");
    } catch (e) {
      failed++;
      console.error(`${group}/${key} FAILED: ${e.message}`);
    }
  }
  for (const group of ["models", "textures", "skies"]) {
    manifest[group] = Object.fromEntries(Object.entries(manifest[group]).sort(([a], [b]) => a.localeCompare(b)));
  }
  fs.writeFileSync(MANIFEST, JSON.stringify(manifest, null, 2) + "\n");
  fs.writeFileSync(path.join(OUT, "LICENSES.md"), licenses(manifest));
  fs.rmSync(tmp, { recursive: true, force: true });
  if (failed) process.exitCode = 1;
}

main();
