import test from "node:test";
import assert from "node:assert/strict";

import { inTelegram, stashInitData, telegramInitData } from "./telegram.ts";

function mockBrowser(hash = "", sdkData = "") {
  const store = new Map<string, string>();
  const sessionStorage = {
    getItem: (key: string) => store.get(key) ?? null,
    setItem: (key: string, value: string) => void store.set(key, value),
    removeItem: (key: string) => void store.delete(key),
  };
  const headers: Record<string, unknown> = { Telegram: { WebApp: { initData: sdkData } } };
  (globalThis as unknown as Record<string, unknown>).window = {
    location: { hash },
    ...headers,
  };
  (globalThis as unknown as Record<string, unknown>).sessionStorage = sessionStorage;
  return { store };
}

test("inTelegram и telegramInitData читают hash и sessionStorage", () => {
  const { store } = mockBrowser("#tgWebAppData=abc%3D1");
  assert.equal(inTelegram(), true);
  assert.equal(telegramInitData(), "abc=1");

  mockBrowser("");
  stashInitData("stashed");
  assert.equal(inTelegram(), true);
  assert.equal(telegramInitData(), "stashed");
  assert.equal(store.size, 0);
});

test("приоритет у initData из SDK", () => {
  mockBrowser("#tgWebAppData=from-hash");
  const win = (globalThis as unknown as { window: { Telegram: { WebApp: { initData: string } } } }).window;
  win.Telegram.WebApp.initData = "from-sdk";
  assert.equal(telegramInitData(), "from-sdk");
});
