import { expect, test } from "@playwright/test";

import { CANDIDATE_PASSWORD, STAFF_EMAIL, STAFF_PASSWORD, loginWithPassword } from "../cabinet/helpers";

test.describe("prefers-reduced-motion", () => {
  test("лендинг: анимации выключены, текст «О Школе» сразу контрастный", async ({ page }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await page.goto("/");
    await expect(page.getByRole("heading", { level: 1, name: "Школа Актива 2026" })).toBeVisible();
    await page.waitForTimeout(150);
    const letterAnimation = await page.locator(".wordmark .letter").first().evaluate((el) => getComputedStyle(el).animationName);
    expect(letterAnimation).toBe("none");
    const wordOpacity = await page.locator(".word").first().evaluate((el) => Number(getComputedStyle(el).opacity));
    expect(wordOpacity).toBe(1);
    const longRunning = await page.evaluate(() =>
      document
        .getAnimations()
        .filter((animation) => {
          const timing = animation.effect?.getComputedTiming();
          return animation.playState === "running" && Number(timing?.duration ?? 0) > 50;
        })
        .map((animation) => (animation.effect as KeyframeEffect | null)?.target?.className?.toString() ?? "?"),
    );
    expect(longRunning).toEqual([]);
  });

  test("кабинет и staff: переходы почти нулевые, интерфейс работает", async ({ page, browser }) => {
    await page.emulateMedia({ reducedMotion: "reduce" });
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet");
    await expect(page.getByRole("heading", { name: /Здравствуйте/ })).toBeVisible();
    const duration = await page
      .locator("a")
      .first()
      .evaluate((el) => getComputedStyle(el).transitionDuration)
      .catch(() => "0s");
    expect(parseFloat(duration)).toBeLessThanOrEqual(0.01);
    await page.goto("/cabinet/settings");
    const staffContext = await browser.newContext({ reducedMotion: "reduce" });
    const staffPage = await staffContext.newPage();
    await loginWithPassword(staffPage, STAFF_EMAIL, STAFF_PASSWORD);
    await staffPage.goto("/staff/dashboards");
    const reduced = await staffPage.evaluate(() => window.matchMedia("(prefers-reduced-motion: reduce)").matches);
    expect(reduced).toBe(true);
    const staffDuration = await staffPage
      .locator(".staff-tab")
      .first()
      .evaluate((el) => getComputedStyle(el).transitionDuration);
    expect(parseFloat(staffDuration)).toBeLessThanOrEqual(0.01);
    await staffContext.close();
  });
});
