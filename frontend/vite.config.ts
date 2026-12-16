/// <reference types="vitest/config" />
import tailwindcss from "@tailwindcss/vite";
import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

const backend = process.env.FIELDOPS_API_ORIGIN ?? "http://127.0.0.1:8000";
// Keep the browser's Host header (as nginx does with `proxy_set_header Host $host`), so Django's
// CSRF origin check sees a same-origin request. Vite's string shorthand would rewrite it.
const toBackend = { target: backend, changeOrigin: false };

export default defineConfig({
  plugins: [react(), tailwindcss()],
  // Same-origin in development too (ADR-0002): the dev server proxies the API, so cookies
  // and CSRF behave exactly as they do behind nginx in production.
  server: {
    port: 5173,
    strictPort: true,
    proxy: { "/api": toBackend, "/healthz": toBackend, "/readyz": toBackend },
  },
  preview: { port: 4173, strictPort: true, proxy: { "/api": toBackend } },
  test: {
    environment: "jsdom",
    setupFiles: ["./src/test/setup.ts"],
    include: ["src/**/*.test.{ts,tsx}"],
    css: false,
  },
});
