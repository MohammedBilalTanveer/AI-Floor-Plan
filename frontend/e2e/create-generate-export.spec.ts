import { expect, test } from "@playwright/test";

test("sign up → create → generate → inspect → export", async ({ page }) => {
  test.setTimeout(300_000); // generates plans (one job may take up to its 300 s limit on a busy machine)
  // protected route redirects to sign-in; create a fresh account
  await page.goto("/new");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Full name").fill("E2E Tester");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Plan2026x");
  await page.getByLabel("Confirm password").fill("Plan2026x");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/:\d+\/new$/, { timeout: 30_000 }); // signup finished: the session exists before /new loads again

  // Quick plan: one page of answers (setbacks left unknown → the whole plot is used)
  await page.getByLabel("Frontage (along the road)").fill("30");
  await page.getByLabel("Depth (away from the road)").fill("40");
  await page.getByRole("radiogroup", { name: "Road side" }).getByRole("radio", { name: "East" }).click();
  await page.getByRole("radiogroup", { name: "Ground floor rooms" }).getByRole("radio", { name: "2BHK" }).click();
  await page.getByRole("switch", { name: "Follow Vastu where possible" }).click();
  await page.getByRole("button", { name: "Generate plans" }).click();

  await expect(page).toHaveURL(/\/jobs\//);
  await expect(page.getByText(/best plans|plan that fits/)).toBeVisible({ timeout: 90_000 });
  await page.getByRole("link", { name: /Open in workspace/ }).first().click();

  // Inspect a room
  await expect(page).toHaveURL(/\/plans\//);
  await page.getByRole("button", { name: /^Master Bedroom/ }).click();
  await expect(page.getByLabel("Room name")).toHaveValue("Master Bedroom");
  await page.getByRole("radio", { name: /Checks/ }).click();
  await expect(page.getByText("All hard constraints pass")).toBeVisible();

  // The 3D view of the same version, on its own page: built from the plan, no extra step
  await page.getByRole("link", { name: /View in 3D/ }).click();
  await expect(page).toHaveURL(/\/plans\/[^/]+\/3d\?version=1/);
  await expect(page.locator("canvas")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/3D · version 1 · matches the plan/)).toBeVisible();
  await page.getByRole("radiogroup", { name: "3D view" }).getByRole("radio", { name: /Top/ }).click();
  await page.getByRole("button", { name: "Go to" }).click();
  await page.getByRole("menuitem", { name: /^Back/ }).click();
  await expect(page.getByRole("radiogroup", { name: "3D view" }).getByRole("radio", { name: /Exterior/ })).toHaveAttribute("aria-checked", "true");
  const glb = page.waitForEvent("download");
  await page.getByRole("button", { name: "GLB" }).click();
  expect((await glb).suggestedFilename()).toMatch(/_v1\.glb$/);
  await page.getByRole("link", { name: "2D plan", exact: true }).click();
  await expect(page).toHaveURL(/\/plans\/[^/]+\?version=1/);

  // Export PDF of the version shown
  await page.getByRole("button", { name: "Export" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Download v1/ }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
});

test("the five-step form is still available as Advanced, with the same draft", async ({ page }) => {
  await page.goto("/signup");
  await page.getByLabel("Full name").fill("E2E Advanced");
  await page.getByLabel("Email").fill(`e2e-adv-${Date.now()}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Plan2026x");
  await page.getByLabel("Confirm password").fill("Plan2026x");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/:\d+\/new$/, { timeout: 30_000 }); // signup finished: the session exists before /new loads again
  await page.goto("/new");
  await page.getByLabel("Frontage (along the road)").fill("35");
  await page.getByRole("link", { name: /Advanced \(5 steps\)/ }).click();
  await expect(page).toHaveURL(/\/new\/advanced/);
  await expect(page.getByLabel("Frontage (width along the road)")).toHaveValue("35");
});
