import react from "@vitejs/plugin-react";
// `vitest/config` rather than `vite`: the plain Vite `defineConfig` has no `test` key, so a
// config written against it type-errors on the very block that configures the test run.
import { defineConfig } from "vitest/config";

export default defineConfig({
  plugins: [react()],
  server: {
    // The dev server and uvicorn are different origins. Proxying keeps every request
    // same-origin in development, so CORS is a deployment concern rather than a daily one.
    proxy: { "/api": { target: "http://localhost:8000", changeOrigin: true } },
  },
  test: {
    globals: true,
    environment: "jsdom",
    setupFiles: ["./src/test-setup.ts"],
  },
});
