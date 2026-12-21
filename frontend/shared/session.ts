import { ref } from "vue";

import { apiGet, apiPost, navigate } from "./api";
import { readJsonScript } from "./browser";
import type { CurrentUser } from "./types";

/** Кто вошёл — один общий объект на страницу. */
const user = ref<CurrentUser | null>(null);
let loaded = false;

/** Берём пользователя из серверного JSON, чтобы не делать лишний запрос. */
export function hydrateSessionFromPage(): void {
  const fromPage = readJsonScript<CurrentUser | null>("script[data-sha-user]");
  if (fromPage !== null) {
    user.value = fromPage;
    loaded = true;
  }
}

export function setSession(next: CurrentUser | null): void {
  user.value = next;
  loaded = true;
}

export async function useSession() {
  if (!loaded) {
    try {
      const response = await apiGet<{ user: CurrentUser | null }>("/api/session");
      user.value = response.user ?? null;
    } catch {
      user.value = null;
    }
    loaded = true;
  }
  return user;
}

/** Перечитать себя после входа, смены пароля или выхода. */
export async function refreshSession(): Promise<CurrentUser | null> {
  const response = await apiGet<{ user: CurrentUser | null }>("/api/session");
  user.value = response.user ?? null;
  loaded = true;
  return user.value;
}

/** Выйти и уйти на главную. */
export async function signOut(): Promise<void> {
  await apiPost("/api/auth/logout", {});
  try {
    await refreshSession();
  } catch {
    user.value = null;
  }
  navigate("/");
}

export function sessionRef() {
  return user;
}
