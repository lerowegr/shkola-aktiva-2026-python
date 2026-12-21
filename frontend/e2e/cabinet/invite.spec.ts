import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll } from "./helpers";

test.describe("Приглашение и пароль", () => {
  test("недействительная ссылка приглашения объясняет, что делать", async ({ page }) => {
    test.skip(!process.env.E2E_DB, "Нужен стенд с базой данных (E2E_DB=1)");
    await page.goto("/invite/not-a-real-token");
    await expect(page.getByRole("heading", { name: "Ссылка не работает" })).toBeVisible();
    await expect(page.getByRole("link", { name: "На страницу входа" })).toBeVisible();
    await page.setViewportSize({ width: 375, height: 812 });
    await expectNoHorizontalScroll(page);
  });

  test("живое приглашение показывает почту и форму пароля", async ({ page }) => {
    const url = process.env.E2E_INVITE_URL;
    test.skip(!url, "Нужна ссылка приглашения синтетического организатора в E2E_INVITE_URL");
    await page.goto(url!);
    await expect(page.getByRole("button", { name: "Задать пароль и войти" })).toBeVisible();
    await page.getByLabel("Пароль", { exact: true }).fill("короткий");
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
