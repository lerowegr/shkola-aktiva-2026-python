import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll } from "./helpers";

test.describe("Приглашение и пароль", () => {
  test("недействительная ссылка приглашения объясняет, что делать", async ({ page }) => {
    await page.goto("/invite/not-a-real-token");
    await expect(page.getByRole("heading", { name: "Ссылка не работает" })).toBeVisible();
    await expect(page.getByRole("link", { name: "На страницу входа" })).toBeVisible();
    await page.setViewportSize({ width: 375, height: 812 });
    await expectNoHorizontalScroll(page);
  });

  test("живое приглашение показывает почту и форму пароля", async ({ page }) => {
    await page.goto(process.env.E2E_INVITE_URL ?? "/invite/e2e-invite-token");
    await expect(page.getByRole("button", { name: "Задать пароль и войти" })).toBeVisible();
    await page.getByLabel("Пароль", { exact: true }).fill("корот");
    await expect(page.getByText(/Пароль короче 8 знаков/)).toBeVisible();
    await page.setViewportSize({ width: 375, height: 812 });
    await expectNoHorizontalScroll(page);
  });

  test("страница обязательной смены пароля без сессии уходит на вход", async ({ page }) => {
    await page.context().clearCookies();
    await page.goto("/password");
    await expect(page).toHaveURL(/\/login$/);
  });
});
