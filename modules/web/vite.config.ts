import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Dev: /api is proxied to the Prism mock server (`pnpm mock`) or a real API via API_PROXY.
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/api": {
        target: process.env.API_PROXY ?? "http://127.0.0.1:4010",
        changeOrigin: true,
        rewrite: (path) => (process.env.API_PROXY ? path : path.replace(/^\/api\/v1/, "")),
      },
    },
  },
  test: {
    environment: "jsdom",
    globals: true,
    setupFiles: ["./src/test-setup.ts"],
  },
});
