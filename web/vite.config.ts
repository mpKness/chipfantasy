import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// npm run dev serves the site on :5173 and forwards /api to python app.py --api-only (:8000).
// npm run build:viewer (--mode viewer) builds the read-only copy that Publish puts on
// Cloudflare Pages: relative paths, no API, reads data/*.json next to index.html.
export default defineConfig(({ mode }) => ({
  plugins: [react()],
  base: mode === "viewer" ? "./" : "/",
  build: { chunkSizeWarningLimit: 1500, outDir: mode === "viewer" ? "dist-viewer" : "dist" },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
}));
