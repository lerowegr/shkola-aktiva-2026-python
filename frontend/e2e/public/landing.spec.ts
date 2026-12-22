import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll } from "../cabinet/helpers";

test.describe("Публичный лендинг /", () => {
  test("отдаёт серверный HTML с SEO-разметкой и всеми разделами", async ({ page, request }) => {
    const response = await request.get("/");
    expect(response.status()).toBe(200);
    expect(response.headers()["x-robots-tag"]).toBeUndefined();
    const html = await response.text();
    expect(html).toContain('<html lang="ru" class="landing">');
    expect(html).toContain('property="og:image"');
    expect(html).toContain('application/ld+json');
    expect(html).toContain("FAQPage");
    expect(html).toContain("Organization");
    expect(html).toContain('rel="canonical"');

    await page.goto("/");
    await expect(page).toHaveTitle("Школа Актива 2026");
    await expect(page.getByRole("heading", { level: 1, name: "Школа Актива 2026" })).toBeVisible();
    await expect(page.locator("html")).toHaveClass(/\blanding\b/);
    for (const id of ["o-shkole", "otbor", "programma", "lyudi", "mesto", "voprosy"]) {
      await expect(page.locator(`#${id}`)).toBeVisible();
    }
    await expect(page.locator("#otbor").getByRole("heading", { name: /Анкета/ }).first()).toBeVisible();
    await expect(page.locator("footer").getByRole("link", { name: /Войти в кабинет/ })).toHaveAttribute("href", "/login");
    await expect(page.locator("header").getByRole("link", { name: /Подать заявку|Мой кабинет/ }).first()).toBeVisible();
  });

  test("FAQ: одновременно открыт один вопрос, первый открыт по умолчанию", async ({ page }) => {
    await page.goto("/");
    const details = page.locator("#voprosy details");
    const count = await details.count();
    expect(count).toBeGreaterThan(1);
    await expect(details.first()).toHaveAttribute("open", "");
    await details.nth(1).locator("summary").click();
    await expect(details.nth(1)).toHaveAttribute("open", "");
    await expect(details.first()).not.toHaveAttribute("open", "");
  });

  test("лендинг на 375px без горизонтальной прокрутки", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: "Школа Актива 2026" })).toBeVisible();
    await expectNoHorizontalScroll(page);
    // Мобильная шапка не прячет CTA.
    await expect(page.getByRole("link", { name: "Подать заявку" }).first()).toBeVisible();
  });

  test("серверный HTML читаем без JavaScript", async ({ browser, request }) => {
    const context = await browser.newContext({ javaScriptEnabled: false });
    const page = await context.newPage();
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: "Школа Актива 2026" })).toBeVisible();
    await expect(page.locator("#o-shkole")).toBeVisible();
    await expect(page.locator("#voprosy")).toBeVisible();
    await context.close();
    const response = await request.get("/");
    expect(response.status()).toBe(200);
  });
});
