import { defineConfig, loadEnv } from "vite";
import react from "@vitejs/plugin-react";

// Dev: the React app runs on :5173 and proxies /api to the FastAPI backend (default :8000),
// so the frontend can use relative URLs everywhere (same code in dev and production).
// Build: output goes to frontend/dist, which FastAPI serves in the Docker image.
export default defineConfig(({ mode }) => {
  const env = loadEnv(mode, process.cwd(), "");
  const proxy = {
    "/api": { target: env.VITE_PROXY_TARGET || "http://localhost:8000", changeOrigin: true },
  };
  return {
    base: "/",
    plugins: [react()],
    build: { outDir: "dist", emptyOutDir: true, chunkSizeWarningLimit: 900 },
    server: { port: 5173, proxy },
    preview: { port: 4173, proxy },
  };
});
