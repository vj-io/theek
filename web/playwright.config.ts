import { defineConfig } from "@playwright/test";

// Against the mock by default. THEEK_URL runs the same tests against a service that is already up.
const url = process.env.THEEK_URL;
export default defineConfig({
  testDir: "tests",
  outputDir: "test-results",
  timeout: 45_000,
  expect: { timeout: 15_000 },
  fullyParallel: true,
  workers: 4,
  use: { baseURL: url ?? "http://localhost:5180/", viewport: { width: 1280, height: 720 } },
  webServer: url
    ? undefined
    : [
        { command: "node mock/server.mjs", url: "http://127.0.0.1:5181/faults", reuseExistingServer: true },
        { command: "npx vite --port 5180 --strictPort", url: "http://localhost:5180/", reuseExistingServer: true },
      ],
});
