import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev only: the page talks to the API server on this computer. The built page is served by that
// same server, so the strict content security policy applies to it.
export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: 5173,
    strictPort: true,
    proxy: { "/api": "http://127.0.0.1:8765" },
  },
  build: { modulePreload: { polyfill: false }, sourcemap: false },
});
