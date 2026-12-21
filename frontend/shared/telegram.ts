/**
 * Сайт внутри Telegram (порт app/utils/telegram.ts).
 * Подпись initData переживает переходы в sessionStorage.
 */
const STASH = "sha:tg-init-data";

export interface TelegramWebApp {
  initData: string;
  ready: () => void;
  expand: () => void;
  close: () => void;
  colorScheme?: "light" | "dark";
  initDataUnsafe?: { user?: { allows_write_to_pm?: boolean } };
  requestWriteAccess?: (callback: (allowed: boolean) => void) => void;
  HapticFeedback?: {
    impactOccurred: (style: "light" | "medium" | "heavy" | "rigid" | "soft") => void;
    notificationOccurred: (type: "error" | "success" | "warning") => void;
  };
}

function globalWindow(): { Telegram?: { WebApp?: TelegramWebApp } } | undefined {
  if (typeof window === "undefined") return undefined;
  return window as unknown as { Telegram?: { WebApp?: TelegramWebApp } };
}

function storage(): Storage | null {
  try {
    return typeof sessionStorage === "undefined" ? null : sessionStorage;
  } catch {
    return null;
  }
}

/** Мы внутри Telegram? Ответ нужен до загрузки его скрипта. */
export function inTelegram(): boolean {
  if (typeof window === "undefined") return false;
  if (globalWindow()?.Telegram?.WebApp?.initData) return true;
  if (window.location?.hash?.includes("tgWebAppData")) return true;
  try {
    return storage()?.getItem(STASH) !== null;
  } catch {
    return false;
  }
}

/** Подписанная строка Telegram — из скрипта, из адреса или из запаса. */
export function telegramInitData(): string | null {
  if (typeof window === "undefined") return null;
  const fromSdk = globalWindow()?.Telegram?.WebApp?.initData;
  if (fromSdk) return fromSdk;
  const hash = (window.location?.hash ?? "").replace(/^#/, "");
  const fromHash = new URLSearchParams(hash).get("tgWebAppData");
  if (fromHash) return fromHash;
  try {
    return storage()?.getItem(STASH) ?? null;
  } catch {
    return null;
  }
}

export function stashInitData(value: string): void {
  try {
    storage()?.setItem(STASH, value);
  } catch {
    // Приватный режим: обойдёмся без запаса.
  }
}

/** Подключает скрипт Telegram. Второй вызов ничего не делает. */
export function loadTelegramSdk(): Promise<TelegramWebApp | null> {
  const existing = globalWindow()?.Telegram?.WebApp;
  if (existing) return Promise.resolve(existing);
  if (typeof document === "undefined") return Promise.resolve(null);

  return new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = "https://telegram.org/js/telegram-web-app.js";
    script.async = true;
    script.onload = () => resolve(globalWindow()?.Telegram?.WebApp ?? null);
    script.onerror = () => resolve(null);
    document.head.appendChild(script);
  });
}

/** Вибрация отклика — только внутри Telegram. */
export function haptic(kind: "tap" | "success" | "error"): void {
  if (typeof window === "undefined") return;
  const feedback = globalWindow()?.Telegram?.WebApp?.HapticFeedback;
  if (!feedback) return;
  if (kind === "tap") feedback.impactOccurred("light");
  else feedback.notificationOccurred(kind);
}
