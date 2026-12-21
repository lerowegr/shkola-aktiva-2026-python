import { createApp, type Component } from "vue";

import { readJsonScript } from "./browser";

/**
 * Читает серверные начальные данные острова:
 * `<script type="application/json" data-island-props="login">{…}</script>`.
 */
export function readIslandProps<T extends Record<string, unknown>>(name: string, fallback: T): T {
  return readJsonScript<T>(`script[data-island-props="${name}"]`) ?? fallback;
}

/**
 * Монтирует Vue-остров в контейнер `[data-island="…"]`.
 * Серверная разметка внутри остаётся до гидрации и заменяется приложением.
 */
export function mountIsland(name: string, component: Component, props: Record<string, unknown> = {}): void {
  if (typeof document === "undefined") return;
  const host = document.querySelector<HTMLElement>(`[data-island="${name}"]`);
  if (!host) return;
  try {
    createApp(component, props).mount(host);
  } catch (error) {
    console.error(`Не удалось запустить остров ${name}`, error);
    host.setAttribute("data-island-error", "true");
    const fallback = host.querySelector<HTMLElement>("[data-island-fallback]");
    if (fallback) fallback.hidden = false;
  }
}

export function mountWhenReady(name: string, component: Component, props: Record<string, unknown> = {}): void {
  if (typeof document === "undefined") return;
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => mountIsland(name, component, props), { once: true });
  } else {
    mountIsland(name, component, props);
  }
}
