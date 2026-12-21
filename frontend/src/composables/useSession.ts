import { ref, type Ref } from "vue";

import type { CurrentUser } from "@/shared/auth/actor";
import { apiFetch } from "@/shared/api";

/**
 * Кто вошёл — на стороне браузера.
 *
 * Ответ держим в общем реактивном состоянии: проверка страниц, шапка и
 * острова спрашивают его один раз за загрузку. Сервер всё равно проверяет
 * сессию в каждом обработчике — это только для интерфейса.
 */
export const sessionUser = ref<CurrentUser | null>(null);
let loaded = false;
let loading: Promise<CurrentUser | null> | null = null;

async function load(force = false): Promise<CurrentUser | null> {
  if (loaded && !force) return sessionUser.value;
  loading ??= apiFetch<{ user: CurrentUser | null }>("/api/session")
    .then((response) => {
      sessionUser.value = response?.user ?? null;
      loaded = true;
      return sessionUser.value;
    })
    .catch(() => {
      // Публичной главной ошибка сессии не должна ломать интерфейс: гость.
      sessionUser.value = null;
      loaded = true;
      return null;
    })
    .finally(() => {
      loading = null;
    });
  return loading;
}

/** Совместимый с исходником асинхронный доступ: `const user = await useSession()`. */
export async function useSession(): Promise<Ref<CurrentUser | null>> {
  await load();
  return sessionUser;
}

/** Синхронный доступ для setup без Suspense: ref сразу, загрузка в фоне. */
export function useSessionRef(): Ref<CurrentUser | null> {
  if (!loaded) void load();
  return sessionUser;
}

/** Перечитать себя после входа или выхода. */
export async function refreshSession(): Promise<CurrentUser | null> {
  return load(true);
}

/** Выйти и уйти на главную. */
export async function signOut(): Promise<void> {
  await apiFetch("/api/auth/logout", { method: "POST", body: {}, ignoreResponseError: true }).catch(() => null);
  await refreshSession();
  if (typeof window !== "undefined") window.location.href = "/";
}

/** Куда вести после входа: в кабинет организатора или кандидата. */
export function homeFor(user: CurrentUser | null): string {
  return user?.isStaff ? "/staff" : "/cabinet";
}

/** Для тестов. */
export function resetSessionStateForTests(): void {
  sessionUser.value = null;
  loaded = false;
  loading = null;
}
