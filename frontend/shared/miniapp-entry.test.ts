import test from "node:test";
import assert from "node:assert/strict";

import { miniAppSitePath, miniAppTarget, testNextAction } from "./miniapp-entry.ts";

const staff = { isStaff: true, needsProfile: false };
const candidate = { isStaff: false, needsProfile: false };
const fresh = { isStaff: false, needsProfile: true };

test("miniAppSitePath: сайт, кабинет кандидата и организатора", () => {
  assert.equal(miniAppSitePath(null), "/");
  assert.equal(miniAppSitePath(fresh), "/");
  assert.equal(miniAppSitePath(candidate), "/cabinet");
  assert.equal(miniAppSitePath(staff), "/staff");
});

test("miniAppTarget: screen=test|site и прямые ссылки ?to=", () => {
  assert.equal(miniAppTarget("test", null, candidate), "/test");
  assert.equal(miniAppTarget("site", null, staff), "/staff");
  assert.equal(miniAppTarget("site", null, null), "/");
  assert.equal(miniAppTarget(null, "/staff/decisions", candidate), "/staff/decisions");
  assert.equal(miniAppTarget(null, "/staff/messages?thread=abc", staff), "/staff/messages?thread=abc");
});

test("miniAppTarget отклоняет опасные и ведущие на /tg ссылки", () => {
  assert.equal(miniAppTarget(null, "//evil.example", candidate), null);
  assert.equal(miniAppTarget(null, "https://evil.example", candidate), null);
  assert.equal(miniAppTarget(null, "/\\evil", candidate), null);
  assert.equal(miniAppTarget(null, "/staff\n", candidate), null);
  assert.equal(miniAppTarget(null, "/tg?screen=site", candidate), null);
  assert.equal(miniAppTarget(null, "/tg", candidate), null);
  assert.equal(miniAppTarget("other", "not-a-path", candidate), null);
});

test("testNextAction ведёт по роли и профилю", () => {
  assert.deepEqual(testNextAction(null), { href: "/", label: "Перейти на сайт ША" });
  assert.equal(testNextAction(staff).href, "/staff");
  assert.equal(testNextAction(fresh).href, "/cabinet/welcome");
  assert.equal(testNextAction(candidate).href, "/cabinet");
});
