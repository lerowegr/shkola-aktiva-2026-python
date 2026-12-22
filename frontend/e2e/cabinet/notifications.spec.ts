import { expect, test } from "@playwright/test";

import { CANDIDATE_PASSWORD, STAFF_EMAIL, STAFF_PASSWORD, loginWithPassword } from "./helpers";

test.describe("Сообщения и уведомления", () => {
  test("кандидат пишет организатору, организатор отвечает, ответ приходит кандидату", async ({
    page,
    browser,
  }) => {
    const suffix = test.info().project.name;
    const question = `Тестовое сообщение из E2E (${suffix})`;
    const answer = `Ответ организатора из E2E (${suffix})`;
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/messages");
    await expect(page.getByRole("heading", { name: "Сообщения" })).toBeVisible();
    await page.getByLabel("Сообщение организаторам").fill(question);
    await page.getByRole("button", { name: "Отправить" }).click();
    await expect(page.getByText(question)).toBeVisible();

    const staffContext = await browser.newContext({ baseURL: test.info().project.use.baseURL });
    const staff = await staffContext.newPage();
    await loginWithPassword(staff, STAFF_EMAIL, STAFF_PASSWORD);
    await staff.goto("/staff/messages");
    const thread = staff.locator(".thread-row").filter({ hasText: "Смирнова Аня" }).first();
    await expect(thread).toBeVisible();
    await thread.click();
    await expect(staff.locator(".chat-pane")).toContainText(question);
    await staff.getByLabel("Сообщение кандидату").fill(answer);
    await staff.getByRole("button", { name: "Отправить" }).click();
    await expect(staff.locator(".chat-pane")).toContainText(answer);

    await page.reload();
    await expect(page.getByText(answer)).toBeVisible();
    await staffContext.close();
  });

  test("колокольчик показывает непрочитанное и отмечает прочитанным", async ({ page }) => {
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    const bell = page.locator("header").getByRole("button", { name: /Уведомления/ });
    await bell.click();
    const dialog = page.getByRole("dialog", { name: "Уведомления" });
    await expect(dialog).toBeVisible();
    await expect(dialog.getByText("Анкета открыта")).toBeVisible();
    const readAll = dialog.getByRole("button", { name: "Прочитать все" });
    if (await readAll.isVisible().catch(() => false)) {
      await readAll.click();
    }
    await expect(page.locator("header").getByRole("button", { name: "Уведомления", exact: true })).toBeVisible();
  });

  test("настройки уведомлений: переключатель сохраняется и откатывается при ошибке", async ({ page }) => {
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/settings");
    await expect(page.getByRole("heading", { name: "Уведомления", exact: true })).toBeVisible();
    const firstSwitch = page.getByRole("switch").first();
    await expect(firstSwitch).toHaveAttribute("aria-checked", "true");
    await firstSwitch.click();
    await expect(firstSwitch).toHaveAttribute("aria-checked", "false");
    await page.reload();
    await expect(page.getByRole("switch").first()).toHaveAttribute("aria-checked", "false");
    // Возвращаем исходное значение, чтобы повторный прогон (mobile) стартовал с тем же состоянием.
    await page.getByRole("switch").first().click();
    await expect(page.getByRole("switch").first()).toHaveAttribute("aria-checked", "true");

    // Ошибка сервера откатывает состояние переключателя и показывает русский текст.
    await page.route("**/api/notifications/preferences", (route) =>
      route.fulfill({ json: { ok: false, message: "Не удалось сохранить настройку." } }),
    );
    const second = page.getByRole("switch").first();
    const before = await second.getAttribute("aria-checked");
    await second.click();
    await expect(page.getByText("Не удалось сохранить настройку.")).toBeVisible();
    await expect(second).toHaveAttribute("aria-checked", before!);
  });
});
