import { createRequire } from "node:module";

import { expect, test, type Page } from "@playwright/test";

import { CANDIDATE_PASSWORD, STAFF_EMAIL, STAFF_PASSWORD, loginWithPassword } from "../cabinet/helpers";

const require = createRequire(import.meta.url);
const AXE_PATH = require.resolve("axe-core/axe.min.js");

async function audit(page: Page, path: string): Promise<void> {
  await page.goto(path);
  await page.waitForTimeout(700);
  await page.addScriptTag({ path: AXE_PATH });
  const result = await page.evaluate(async () => {
    const axe = (window as unknown as { axe: { run: (ctx: Document, opts: unknown) => Promise<{ violations: Violation[] }> } }).axe;
    const report = await axe.run(document, {
      runOnly: { type: "tag", values: ["wcag2a", "wcag2aa", "wcag21a", "wcag21aa"] },
    });
    return report.violations
      .filter((violation) => violation.impact === "critical" || violation.impact === "serious")
      .map((violation) => ({
        id: violation.id,
        impact: violation.impact,
        help: violation.help,
        nodes: violation.nodes.map((node) => ({
          target: node.target.join(" "),
          html: node.html.slice(0, 240),
        })),
      }));
  });
  expect(result, `axe serious/critical на ${path}: ${JSON.stringify(result, null, 2)}`).toEqual([]);
}

interface Violation {
  id: string;
  impact: string | null;
  help: string;
  nodes: { target: string[]; html: string }[];
}

test.describe("Доступность: axe (0 critical/serious)", () => {
  test("публичные страницы", async ({ page }) => {
    test.setTimeout(120_000);
    await audit(page, "/");
    await audit(page, "/login");
    await audit(page, "/tg");
    await page.goto("/offline.html");
    await expect(page.getByText("Нет связи")).toBeVisible();
  });

  test("кабинет кандидата", async ({ page }) => {
    test.setTimeout(180_000);
    await loginWithPassword(page, "anya@demo.local", CANDIDATE_PASSWORD);
    await audit(page, "/test");
    for (const path of [
      "/cabinet",
      "/cabinet/application",
      "/cabinet/assessment",
      "/cabinet/interview",
      "/cabinet/messages",
      "/cabinet/participation",
      "/cabinet/profile",
      "/cabinet/settings",
      "/cabinet/rating",
      "/cabinet/daily",
      "/cabinet/games",
      "/cabinet/games/memory",
    ]) {
      await audit(page, path);
    }
  });

  test("кабинет организатора и админка", async ({ page }) => {
    test.setTimeout(180_000);
    await loginWithPassword(page, STAFF_EMAIL, STAFF_PASSWORD);
    for (const path of [
      "/staff",
      "/staff/all",
      "/staff/dashboards",
      "/staff/decisions",
      "/staff/interviews",
      "/staff/assessment",
      "/staff/admin/forms",
      "/staff/admin/site",
    ]) {
      await audit(page, path);
    }
  });
});
