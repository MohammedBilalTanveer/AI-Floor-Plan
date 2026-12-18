import { expect, type APIRequestContext, type Page, test } from "@playwright/test";

// Full-coverage campaign journeys (docs/full-test-campaign): one plan per house type, made through the local API (the
// same backend the app uses, LLM_PROVIDER=rules), then opened in the real UI: the job page's options, the workspace's
// floors and rooms, the 3D view's floors and modes, and the exports. The quick form's own path (sign up → form →
// generate → export) is create-generate-export.spec.ts; the AI-guided Vastu flow is ai-vastu-guided.spec.ts.

type Req = Record<string, unknown>;
const R = (type: string, extra: Record<string, unknown> = {}) => ({ type, ...extra });
const TWO_BHK = [R("living"), R("dining"), R("kitchen"), R("bedroom", { is_master: true, attached_bathroom: true }), R("bedroom"), R("bathroom")];
const UPPER = [R("family_lounge"), R("bedroom", { count: 2, attached_bathroom: true })];

function brief(plot: [number, number, string], building: Req, floors: Req[][], extra: Req = {}): Req {
  return {
    plot: { width: plot[0], length: plot[1], unit: "ft", facing: plot[2], road_sides: [plot[2]] },
    building: { floors: floors.length, ...building },
    floors: floors.map((rooms, level) => ({ level, rooms })),
    preferences: { vastu_enabled: true, vastu_profile: "vastu-planwright-priority", vastu_strength: "balanced" },
    confirmed_assumptions: ["provisional_footprint"],
    ...extra,
  };
}

async function signup(page: Page, who: string): Promise<string> {
  const r = await page.request.post("/api/v1/auth/signup", {
    data: { name: `Campaign ${who}`, email: `campaign-${who}-${Date.now()}@example.com`, password: "Plan2026x" },
  });
  expect(r.status(), await r.text()).toBe(201);
  return (await r.json()).access_token as string;
}

async function generate(api: APIRequestContext, token: string, requirements: Req) {
  const auth = { Authorization: `Bearer ${token}` };
  const r = await api.post("/api/v1/plans/generate", { data: { requirements }, headers: auth });
  expect(r.status(), await r.text()).toBe(202);
  const jobId = (await r.json()).job_id as string;
  let job: any;
  await expect.poll(async () => {
    job = await (await api.get(`/api/v1/jobs/${jobId}`, { headers: auth })).json();
    return job.state;
  }, { timeout: 330_000, intervals: [2_000, 5_000] }).toMatch(/completed|failed|needs_clarification/);
  expect(job.state, JSON.stringify(job.error ?? job.result?.infeasibility ?? {})).toBe("completed");
  const pid = job.result.candidates[0].plan_id as string;
  const plan = await (await api.get(`/api/v1/plans/${pid}`, { headers: auth })).json();
  return { jobId, pid, plan: plan.candidate.plan, auth };
}

