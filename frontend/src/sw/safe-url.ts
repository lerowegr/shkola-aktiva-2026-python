/**
 * Только свои адреса: чужую ссылку из пуша не открываем.
 * Вынесено отдельно от sw.ts, чтобы проверяться обычными unit-тестами.
 */
export function safeUrl(raw: string | null | undefined, origin?: string): string {
  const base = origin ?? (typeof self !== "undefined" && "location" in self ? self.location.origin : "http://localhost");
  try {
    const url = new URL(raw ?? "/cabinet", base);
    return url.origin === new URL(base).origin ? url.href : new URL("/cabinet", base).href;
  } catch {
    return new URL("/cabinet", base).href;
  }
}
