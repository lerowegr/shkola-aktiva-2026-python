/**
 * Съёмка эталонных скриншотов кабинета кандидата и организатора.
 *
 * Данные — только синтетические из `frontend/e2e/fixtures.py` (`@demo.local`,
 * выдуманные имена). Запуск после подготовки фикстур:
 *
 *   E2E_BASE_URL=http://127.0.0.1:8017 node frontend/e2e/capture-baseline.mjs
 *
 * Скриншоты кладутся в `docs/visual-baseline/cabinet` (1280×900 и 375×812)
 * и `docs/visual-baseline/staff` (1440×900 и 375×812).
 */
import { mkdir } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { chromium } from "@playwright/test";

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "../..");
const BASE_URL = process.env.E2E_BASE_URL ?? "http://localhost:8000";
const CANDIDATE_PASSWORD = process.env.E2E_PASSWORD ?? "Candidate-password-123";
const STAFF_EMAIL = process.env.E2E_STAFF_LOGIN ?? "owner@demo.local";
const STAFF_PASSWORD = process.env.E2E_STAFF_PASSWORD ?? "Demo-password-123";
const CABINET_DIR = path.join(ROOT, "docs", "visual-baseline", "cabinet");
const STAFF_DIR = path.join(ROOT, "docs", "visual-baseline", "staff");

const browser = await chromium.launch();

async function newPage(viewport) {
  const context = await browser.newContext({
    baseURL: BASE_URL,
    viewport,
    deviceScaleFactor: 1,
    locale: "ru-RU",
    timezoneId: "Europe/Moscow",
    reducedMotion: "reduce",
    serviceWorkers: "block",
  });
  const page = await context.newPage();
  return { context, page };
}

async function login(page, email, password) {
  await page.goto("/login");
  await page.getByLabel("Логин или почта").fill(email);
  await page.getByLabel("Пароль", { exact: true }).fill(password);
  await page.getByRole("button", { name: "Войти" }).click();
  await page.waitForURL(/\/(cabinet|staff|password)(\/|$|\?)/, { timeout: 15_000 });
}

async function prepare(page, pathname, waitFor) {
  await page.goto(pathname);
  if (waitFor) await page.locator(waitFor).first().waitFor({ state: "visible", timeout: 15_000 });
  await page.evaluate(() => document.fonts.ready);
  await page.waitForTimeout(350);
}

async function shot(page, dir, name) {
  await page.screenshot({ path: path.join(dir, `${name}.png`), animations: "disabled" });
  console.log("saved", path.relative(ROOT, path.join(dir, `${name}.png`)));
}

async function cabinetSet(viewport, suffix, mobile) {
  // Гость: вход.
  {
    const { context, page } = await newPage(viewport);
    await prepare(page, "/login", "h1");
    await shot(page, CABINET_DIR, `login-${suffix}`);
    await context.close();
  }
  // Знакомство: новый кандидат (masha).
  {
    const { context, page } = await newPage(viewport);
    await login(page, "masha@demo.local", CANDIDATE_PASSWORD);
    await prepare(page, "/cabinet/welcome", "h1");
    await shot(page, CABINET_DIR, `welcome-${suffix}`);
    await context.close();
  }
  // Основной кандидат — черновик анкеты, пустые ЦО/собеседование/участие.
  {
    const { context, page } = await newPage(viewport);
    await login(page, "anya@demo.local", CANDIDATE_PASSWORD);
    const screens = [
      ["cabinet", "/cabinet", "h1"],
      ["application", "/cabinet/application", "h1"],
      ["test", "/test", "h1"],
      ["assessment", "/cabinet/assessment", "h1"],
      ["interview", "/cabinet/interview", "h1"],
      ["participation", "/cabinet/participation", "h1"],
      ["messages", "/cabinet/messages", "h1"],
      ["profile", "/cabinet/profile", "h1"],
      ["settings", "/cabinet/settings", "h1"],
      ["rating", "/cabinet/rating", "h1"],
      ["daily", "/cabinet/daily", "h1"],
      ["games", "/cabinet/games", "h1"],
      ["game-memory", "/cabinet/games/memory", "h1"],
      ["game-quiz", "/cabinet/games/quiz", "h1"],
    ];
    for (const [name, pathname, selector] of screens) {
      await prepare(page, pathname, selector);
      await shot(page, CABINET_DIR, `${name}-${suffix}`);
    }
    await context.close();
  }
  // Центр оценки с приглашением и записью (dasha).
  {
    const { context, page } = await newPage(viewport);
    await login(page, "dasha@demo.local", CANDIDATE_PASSWORD);
    await prepare(page, "/cabinet/assessment", "#co-title");
    await shot(page, CABINET_DIR, `assessment-booked-${suffix}`);
    await context.close();
  }
  // Собеседование с записью (zhenya) и итог PASSED (kira).
  {
    const { context, page } = await newPage(viewport);
    await login(page, "zhenya@demo.local", CANDIDATE_PASSWORD);
    await prepare(page, "/cabinet/interview", "h1");
    await shot(page, CABINET_DIR, `interview-booked-${suffix}`);
    await context.close();
  }
  {
    const { context, page } = await newPage(viewport);
    await login(page, "kira@demo.local", CANDIDATE_PASSWORD);
    await prepare(page, "/cabinet/interview", "h1");
    await shot(page, CABINET_DIR, `interview-passed-${suffix}`);
    await prepare(page, "/cabinet/participation", "h1");
    await shot(page, CABINET_DIR, `participation-form-${suffix}`);
    await context.close();
  }
  console.log(mobile ? "cabinet 375 готов" : "cabinet desktop готов");
}

