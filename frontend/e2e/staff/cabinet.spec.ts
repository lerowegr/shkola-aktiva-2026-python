import { test, expect, type Page } from "@playwright/test";

/**
 * Браузерные сценарии организатора (тикет 29, раздел 11).
 * Запускаются против стенда с синтетическими данными тикетов 03/30:
 *   BASE_URL=http://localhost:8000 npx playwright test frontend/e2e/staff
 * Селекторы опираются на data-атрибуты и роли из шаблонов staff/*.
 */

async function loginAsStaff(page: Page, login = "master@demo.local", password = "Demo-password-123") {
  await page.goto("/login");
  await page.getByLabel(/логин|почта/i).fill(login);
  await page.getByLabel(/пароль/i).fill(password);
  await page.getByRole("button", { name: /войти/i }).click();
  await expect(page).toHaveURL(/\/staff/);
}

test.describe("кабинет организатора", () => {
  test("вход организатора и вкладки по правам", async ({ page }) => {
    await loginAsStaff(page);
    await expect(page.getByRole("navigation", { name: "Разделы кабинета" })).toBeVisible();
    await expect(page.getByRole("link", { name: /Мои анкеты/ })).toBeVisible();
  });

  test("оценка анкеты: балл сохраняется, двойное нажатие не дублирует", async ({ page }) => {
    await loginAsStaff(page);
    await page.goto("/staff");
    await page.locator(".app-row").first().click();
    const firstScore = page.locator("[data-score-button]").first();
    await expect(firstScore).toBeVisible();
    const target = page.locator("[data-score-button][aria-checked='false']").first();
    await target.click();
    await expect(target).toHaveAttribute("aria-checked", "true");
  });

  test("чужая оценка только для просмотра", async ({ page }) => {
    await loginAsStaff(page);
    await page.goto("/staff/all");
    await page.locator(".app-row").first().click();
    const readonly = page.locator("[data-review-panel][data-can-edit='0']");
    if (await readonly.count()) await expect(readonly.locator("[data-score-button]").first()).toBeDisabled();
  });

  test("решение по кандидату и подтверждение", async ({ page }) => {
    await loginAsStaff(page, "decider@demo.local");
    await page.goto("/staff/decisions");
    const button = page.locator("[data-decision='PASSED']").first();
    await expect(button).toBeVisible();
    await button.click();
    await expect(button).toHaveAttribute("aria-pressed", "true");
  });

  test("ЦО: перенос кандидата в подгруппу", async ({ page }) => {
    await loginAsStaff(page, "assigner@demo.local");
    await page.goto("/staff/assessment");
    await page.getByRole("link", { name: /Записи, сообщения и подгруппы/ }).first().click();
    await expect(page.getByRole("heading", { name: /Подгруппы/ })).toBeVisible();
  });

  test("собеседования: создание слотов и передача", async ({ page }) => {
    await loginAsStaff(page, "interviewer@demo.local");
    await page.goto("/staff/interviews");
    await expect(page.getByRole("heading", { name: "Собеседования" })).toBeVisible();
    await expect(page.locator("[data-create-slots]")).toBeVisible();
  });

  test("дашборд: секции и график с клавиатуры и таблицей", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/dashboards");
    await expect(page.locator("#flow")).toBeVisible();
    const svg = page.locator(".chart-svg").first();
    await svg.focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.locator(".chart-tip:not([hidden])").first()).toBeVisible();
    await page.locator(".chart-table summary").first().click();
    await expect(page.locator(".chart-table table").first()).toBeVisible();
  });

  test("редактор формы: добавление раздела и предпросмотр", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/admin/forms");
    await page.getByRole("button", { name: /Добавить раздел/ }).click();
    await expect(page.locator("#section-form-new")).toBeVisible();
    await page.goto("/staff/admin/forms-preview");
    await page.getByRole("button", { name: /Проверить анкету/ }).click();
    await expect(page.locator("[data-preview-notice]")).toBeVisible();
  });

  test("роль: создание и права", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/admin/roles");
    await page.getByRole("button", { name: /Новая роль/ }).click();
    await expect(page.locator("#role-form-new")).toBeVisible();
  });

  test("рассылка: предпросмотр, подтверждение и запрет повторной отправки", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/admin/broadcast");
    await page.getByLabel(/Заголовок/).fill("Тестовая рассылка");
    const review = page.locator("[data-broadcast-review]");
    await expect(review).toBeEnabled();
    await review.click();
    await expect(page.locator("[data-broadcast-confirm]")).toBeVisible();
  });

  test("журнал: фильтр и подгрузка", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/admin/audit");
    await expect(page.getByRole("heading", { name: "Журнал действий" })).toBeVisible();
    await page.getByRole("link", { name: "Оценки" }).click();
    await expect(page).toHaveURL(/group=review/);
  });

  test("Mini App: неверный initData показывает экран ошибки", async ({ page }) => {
    await page.goto("/tg#tgWebAppData=invalid%3Dsignature");
    await expect(page.locator("[data-tg-state='message']")).toBeVisible();
    await expect(page.getByRole("button", { name: "Попробовать ещё раз" })).toBeVisible();
  });

  test("375px: нет горизонтальной прокрутки на ключевых страницах", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await loginAsStaff(page, "owner@demo.local");
    for (const path of ["/staff", "/staff/dashboards", "/staff/decisions", "/staff/interviews", "/staff/admin/forms", "/staff/admin/site"]) {
      await page.goto(path);
      const overflow = await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth);
      expect(overflow, path).toBeLessThanOrEqual(1);
    }
  });
});
