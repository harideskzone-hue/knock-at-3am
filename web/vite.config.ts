import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// Dev only: the page talks to the API server on this computer. Demos use `make demo`, which
// serves the BUILT page from the Python server under the strict content security policy.
const apiPort = Number(process.env.VIZHI_PORT ?? 8765);
const webPort = Number(process.env.VIZHI_WEB_PORT ?? 5173);

export default defineConfig({
  plugins: [react()],
  server: {
    host: "127.0.0.1",
    port: webPort,
    strictPort: true,
    proxy: { "/api": `http://127.0.0.1:${apiPort}` },
  },
  build: { modulePreload: { polyfill: false }, sourcemap: false },
});
