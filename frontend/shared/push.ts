import { getCurrentInstance, onMounted, ref } from "vue";

import { apiPost } from "./api";
import { runtimeConfig } from "./runtime";

/**
 * Пуши на этом устройстве (порт usePush): состояние, включение, выключение.
 * На iPhone без установки на «Домой» PushManager недоступен — needs-install.
 */
export type PushState = "unsupported" | "needs-install" | "denied" | "off" | "on" | "loading";

function base64ToBytes(base64: string): Uint8Array<ArrayBuffer> {
  const padded = (base64 + "=".repeat((4 - (base64.length % 4)) % 4)).replace(/-/g, "+").replace(/_/g, "/");
  const raw = atob(padded);
  const bytes = new Uint8Array(new ArrayBuffer(raw.length));
  for (let i = 0; i < raw.length; i++) bytes[i] = raw.charCodeAt(i);
  return bytes;
}

function isIos(): boolean {
  return (
    /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
  );
}

function isStandalone(): boolean {
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    (navigator as { standalone?: boolean }).standalone === true
  );
}

export function usePush() {
  const publicKey = String(runtimeConfig().vapidPublicKey ?? "");
  const state = ref<PushState>("loading");
  const message = ref<string | null>(null);

  async function registration(): Promise<ServiceWorkerRegistration | null> {
    if (!("serviceWorker" in navigator)) return null;
    return (await navigator.serviceWorker.getRegistration()) ?? null;
  }

  async function detect(): Promise<void> {
    if (typeof window === "undefined") return;
    if (!publicKey) {
      state.value = "unsupported";
      return;
    }
    if (!("serviceWorker" in navigator) || !("PushManager" in window) || !("Notification" in window)) {
      state.value = isIos() && !isStandalone() ? "needs-install" : "unsupported";
      return;
    }
    if (Notification.permission === "denied") {
      state.value = "denied";
      return;
    }
    const reg = await registration();
    const subscription = await reg?.pushManager.getSubscription();
    state.value = subscription ? "on" : "off";
  }

  async function enable(): Promise<void> {
    message.value = null;
    const reg = await registration();
    if (!reg) {
      message.value = "Приложение ещё загружается. Обновите страницу и попробуйте снова.";
      return;
    }
    const permission = await Notification.requestPermission();
    if (permission !== "granted") {
      state.value = permission === "denied" ? "denied" : "off";
      return;
    }
    try {
      const subscription = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: base64ToBytes(publicKey),
      });
      const json = subscription.toJSON();
      const result = await apiPost<{ ok: boolean; message?: string }>("/api/push/subscribe", {
        endpoint: json.endpoint,
        keys: json.keys,
      });
      if (!result.ok) {
        message.value = result.message ?? "Не получилось включить уведомления. Попробуйте ещё раз.";
        return;
      }
      state.value = "on";
    } catch {
      message.value = "Не получилось включить уведомления. Попробуйте ещё раз или в другом браузере.";
    }
  }

  async function disable(): Promise<void> {
    message.value = null;
    const reg = await registration();
    const subscription = await reg?.pushManager.getSubscription();
    if (subscription) {
      await apiPost("/api/push/unsubscribe", { endpoint: subscription.endpoint });
      await subscription.unsubscribe();
    }
    state.value = "off";
  }

  if (getCurrentInstance()) onMounted(() => void detect());

  return { state, message, enable, disable, detect };
}
