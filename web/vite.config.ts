import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Start the service first: `uv run theek`.
const service = "http://127.0.0.1:8000";

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "../src/theek/static", emptyOutDir: true },
  server: { proxy: { "/api": service, "/ingest": service } },
});
