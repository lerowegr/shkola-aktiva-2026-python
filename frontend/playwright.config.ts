import { defineConfig, devices } from "@playwright/test";

/**
 * Браузерные сценарии платформы Школа Актива.
 *
 * Проекты:
 *  - public-desktop — лендинг `/`, `/test` и Telegram Mini App `/tg`
 *    (`e2e/public/*.spec.ts`);
 *  - cabinet-desktop / cabinet-mobile — вход/демо, приглашения, кабинет
 *    кандидата, PWA, сообщения и уведомления (`e2e/cabinet/*.spec.ts`);
 *  - staff-desktop — кабинет организатора, админка, дашборды, права и /tg
 *    (`e2e/staff/*.spec.ts`);
 *  - quality — axe (0 critical/serious), prefers-reduced-motion и PWA
 *    (`e2e/quality/*.spec.ts`).
 *
 * Запускаются против поднятого интегрированного стенда (URL из E2E_BASE_URL,
 * по умолчанию http://localhost:8000) с синтетическими данными из
 * `frontend/e2e/fixtures.py`:
 *   E2E_BASE_URL=http://127.0.0.1:8017 npm run test:e2e
 */
export default defineConfig({
  testDir: "./e2e",
  timeout: 60_000,
  expect: { timeout: 10_000 },
  fullyParallel: false,
  workers: process.env.E2E_WORKERS ? Number(process.env.E2E_WORKERS) : 1,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    video: "off",
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
  },
  projects: [
    {
      name: "public-desktop",
      testMatch: /public\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } },
    },
    {
      name: "cabinet-desktop",
      testMatch: /cabinet\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } },
    },
    {
      name: "cabinet-mobile",
      testMatch: /cabinet\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true },
    },
    {
      name: "staff-desktop",
      testMatch: /staff\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } },
    },
    {
      name: "quality",
      testMatch: /quality\/.*\.spec\.ts/,
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } },
    },
  ],
});
