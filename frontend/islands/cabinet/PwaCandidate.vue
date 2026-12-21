<script setup lang="ts">
import { computed, onBeforeUnmount, onMounted, ref } from "vue";

/**
 * PWA-интерфейс кандидата: установка приложения, обновление service worker
 * с подтверждением посреди формы, офлайн-уведомление. Подписка на пуши —
 * в настройках (`usePush`).
 *
 * Работает поверх service worker из тикета 27: слушает waiting-воркер и
 * событие `sha:update-available`; кнопка «Обновить» шлёт SKIP_WAITING и
 * перезагружает страницу. Если посреди формы — сначала спрашивает.
 */
interface InstallPromptEvent extends Event {
  prompt: () => Promise<void>;
  userChoice: Promise<{ outcome: "accepted" | "dismissed" }>;
}

const STORAGE_DISMISSED = "sha:pwa-install-dismissed";
const STORAGE_UPDATE_LATER = "sha:pwa-update-later";

const online = ref(typeof navigator === "undefined" ? true : navigator.onLine);
const deferredPrompt = ref<InstallPromptEvent | null>(null);
const installed = ref(false);
const iosHintOpen = ref(false);
const installDismissed = ref(readDismissed());

const updateReady = ref(false);
const updateDismissed = ref(readLater("update"));

function readDismissed(): boolean {
  if (typeof window === "undefined") return true;
  try {
    return localStorage.getItem(STORAGE_DISMISSED) === "1";
  } catch {
    return false;
  }
}

function readLater(key: string): boolean {
  if (typeof sessionStorage === "undefined") return false;
  try {
    return sessionStorage.getItem(`${STORAGE_UPDATE_LATER}:${key}`) === "1";
  } catch {
    return false;
  }
}

function isIos(): boolean {
  if (typeof navigator === "undefined") return false;
  return (
    /iphone|ipad|ipod/i.test(navigator.userAgent) ||
    (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1)
  );
}

function isStandalone(): boolean {
  if (typeof window === "undefined") return false;
  return (
    window.matchMedia("(display-mode: standalone)").matches ||
    (navigator as { standalone?: boolean }).standalone === true
  );
}

const showIosInstall = computed(() => isIos() && !isStandalone() && !installDismissed.value && !installed.value);
const showInstallButton = computed(() => Boolean(deferredPrompt.value) && !installed.value && !installDismissed.value);
const canInstall = computed(() => showInstallButton.value || (showIosInstall.value && iosHintOpen.value));

function onOnline(): void {
  online.value = true;
  void checkRegistration();
}
function onOffline(): void {
  online.value = false;
}

function onBeforeInstall(event: Event): void {
  event.preventDefault();
  deferredPrompt.value = event as InstallPromptEvent;
}
function onInstalled(): void {
  installed.value = true;
  deferredPrompt.value = null;
  iosHintOpen.value = false;
}

function dismissInstall(): void {
  installDismissed.value = true;
  iosHintOpen.value = false;
  try {
    localStorage.setItem(STORAGE_DISMISSED, "1");
  } catch {
    // Приватный режим — просто скрываем до следующей загрузки.
  }
}

async function install(): Promise<void> {
  if (deferredPrompt.value) {
    const prompt = deferredPrompt.value;
    deferredPrompt.value = null;
    await prompt.prompt();
    const choice = await prompt.userChoice.catch(() => ({ outcome: "dismissed" as const }));
    if (choice.outcome !== "accepted") installDismissed.value = true;
    return;
  }
  if (showIosInstall.value) iosHintOpen.value = true;
}

function isEditingForm(): boolean {
  if (typeof document === "undefined") return false;
  const active = document.activeElement;
  if (
    active instanceof HTMLElement &&
    (active.matches("input, textarea, select") || active.isContentEditable)
  ) {
    return true;
  }
  if (document.querySelector("[data-dirty='true'], [data-autosave-state='saving']")) return true;
  // Анкета с заполненными/изменёнными полями: обновление посреди формы спрашиваем.
  const application = document.querySelector("[data-island='application']");
  if (application) {
    const fields = application.querySelectorAll<HTMLInputElement | HTMLTextAreaElement>("input, textarea");
    return [...fields].some((field) => field.type !== "hidden" && field.value.trim().length > 0);
  }
  return false;
}

function checkWorker(registration: ServiceWorkerRegistration): void {
  if (registration.waiting && navigator.serviceWorker.controller) {
    updateReady.value = true;
    updateDismissed.value = false;
  }
  registration.addEventListener("updatefound", () => {
    const installing = registration.installing;
    if (!installing) return;
    installing.addEventListener("statechange", () => {
      if (installing.state === "installed" && navigator.serviceWorker.controller) {
        updateReady.value = true;
        updateDismissed.value = false;
      }
    });
  });
}

async function checkRegistration(): Promise<void> {
  if (typeof navigator === "undefined" || !("serviceWorker" in navigator)) return;
  try {
    const registration = await navigator.serviceWorker.getRegistration();
    if (registration) checkWorker(registration);
  } catch {
    // Без SW обновление приложения недоступно — остальное работает.
  }
}

