import { getCurrentInstance, onBeforeUnmount, onMounted, ref } from "vue";

import { apiGet, apiPost } from "./api";
import { runtimeConfig } from "./runtime";

/**
 * Вход через Telegram по коду (порт useTelegramLogin):
 * код готовится заранее, ссылка — обычная <a>; после клика опрос раз в 2с.
 */
export function useTelegramLogin(onSignedIn: () => Promise<void>) {
  const bot = runtimeConfig().telegramBotUsername.replace(/^@/, "");
  const available = bot.length > 0;
  const link = ref<string | null>(null);
  const waiting = ref(false);
  const message = ref<string | null>(null);

  let code: string | null = null;
  let timer: ReturnType<typeof setInterval> | null = null;
  let expiry: ReturnType<typeof setTimeout> | null = null;
  let disposed = false;

  function stop(): void {
    if (timer) clearInterval(timer);
    if (expiry) clearTimeout(expiry);
    timer = null;
    expiry = null;
  }

  async function prepare(): Promise<void> {
    if (!available) return;
    stop();
    waiting.value = false;
    try {
      const response = await apiPost<{ code?: string; expiresIn?: number; ok?: boolean; message?: string }>(
        "/api/auth/telegram-code",
        {},
      );
      if (!response.code) throw new Error(response.message ?? "Нет кода");
      code = response.code;
      link.value = `https://t.me/${bot}?start=login_${code}`;
      const seconds = typeof response.expiresIn === "number" ? response.expiresIn : 300;
      expiry = setTimeout(() => void prepare(), Math.max(1, seconds - 15) * 1000);
    } catch {
      message.value = "Не получилось подготовить вход через Telegram. Обновите страницу.";
    }
  }

  async function check(): Promise<void> {
    if (!code || disposed) return;
    let status: { done: boolean; expired: boolean } | null = null;
    try {
      status = await apiGet<{ done: boolean; expired: boolean }>("/api/auth/telegram-status", { code });
    } catch {
      return;
    }
    if (!status) return;
    if (status.expired) {
      message.value = "Ссылка устарела. Нажмите кнопку ещё раз.";
      await prepare();
      return;
    }
    if (!status.done) return;
    stop();
    const result = await apiPost<{ ok: boolean; message?: string }>("/api/auth/telegram-login", { code });
    if (result.ok) {
      await onSignedIn();
    } else {
      message.value = result.message ?? "Не получилось войти. Попробуйте ещё раз.";
      await prepare();
    }
  }

  function started(): void {
    message.value = null;
    waiting.value = true;
    if (!timer) timer = setInterval(() => void check(), 2000);
  }

  if (getCurrentInstance()) {
    onMounted(() => void prepare());
    onBeforeUnmount(() => {
      disposed = true;
      stop();
    });
  }

  return { available, link, waiting, message, started };
}
