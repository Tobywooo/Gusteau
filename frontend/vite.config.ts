import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// In production, Caddy forwards /api to Azure and adds the function key. Locally, Vite forwards it to `func start`.
export default defineConfig({
  plugins: [react()],
  server: { host: "127.0.0.1", port: 5173, strictPort: true, proxy: { "/api": { target: "http://127.0.0.1:7071", changeOrigin: true } } },
});
