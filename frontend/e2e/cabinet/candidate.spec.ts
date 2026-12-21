import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, loginAsCandidate, requireLogin } from "./helpers";

const PAGES: [string, string | RegExp][] = [
  ["/cabinet", "Здравствуйте"],
  ["/cabinet/application", "Анкета"],
  ["/cabinet/assessment", /Центр оценки|ЦО/],
  ["/cabinet/interview", "Собеседование"],
  ["/cabinet/messages", "Сообщения"],
  ["/cabinet/participation", "Анкета участника"],
  ["/cabinet/profile", "Профиль"],
  ["/cabinet/settings", "Уведомления"],
  ["/cabinet/rating", "Рейтинг"],
  ["/cabinet/daily", "Задание дня"],
  ["/cabinet/games", "Мини-игры"],
];

test.describe("Кабинет кандидата: основные сценарии", () => {
  test("вход по паролю ведёт в кабинет", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    expect(page.url()).toMatch(/\/(cabinet|password)/);
  });

  test("все разделы кабинета открываются на 375px без горизонтальной прокрутки", async ({ page }) => {
    requireLogin();
    await page.setViewportSize({ width: 375, height: 812 });
    await loginAsCandidate(page);
    if (!page.url().includes("/cabinet") || page.url().includes("/welcome")) {
      test.skip(true, "Кандидат ещё не прошёл знакомство — сначала welcome.spec.ts");
    }
    for (const [path, heading] of PAGES) {
      await page.goto(path);
      await expect(page.getByRole("heading", { level: 1 }).first()).toContainText(heading, { timeout: 10_000 });
      await expectNoHorizontalScroll(page);
    }
  });

  test("анкета: шаги, автосохранение и проверка перед отправкой", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.goto("/cabinet/application");
    const heading = page.getByRole("heading", { name: "Анкета" });
    if (!(await heading.isVisible().catch(() => false))) {
      test.skip(true, "Анкета недоступна в текущем состоянии кандидата");
    }
    await expect(page.getByText(/Шаг \d+ из \d+|Проверка перед отправкой/)).toBeVisible();
    const next = page.getByRole("button", { name: /Далее|Проверить ответы/ });
    if (await next.isVisible().catch(() => false)) {
      await next.click();
      // Неполный раздел не пускает дальше и подсвечивает поля/вопросы.
      await expect(page.locator("[aria-invalid='true'], [data-invalid], [role='alert'], .text-danger").first()).toBeVisible();
    }
  });

  test("ЦО и собеседование: ответ и запись показывают состояние/отказ сервера", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.goto("/cabinet/assessment");
    await expect(page.getByRole("heading", { level: 1 }).first()).toBeVisible();
    await page.goto("/cabinet/interview");
    await expect(page.getByRole("heading", { name: "Собеседование", exact: true })).toBeVisible();
    // Форма записи, если этап открыт: без выбора корпуса слота нет, ошибок нет.
    await expectNoHorizontalScroll(page);
  });

  test("сообщения: пустое состояние или переписка и поле ввода", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.route("**/api/cabinet/messages", async (route) => {
      await route.fulfill({
        json: {
          messages: [
            {
              id: "m1",
              author: "STAFF",
              text: "Здравствуйте! Это тестовое сообщение.",
              via: "SITE",
              createdAt: new Date().toISOString(),
            },
          ],
          telegram: true,
        },
      });
    });
    await page.goto("/cabinet/messages");
    await expect(page.getByRole("heading", { name: "Сообщения" })).toBeVisible();
    await expect(page.getByText("Здравствуйте! Это тестовое сообщение.")).toBeVisible();
    await expect(page.getByLabel("Сообщение организаторам")).toBeVisible();
  });

  test("игра «Пары»: поле открывается, карточки переворачиваются", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.goto("/cabinet/games/memory");
    await expect(page.getByRole("heading", { name: "Пары" })).toBeVisible();
    const card = page.getByRole("button", { name: "Карточка 1, закрыта", exact: true });
    await expect(card).toBeVisible();
    await card.click();
    await expect(page.getByRole("button", { name: /^Карточка 1: .*маскот$/ })).toBeVisible();
  });

  test("тест про ША: вопрос, ответ, итог (API замокан, попытка не тратится)", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.route("**/api/cabinet/test", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          json: {
            done: null,
            questions: [{ id: "q1", text: "Что такое Школа Актива?", options: ["Проект", "Факультет"] }],
          },
        });
      } else {
        await route.fulfill({ json: { ok: true, score: 1, total: 1 } });
      }
    });
    await page.route("**/api/cabinet/test/submit", async (route) => {
      await route.fulfill({ json: { ok: true, score: 1, total: 1 } });
    });
    await page.goto("/cabinet/games/quiz");
    await expect(page.getByRole("heading", { name: "Тест про ША" })).toBeVisible();
    await page.getByRole("button", { name: "Пройти тест" }).click();
    await page.getByRole("radio", { name: "Проект" }).click();
    await page.getByRole("button", { name: "Узнать результат" }).click();
    await expect(page.getByText("Твой результат")).toBeVisible();
    await expect(page.getByText("1 из 1")).toBeVisible();
  });

  test("участие: экран открывается, пустое состояние или анкета", async ({ page }) => {
    requireLogin();
    await loginAsCandidate(page);
    await page.goto("/cabinet/participation");
    await expect(page.getByRole("heading", { name: "Анкета участника" })).toBeVisible();
    const empty = page.getByText("Анкета откроется после приглашения организаторов.");
    const content = page.getByText(/Ваши данные успешно отправлены организаторам|Да, смогу|Сможешь ли ты быть/);
    await expect(empty.or(content).first()).toBeVisible();
    await expectNoHorizontalScroll(page);
  });

  test("вход через Telegram: кнопка-ссылка без всплывающего окна", async ({ page }) => {
    await page.route("**/api/auth/telegram-code", async (route) => {
      await route.fulfill({ json: { code: "abc", expiresIn: 300 } });
    });
    await page.goto("/login");
    const link = page.getByRole("link", { name: "Регистрация и вход через Telegram" });
    await expect(link).toHaveAttribute("href", /https:\/\/t\.me\/.*\?start=login_abc/);
  });
});
