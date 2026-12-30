import { defineConfig } from "@playwright/test";

// Against the real world and the mock of the service. The world keeps at most 50 rooms, so each run starts its own.
// THEEK_URL runs the same tests against a service that is already up.
const url = process.env.THEEK_URL;
export default defineConfig({
  testDir: "tests",
  outputDir: "test-results",
  timeout: 90_000,
  expect: { timeout: 20_000 },
  fullyParallel: true,
  workers: 4,
  use: { baseURL: url ?? "http://localhost:5180/", viewport: { width: 1280, height: 720 } },
  webServer: url
    ? undefined
    : [
        { command: "uv run python -m world --port 8020", cwd: "..", env: { THEEK_INGEST_URL: "http://127.0.0.1:5181/api/ingest" }, url: "http://127.0.0.1:8020/health" },
        { command: "node mock/server.mjs", url: "http://127.0.0.1:5181/api/health" },
        { command: "npx vite --port 5180 --strictPort", url: "http://localhost:5180/" },
      ],
});
