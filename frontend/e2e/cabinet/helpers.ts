import { expect, test, type Page } from "@playwright/test";

export const E2E_LOGIN = process.env.E2E_LOGIN ?? "";
export const E2E_PASSWORD = process.env.E2E_PASSWORD ?? "";

export function requireLogin(): void {
  test.skip(!E2E_LOGIN || !E2E_PASSWORD, "Нужны E2E_LOGIN и E2E_PASSWORD синтетического кандидата");
}

export async function loginAsCandidate(page: Page): Promise<void> {
  await page.goto("/login");
  const login = page.getByLabel("Логин или почта");
  const password = page.getByLabel("Пароль", { exact: true });
  await login.fill(E2E_LOGIN);
  await password.fill(E2E_PASSWORD);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL(/\/(cabinet|password)(\/|$|\?)/, { timeout: 15_000 });
  if (page.url().includes("/password")) {
    await page.getByLabel("Новый пароль — от 8 знаков").fill("E2e-новый-пароль-2026");
    await page.getByLabel("Пароль ещё раз").fill("E2e-новый-пароль-2026");
    await page.getByRole("button", { name: "Сохранить пароль" }).click();
    await page.waitForURL(/\/(cabinet|staff)(\/|$|\?)/, { timeout: 15_000 });
  }
  if (page.url().includes("/cabinet/welcome")) {
    // Знакомство — отдельный сценарий welcome.spec.ts; здесь просто фиксируем состояние.
    return;
  }
}

export async function expectNoHorizontalScroll(page: Page): Promise<void> {
  const overflow = await page.evaluate(() => {
    const root = document.documentElement;
    return Math.max(root.scrollWidth, document.body.scrollWidth) - window.innerWidth;
  });
  expect(overflow, "горизонтальная прокрутка на 375px").toBeLessThanOrEqual(1);
}
