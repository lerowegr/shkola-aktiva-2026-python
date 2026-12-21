import { inTelegram, loadTelegramSdk, stashInitData, telegramInitData } from "@/shared/telegram";

/**
 * Обустройство сайта внутри Telegram — порт plugins/telegram.client.ts.
 *
 * Скрипт Telegram грузим только внутри Telegram. `ready()` говорит
 * Telegram, что страница загрузилась, `expand()` разворачивает окно на весь
 * экран; подпись initData сразу сохраняем в sessionStorage, чтобы она
 * пережила переходы по страницам.
 */
async function boot(): Promise<void> {
  if (!inTelegram()) return;

  // Подпись забираем из адреса сразу: дальше адресная строка её теряет.
  const initData = telegramInitData();
  if (initData) stashInitData(initData);

  const webApp = await loadTelegramSdk();
  if (!webApp) return;

  webApp.ready();
  webApp.expand();

  // Скрипт мог отдать подпись, которой не было в адресе.
  if (!initData && webApp.initData) stashInitData(webApp.initData);
}

void boot();