async function openAndInspect(page: Page, jobId: string, plan: any) {
  // the job page lists the options; open the first in the workspace
  await page.goto(`/jobs/${jobId}`);
  await expect(page.getByText(/best plans|plan that fits/)).toBeVisible({ timeout: 60_000 });
  await page.getByRole("link", { name: /Open in workspace/ }).first().click();
  await expect(page).toHaveURL(/\/plans\//);
  const floors = plan.floors as any[];
  if (floors.length > 1) {
    const tabs = page.getByRole("radiogroup", { name: "Floor" }).getByRole("radio");
    await expect(tabs).toHaveCount(floors.length);
    for (let i = 0; i < floors.length; i++) {
      await tabs.nth(i).click();
      const room = floors[i].rooms.find((r: any) => r.type !== "void");
      if (room) await expect(page.getByRole("button", { name: new RegExp(`^${esc(room.name)}`) }).first()).toBeVisible();
    }
  } else {
    const room = floors[0].rooms[0];
    await expect(page.getByRole("button", { name: new RegExp(`^${esc(room.name)}`) }).first()).toBeVisible();
  }
  // 3D: built from the same version, every storey in the floor bar, the view modes switch
  await page.getByRole("link", { name: /View in 3D/ }).click();
  await expect(page).toHaveURL(/\/plans\/[^/]+\/3d\?version=1/);
  await expect(page.locator("canvas")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByText(/3D · version 1 · matches the plan/)).toBeVisible({ timeout: 60_000 });
  const views = page.getByRole("radiogroup", { name: "3D view" });
  await views.getByRole("radio", { name: /Cutaway/ }).click();
  await expect(views.getByRole("radio", { name: /Cutaway/ })).toHaveAttribute("aria-checked", "true", { timeout: 30_000 });
  if (floors.length > 1) {
    const explode = page.getByRole("radio", { name: /Explode/ }).first();
    if (await explode.count()) await explode.click();
    const current = page.getByRole("radio", { name: /Current only/ }).first();
    if (await current.count()) await current.click();
  }
}

async function exportsWork(api: APIRequestContext, pid: string, auth: Record<string, string>, levels: number[]) {
  for (const lv of levels) {
    const svg = await api.get(`/api/v1/plans/${pid}/svg?level=${lv}`, { headers: auth });
    expect(svg.status()).toBe(200);
  }
  for (const fmt of ["pdf", "dxf", "json"]) {
    const x = await api.get(`/api/v1/plans/${pid}/exports/${fmt}`, { headers: auth });
    expect(x.status(), fmt).toBe(200);
  }
}

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
const rooms = (plan: any, type: string) => plan.floors.flatMap((f: any) => f.rooms.filter((r: any) => r.type === type));

const JOURNEYS: { name: string; req: Req; check?: (plan: any) => void }[] = [
  { name: "B multi-floor G+2 independent", req: brief([30, 50, "north"], { house_type: "independent", lift: false, parking: false }, [TWO_BHK, UPPER, UPPER]),
    check: (p) => { expect(p.floors.length).toBe(3); expect(rooms(p, "lift").length).toBe(0); } },
  { name: "C lift on + parking", req: brief([40, 60, "east"], { house_type: "independent", lift: true, parking: true, parking_required: true }, [TWO_BHK, UPPER]),
    check: (p) => { expect(rooms(p, "lift").length).toBe(2); expect(rooms(p, "parking").length).toBeGreaterThan(0); } },
  { name: "C lift off + no parking", req: brief([40, 60, "east"], { house_type: "independent", lift: false, parking: false }, [TWO_BHK, UPPER]),
    check: (p) => { expect(rooms(p, "lift").length).toBe(0); expect(rooms(p, "parking").length).toBe(0); } },
  { name: "D stilt house G+2", req: brief([30, 40, "east"], { house_type: "stilt", lift: true, parking: true }, [[R("store")], TWO_BHK, UPPER]),
    check: (p) => { expect(p.floors[0].rooms.some((r: any) => r.type === "parking")).toBe(true); expect(p.floors.length).toBe(3); } },
  { name: "E twin homes 2BHK + 1BHK", req: brief([50, 60, "east"], { house_type: "twin" }, [TWO_BHK], {
      units: [{ id: "a", floors: [{ level: 0, rooms: TWO_BHK }] },
              { id: "b", floors: [{ level: 0, rooms: [R("living"), R("kitchen"), R("bedroom"), R("bathroom")] }] }] }),
    check: (p) => { const units = new Set(p.floors[0].rooms.map((r: any) => r.unit).filter(Boolean)); expect(units.size).toBeGreaterThanOrEqual(2);
      expect(p.floors[0].openings.filter((o: any) => o.kind === "main_door").length).toBe(2); } },
  { name: "F flats per floor 2BHK / 1BHK", req: brief([40, 60, "north"], { house_type: "flats_per_floor" }, [TWO_BHK, [R("living"), R("kitchen"), R("bedroom"), R("bathroom")]]),
    check: (p) => { expect(p.floors.every((f: any) => f.rooms.some((r: any) => r.type === "kitchen"))).toBe(true); } },
  { name: "G apartment G+3 4 flats", req: brief([60, 60, "east"], { house_type: "apartment", floors: 4, units_per_floor: 4 }, [TWO_BHK]),
    check: (p) => { expect(p.apartment.flats_per_floor).toBe(4); expect(p.apartment.storeys).toBe(4); } },
];

// Seven more generation jobs would not fit CI's 30-minute E2E job beside the other specs: run on demand
// (CAMPAIGN_E2E=1 npx playwright test campaign-journeys), as the test campaign did.
test.skip(!process.env.CAMPAIGN_E2E, "campaign journeys run on demand: set CAMPAIGN_E2E=1");

for (const j of JOURNEYS) {
  test(`campaign journey ${j.name}`, async ({ page }) => {
    test.setTimeout(600_000); // one generation job (up to its 300 s limit on a busy machine) plus the 3D view
    const token = await signup(page, j.name.split(" ")[0].toLowerCase());
    const { jobId, pid, plan, auth } = await generate(page.request, token, j.req);
    j.check?.(plan);
    await exportsWork(page.request, pid, auth, plan.floors.map((f: any) => f.level));
    await openAndInspect(page, jobId, plan);
  });
}
