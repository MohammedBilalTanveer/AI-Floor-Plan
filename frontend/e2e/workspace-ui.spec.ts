import { expect, type Page, test } from "@playwright/test";

// The 3D workspace's layout at the sizes the UI upgrade names (desktop, laptop, tablet both ways, phone), on the
// demo plan (no sign-in, no generation): nothing spills sideways, the customise panel is a column on a wide screen,
// a drawer over the view on a tablet and a sheet on a phone, and each of its four tabs works there.
const SIZES = [
  { name: "desktop 1920", width: 1920, height: 1080, column: true },
  { name: "desktop 1440", width: 1440, height: 900, column: true },
  { name: "laptop 1280", width: 1280, height: 800, column: true },
  { name: "tablet landscape 1024", width: 1024, height: 768, column: false },
  { name: "tablet portrait 768", width: 768, height: 1024, column: false, touch: true },
  { name: "phone 390", width: 390, height: 844, column: false, touch: true },
];

async function noSidewaysSpill(page: Page) {
  const spill = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
  expect(spill, "the page scrolls sideways").toBeLessThanOrEqual(0);
}

// Playwright's Chromium draws the 3D view on the CPU (SwiftShader): at 1920 x 1080 a frame can keep the page busy for
// seconds, so a tab switch may take longer than the usual 15 s to show. The checks wait longer here instead.
const slow = expect.configure({ timeout: 45_000 });
// The theme picture's decode check runs on the page's main thread, which the CPU-drawn 1920 view starved for well over
// 45 s on CI while the plan-generation spec ran beside it (it passes in seconds alone): it gets the test's own margin.
const slowest = expect.configure({ timeout: 180_000 });

for (const size of SIZES) {
  test.describe(size.name, () => {
    test.use({ viewport: { width: size.width, height: size.height }, hasTouch: !!size.touch, isMobile: size.width < 500 });

    test("the workspace fits, and the customise panel's tabs work", async ({ page }) => {
      // the first visit compiles the 3D chunk and the view renders on the CPU; run as CI runs it (two workers, beside the
      // plan-generation spec) the 1920 size took 4.9 of 5 minutes, so it gets 8 (the CI job allows 30 in all)
      test.setTimeout(480_000);
      // the first theme picture the page asks for (the Themes tab is open by default, so it loads with the panel)
      const servedPicture = page.waitForResponse((r) => /\/3d\/themes\/[\w-]+-(room|front)\.webp$/.test(new URL(r.url()).pathname), { timeout: 180_000 });
      await page.goto("/demo/3d?version=1");
      await slow(page.getByRole("heading", { level: 1 })).toBeVisible({ timeout: 60_000 });
      await noSidewaysSpill(page);

      const panel = page.getByRole("complementary", { name: "Customise" });
      if (size.column) {
        await slow(panel).toBeVisible();
      } else {
        await slow(panel).toBeHidden();
        await page.getByRole("button", { name: "Customise", exact: true }).click();
        await slow(panel).toBeVisible();
      }
      const box = (await panel.boundingBox())!;
      expect(box.x).toBeGreaterThanOrEqual(0);
      expect(box.x + box.width).toBeLessThanOrEqual(size.width + 1);
      expect(box.y + box.height).toBeLessThanOrEqual(size.height + 1);

      // Themes: real pictures on the cards
      const tabs = panel.getByRole("tablist", { name: "Customise" });
      await tabs.getByRole("tab", { name: /Themes/ }).click();
      const picture = panel.getByRole("listitem").first().locator("img").first();
      await slow(picture).toBeVisible();
      // the server sends the rendered picture (a missing file fails here, with its address)...
      const served = await servedPicture;
      expect([200, 304], `${served.url()} was not served`).toContain(served.status());
      // ...and the card shows it. Each check needs the page's main thread, which the CPU-drawn 3D view can starve
      // for long stretches on a busy CI machine (beside the plan-generation spec), so this waits as long as the rest.
      await slowest.poll(() => picture.evaluate((img: HTMLImageElement) => img.complete && img.naturalWidth > 0), { intervals: [1_000, 2_000, 5_000] }).toBe(true);

      // Interior and Exterior: groups of real finishes
      await tabs.getByRole("tab", { name: /Interior/ }).click();
      await slow(panel.getByRole("button", { name: /Kitchen/ }).first()).toBeVisible();
      await tabs.getByRole("tab", { name: /Exterior/ }).click();
      await slow(panel.getByRole("button", { name: /Facade/ }).first()).toBeVisible();

      // Selected: the floor's rooms and objects as a tree
      await tabs.getByRole("tab", { name: /Selected/ }).click();
      const tree = panel.getByRole("tree", { name: /Rooms and objects/ });
      await slow(tree).toBeVisible();
      await tree.getByRole("button", { name: /^Living Room, / }).click();
      await slow(panel.getByRole("region", { name: "Selected room" })).toBeVisible();
      await noSidewaysSpill(page);

      if (!size.column) {
        // over the view, Escape puts the panel away
        await page.keyboard.press("Escape");
        await slow(panel).toBeHidden();
      }
    });
  });
}
