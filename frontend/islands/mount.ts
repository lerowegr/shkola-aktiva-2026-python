/**
 * Монтирование Vue-островов тикета 29 без Nuxt.
 * Разметка Jinja кладёт рядом с контейнером `<script type="application/json"
 * data-island-props>` (или кладёт props в data-props). Компоненты грузятся
 * лениво через import.meta.glob Vite.
 */
import { createApp, type Component } from "vue";

const modules = import.meta.glob<{ default: Component }>("./**/*.vue");

function readProps(element: HTMLElement): Record<string, unknown> {
  const holder = element.querySelector<HTMLScriptElement>("script[data-island-props]");
  const raw = holder?.textContent || element.dataset.props || "{}";
  try {
    return JSON.parse(raw) as Record<string, unknown>;
  } catch {
    return {};
  }
}

export async function mountIsland(element: HTMLElement): Promise<void> {
  if (element.dataset.islandMounted === "1") return;
  const name = element.dataset.island;
  if (!name) return;
  const key = `./${name.replace(/^\/+/, "")}.vue`;
  const loader = modules[key];
  if (!loader) {
    console.warn(`[staff] Vue-остров не найден: ${name}`);
    return;
  }
  const component = (await loader()).default;
  element.dataset.islandMounted = "1";
  createApp(component, readProps(element)).mount(element);
}

export function mountDeclaredIslands(root: ParentNode = document): void {
  root.querySelectorAll<HTMLElement>("[data-island]").forEach((element) => {
    void mountIsland(element);
  });
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", () => mountDeclaredIslands());
  } else {
    mountDeclaredIslands();
  }
}