await mkdir(CABINET_DIR, { recursive: true });
await mkdir(STAFF_DIR, { recursive: true });

await cabinetSet({ width: 1280, height: 900 }, "desktop", false);
await cabinetSet({ width: 375, height: 812 }, "375", true);

// Кабинет организатора (owner@demo.local).
async function staffSet(viewport, suffix, wide) {
  const { context, page } = await newPage(viewport);
  await login(page, STAFF_EMAIL, STAFF_PASSWORD);
  const screens = [
    ["dashboard", "/staff/dashboards"],
    ["applications", "/staff"],
    ["assessment", "/staff/assessment"],
    ["interviews", "/staff/interviews"],
    ["decisions", "/staff/decisions"],
    ["admin-forms", "/staff/admin/forms"],
    ["admin-site", "/staff/admin/site"],
    ["admin-people", "/staff/admin/people"],
    ["admin-audit", "/staff/admin/audit"],
  ];
  for (const [name, pathname] of screens) {
    if (!wide && !["dashboard", "assessment"].includes(name)) continue;
    await prepare(page, pathname, "h1, h2");
    await shot(page, STAFF_DIR, `${name}-${suffix}`);
  }
  if (wide) {
    await prepare(page, "/staff/all", "h1");
    const href = await page.locator(".app-row").first().getAttribute("href");
    if (href) {
      await prepare(page, href, "h1");
      await shot(page, STAFF_DIR, "application-card-1440");
    }
    await prepare(page, "/staff/assessment", "h1");
    const sessionHref = await page.locator("a[href^='/staff/assessment/session/']").first().getAttribute("href");
    if (sessionHref) {
      await prepare(page, sessionHref, "h1");
      const groupHref = await page
        .locator("a[href^='/staff/assessment/']")
        .evaluateAll((links) =>
          links
            .map((link) => link.getAttribute("href"))
            .find((item) => item && !item.includes("/session/") && !item.includes("non-attendance")),
        );
      if (groupHref) {
        await prepare(page, groupHref, "h1");
        await shot(page, STAFF_DIR, "assessment-group-1440");
      }
    }
  }
  await context.close();
}

await staffSet({ width: 1440, height: 900 }, "1440", true);
await staffSet({ width: 375, height: 812 }, "375", false);

// Mini App /tg: вне Telegram и с неверным initData (отдельные загрузки —
// смена только hash не перезапускает boot страницы).
{
  const { context, page } = await newPage({ width: 375, height: 812 });
  await prepare(page, "/tg", "[data-tg-state='outside']:visible");
  await shot(page, STAFF_DIR, "tg-375");
  await context.close();
}
{
  const { context, page } = await newPage({ width: 375, height: 812 });
  await prepare(page, "/tg#tgWebAppData=invalid%3Dsignature", "[data-tg-state='message']:visible");
  await shot(page, STAFF_DIR, "tg-message-375");
  await context.close();
}

await browser.close();
console.log("Готово: скриншоты в docs/visual-baseline/{cabinet,staff}");
