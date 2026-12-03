import { defineConfig, devices } from "@playwright/test";

// E2E: starts the FastAPI backend (LLM disabled -> deterministic) and the Vite dev server.
export default defineConfig({
  testDir: "./e2e",
  timeout: 120_000,
  expect: { timeout: 15_000 },
  // CI (.github/workflows/e2e.yml): no stray test.only, one retry for a flaky start, an HTML report kept as an artifact
  forbidOnly: !!process.env.CI,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: { baseURL: "http://localhost:5175", trace: "retain-on-failure" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: [
    {
      command: process.platform === "win32"
        ? "..\\backend\\.venv\\Scripts\\python -m uvicorn app.main:app --app-dir ../backend --port 8001"
        : "../backend/.venv/bin/python -m uvicorn app.main:app --app-dir ../backend --port 8001",
      url: "http://localhost:8001/api/v1/health",
      env: { LLM_PROVIDER: "rules", DATABASE_URL: "sqlite:///./e2e.db", MONGODB_DB: "planwright_playwright", FRONTEND_ORIGIN: "http://localhost:5175" },
      reuseExistingServer: false,
    },
    {
      command: "npx vite --port 5175 --strictPort",
      url: "http://localhost:5175",
      env: { VITE_PROXY_TARGET: "http://localhost:8001" },
      reuseExistingServer: false,
    },
  ],
});
