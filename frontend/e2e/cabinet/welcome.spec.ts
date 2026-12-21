import { expect, test } from "@playwright/test";

import { expectNoHorizontalScroll, loginAsCandidate, requireLogin } from "./helpers";

test.describe("Знакомство кандидата", () => {
  test("форма знакомства валидирует поля и показывает подсказки", async ({ page }) => {
    requireLogin();
    await page.route("**/api/cabinet/onboarding", async (route) => {
      if (route.request().method() === "GET") {
        await route.fulfill({
          json: {
            lastName: "",
            firstName: "",
            middleName: "",
            course: "",
            faculty: "",
            studentId: "",
            phone: "",
            done: false,
            needsCredentials: true,
            login: "",
            email: "",
          },
        });
      } else {
        await route.fulfill({
          json: {
            ok: false,
            message: "Укажите фамилию.",
            problems: [
              { field: "lastName", message: "Укажите фамилию." },
              { field: "firstName", message: "Укажите имя." },
              { field: "course", message: "Выберите курс." },
              { field: "faculty", message: "Выберите факультет." },
            ],
          },
        });
      }
    });
    await loginAsCandidate(page);
    await page.goto("/cabinet/welcome");
    await expect(page.getByRole("heading", { name: "Давай познакомимся" })).toBeVisible();
    await page.getByRole("button", { name: "Готово" }).click();
    await expect(page.getByText("Проверьте выделенные поля.")).toBeVisible();
    await expect(page.getByText("Укажите фамилию.")).toBeVisible();
    await page.setViewportSize({ width: 375, height: 812 });
    await expectNoHorizontalScroll(page);
  });
});
