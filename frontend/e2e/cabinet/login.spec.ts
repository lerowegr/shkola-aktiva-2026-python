import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll } from "./helpers";

test.describe("Вход кандидата", () => {
  test("страница входа открывается, показывает форму пароля и Telegram", async ({ page }) => {
    await page.goto("/login");
    await expect(page.getByRole("heading", { name: "Вход" })).toBeVisible();
    await expect(page.getByLabel("Логин или почта")).toBeVisible();
    await expect(page.getByLabel("Пароль", { exact: true })).toBeVisible();
    await expect(page.getByRole("button", { name: "Войти" })).toBeDisabled();
  });

  test("неверный пароль показывает русское сообщение сервера и не отправляет дубль", async ({ page }) => {
    await page.route("**/api/auth/password-login", async (route) => {
      await route.fulfill({ json: { ok: false, message: "Логин или пароль не подходят." } });
    });
    let calls = 0;
    page.on("request", (request) => {
      if (request.url().includes("/api/auth/password-login")) calls += 1;
    });
    await page.goto("/login");
    await page.getByLabel("Логин или почта").fill("candidate@demo.local");
    await page.getByLabel("Пароль", { exact: true }).fill("неверный пароль");
    await page.getByRole("button", { name: "Войти" }).click();
    await expect(page.getByText("Логин или пароль не подходят.")).toBeVisible();
    expect(calls).toBe(1);
  });

  test("Mini App ссылка ведёт на /tg, 375px без горизонтальной прокрутки", async ({ page }) => {
    await page.route("**/api/auth/telegram-code", async (route) => {
      await route.fulfill({ json: { code: "test-code", expiresIn: 300 } });
    });
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/login");
    await expect(page.getByRole("link", { name: "Открыть мини-приложение в Telegram" })).toHaveAttribute("href", "/tg");
    await expectNoHorizontalScroll(page);
  });
});
