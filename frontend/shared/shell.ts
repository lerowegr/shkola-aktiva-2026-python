import "../styles/candidate.css";

import PwaCandidate from "../islands/cabinet/PwaCandidate.vue";
import { mountWhenReady } from "./mount";
import { hydrateSessionFromPage } from "./session";
import { initTelegramWebApp } from "./telegram-entry";

/**
 * Оболочка всех страниц входа и кабинета кандидата: Telegram Mini App,
 * сессия из серверного JSON и PWA-интерфейс (установка/обновление/офлайн).
 * Подключается каждым входным файлом страницы.
 */
export function initShell(): void {
  hydrateSessionFromPage();
  void initTelegramWebApp();
  mountWhenReady("pwa", PwaCandidate);
  registerServiceWorker();
}

/**
 * Регистрация service worker из тикета 27. Если он уже зарегистрирован
 * (общий entries/pwa.ts), второй регистрации не делаем. Обновление — с
 * подтверждением: PwaCandidate показывает полосу и шлёт SKIP_WAITING.
 */
function registerServiceWorker(): void {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return;
  const run = async (): Promise<void> => {
    try {
      const existing = await navigator.serviceWorker.getRegistration();
      if (existing) return;
      await navigator.serviceWorker.register("/sw.js", { scope: "/" });
    } catch {
      // Без service worker сайт и кабинет работают как обычные страницы.
    }
  };
  if (document.readyState === "complete") void run();
  else window.addEventListener("load", () => void run(), { once: true });
}

initShell();
