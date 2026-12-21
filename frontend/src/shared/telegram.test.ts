import { beforeEach, describe, expect, it, vi } from "vitest";

import {
  haptic,
  inTelegram,
  loadTelegramSdk,
  resetTelegramSdkLoaderForTests,
  STASH,
  stashInitData,
  telegramInitData,
} from "./telegram";

function cleanup(): void {
  delete (window as unknown as { Telegram?: unknown }).Telegram;
  window.location.hash = "";
  sessionStorage.clear();
  document.head.innerHTML = "";
  resetTelegramSdkLoaderForTests();
}

describe("Telegram Mini App", () => {
  beforeEach(cleanup);

  it("вне Telegram не считает себя Mini App и не грузит SDK", () => {
    expect(inTelegram()).toBe(false);
    expect(telegramInitData()).toBeNull();
  });

  it("узнаёт Telegram по hash и сохраняет initData в sessionStorage", () => {
    window.location.hash = "#tgWebAppData=user%3D1%26hash%3Dabc&tgWebAppVersion=7.0";
    expect(inTelegram()).toBe(true);
    expect(telegramInitData()).toBe("user=1&hash=abc");
    stashInitData("user=1&hash=abc");
    expect(sessionStorage.getItem(STASH)).toBe("user=1&hash=abc");
    window.location.hash = "";
    expect(inTelegram()).toBe(true);
    expect(telegramInitData()).toBe("user=1&hash=abc");
  });

  it("приоритет initData: SDK, затем hash, затем sessionStorage", () => {
    sessionStorage.setItem(STASH, "stash");
    (window as unknown as { Telegram: { WebApp: { initData: string } } }).Telegram = {
      WebApp: { initData: "sdk-data" },
    };
    expect(telegramInitData()).toBe("sdk-data");
    delete (window as unknown as { Telegram?: unknown }).Telegram;
    window.location.hash = "#tgWebAppData=hash-data";
    expect(telegramInitData()).toBe("hash-data");
  });

  it("loadTelegramSdk вставляет скрипт один раз и возвращает null при ошибке", async () => {
    let appended: HTMLScriptElement | null = null;
    const append = vi.spyOn(document.head, "appendChild").mockImplementation(((
      node: Node,
    ) => {
      appended = node as HTMLScriptElement;
      return node;
    }) as typeof document.head.appendChild);

    const first = loadTelegramSdk();
    const second = loadTelegramSdk();
    expect(first).toBe(second);
    expect(append).toHaveBeenCalledTimes(1);
    expect(appended).not.toBeNull();
    const script = appended as unknown as HTMLScriptElement;
    expect(script.src).toBe("https://telegram.org/js/telegram-web-app.js");
    const onError = script.onerror as ((event: Event) => void) | null;
    onError?.(new Event("error"));
    await expect(first).resolves.toBeNull();
    append.mockRestore();
  });

  it("haptic не трогает navigator.vibrate вне Telegram", () => {
    const vibrate = vi.fn();
    Object.defineProperty(navigator, "vibrate", { value: vibrate, configurable: true });
    haptic("tap");
    expect(vibrate).not.toHaveBeenCalled();
  });
});
