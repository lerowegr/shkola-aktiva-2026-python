import { defineConfig } from "vite";
import vue from "@vitejs/plugin-vue";

/**
 * Отдельная сборка тикета 29. При интеграции с тикетом 27 входы staff/tg
 * можно добавить в общий frontend/vite.config.ts; шаблоны staff/base.html.j2
 * и tg/index.html.j2 принимают vite_staff_css / vite_staff_js / vite_tg_js.
 */
export default defineConfig({
  plugins: [vue()],
  build: {
    outDir: "../.frontend-dist/staff",
    manifest: true,
    rollupOptions: {
      input: {
        staff: "entries/staff.ts",
        tg: "entries/tg.ts",
      },
    },
  },
});
