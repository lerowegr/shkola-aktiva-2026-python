import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll } from "../cabinet/helpers";

const CANDIDATE = {
  id: "tg-user",
  email: "tg@demo.local",
  firstName: "Аня",
  lastName: "Смирнова",
  name: "Аня Смирнова",
  telegramUsername: "anna_tg",
  hasTelegram: true,
  avatar: null,
  status: "ACTIVE",
  isOwner: false,
  isActive: true,
  permissions: [],
  isStaff: false,
  needsProfile: false,
  mustChangePassword: false,
};

const STAFF = {
  ...CANDIDATE,
  id: "tg-staff",
  email: "tg-staff@demo.local",
  name: "Полина Орлова",
  isStaff: true,
  permissions: ["applications.view_all"],
};

test.describe("Telegram Mini App /tg", () => {
  test("вне Telegram показывает экран outside и не редиректит", async ({ page, request }) => {
    const response = await request.get("/tg");
    expect(response.status()).toBe(200);
    expect(response.headers()["x-robots-tag"]).toBe("noindex");
    await page.goto("/tg");
    await expect(page.locator("[data-tg-state='outside']")).toBeVisible();
    await expect(page.getByText("Эта страница открывается из Telegram-бота.")).toBeVisible();
    await expect(page.locator("[data-tg-state='outside']").getByRole("link", { name: "Войти на сайте" })).toHaveAttribute(
      "href",
      "/login",
    );
  });

  test("неверный initData показывает ошибку и кнопку повтора", async ({ page }) => {
    await page.goto("/tg#tgWebAppData=invalid%3Dsignature");
    await expect(page.locator("[data-tg-state='message']")).toBeVisible();
    await expect(page.getByRole("button", { name: "Попробовать ещё раз" })).toBeVisible();
    await expect(page.locator("[data-tg-state='message']").getByRole("link", { name: "Войти на сайте" })).toHaveAttribute(
      "href",
      "/login",
    );
  });

  test("deep link ?to= ведёт в кабинет, initData сохраняется в sessionStorage", async ({ page }) => {
    await page.route("**/api/auth/telegram-miniapp", (route) => route.fulfill({ json: { ok: true } }));
    await page.route("https://telegram.org/**", (route) => route.abort());
    await page.route("**/api/session", (route) => route.fulfill({ json: { user: CANDIDATE } }));
    await page.route(/^https?:\/\/[^/]+\/cabinet\/application$/, (route) =>
      route.fulfill({ status: 200, contentType: "text/html", body: "<!doctype html><title>target</title>target" }),
    );
    await page.goto("/tg?to=/cabinet/application#tgWebAppData=query_id%3Dtest%26user%3D%7B%22id%22%3A1%7D");
    await expect(page).toHaveURL(/\/cabinet\/application$/);
    const stashed = await page.evaluate(() => sessionStorage.getItem("sha:tg-init-data"));
    expect(stashed).toContain("query_id=test");
  });

  test("?screen=test ведёт на /test, ?screen=site — в кабинет кандидата или организатора", async ({ browser }) => {
    for (const [screen, user, expected] of [
      ["test", CANDIDATE, "/test"],
      ["site", CANDIDATE, "/cabinet"],
      ["site", STAFF, "/staff"],
    ] as const) {
      const context = await browser.newContext();
      const page = await context.newPage();
      await page.route("**/api/auth/telegram-miniapp", (route) => route.fulfill({ json: { ok: true } }));
      await page.route("https://telegram.org/**", (route) => route.abort());
    await page.route("https://telegram.org/**", (route) => route.abort());
      await page.route("**/api/session", (route) => route.fulfill({ json: { user } }));
      await page.route(new RegExp(`^https?://[^/]+${expected}$`), (route) =>
        route.fulfill({ status: 200, contentType: "text/html", body: "<!doctype html><title>target</title>target" }),
      );
      await page.goto(`/tg?screen=${screen}#tgWebAppData=query_id%3Dtest`);
      await expect(page).toHaveURL(new RegExp(`${expected}$`));
      await context.close();
    }
  });

  test("SDK Telegram: ready() и expand() вызываются, экран ready открывается", async ({ page }) => {
    await page.addInitScript(() => {
      (window as unknown as { __tg: Record<string, number> }).__tg = { ready: 0, expand: 0 };
      (window as unknown as { Telegram: unknown }).Telegram = {
        WebApp: {
          initData: "query_id=sdk&user=%7B%22id%22%3A1%7D",
          ready() {
            (window as unknown as { __tg: Record<string, number> }).__tg.ready += 1;
          },
          expand() {
            (window as unknown as { __tg: Record<string, number> }).__tg.expand += 1;
          },
        },
      };
    });
    await page.route("**/api/auth/telegram-miniapp", (route) => route.fulfill({ json: { ok: true } }));
    await page.route("https://telegram.org/**", (route) => route.abort());
    await page.route("**/api/session", (route) => route.fulfill({ json: { user: CANDIDATE } }));
    await page.goto("/tg");
    await expect(page.locator("[data-tg-state='ready']")).toBeVisible();
    await expect(page.locator("[data-tg-site]")).toHaveAttribute("href", "/cabinet");
    const calls = await page.evaluate(() => (window as unknown as { __tg: Record<string, number> }).__tg);
    expect(calls.ready).toBeGreaterThanOrEqual(1);
    expect(calls.expand).toBeGreaterThanOrEqual(1);
  });

  test("/tg на 375px без горизонтальной прокрутки", async ({ page }) => {
    await page.setViewportSize({ width: 375, height: 812 });
    await page.goto("/tg");
    await expect(page.locator("[data-tg-state='outside']")).toBeVisible();
    await expectNoHorizontalScroll(page);
  });
});
