// The Themes tab's pictures (public/3d/themes/<theme>-room.webp and -front.webp): each theme's living room and house
// front, built from the theme's own finishes, the furniture models and the day sky (src/.../workspace/themeScene.ts),
// path-traced on the graphics card in a browser and saved as WebP. Run it again after changing a theme, its finishes
// or the picture scenes; the tab draws a theme without a picture live (rasterised) until then.
//
//   node scripts/render_theme_pictures.mjs [--only=theme,theme] [--kind=room|front] [--samples=N] [--fresh]
//   (every theme, both pictures; 224 samples for a room, 128 for a front)
//
// Each picture is made by a process of its own (this script with --picture=<theme>:<kind>): its own development
// server (no file watching, so editing the app meanwhile cannot reset the page) and its own browser. On a laptop's
// integrated graphics a long run in one process lost the GPU context again and again after its first picture or two
// (a blank picture), even with the browser started again; a fresh process made every one of those pictures at the
// first try. A blank or failed picture is tried again, up to three times, after a rest.
//
// Each picture waits a minute or two while the graphics driver compiles the path tracer, then takes two to four
// minutes for a room and half a minute for a front on integrated graphics.
//
// Pictures are made in a staging folder (node_modules/.cache/theme-pictures) and copied into public/ at the end: a
// file written into public/ makes a running dev server reload. A picture already in the staging folder is kept, so an
// interrupted run carries on where it stopped (--fresh starts again).
//
// It uses Playwright's Chromium on the real graphics card (Direct3D 11 on Windows, the default GL elsewhere); the
// WebP is encoded by the browser itself (canvas.toDataURL), so no image tools are needed.
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const here = path.dirname(fileURLToPath(import.meta.url));
const args = process.argv.slice(2);
const opt = (name, dflt) => args.find((a) => a.startsWith(`--${name}=`))?.split("=")[1] ?? dflt;
const SAMPLES = { room: 224, front: 128 };
const SIZE = { width: 960, height: 600 };
// each sample is drawn in tiles x tiles pieces, so no single draw runs long (the picture is the same)
const TILES = Number(opt("tiles", 8));
// a picture smaller than this is blank (the GPU context was lost)
const MIN_BYTES = 15 * 1024;
// seconds of rest before a retry
const REST = Number(opt("rest", 90));
const out = path.join(here, "..", "public", "3d", "themes");
const staging = path.join(here, "..", "node_modules", ".cache", "theme-pictures");
const done = (file) => fs.existsSync(file) && fs.statSync(file).size >= MIN_BYTES;

const picture = opt("picture", "");
if (picture) await renderOne(...picture.split(":"));
else await renderAll();

/** Every picture asked for, each by a process of its own, then copied into public/. */
async function renderAll() {
  if (args.includes("--fresh")) fs.rmSync(staging, { recursive: true, force: true });
  fs.mkdirSync(out, { recursive: true });
  fs.mkdirSync(staging, { recursive: true });
  const catalog = JSON.parse(fs.readFileSync(path.join(here, "..", "src", "features", "viewer3d", "design", "catalog.json"), "utf8"));
  const only = opt("only", "");
  const themes = only ? only.split(",") : catalog.themes.map((t) => t.id);
  const kinds = opt("kind", "room,front").split(",");
  const pass = args.filter((a) => /^--(samples|tiles)=/.test(a));
  const failed = [];
  for (const id of themes) for (const kind of kinds) {
    const name = `${id}-${kind}.webp`;
    if (done(path.join(staging, name))) { console.log(`${name}  already made`); continue; }
    let ok = false;
    for (let attempt = 1; attempt <= 3 && !ok; attempt++) {
      if (attempt > 1) {
        console.log(`  ${name} failed; resting ${REST} s, then again (${attempt})`);
        await new Promise((r) => setTimeout(r, REST * 1000));
      }
      const run = spawnSync(process.execPath, [fileURLToPath(import.meta.url), `--picture=${id}:${kind}`, ...pass], { stdio: "inherit" });
      ok = run.status === 0 && done(path.join(staging, name));
    }
    if (!ok) failed.push(name);
  }
  const made = themes.flatMap((id) => kinds.map((kind) => `${id}-${kind}.webp`)).filter((n) => done(path.join(staging, n)));
  for (const name of made) fs.copyFileSync(path.join(staging, name), path.join(out, name));
  console.log(`copied ${made.length} pictures to ${path.relative(process.cwd(), out)}`);
  if (failed.length) {
    console.error(`not made (the tab draws these live): ${failed.join(", ")}`);
    process.exitCode = 1;
  }
}

/** One picture, in this process: its own server and browser. Exits non-zero if the picture is blank or fails. */
async function renderOne(id, kind) {
  const { chromium } = await import("@playwright/test");
  const { createServer } = await import("vite");
  const server = await createServer({
    root: path.join(here, ".."), configFile: path.join(here, "..", "vite.config.ts"), logLevel: "warn", clearScreen: false,
    // its own dependency cache, apart from a dev server that may be running too
    cacheDir: path.join(here, "..", "node_modules", ".vite-theme-pictures"),
    server: { port: 5190, strictPort: false, hmr: false, watch: null },
  });
  await server.listen();
  const base = server.resolvedUrls.local[0].replace(/\/$/, "");
  // the tracer's shader compiles for a minute or two in Chrome's GPU process: its watchdog must not take that for a hang
  const gpu = [...(process.platform === "win32" ? ["--use-angle=d3d11"] : []), "--enable-gpu", "--ignore-gpu-blocklist", "--disable-gpu-watchdog"];
  const browser = await chromium.launch({ args: gpu });
  try {
    const page = await browser.newPage({ viewport: { width: 400, height: 200 } });
    page.on("console", (m) => { if (m.type() === "error") console.error("  page:", m.text()); });
    page.setDefaultTimeout(0);
    await page.goto(`${base}/tools/theme-pictures.html`);
    await page.waitForFunction(() => window.renderThemePicture, null, { timeout: 120_000 });
    const t0 = Date.now();
    const webp = await page.evaluate(async ({ id, kind, w, h, n, tiles }) => {
      const png = await window.renderThemePicture(id, kind, w, h, n, undefined, tiles);
      const img = new Image();
      img.src = png;
      await img.decode();
      const c = document.createElement("canvas");
      c.width = w;
      c.height = h;
      c.getContext("2d").drawImage(img, 0, 0);
      return c.toDataURL("image/webp", 0.86).split(",")[1];
    }, { id, kind, w: SIZE.width, h: SIZE.height, n: Number(opt("samples", SAMPLES[kind])), tiles: TILES });
    const bytes = Buffer.from(webp, "base64");
    if (bytes.length < MIN_BYTES) {
      console.error(`  ${id}-${kind}: the picture came out blank (the GPU context was lost)`);
      process.exitCode = 1;
      return;
    }
    fs.mkdirSync(staging, { recursive: true });
    fs.writeFileSync(path.join(staging, `${id}-${kind}.webp`), bytes);
    console.log(`${id}-${kind}.webp  ${(bytes.length / 1024).toFixed(0)} KB  ${((Date.now() - t0) / 1000).toFixed(0)} s`);
  } catch (e) {
    console.error(`  ${id}-${kind}: ${String(e).split("\n")[0]}`);
    process.exitCode = 1;
  } finally {
    await browser.close();
    await server.close();
  }
}
