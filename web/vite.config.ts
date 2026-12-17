import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";

// npm run dev serves the site on :5173 and forwards /api to python app.py --api-only (:8000).
export default defineConfig({
  plugins: [react()],
  build: { chunkSizeWarningLimit: 1500 },
  server: { proxy: { "/api": "http://127.0.0.1:8000" } },
});
