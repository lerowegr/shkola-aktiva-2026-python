/** Мелкие браузерные помощники без зависимости от Nuxt. */

export function readJsonScript<T>(selector: string): T | null {
  if (typeof document === "undefined") return null;
  const node = document.querySelector<HTMLScriptElement>(selector);
  if (!node?.textContent) return null;
  try {
    return JSON.parse(node.textContent) as T;
  } catch {
    return null;
  }
}

export function queryValue(key: string): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get(key);
}

/** Заменяет query-параметр без перезагрузки (шаг анкеты, фильтр). */
export function setQueryValue(key: string, value: string | null, replace = false): void {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (value === null || value === "") url.searchParams.delete(key);
  else url.searchParams.set(key, value);
  const next = `${url.pathname}${url.search}${url.hash}`;
  if (replace) window.history.replaceState(window.history.state, "", next);
  else window.history.pushState(window.history.state, "", next);
}

export function onPopState(handler: () => void): () => void {
  if (typeof window === "undefined") return () => undefined;
  window.addEventListener("popstate", handler);
  return () => window.removeEventListener("popstate", handler);
}
