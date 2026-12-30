import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The service, or the mock while the service is being built.
const service = process.env.THEEK_API ?? "http://127.0.0.1:5181";

export default defineConfig({
  plugins: [react()],
  base: "./",
  build: { outDir: "../src/theek/static", emptyOutDir: true },
  server: { proxy: { "/api": service } },
});
