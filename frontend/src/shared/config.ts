/**
 * Публичная конфигурация страницы. Сервер кладёт её в
 * `<script type="application/json" id="app-config">` в base.html.j2.
 */
export interface AppConfig {
  appUrl: string;
  telegramBotUsername: string;
  vapidPublicKey: string;
  demo: boolean;
  pwaDev: boolean;
}

const FALLBACK: AppConfig = {
  appUrl: "",
  telegramBotUsername: "",
  vapidPublicKey: "",
  demo: false,
  pwaDev: false,
};

let cached: AppConfig | null = null;

export function getConfig(): AppConfig {
  if (cached) return cached;
  if (typeof document !== "undefined") {
    const node = document.getElementById("app-config");
    if (node?.textContent) {
      try {
        const parsed = JSON.parse(node.textContent) as Partial<AppConfig>;
        cached = { ...FALLBACK, ...parsed };
        return cached;
      } catch {
        // Битый JSON — работаем с безопасными значениями по умолчанию.
      }
    }
  }
  cached = FALLBACK;
  return cached;
}

export function resetConfigCacheForTests(value: AppConfig | null = null): void {
  cached = value;
}
