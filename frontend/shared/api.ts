/** Клиентский вызов серверных действий (порт useAction.ts без Nuxt). */
export interface ActionResult {
  ok: boolean;
  message?: string;
  [extra: string]: unknown;
}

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