let hourly: ReturnType<typeof setInterval> | null = null;
function onUpdateEvent(): void {
  updateReady.value = true;
  updateDismissed.value = false;
}
function onControllerChange(): void {
  window.location.reload();
}

async function applyUpdate(): Promise<void> {
  if (isEditingForm()) {
    const confirmed = window.confirm(
      "Вы заполняете форму. Обновить страницу? Несохранённые ответы могут потеряться.",
    );
    if (!confirmed) return;
  }
  try {
    const registration = await navigator.serviceWorker?.getRegistration();
    const waiting = registration?.waiting;
    if (waiting) {
      navigator.serviceWorker.addEventListener("controllerchange", onControllerChange, { once: true });
      waiting.postMessage({ type: "SKIP_WAITING" });
      setTimeout(() => window.location.reload(), 1200);
      return;
    }
  } catch {
    // Падаем в обычную перезагрузку.
  }
  window.location.reload();
}

function updateLater(): void {
  updateDismissed.value = true;
  try {
    sessionStorage.setItem(`${STORAGE_UPDATE_LATER}:update`, "1");
  } catch {
    // ignore
  }
}

function reload(): void {
  window.location.reload();
}

onMounted(() => {
  window.addEventListener("online", onOnline);
  window.addEventListener("offline", onOffline);
  window.addEventListener("beforeinstallprompt", onBeforeInstall);
  window.addEventListener("appinstalled", onInstalled);
  window.addEventListener("sha:update-available", onUpdateEvent);
  window.addEventListener("sha:sw-update", onUpdateEvent);
  installed.value = isStandalone();
  void checkRegistration();
  hourly = setInterval(() => {
    void navigator.serviceWorker?.getRegistration().then((registration) => registration?.update()).catch(() => undefined);
  }, 3_600_000);
});

onBeforeUnmount(() => {
  window.removeEventListener("online", onOnline);
  window.removeEventListener("offline", onOffline);
  window.removeEventListener("beforeinstallprompt", onBeforeInstall);
  window.removeEventListener("appinstalled", onInstalled);
  window.removeEventListener("sha:update-available", onUpdateEvent);
  window.removeEventListener("sha:sw-update", onUpdateEvent);
  if (hourly) clearInterval(hourly);
  navigator.serviceWorker?.removeEventListener("controllerchange", onControllerChange);
});
</script>

<template>
  <div class="contents">
    <div v-if="!online" class="candidate-offline-bar pt-safe" role="status" aria-live="polite">
      <span>Нет соединения. Проверьте интернет — страница обновится, когда связь вернётся.</span>
      <button type="button" class="shrink-0 font-semibold underline" @click="reload">Повторить</button>
    </div>

    <div
      v-if="updateReady && !updateDismissed"
      class="candidate-pwa-bar"
      role="status"
      aria-live="polite"
      aria-label="Доступно обновление"
    >
      <div class="min-w-0">
        <p class="text-sm font-semibold">Доступна новая версия приложения</p>
        <p class="text-ink-soft text-xs">Обновите страницу, чтобы получить свежие исправления.</p>
      </div>
      <div class="flex shrink-0 gap-2">
        <button
          type="button"
          class="min-h-11 rounded-xl border border-line bg-card px-4 text-sm font-semibold"
          @click="updateLater"
        >
          Позже
        </button>
        <button
          type="button"
          class="bg-accent text-accent-ink min-h-11 rounded-xl px-4 text-sm font-semibold"
          @click="applyUpdate"
        >
          Обновить
        </button>
      </div>
    </div>

    <div
      v-else-if="showIosInstall || showInstallButton"
      class="candidate-pwa-bar"
      role="region"
      aria-label="Установка приложения"
    >
      <template v-if="iosHintOpen">
        <div class="min-w-0 text-sm">
          <p class="font-semibold">Установите «Школу Актива» на iPhone</p>
          <p class="text-ink-soft mt-1">
            В Safari нажмите «Поделиться» → «На экран „Домой“», затем откройте приложение с иконки.
          </p>
        </div>
        <div class="flex shrink-0 gap-2">
          <button type="button" class="min-h-11 rounded-xl border border-line bg-card px-4 text-sm font-semibold" @click="dismissInstall">
            Понятно
          </button>
          <button type="button" class="bg-accent text-accent-ink min-h-11 rounded-xl px-4 text-sm font-semibold" @click="iosHintOpen = false">
            Скрыть
          </button>
        </div>
      </template>
      <template v-else>
        <div class="min-w-0">
          <p class="text-sm font-semibold">Установить «Школу Актива»</p>
          <p class="text-ink-soft text-xs">Быстрый вход с экрана «Домой» и уведомления на этом устройстве.</p>
        </div>
        <div class="flex shrink-0 gap-2">
          <button type="button" class="min-h-11 rounded-xl border border-line bg-card px-4 text-sm font-semibold" @click="dismissInstall">
            Не сейчас
          </button>
          <button type="button" class="bg-accent text-accent-ink min-h-11 rounded-xl px-4 text-sm font-semibold" @click="install">
            Установить
          </button>
        </div>
      </template>
    </div>
  </div>
</template>
