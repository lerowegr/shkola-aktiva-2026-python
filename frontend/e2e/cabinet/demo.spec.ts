import { expect, test } from "@playwright/test";

import { CANDIDATE_PASSWORD, STAFF_EMAIL, STAFF_PASSWORD, loginWithPassword } from "./helpers";

test.describe("Демо-вход и роли", () => {
  test("демо-режим: вход кандидата в один клик ведёт в кабинет", async ({ page }) => {
    await page.goto("/login");
    const demo = page.getByRole("heading", { name: "Войти как…" });
    await expect(demo).toBeVisible();
    await page.getByRole("button", { name: /Смирнова Аня/ }).click();
    await expect(page).toHaveURL(/\/cabinet$/);
    await expect(page.getByRole("heading", { name: /Здравствуйте, Аня!/ })).toBeVisible();
  });

  test("демо-режим: вход организатора ведёт в /staff", async ({ page }) => {
    await page.goto("/login");
    await page.getByRole("button", { name: /Орлова Полина/ }).click();
    await expect(page).toHaveURL(/\/staff/);
    await expect(page.getByRole("navigation", { name: "Разделы кабинета" })).toBeVisible();
  });

  test("неверный пароль не создаёт сессию и показывает русскую ошибку", async ({ page }) => {
    await page.goto("/login");
    await page.getByLabel("Логин или почта").fill(STAFF_EMAIL);
    await page.getByLabel("Пароль", { exact: true }).fill("неверный-пароль-123");
    await page.getByRole("button", { name: "Войти" }).click();
    await expect(page.getByText(/Логин или пароль не подходят/)).toBeVisible();
    await expect(page).toHaveURL(/\/login$/);
  });

  test("сессия по паролю: cookie sha_session, доступ к кабинету и выход", async ({ page, context }) => {
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    const cookies = await context.cookies();
    const session = cookies.find((cookie) => cookie.name === "sha_session" || cookie.name === "__Secure-sha_session");
    expect(session, "cookie сессии").toBeTruthy();
    expect(session?.httpOnly).toBe(true);
    expect(session?.path).toBe("/");
    expect(session?.sameSite).toBe("Lax");

    // Старая cookie с тем же именем принимается сервером как обычная сессия.
    const token = session!.value;
    const origin = new URL(page.url()).origin;
    const fresh = await context.browser()!.newContext();
    await fresh.addCookies([
      { name: session!.name, value: token, url: origin, httpOnly: true, sameSite: "Lax" },
    ]);
    const reused = await fresh.newPage();
    const response = await reused.goto("/staff");
    expect(response?.status()).toBe(200);
    await expect(reused.getByRole("navigation", { name: "Разделы кабинета" })).toBeVisible();
    await fresh.close();

    await page.getByRole("button", { name: "Выйти из аккаунта" }).click();
    await expect(page).toHaveURL(/\/$/);
    await page.goto("/staff");
    await expect(page).toHaveURL(/\/login/);
  });

  test("чужой Origin отклоняется на изменяющих запросах", async ({ request }) => {
    const response = await request.post("/api/auth/password-login", {
      headers: { Origin: "https://evil.example" },
      data: { email: "anya@demo.local", password: CANDIDATE_PASSWORD },
    });
    expect(response.status()).toBe(403);
    expect((await response.json()).statusMessage).toContain("чужого сайта");
  });
});
