// Landing-page screenshots of the 3D design workspace (public/showcase/09-3d-themes, 10-3d-edit, 11-3d-interior),
// captured from the running app's demo plan (/demo/3d), so they show exactly what the workspace looks like. No account
// is needed: the demo keeps its changes in the tab.
//
//   1. run the backend and the dev server (npm run dev, with VITE_PROXY_TARGET pointing at the backend)
//   2. node scripts/render_workspace_showcase.cjs [base-url] [out-dir]   (defaults http://localhost:5173, public/showcase)
//
// Uses Microsoft Edge through Playwright (or Chromium: set PW_CHANNEL=chromium after "npx playwright install chromium").
// Pictures are taken as PNG and converted to WebP by the browser itself, as in render_showcase.cjs.
const fs = require("fs");
const path = require("path");
const { chromium } = require("playwright");

const VIEW = { width: 1440, height: 900 };
const SCALE = 1.25; // 1800 x 1125 pictures, as the landing page expects
const SETTLE = 6000; // textures, shadows and the camera's glide

async function webp(page, png, file) {
  const b64 = fs.readFileSync(png).toString("base64");
  const data = await page.evaluate(async (src) => {
    const img = new Image();
    img.src = `data:image/png;base64,${src}`;
    await img.decode();
    const c = document.createElement("canvas");
    c.width = img.naturalWidth;
    c.height = img.naturalHeight;
    c.getContext("2d").drawImage(img, 0, 0);
    return c.toDataURL("image/webp", 0.88).split(",")[1];
  }, b64);
  fs.writeFileSync(file, Buffer.from(data, "base64"));
  fs.unlinkSync(png);
  console.log(path.basename(file), fs.statSync(file).size);
}

async function shoot(page, out, name) {
  await page.mouse.move(VIEW.width / 2, 2); // no hover tooltips in the picture
  await page.waitForTimeout(SETTLE);
  const png = path.join(out, `${name}.png`);
  await page.screenshot({ path: png, fullPage: false });
  await webp(page, png, path.join(out, `${name}.webp`));
}

async function open(page) {
  await page.goto("/demo/3d");
  await page.getByRole("tablist", { name: "Customise" }).waitFor({ timeout: 120_000 });
  await page.locator("canvas").first().waitFor();
  const hint = page.getByRole("button", { name: "Dismiss the hint" });
  if (await hint.isVisible().catch(() => false)) await hint.click();
}

(async () => {
  const base = process.argv[2] || "http://localhost:5173";
  const out = process.argv[3] || path.join(__dirname, "..", "public", "showcase");
  fs.mkdirSync(out, { recursive: true });
  const browser = await chromium.launch(process.env.PW_CHANNEL === "chromium" ? {} : { channel: "msedge" });
  const page = await browser.newPage({ viewport: VIEW, deviceScaleFactor: SCALE, baseURL: base });

  // 09-3d-themes: the house from outside in the Realistic presentation, with the Themes tab open
  await open(page);
  await page.getByRole("radio", { name: "Realistic", exact: true }).click();
  await page.getByRole("tab", { name: "Themes", exact: true }).click();
  await shoot(page, out, "09-3d-themes");

  // 10-3d-edit: cut open, the living room's sofa selected, its fabrics in the Selected tab
  await page.getByRole("radio", { name: "Standard", exact: true }).click();
  await page.getByRole("radio", { name: "Cutaway", exact: true }).click();
  await page.getByRole("tab", { name: "Selected", exact: true }).click();
  await page.getByRole("button", { name: "Expand Living Room" }).click();
  await page.getByRole("button", { name: "Sofa · Living Room" }).click();
  await shoot(page, out, "10-3d-edit");

  // 11-3d-interior: inside the living room, with the Interior tab (walls, floors, kitchens, baths) open
  await open(page);
  await page.getByRole("radio", { name: "Realistic", exact: true }).click();
  await page.getByRole("radio", { name: "Interior", exact: true }).click();
  await page.getByRole("tab", { name: "Interior", exact: true }).click();
  await shoot(page, out, "11-3d-interior");

  await browser.close();
})();
