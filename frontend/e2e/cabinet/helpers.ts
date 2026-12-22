import { expect, type Page } from "@playwright/test";

export const E2E_LOGIN = process.env.E2E_LOGIN ?? "anya@demo.local";
export const E2E_PASSWORD = process.env.E2E_PASSWORD ?? "Candidate-password-123";

/**
 * Сценарии опираются на синтетического кандидата из `frontend/e2e/fixtures.py`.
 * Если стенд ещё не подготовлен, тест должен упасть на входе, а не тихо
 * пропускаться: skip скрывает реальные регрессии.
 */
export function requireLogin(): void {
  expect(E2E_LOGIN, "E2E_LOGIN не должен быть пустым").not.toBe("");
  expect(E2E_PASSWORD, "E2E_PASSWORD не должен быть пустым").not.toBe("");
}


/** Вход по паролю для любого синтетического аккаунта (кандидат/организатор). */
export async function loginWithPassword(page: Page, email: string, password: string): Promise<void> {
  await page.goto("/login");
  await page.getByLabel("Логин или почта").fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL(/\/(cabinet|password|staff)(\/|$|\?)/, { timeout: 15_000 });
  if (page.url().includes("/password")) {
    await page.getByLabel("Новый пароль — от 8 знаков").fill("E2e-новый-пароль-2026");
    await page.getByLabel("Пароль ещё раз").fill("E2e-новый-пароль-2026");
    await page.getByRole("button", { name: "Сохранить пароль" }).click();
    await page.waitForURL(/\/(cabinet|staff)(\/|$|\?)/, { timeout: 15_000 });
  }
}

export const STAFF_EMAIL = process.env.E2E_STAFF_LOGIN ?? "owner@demo.local";
export const STAFF_PASSWORD = process.env.E2E_STAFF_PASSWORD ?? "Demo-password-123";
export const CANDIDATE_PASSWORD = process.env.E2E_PASSWORD ?? "Candidate-password-123";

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
