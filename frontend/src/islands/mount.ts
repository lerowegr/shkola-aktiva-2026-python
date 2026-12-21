import { createApp, type App, type Component } from "vue";

/**
 * Монтирование Vue-острова без Nuxt.
 *
 * Сервер рендерит разметку в HTML (она видна без JS и поисковику) и кладёт
 * начальные данные в `<script type="application/json" id="island-props-…"
 * data-island-props="…">`. Остров находит свой корень `[data-island-root="…"]`
 * и заменяет серверную заглушку приложением Vue с теми же данными.
 */
export function readIslandProps<T extends Record<string, unknown> = Record<string, unknown>>(name: string): T {
  if (typeof document === "undefined") return {} as T;
  const script =
    document.querySelector<HTMLScriptElement>(`script[data-island-props="${name}"]`) ??
    document.getElementById(`island-props-${name}`);
  if (!script?.textContent) return {} as T;
  try {
    const parsed: unknown = JSON.parse(script.textContent);
    return parsed && typeof parsed === "object" ? (parsed as T) : ({} as T);
  } catch {
    return {} as T;
  }
}

export function mountIsland<P extends Record<string, unknown>>(
  name: string,
  component: Component,
  options: { props?: Partial<P>; root?: Element | null } = {},
): App<Element> | null {
  if (typeof document === "undefined") return null;
  const root = options.root ?? document.querySelector(`[data-island-root="${name}"]`);
  if (!root || root.getAttribute("data-island-mounted") === "true") return null;
  root.setAttribute("data-island-mounted", "true");
  const props = { ...readIslandProps<P>(name), ...(options.props ?? {}) };
  const app = createApp(component, props);
  app.config.errorHandler = (error) => {
    // Ошибка острова не должна ломать серверный HTML: оставляем заглушку.
    console.warn("Остров не запустился", error);
  };
  app.mount(root);
  return app;
}

type Registry = Record<string, Component>;

/**
 * Найти все объявленные на странице корни `data-island-root` и смонтировать
 * те, что есть в реестре этого входного файла. Повторный вызов идемпотентен.
 */
export function autoMount(registry: Registry): void {
  if (typeof document === "undefined") return;
  for (const root of document.querySelectorAll<HTMLElement>("[data-island-root]")) {
    const name = root.dataset.islandRoot ?? "";
    const component = registry[name];
    if (!component) continue;
    mountIsland(name, component, { root });
  }
}
