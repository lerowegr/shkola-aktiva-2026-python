import { resolve } from "node:path";
import { fileURLToPath } from "node:url";
import vue from "@vitejs/plugin-vue";
import { defineConfig } from "vitest/config";

const root = fileURLToPath(new URL(".", import.meta.url));

export default defineConfig({
  plugins: [vue()],
  resolve: {
    alias: {
      "@shared": resolve(root, "shared"),
      "@games": resolve(root, "games"),
      "@islands": resolve(root, "islands"),
    },
  },
  test: {
    environment: "node",
    include: ["tests/**/*.test.ts", "games/**/*.test.ts"],
    globals: false,
  },
});
