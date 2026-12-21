import { reactive } from "vue";

import { getConfig } from "@/shared/config";

/**
 * Регистрация service worker и состояние обновления.
 *
 * registerType: prompt — новая версия ждёт согласия человека (AppUpdateBar),
 * чтобы не перезагрузить страницу посреди заполняемой анкеты. Проверяем
 * обновление раз в час; в dev SW выключен, пока явно не включён PWA_DEV=1.
 */
export interface PwaState {
  needRefresh: boolean;
  updating: boolean;
  dismissed: boolean;
}

export const pwaState = reactive<PwaState>({
  needRefresh: false,
  updating: false,
  dismissed: false,
});

let registration: ServiceWorkerRegistration | null = null;
let applyingUpdate = false;
let reloaded = false;
let hourTimer: ReturnType<typeof setInterval> | null = null;

function markNeedRefresh(): void {
  pwaState.needRefresh = true;
  pwaState.dismissed = false;
}

function watchWorker(worker: ServiceWorker | null): void {
  if (!worker) return;
  worker.addEventListener("statechange", () => {
    if (worker.state === "installed" && navigator.serviceWorker.controller) markNeedRefresh();
  });
}

export async function registerServiceWorker(): Promise<void> {
  if (typeof window === "undefined" || !("serviceWorker" in navigator)) return;
  if (import.meta.env.DEV && !getConfig().pwaDev) return;

  try {
    registration = await navigator.serviceWorker.register("/sw.js", {
      scope: "/",
      updateViaCache: "none",
    });

    if (registration.waiting && navigator.serviceWorker.controller) markNeedRefresh();
    watchWorker(registration.installing);
    registration.addEventListener("updatefound", () => {
      watchWorker(registration?.installing ?? null);
    });

    navigator.serviceWorker.addEventListener("controllerchange", () => {
      // Первый clientsClaim() тоже шлёт controllerchange — перезагружаемся
      // только когда человек сам согласился на обновление.
      if (!applyingUpdate || reloaded) return;
      reloaded = true;
      window.location.reload();
    });

    // Раз в час проверяем, не вышла ли новая версия у тех, кто не закрывает вкладку.
    if (!hourTimer) {
      hourTimer = setInterval(() => {
        void registration?.update().catch(() => null);
      }, 3600_000);
    }
    // Вернулись на вкладку — тихо проверим обновление, если давно не проверяли.
    document.addEventListener("visibilitychange", () => {
      if (
        document.visibilityState === "visible" &&
        registration?.waiting &&
        navigator.serviceWorker.controller &&
        !pwaState.dismissed
      ) {
        markNeedRefresh();
      }
    });
  } catch {
    // Ошибка регистрации не должна ломать сайт: он работает и без SW.
  }
}

/** Активировать ожидающий service worker и перезагрузить страницу. */
export async function applyPwaUpdate(): Promise<void> {
  pwaState.updating = true;
  applyingUpdate = true;
  const waiting = registration?.waiting;
  if (!waiting) {
    pwaState.updating = false;
    window.location.reload();
    return;
  }
  waiting.postMessage({ type: "SKIP_WAITING" });
  // controllerchange перезагрузит страницу; страховка на случай старого клиента.
  setTimeout(() => {
    if (reloaded) return;
    reloaded = true;
    window.location.reload();
  }, 1500);
}

export function dismissPwaUpdate(): void {
  pwaState.dismissed = true;
  pwaState.needRefresh = false;
}

export function resetPwaStateForTests(): void {
  pwaState.needRefresh = false;
  pwaState.updating = false;
  pwaState.dismissed = false;
  registration = null;
  applyingUpdate = false;
  reloaded = false;
  if (hourTimer) clearInterval(hourTimer);
  hourTimer = null;
}
