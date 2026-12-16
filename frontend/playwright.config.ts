import { defineConfig, devices } from "@playwright/test";

/**
 * Local: starts a fresh backend (scripts/e2e-backend.sh, dedicated DB) and the Vite dev server.
 * Against a deployment: E2E_BASE_URL=https://… npx playwright test (no servers are started).
 */
const external = process.env.E2E_BASE_URL;

export default defineConfig({
  testDir: "./e2e",
  fullyParallel: false,
  workers: 1,
  // Against a deployment, sign-ins may wait out the real rate limit (see login() in e2e/helpers.ts).
  timeout: external ? 180_000 : 30_000,
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    baseURL: external ?? "http://127.0.0.1:5174",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { ...devices["Desktop Chrome"] }, testIgnore: /mobile/ },
    { name: "mobile", use: { ...devices["Pixel 7"] }, testMatch: /mobile/ },
  ],
  webServer: external
    ? undefined
    : [
        {
          command: "../scripts/e2e-backend.sh",
          url: "http://127.0.0.1:8001/readyz",
          timeout: 120_000,
          reuseExistingServer: false,
        },
        {
          command: "npx vite --port 5174 --host 127.0.0.1 --strictPort",
          url: "http://127.0.0.1:5174",
          env: { FIELDOPS_API_ORIGIN: "http://127.0.0.1:8001" },
          timeout: 60_000,
          reuseExistingServer: false,
        },
      ],
});
