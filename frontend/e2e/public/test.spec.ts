import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, loginAsCandidate } from "../cabinet/helpers";

test.describe("Публичная страница теста /test", () => {
  test("гость перенаправляется на вход с возвратом на /test", async ({ page }) => {
    await page.goto("/test");
    await expect(page).toHaveURL(/\/login\?from=%2Ftest$/);
    await expect(page.getByRole("heading", { name: "Вход" })).toBeVisible();
  });

  test("кандидат проходит тест: вопрос, ответ, итог (API замокан)", async ({ page }) => {
    await loginAsCandidate(page);
    await page.route(/\/api\/cabinet\/test$/, async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          json: {
            done: null,
            questions: [{ id: "q1", text: "Что такое Школа Актива?", options: ["Проект", "Факультет"] }],
          },
        });
      } else {
        await route.fulfill({ json: { ok: true, score: 1, total: 1 } });
      }
    });
    await page.route("**/api/cabinet/test/submit", async (route) => {
      await route.fulfill({ json: { ok: true, score: 1, total: 1 } });
    });
    const response = await page.goto("/test");
    expect(response?.status()).toBe(200);
    await expect(page.getByRole("heading", { name: "Тест про ША" })).toBeVisible();
    await expect(page.getByText("Насколько хорошо ты знаешь ША?")).toBeVisible();
    await page.getByRole("button", { name: "Пройти тест" }).click();
    await page.getByRole("radio", { name: "Проект" }).click();
    await page.getByRole("button", { name: "Узнать результат" }).click();
    await expect(page.getByText("Твой результат")).toBeVisible();
    await expect(page.getByText("1 из 1")).toBeVisible();
  });

  test("серверный HTML /test не раскрывает правильные ответы", async ({ page }) => {
    await loginAsCandidate(page);
    const response = await page.request.get("/test");
    expect(response.status()).toBe(200);
    const html = await response.text();
    expect(html).toContain("Тест про ША");
    expect(html).not.toContain("Правильный ответ");
    expect(html).not.toContain("correct");
  });

  test("/test на 375px без горизонтальной прокрутки", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await loginAsCandidate(page);
    await page.goto("/test");
    await expect(page.getByRole("heading", { name: "Тест про ША" })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
