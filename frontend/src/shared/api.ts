/**
 * Тонкая замена Nuxt $fetch для клиентских островов.
 *
 * Возвращает разобранный JSON. С `ignoreResponseError` не бросает на 4xx/5xx:
 * серверные действия отдают содержательные `{ ok: false, message }` и с
 * кодом 403/500, которые форма должна показать человеку. Сетевые ошибки
 * пробрасываются, чтобы вызывающий код мог показать русское сообщение.
 */
export interface ApiFetchOptions {
  method?: "GET" | "POST" | "PUT" | "PATCH" | "DELETE";
  body?: unknown;
  query?: Record<string, string | number | boolean | undefined>;
  headers?: Record<string, string>;
  ignoreResponseError?: boolean;
}

export async function apiFetch<T = unknown>(url: string, options: ApiFetchOptions = {}): Promise<T> {
  const { method = "GET", body, query, headers = {}, ignoreResponseError = false } = options;

  let target = url;
  if (query) {
    const params = new URLSearchParams();
    for (const [key, value] of Object.entries(query)) {
      if (value !== undefined) params.set(key, String(value));
    }
    const text = params.toString();
    if (text) target += `${url.includes("?") ? "&" : "?"}${text}`;
  }

  const init: RequestInit = {
    method,
    credentials: "same-origin",
    headers: {
      Accept: "application/json",
      ...(body !== undefined ? { "Content-Type": "application/json" } : {}),
      ...headers,
    },
  };
  if (body !== undefined) init.body = JSON.stringify(body);

  const response = await fetch(target, init);

  let data: unknown = null;
  const text = await response.text();
  if (text) {
    try {
      data = JSON.parse(text);
    } catch {
      data = null;
    }
  }

  if (!response.ok && !ignoreResponseError) {
    throw new Error(`HTTP ${response.status}`);
  }
  return data as T;
}
