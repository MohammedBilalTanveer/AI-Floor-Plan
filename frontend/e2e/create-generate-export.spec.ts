import { expect, test } from "@playwright/test";

test("sign up → create → generate → inspect → export", async ({ page }) => {
  // protected route redirects to sign-in; create a fresh account
  await page.goto("/new");
  await expect(page).toHaveURL(/\/login\?next=/);
  await page.getByRole("link", { name: "Create an account" }).click();
  await page.getByLabel("Full name").fill("E2E Tester");
  await page.getByLabel("Email").fill(`e2e-${Date.now()}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Plan2026x");
  await page.getByLabel("Confirm password").fill("Plan2026x");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/\/new/);

  // Plot
  await page.getByRole("radio", { name: "Feet" }).click();
  await page.getByLabel("Frontage (width along the road)").fill("30");
  await page.getByLabel("Depth (length away from the road)").fill("40");
  await page.getByRole("radiogroup", { name: "Road side" }).getByRole("radio", { name: "East" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  // Building: ground only
  await page.getByRole("button", { name: "Continue" }).click();

  // Rooms: 2BHK preset
  await page.getByRole("button", { name: "2BHK" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  // Preferences: Vastu on
  await page.getByRole("switch", { name: "Apply Vastu preferences" }).click();
  await page.getByRole("button", { name: "Continue" }).click();

  // Review: confirm the provisional footprint, then generate
  await page.getByLabel("I understand").check();
  await expect(page.getByText("Ready to generate")).toBeVisible();
  await page.getByRole("button", { name: "Generate plans" }).click();

  await expect(page).toHaveURL(/\/jobs\//);
  await expect(page.getByText(/valid options/)).toBeVisible({ timeout: 90_000 });
  await page.getByRole("link", { name: /Open in workspace/ }).first().click();

  // Inspect a room
  await expect(page).toHaveURL(/\/plans\//);
  await page.getByRole("button", { name: /^Master Bedroom/ }).click();
  await expect(page.getByLabel("Room name")).toHaveValue("Master Bedroom");
  await page.getByRole("radio", { name: /Checks/ }).click();
  await expect(page.getByText("All hard constraints pass")).toBeVisible();

  // Export PDF of the version shown
  await page.getByRole("button", { name: "Export" }).click();
  const download = page.waitForEvent("download");
  await page.getByRole("button", { name: /Download v1/ }).click();
  expect((await download).suggestedFilename()).toMatch(/\.pdf$/);
});
