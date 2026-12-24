import { defineConfig, devices } from "@playwright/test";

// Set E2E_PORT and E2E_WEB (a build folder) to run next to another test run.
const port = process.env.E2E_PORT ?? "8319";

const SETTINGS = /@settings/;
const desktop = { ...devices["Desktop Chrome"], viewport: { width: 1440, height: 900 } };

// Tests run against the built interface served by the real API, with its content policy.
export default defineConfig({
  testDir: "e2e",
  // Six browsers share two analysis workers, so an email can wait in the queue for a while.
  expect: { timeout: 30_000 },
  // A laptop on battery needs far longer for the same steps.
  timeout: 120_000,
  use: { baseURL: `http://127.0.0.1:${port}` },
  projects: [
    { name: "desktop", use: desktop, grepInvert: SETTINGS },
    { name: "phone", use: { ...devices["Pixel 7"] }, grepInvert: SETTINGS },
    // A setting changes the app for everyone, so these tests run alone at the end.
    { name: "settings", use: desktop, grep: SETTINGS, workers: 1, dependencies: ["desktop", "phone"] },
  ],
  webServer: {
    // A throwaway database with one user per role. PostgreSQL must be running.
    command: "uv run python -m tests.e2e_server",
    cwd: "../backend",
    url: `http://127.0.0.1:${port}/api/v1/health`,
  },
});
