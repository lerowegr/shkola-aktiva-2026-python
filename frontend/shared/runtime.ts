import type { RuntimeConfig } from "./types";

const DEFAULTS: RuntimeConfig = {
  appUrl: "",
  telegramBotUsername: "",
  vapidPublicKey: "",
  demo: false,
};

let cached: RuntimeConfig | null = null;

/** Настройки страницы из `<script type="application/json" data-sha-config>`. */
export function runtimeConfig(): RuntimeConfig {
  if (cached) return cached;
  let fromPage: Partial<RuntimeConfig> = {};
  if (typeof document !== "undefined") {
    const node = document.querySelector<HTMLScriptElement>("script[data-sha-config]");
    if (node?.textContent) {
      try {
        fromPage = JSON.parse(node.textContent) as Partial<RuntimeConfig>;
      } catch {
        fromPage = {};
      }
    }
    const globalConfig = (window as unknown as { __SHA_CONFIG__?: Partial<RuntimeConfig> }).__SHA_CONFIG__;
    if (globalConfig) fromPage = { ...fromPage, ...globalConfig };
  }
  cached = { ...DEFAULTS, ...fromPage };
  return cached;
}

/** Только для тестов: сбросить/подменить настройки. */
export function setRuntimeConfig(config: Partial<RuntimeConfig> | null): void {
  cached = config ? { ...DEFAULTS, ...config } : null;
}
