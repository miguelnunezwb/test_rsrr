import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import path from "node:path";
import { fileURLToPath } from "node:url";

const dir = path.dirname(fileURLToPath(import.meta.url));

export default defineConfig({
  plugins: [react()],
  root: dir,
  resolve: {
    alias: {
      "@shared": path.resolve(dir, "../shared"),
    },
  },
  server: {
    port: 5173,
    allowedHosts: [".trycloudflare.com"],
    proxy: {
      "/api": "http://127.0.0.1:8787",
      "/collaboration": {
        target: "ws://127.0.0.1:8787",
        ws: true,
      },
    },
  },
});
