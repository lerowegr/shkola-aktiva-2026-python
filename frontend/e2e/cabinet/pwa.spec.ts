import { expect, test } from "@playwright/test";

test.describe("PWA-интерфейс кандидата", () => {
  test("манифест и офлайн-страница соответствуют контракту", async ({ request }) => {
    const manifest = await request.get("/manifest.webmanifest");
    expect(manifest.status()).toBe(200);
    const body = (await manifest.json()) as Record<string, unknown>;
    expect(body.name).toBe("Школа Актива 2026");
    expect(body.start_url).toBe("/cabinet");
    expect(body.scope).toBe("/");
    expect(body.display).toBe("standalone");

    const offline = await request.get("/offline.html");
    expect(offline.status()).toBe(200);
    expect(await offline.text()).toContain("Нет связи");
  });

  test("service worker регистрируется на странице входа", async ({ page }) => {
    await page.goto("/login");
    await expect
      .poll(
        () =>
          page.evaluate(async () => {
            if (!("serviceWorker" in navigator)) return false;
            const registration = await navigator.serviceWorker.getRegistration();
            return Boolean(registration);
          }),
        { timeout: 10_000 },
      )
      .toBe(true);
  });

  test("офлайн-полоса появляется при потере сети", async ({ page, context }) => {
    await page.goto("/login");
    await context.setOffline(true);
    await page.evaluate(() => window.dispatchEvent(new Event("offline")));
    await expect(page.getByText("Нет соединения. Проверьте интернет")).toBeVisible();
    await context.setOffline(false);
    await page.evaluate(() => window.dispatchEvent(new Event("online")));
    await expect(page.getByText("Нет соединения. Проверьте интернет")).toBeHidden();
  });
});
