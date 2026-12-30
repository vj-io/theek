import { defineConfig } from "@playwright/test";

// Against the built pages, the real service and the real world. Each run starts its own, on 8000 and 8020 unless THEEK_PORT
// and THEEK_WORLD_PORT say otherwise. THEEK_URL runs the same tests against a service that is already up.
const url = process.env.THEEK_URL;
const port = process.env.THEEK_PORT ?? "8000";
export default defineConfig({
  testDir: "tests",
  outputDir: "test-results",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: true,
  workers: 4,
  use: { baseURL: url ?? `http://localhost:${port}/`, viewport: { width: 1280, height: 720 } },
  webServer: url
    ? undefined
    : { command: "npm --prefix web run build && uv run python web/tests/serve.py --no-open", cwd: "..", url: `http://127.0.0.1:${port}/api/health`, timeout: 120_000 },
});
