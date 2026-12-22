import { expect, test } from "@playwright/test";

import { CANDIDATE_PASSWORD, expectNoHorizontalScroll, loginWithPassword } from "./helpers";

test.describe("Кабинет кандидата: реальные состояния демо-отбора", () => {
  test("знакомство: новый кандидат заполняет профиль и попадает в кабинет", async ({ page }) => {
    await loginWithPassword(page, "masha@demo.local", CANDIDATE_PASSWORD);
    if (!page.url().includes("/cabinet/welcome")) await page.goto("/cabinet/welcome");
    await expect(page.getByRole("heading", { name: "Давай познакомимся" })).toBeVisible();
    // Поля подставлены из имени, остальное заполняем синтетикой.
    await expect(page.getByLabel("Фамилия")).toHaveValue("Новикова");
    await page.getByRole("radio", { name: "1 курс" }).click();
    await page.getByRole("radio", { name: "МЭО" }).click();
    await page.getByLabel("Номер студенческого билета").fill("190123");
    await page.getByLabel("Телефон").fill("+7 900 000-00-01");
    await page.getByRole("button", { name: "Готово" }).click();
    await expect(page).toHaveURL(/\/cabinet(\/|$|\?)/);
    await expect(page.getByRole("heading", { name: /Здравствуйте, Маша!/ })).toBeVisible();
  });

  test("Центр оценки: кандидат выбирает слот и подтверждает запись", async ({ page }) => {
    await loginWithPassword(page, "vika@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/assessment");
    await expect(page.locator("h1", { hasText: "Центр оценки" })).toBeVisible();
    // Повторный прогон (mobile после desktop) видит уже подтверждённую запись.
    if (await page.getByText("Ваше время").isVisible().catch(() => false)) {
      await expect(page.getByRole("button", { name: /Поменять время или отказаться/ })).toBeVisible();
      await expectNoHorizontalScroll(page);
      return;
    }
    await expect(page.getByText("Выберите время своего факультета")).toBeVisible();
    const slot = page.getByRole("button", { name: /Выбрать это время/ }).first();
    await expect(slot).toBeEnabled();
    await slot.click();
    await expect(page.getByRole("alertdialog", { name: "Подтвердите выбор" })).toBeVisible();
    await page.getByRole("button", { name: "Подтвердить", exact: true }).click();
    await expect(page.getByText(/Вы записаны на выбранное время/)).toBeVisible();
    await expect(page.getByText("Ваше время")).toBeVisible();
    await expect(page.getByRole("button", { name: /Поменять время или отказаться/ })).toBeVisible();
    await expectNoHorizontalScroll(page);
  });

  test("Собеседование: запись показывает время, место и срок перезаписи", async ({ page }) => {
    await loginWithPassword(page, "zhenya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/interview");
    await expect(page.getByRole("heading", { name: "Собеседование", exact: true })).toBeVisible();
    await expect(page.getByText(/Перезаписаться можно 1 раз/)).toBeVisible();
    await expect(page.getByRole("button", { name: /Перезаписаться/ })).toBeVisible();
    await expect(page.getByText(/Корпус 2/)).toBeVisible();
    await expectNoHorizontalScroll(page);
  });

  test("Итоги: кандидат с решением PASSED видит поздравление и анкету участника", async ({ page }) => {
    await loginWithPassword(page, "kira@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/interview");
    await expect(page.getByText("Вы в Школе Актива!")).toBeVisible();
    await page.goto("/cabinet/participation");
    await expect(page.getByRole("heading", { name: "Анкета участника" })).toBeVisible();
    const done = page.getByText("Ваши данные успешно отправлены организаторам");
    if (!(await done.isVisible().catch(() => false))) {
      await page.getByRole("checkbox").check();
      await page.getByRole("button", { name: "Нет, отправить ответ" }).click();
    }
    await expect(done).toBeVisible();
  });

  test("Профиль: ник сохраняется, неверный ник показывает ошибку", async ({ page }) => {
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/profile");
    await expect(page.getByRole("heading", { name: "Профиль" })).toBeVisible();
    const input = page.getByLabel("Никнейм");
    await input.fill("ab");
    await page.getByRole("button", { name: "Ок" }).click();
    await expect(page.getByText("Ник — от 3 до 20 символов.")).toBeVisible();
    await input.fill("anya_e2e");
    await page.getByRole("button", { name: "Ок" }).click();
    await expect(page.getByText("Сохранено.")).toBeVisible();
    await expect(page.getByText("anya_e2e").first()).toBeVisible();
  });

  test("Игры и задание дня открываются без ошибок", async ({ page }) => {
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await page.goto("/cabinet/daily");
    await expect(page.getByRole("heading", { name: "Задание дня" })).toBeVisible();
    await expect(page.getByText("Задание дня").first()).toBeVisible();
    await page.goto("/cabinet/games");
    await expect(page.getByRole("heading", { name: "Мини-игры" })).toBeVisible();
    const links = page.locator("main a[href^='/cabinet/games/']");
    expect(await links.count()).toBeGreaterThanOrEqual(7);
    await page.goto("/cabinet/games/memory");
    await expect(page.getByRole("heading", { name: "Пары" })).toBeVisible();
    await page.goto("/cabinet/games/quiz");
    await expect(page.getByRole("heading", { name: "Тест про ША" })).toBeVisible();
  });
});
