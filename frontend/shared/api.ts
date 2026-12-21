import type { ActionResult } from "./types";

/**
 * Безопасный путь для перехода после входа/знакомства.
 * Только свой путь от корня, без `//`, обратных слэшей и управляющих знаков.
 */
export function safeNextPath(raw: unknown, fallback: string): string {
  if (typeof raw !== "string" || !raw.startsWith("/") || raw.startsWith("//")) return fallback;
  for (const char of raw) {
    if (char === "\\" || char.charCodeAt(0) <= 32) return fallback;
  }
  return raw;
}

export function currentFullPath(): string {
  if (typeof window === "undefined") return "/";
  return `${window.location.pathname}${window.location.search}`;
}

export function loginUrlFor(path = currentFullPath()): string {
  return `/login?from=${encodeURIComponent(path)}`;
}

/** Уходим на вход, сохранив адрес возврата. Неавторизованный ответ сервера. */
export function redirectToLogin(path = currentFullPath()): void {
  if (typeof window === "undefined") return;
  if (window.location.pathname === "/login" || window.location.pathname === "/password") return;
  window.location.assign(loginUrlFor(path));
}

export function navigate(path: string): void {
  if (typeof window === "undefined") return;
  window.location.assign(path);
}

function messageFromBody(body: unknown, fallback: string): string {
  if (body && typeof body === "object") {
    const value = body as Record<string, unknown>;
    for (const key of ["message", "statusMessage", "detail"]) {
      if (typeof value[key] === "string" && value[key]) return value[key] as string;
    }
  }
  return fallback;
}

function isAuthFailure(status: number, body: unknown): boolean {
  if (status === 401) return true;
  if (body && typeof body === "object") {
    const message = (body as Record<string, unknown>).message;
    return typeof message === "string" && message === "Нужно войти.";
  }
  return false;
}

/** GET JSON. Сетевые и серверные ошибки превращаются в Error с русским текстом. */
export async function apiGet<T>(url: string, params?: Record<string, string | number | boolean | undefined>): Promise<T> {
  const address = new URL(url, typeof window === "undefined" ? "http://localhost" : window.location.origin);
  if (params) {
    for (const [key, value] of Object.entries(params)) {
      if (value !== undefined && value !== "") address.searchParams.set(key, String(value));
    }
  }
  const target = params ? `${address.pathname}${address.search}` : url;
  let response: Response;
  try {
    response = await fetch(target, {
      method: "GET",
      headers: { Accept: "application/json" },
      credentials: "include",
    });
  } catch {
    throw new Error("Нет связи с сайтом. Проверьте интернет.");
  }
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (isAuthFailure(response.status, body)) {
    redirectToLogin();
    throw new Error("Нужно войти.");
  }
  if (!response.ok) {
    throw new Error(messageFromBody(body, `Не удалось загрузить данные (код ${response.status}).`));
  }
  return body as T;
}

/** POST JSON для действий (defineAction). Ответ 403/500 читается как ActionResult. */
export async function apiPost<T = ActionResult>(url: string, body: Record<string, unknown> | object = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, {
      method: "POST",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      credentials: "include",
      body: JSON.stringify(body),
    });
  } catch {
    return { ok: false, message: "Нет связи с сайтом. Проверьте интернет." } as T;
  }
  let reply: unknown = null;
  try {
    reply = await response.json();
  } catch {
    reply = null;
  }
  if (isAuthFailure(response.status, reply)) {
    redirectToLogin();
    return { ok: false, message: "Нужно войти." } as T;
  }
  if (!reply || typeof reply !== "object") {
    return {
      ok: false,
      message: response.ok ? "Сервер вернул пустой ответ. Попробуйте ещё раз." : `Ошибка сервера (${response.status}). Попробуйте ещё раз.`,
    } as T;
  }
  return reply as T;
}

