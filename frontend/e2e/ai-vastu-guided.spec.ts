import { expect, test } from "@playwright/test";

// AI-guided Vastu placement end to end, with the LLM disabled (LLM_PROVIDER=rules): the built-in rules recommend the
// strategy, the user accepts it, the engine plans it, and the guided job shows recommended against actual.
test("generate → anchors on the options → recommend → accept → compare", async ({ page }) => {
  // two jobs (the plans, then the guided plans), each allowed its 300 s job limit: run beside the other spec, which
  // renders 3D, a GLB and a PDF at the same time, the guided search took about 150 s here (15 s alone)
  test.setTimeout(660_000);
  await page.goto("/signup");
  await page.getByLabel("Full name").fill("E2E Vastu");
  await page.getByLabel("Email").fill(`e2e-vastu-${Date.now()}@example.com`);
  await page.getByLabel("Password", { exact: true }).fill("Plan2026x");
  await page.getByLabel("Confirm password").fill("Plan2026x");
  await page.getByRole("button", { name: "Create account" }).click();
  await expect(page).toHaveURL(/:\d+\/new$/, { timeout: 30_000 }); // signup finished: the session exists before /new loads again
  await page.goto("/new");

  await page.getByLabel("Frontage (along the road)").fill("30");
  await page.getByLabel("Depth (away from the road)").fill("40");
  await page.getByRole("radiogroup", { name: "Road side" }).getByRole("radio", { name: "North" }).click();
  await page.getByRole("radiogroup", { name: "Ground floor rooms" }).getByRole("radio", { name: "2BHK" }).click();
  await page.getByRole("switch", { name: "Follow Vastu where possible" }).click();
  await page.getByRole("button", { name: "Generate plans" }).click();

  await expect(page).toHaveURL(/\/jobs\//);
  await expect(page.getByText(/best plans|plan that fits/)).toBeVisible({ timeout: 300_000 });
  // every option states its three critical anchors (the priority profile is the default for new plans)
  await expect(page.getByLabel("Critical Vastu anchors").first()).toContainText(/of 3 exact/);

  await page.getByRole("button", { name: "Recommend a Vastu strategy" }).click();
  const review = page.getByLabel("Recommended strategy");
  await expect(review).toContainText("Main entrance → North-east");
  await expect(review).toContainText("Kitchen → South-east");
  await expect(review).toContainText("Master bedroom → South-west");
  await expect(review).toContainText("built-in Vastu rules");

  await page.getByRole("button", { name: "Accept and generate" }).click();
  await expect(page).toHaveURL(/\/jobs\/[^?]+\?rec=/);
  await expect(page.getByRole("heading", { name: /Recommended vs actual/ })).toBeVisible({ timeout: 300_000 });
  await expect(page.getByLabel("Recommended against actual")).toContainText(/room placements in the recommended zone/);
  await page.getByLabel("Rate this recommendation").getByRole("button", { name: "5" }).click();
  await expect(page.getByLabel("Rate this recommendation").getByRole("button", { name: "5" })).toHaveAttribute("aria-pressed", "true");
});
