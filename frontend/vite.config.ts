import react from "@vitejs/plugin-react";
import { defineConfig } from "vite";

// The production build goes to frontend/dist, which the appliance serves directly (no Node at runtime).
// In development, /api is proxied to the backend (python -m veat on 127.0.0.1:8443).
export default defineConfig({
  plugins: [react()],
  build: { outDir: "dist", emptyOutDir: true, sourcemap: false, target: "es2020" },
  server: { proxy: { "/api": { target: process.env.VEAT_API ?? "http://127.0.0.1:8443", changeOrigin: false } } },
});
