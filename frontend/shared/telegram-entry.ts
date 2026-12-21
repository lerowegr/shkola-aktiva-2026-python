import { inTelegram, loadTelegramSdk, stashInitData, telegramInitData } from "./telegram";

/**
 * Обустройство страницы внутри Telegram (порт плагина telegram.client.ts):
 * подпись в sessionStorage, ready() и expand() у SDK.
 */
export async function initTelegramWebApp(): Promise<void> {
  if (!inTelegram()) return;
  const initData = telegramInitData();
  if (initData) stashInitData(initData);
  const webApp = await loadTelegramSdk();
  if (!webApp) return;
  try {
    webApp.ready();
    webApp.expand();
  } catch {
    // Старая версия SDK может не знать метода — страница всё равно работает.
  }
  if (!initData && webApp.initData) stashInitData(webApp.initData);
}