/** POST multipart (аватарка): Content-Type выставляет браузер. */
export async function apiUpload<T = ActionResult>(url: string, form: FormData): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, { method: "POST", body: form, credentials: "include" });
  } catch {
    return { ok: false, message: "Нет связи с сайтом. Проверьте интернет." } as T;
  }
  let reply: unknown = null;
  try {
    reply = await response.json();
  } catch {
    reply = null;
  }
  if (isAuthFailure(response.status, reply)) {
    redirectToLogin();
    return { ok: false, message: "Нужно войти." } as T;
  }
  if (!reply || typeof reply !== "object") {
    return { ok: false, message: `Ошибка сервера (${response.status}). Попробуйте ещё раз.` } as T;
  }
  return reply as T;
}

/**
 * Нормализация конверта ответа: старый Nuxt заворачивал часть ответов
 * (`{assessment}` / `{interview}`), а FastAPI отдаёт объект напрямую.
 * Клиент понимает оба варианта, пока контракт не сведён в тикете 30.
 */
export function unwrapKey<T>(payload: unknown, key: string): T | null {
  if (!payload || typeof payload !== "object") return null;
  const object = payload as Record<string, unknown>;
  if (key in object) return (object[key] as T) ?? null;
  return payload as T;
}

export type { ActionResult };

export const NETWORK_ERROR = "Нет связи с сайтом. Проверьте интернет.";

export interface FetchOptions {
  method?: string;
  body?: unknown;
  headers?: Record<string, string>;
  ignoreResponseError?: boolean;
  redirectOn401?: boolean;
  fetchImpl?: typeof fetch;
}

export interface ApiResult<T = ActionResult> {
  ok: boolean;
  status: number;
  data: T & { ok?: boolean; message?: string };
}

export async function apiFetch<T = ActionResult>(url: string, options: FetchOptions = {}): Promise<ApiResult<T>> {
  const {
    method = "GET",
    body,
    headers = {},
    ignoreResponseError = true,
    redirectOn401 = true,
    fetchImpl = globalThis.fetch,
  } = options;
  const isForm = typeof FormData !== "undefined" && body instanceof FormData;
  let response: Response;
  try {
    response = await fetchImpl(url, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(body !== undefined && !isForm ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body === undefined ? undefined : isForm ? (body as FormData) : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, data: { ok: false, message: NETWORK_ERROR } as T & { ok: boolean; message: string } };
  }

  let data: unknown = null;
  try {
    data = await response.json();
  } catch {
    data = null;
  }
  const payload = (data && typeof data === "object" ? data : {}) as T & { ok?: boolean; message?: string };

  if (response.status === 401) {
    const message = payload.message || "Сессия истекла. Войдите снова.";
    if (redirectOn401 && typeof window !== "undefined") {
      const from = `${window.location.pathname}${window.location.search}`;
      window.location.assign(`/login?from=${encodeURIComponent(from)}`);
    }
    return { ok: false, status: 401, data: { ...payload, ok: false, message } };
  }
  if (response.status === 403) {
    return {
      ok: false,
      status: 403,
      data: { ...payload, ok: false, message: payload.message || "Недостаточно прав для этого действия." },
    };
  }
  if (!response.ok) {
    if (!ignoreResponseError) throw new Error(payload.message || `HTTP ${response.status}`);
    const message =
      response.status >= 500
        ? "Внутренняя ошибка. Попробуйте ещё раз чуть позже."
        : payload.message || "Не удалось выполнить действие. Попробуйте ещё раз.";
    return { ok: false, status: response.status, data: { ...payload, ok: false, message } };
  }
  if (data === null) {
    return { ok: false, status: response.status, data: { ok: false, message: "Не удалось выполнить действие. Попробуйте ещё раз." } as T & { ok: boolean; message: string } };
  }
  if (payload.ok === false) {
    return { ok: false, status: response.status, data: { ...payload, message: payload.message || "Не удалось выполнить действие." } };
  }
  return { ok: true, status: response.status, data: payload };
}

/** POST JSON без ручной сборки заголовков — замена useAction.submit. */
export function postAction<T = ActionResult>(url: string, body: unknown = {}, fetchImpl?: typeof fetch): Promise<ApiResult<T>> {
  return apiFetch<T>(url, { method: "POST", body, fetchImpl });
}
