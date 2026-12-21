import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

const root = fileURLToPath(new URL(".", import.meta.url));
const entries = [
  "login",
  "password",
  "invite",
  "welcome",
  "cabinet-index",
  "application",
  "assessment",
  "interview",
  "messages",
  "participation",
  "profile",
  "settings",
  "rating",
  "daily",
  "games",
  "game",
  "arrival",
];

export default defineConfig({
  root,
  publicDir: false,
  // Статика (/brand, /fonts, /icons) отдаётся FastAPI из public, не бандлим её.
  plugins: [vue({ template: { transformAssetUrls: false } }), tailwindcss()],
  resolve: {
    alias: {
      "@shared": resolve(root, "shared"),
      "@games": resolve(root, "games"),
      "@islands": resolve(root, "islands"),
    },
  },
  build: {
    outDir: resolve(root, "../.frontend-dist"),
    emptyOutDir: true,
    manifest: true,
    rollupOptions: {
      input: Object.fromEntries(entries.map((name) => [`entries/${name}`, resolve(root, `entries/${name}.ts`)])),
    },
  },
  server: {
    port: 5173,
    strictPort: false,
  },
});
