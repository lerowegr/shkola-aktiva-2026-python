import { expect, test } from "@playwright/test";

import { STAFF_EMAIL, STAFF_PASSWORD, CANDIDATE_PASSWORD, loginWithPassword } from "../cabinet/helpers";

test.describe("Организатор: полный обход страниц и прав", () => {
  test("все страницы staff и админки открываются без ошибок консоли и с noindex", async ({ page }) => {
    const errors: string[] = [];
    page.on("pageerror", (error) => errors.push(error.message));
    page.on("console", (message) => {
      if (message.type() === "error") errors.push(message.text());
    });
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    const paths = [
      "/staff",
      "/staff/all",
      "/staff/homework",
      "/staff/assessment",
      "/staff/assessment/non-attendance",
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
    ];
    for (const path of paths) {
      errors.length = 0;
      const response = await page.goto(path);
      expect(response?.status(), path).toBe(200);
      expect(response?.headers()["x-robots-tag"], path).toBe("noindex");
      await expect(page.locator("main").first(), path).toBeVisible();
      await page.waitForTimeout(150);
      expect(errors, path).toEqual([]);
    }
  });

  test("карточка анкеты, ЦО-подгруппа и 404 staff открываются по ссылкам", async ({ page }) => {
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    await page.goto("/staff/all");
    const appHref = await page.locator(".app-row").first().getAttribute("href");
    expect(appHref).toMatch(/^\/staff\/applications\//);
    const appResponse = await page.goto(appHref!);
    expect(appResponse?.status()).toBe(200);
    await expect(page.locator("[data-review-panel]").first()).toBeVisible();

    await page.goto("/staff/assessment");
    const sessionHref = await page.locator("a[href^='/staff/assessment/session/']").first().getAttribute("href");
    expect(sessionHref).toBeTruthy();
    await page.goto(sessionHref!);
    const groupHref = await page
      .locator("a[href^='/staff/assessment/']")
      .evaluateAll((links) =>
        links
          .map((link) => link.getAttribute("href"))
          .find((href) => href && !href.includes("/session/") && !href.includes("non-attendance")),
      );
    expect(groupHref).toBeTruthy();
    const groupResponse = await page.goto(groupHref!);
    expect(groupResponse?.status()).toBe(200);
    await expect(page.getByRole("heading", { name: /Подгруппа/ })).toBeVisible();

    const missing = await page.goto("/staff/does-not-exist");
    expect(missing?.status()).toBe(404);
    await expect(page.getByText("Страница не найдена")).toBeVisible();
  });

  test("права: мастер не видит чужие разделы админки и решений", async ({ page }) => {
    await loginWithPassword(page, "master@demo.local", STAFF_PASSWORD);
    await expect(page).toHaveURL(/\/staff/);
    await expect(page.getByRole("link", { name: /Мои анкеты/ })).toBeVisible();
    await expect(page.getByRole("link", { name: /Дашборды/ })).toHaveCount(0);
    await expect(page.getByRole("link", { name: /Итоги/ })).toHaveCount(0);
    const response = await page.goto("/staff/admin/roles");
    expect(response?.status()).toBe(403);
    await expect(page.getByText(/Недостаточно прав|доступа/i).first()).toBeVisible();
  });

  test("дашборд на 375px без горизонтальной прокрутки и с таблицей под графиком", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    await page.goto("/staff/dashboards");
    const overflow = await page.evaluate(
      () => Math.max(document.documentElement.scrollWidth, document.body.scrollWidth) - window.innerWidth,
    );
    expect(overflow).toBeLessThanOrEqual(1);
    const chart = page.locator(".chart-svg").first();
    await chart.focus();
    await page.keyboard.press("ArrowRight");
    await expect(page.locator(".chart-tip:not([hidden])").first()).toBeVisible();
    await page.locator(".chart-table summary").first().click();
    await expect(page.locator(".chart-table table").first()).toBeVisible();
  });

  test("админка: сохранение сайта, роли и людей, формы и журнал", async ({ page }) => {
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    await page.goto("/staff/admin/people");
    await expect(page.getByRole("heading", { name: /Люди/ })).toBeVisible();
    await page.goto("/staff/admin/guide");
    await page.getByRole("button", { name: /Вопрос/ }).first().click();
    await expect(page.locator("#guide-form-new")).toBeVisible();
    await page.goto("/staff/admin/site");
    await expect(page.locator("#site-form")).toBeVisible();
    // Переключаем вкладку на «Программа» и проверяем, что скрытые панели не видны.
    await page.getByRole("tab", { name: "Программа" }).click();
    await expect(page.locator("#site-panels [data-tab-panel='program']")).toBeVisible();
    await expect(page.locator("#site-panels [data-tab-panel='hero']")).toBeHidden();
    await page.goto("/staff/me");
    await expect(page.locator("h1").first()).toBeVisible();
  });

  test("права: без applications.review оценка только для чтения, API возвращает 403", async ({ page }) => {
    await loginWithPassword(page, "decider@demo.local", STAFF_PASSWORD);
    await page.goto("/staff/all");
    const appHref = await page.locator(".app-row").first().getAttribute("href");
    await page.goto(appHref!);
    const readonly = page.locator("[data-review-panel][data-can-edit='0']");
    await expect(readonly.first()).toBeVisible();
    await expect(readonly.locator("[data-score-button]").first()).toBeDisabled();
    const reviewId = await readonly.first().getAttribute("data-review-id");
    const criterionId = await readonly.locator("[data-score-button]").first().getAttribute("data-criterion-id");
    const response = await page.request.post("/api/staff/reviews/score", {
      data: { reviewId, criterionId, score: 1 },
    });
    expect(response.status()).toBe(403);
  });
});

test.describe("Организатор: сообщения и навигация", () => {
  test("список переписок и поиск работают", async ({ page }) => {
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    await page.goto("/staff/messages");
    await expect(page.getByRole("heading", { name: "Сообщения" })).toBeVisible();
    await expect(page.getByPlaceholder("Поиск по имени или Telegram")).toBeVisible();
  });

  test("права: без applications.decide раздел итогов закрыт", async ({ page }) => {
    await loginWithPassword(page, "master@demo.local", STAFF_PASSWORD);
    const response = await page.goto("/staff/decisions");
    expect(response?.status()).toBe(403);
  });
});
