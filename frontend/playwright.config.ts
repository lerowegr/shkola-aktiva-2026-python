import { defineConfig, devices } from "@playwright/test";

/**
 * Браузерные сценарии кабинета кандидата.
 * Запускаются против поднятого стенда (URL из E2E_BASE_URL) или локального
 * FastAPI: `E2E_BASE_URL=http://localhost:8000 npm run test:e2e`.
 */
export default defineConfig({
  testDir: "./e2e/cabinet",
  timeout: 45_000,
  expect: { timeout: 8_000 },
  fullyParallel: false,
  retries: 0,
  reporter: [["list"]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:8000",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
  },
  projects: [
    {
      name: "desktop-chromium",
      use: { ...devices["Desktop Chrome"], viewport: { width: 1280, height: 900 } },
    },
    {
      name: "mobile-375",
      use: { ...devices["Desktop Chrome"], viewport: { width: 375, height: 812 }, isMobile: true, hasTouch: true },
    },
  ],
});
