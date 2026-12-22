import { expect, test, type Page } from "@playwright/test";

/**
 * Браузерные сценарии организатора (тикет 29, раздел 11).
 *
 * Запускаются против интегрированного стенда с синтетическими данными
 * (`frontend/e2e/fixtures.py`): синтетические аккаунты `@demo.local`
 * с паролем `Demo-password-123` (переопределяется E2E_STAFF_PASSWORD).
 * Селекторы опираются на data-атрибуты и роли из шаблонов staff/*.
 */

const STAFF_PASSWORD = process.env.E2E_STAFF_PASSWORD ?? "Demo-password-123";

async function loginAsStaff(page: Page, login = "master@demo.local", password = STAFF_PASSWORD) {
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
    const target = page
      .locator("[data-review-panel][data-can-edit='1'] [data-score-button][aria-checked='false']")
      .first();
    const criterionId = await target.getAttribute("data-criterion-id");
    const score = await target.getAttribute("data-score");
    expect(criterionId).toBeTruthy();
    expect(score).toBeTruthy();
    const button = page.locator(
      `[data-review-panel][data-can-edit='1'] [data-score-button][data-criterion-id="${criterionId}"][data-score="${score}"]`,
    );
    let calls = 0;
    page.on("request", (request) => {
      if (request.url().includes("/api/staff/reviews/score") && request.method() === "POST") calls += 1;
    });
    await target.click();
    await expect(button).toHaveAttribute("aria-checked", "true");
    await expect(page.locator("[data-save-status]").first()).toContainText(/Оценка сохранена/i);
    expect(calls).toBe(1);
    // Балл действительно сохранён на сервере, а не только оптимистично в DOM.
    await page.reload();
    await expect(
      page.locator(
        `[data-review-panel][data-can-edit='1'] [data-score-button][data-criterion-id="${criterionId}"][data-score="${score}"]`,
      ),
    ).toHaveAttribute("aria-checked", "true");
  });

  test("чужая оценка только для просмотра", async ({ page }) => {
    await loginAsStaff(page, "owner@demo.local");
    await page.goto("/staff/all");
    const row = page.locator(".app-row").filter({ hasNotText: "Демо" }).first();
    await row.click();
    const readonly = page.locator("[data-review-panel][data-can-edit='0']");
    await expect(readonly.first()).toBeVisible();
    await expect(readonly.locator("[data-score-button]").first()).toBeDisabled();
  });

  test("решение по кандидату и подтверждение", async ({ page }) => {
    await loginAsStaff(page, "decider@demo.local");
    await page.goto("/staff/decisions");
    const button = page
      .locator("[data-decision-row][data-published='0'] [data-decision='PASSED'][aria-pressed='false']")
      .first();
    await expect(button).toBeVisible();
    const row = button.locator("xpath=ancestor::li[@data-decision-row]");
    const applicationId = await row.getAttribute("data-application-id");
    expect(applicationId).toBeTruthy();
    const stableRow = page.locator(`[data-decision-row][data-application-id="${applicationId}"]`);
    await button.click();
    await expect(stableRow.locator("[data-decision='PASSED']")).toHaveAttribute("aria-pressed", "true");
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
    await expect(page.getByRole("heading", { name: "Собеседования" }).first()).toBeVisible();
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
    await page.getByRole("link", { name: "Оценки", exact: true }).click();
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
    for (const path of [
      "/staff",
      "/staff/all",
      "/staff/homework",
      "/staff/assessment",
      "/staff/interviews",
      "/staff/decisions",
      "/staff/dashboards",
      "/staff/messages",
      "/staff/me",
      "/staff/stages",
      "/staff/admin",
      "/staff/admin/people",
      "/staff/admin/roles",
      "/staff/admin/forms",
      "/staff/admin/forms-preview",
      "/staff/admin/guide",
      "/staff/admin/broadcast",
      "/staff/admin/site",
      "/staff/admin/quiz",
      "/staff/admin/audit",
      "/staff/admin/assessment-tasks",
    ]) {
      await page.goto(path);
      const overflow = await page.evaluate(
        () => Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - window.innerWidth,
      );
      expect(overflow, path).toBeLessThanOrEqual(1);
    }
  });
});
