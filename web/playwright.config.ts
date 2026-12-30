import { defineConfig } from "@playwright/test";

// Against the built pages, the real service and the real world. The world keeps at most 50 rooms, so each run starts its
// own. THEEK_URL runs the same tests against a service that is already up.
const url = process.env.THEEK_URL;
export default defineConfig({
  testDir: "tests",
  outputDir: "test-results",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: true,
  workers: 4,
  use: { baseURL: url ?? "http://localhost:8000/", viewport: { width: 1280, height: 720 } },
  webServer: url
    ? undefined
    : { command: "npm --prefix web run build && uv run python web/tests/serve.py --no-open", cwd: "..", url: "http://127.0.0.1:8000/api/health", timeout: 120_000 },
});
