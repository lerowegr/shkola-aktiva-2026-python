import { fileURLToPath, URL } from "node:url";

import tailwindcss from "@tailwindcss/vite";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vite";

const root = fileURLToPath(new URL(".", import.meta.url));
const dist = fileURLToPath(new URL("../.frontend-dist", import.meta.url));

const candidateEntries = [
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

const inputs: Record<string, string> = {
  landing: fileURLToPath(new URL("./src/entries/landing.ts", import.meta.url)),
  test: fileURLToPath(new URL("./src/entries/test.ts", import.meta.url)),
  shared: fileURLToPath(new URL("./src/entries/shared.ts", import.meta.url)),
  pwa: fileURLToPath(new URL("./src/entries/pwa.ts", import.meta.url)),
  telegram: fileURLToPath(new URL("./src/entries/telegram.ts", import.meta.url)),
  staff: fileURLToPath(new URL("./entries/staff.ts", import.meta.url)),
  tg: fileURLToPath(new URL("./entries/tg.ts", import.meta.url)),
};
for (const name of candidateEntries) {
  inputs[`entries/${name}`] = fileURLToPath(new URL(`./entries/${name}.ts`, import.meta.url));
}

/**
 * Единая сборка клиента: Jinja-страницы получают hashed-ассеты через
 * manifest.json. Three.js и GSAP остаются в отдельных динамических чанках
 * (manualChunks), чтобы не попадать в общий бандл и не прекешироваться SW.
 */
export default defineConfig({
  root,
  publicDir: "public",
  plugins: [vue({ template: { transformAssetUrls: false } }), tailwindcss()],
  resolve: {
    alias: {
      "@": fileURLToPath(new URL("./src", import.meta.url)),
      "@shared": fileURLToPath(new URL("./shared", import.meta.url)),
      "@games": fileURLToPath(new URL("./games", import.meta.url)),
      "@islands": fileURLToPath(new URL("./islands", import.meta.url)),
    },
  },
  build: {
    outDir: dist,
    emptyOutDir: true,
    manifest: true,
    sourcemap: false,
    cssCodeSplit: true,
    rollupOptions: {
      input: inputs,
      output: {
        manualChunks(id) {
          if (id.includes("node_modules/three") || id.includes("node_modules/.pnpm/three")) return "three";
          if (id.includes("node_modules/gsap") || id.includes("node_modules/.pnpm/gsap")) return "gsap";
          return undefined;
        },
      },
    },
  },
  server: {
    port: 5173,
    strictPort: false,
  },
});
