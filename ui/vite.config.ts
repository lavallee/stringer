import path from "node:path";
import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { viteSingleFile } from "vite-plugin-singlefile";

// One file out: ui -> ../web/index.html, served by the admin backend.
export default defineConfig({
  base: "./",
  plugins: [react(), tailwindcss(), viteSingleFile()],
  resolve: { alias: { "@": path.resolve(import.meta.dirname, "src") } },
  build: { outDir: "../web", emptyOutDir: true },
  // `npm run dev` proxies the API to a locally running backend (`./dev.sh`, port 8896).
  // The server accepts a command only when the browser's Origin names the Host the request
  // arrived with. Vite's shorthand proxy rewrites Host to the backend's address, so every
  // command looked cross-origin. `changeOrigin: false` forwards the browser's own Host
  // (the dev server's), which matches its Origin: the check passes because the request is
  // in fact same-origin from the browser's side, and the server's rule is unchanged.
  server: {
    proxy: {
      "/api": { target: process.env.ADMIN_API || "http://127.0.0.1:8896", changeOrigin: false, ws: false },
    },
  },
});
