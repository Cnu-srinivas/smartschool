import { defineConfig, devices } from "@playwright/test";

const PORT = Number(process.env.E2E_PORT ?? 3100);
const baseURL = `http://localhost:${PORT}`;

/**
 * Smoke e2e runs against `next dev` with the API served by MSW
 * (NEXT_PUBLIC_API_MOCKING=enabled), so no backend is needed.
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 90_000,
  // `next dev` compiles each route on first visit.
  expect: { timeout: 30_000 },
  // One worker: `next dev` compiles routes on demand and broadcasts HMR updates to every
  // open page, which can cancel another test's in-flight client navigation.
  fullyParallel: false,
  workers: 1,
  forbidOnly: Boolean(process.env.CI),
  retries: process.env.CI ? 1 : 0,
  reporter: process.env.CI ? "github" : "list",
  use: { baseURL, trace: "on-first-retry" },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"] } }],
  webServer: {
    command: `npx next dev -p ${PORT}`,
    url: `${baseURL}/login`,
    reuseExistingServer: !process.env.CI,
    timeout: 180_000,
    env: {
      NEXT_PUBLIC_API_URL: "http://localhost:8000/api/v1",
      NEXT_PUBLIC_API_MOCKING: "enabled",
    },
  },
});
