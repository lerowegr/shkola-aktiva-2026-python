import { expect, test } from "@playwright/test";

test.describe("Mini App / Telegram-фрейм", () => {
  test("подпись initData из hash сохраняется в sessionStorage", async ({ page }) => {
    // Telegram открывает Mini App с #tgWebAppData=…; страница должна запомнить подпись.
    await page.addInitScript(() => {
      window.addEventListener("DOMContentLoaded", () => {
        // SDK недоступен без сети Telegram — проверяем только перехват адреса.
      });
    });
    await page.goto("/login#tgWebAppData=query_id%3Dtest%26user%3D%7B%22id%22%3A1%7D");
    const stashed = await page.evaluate(() => sessionStorage.getItem("sha:tg-init-data"));
    expect(stashed).toContain("query_id=test");
  });
});
