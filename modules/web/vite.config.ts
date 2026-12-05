import react from "@vitejs/plugin-react";
import { defineConfig } from "vitest/config";

// Dev: /api is proxied to the Prism mock server (`pnpm mock`) or a real API via API_PROXY.
// /live is go2rtc (profile `video`, port 1984), as the Caddy edge proxy serves it.
const GO2RTC = process.env.GO2RTC_PROXY ?? "http://127.0.0.1:1984";
export default defineConfig({
  plugins: [react()],
  server: {
    port: 5173,
    proxy: {
      "/live": {
        target: GO2RTC,
        ws: true,
        changeOrigin: true,
        rewrite: (path) => path.replace(/^\/live/, ""),
        // go2rtc refuses a WebSocket whose Origin differs from its Host. Behind Caddy both
        // are the same site; here the page is on :5173, so make Origin match the target.
        configure: (proxy) => {
          proxy.on("proxyReqWs", (proxyReq) => {
            proxyReq.setHeader("Origin", GO2RTC);
          });
        },
      },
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
    // Tests see exactly what the fake API returns, whatever .env.local says.
    env: { VITE_DEMO_DATA: "" },
  },
});
