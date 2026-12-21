/*
 * Telegram Mini App /tg (тикет 29).
 * Вход по подписанному initData, ready()/expand(), глубокие ссылки
 * ?screen=test|site и ?to=, сохранение initData в sessionStorage.
 */
const STASH = "sha:tg-init-data";
const NETWORK_ERROR = "Нет связи с сайтом. Проверьте интернет.";

function webApp() {
  return window.Telegram?.WebApp ?? null;
}

export function inTelegram() {
  if (typeof window === "undefined") return false;
  if (webApp()?.initData) return true;
  if (location.hash.includes("tgWebAppData")) return true;
  try {
    return sessionStorage.getItem(STASH) !== null;
  } catch {
    return false;
  }
}

export function telegramInitData() {
  const sdk = webApp()?.initData;
  if (sdk) return sdk;
  const hash = location.hash.replace(/^#/, "");
  const fromHash = new URLSearchParams(hash).get("tgWebAppData");
  if (fromHash) return fromHash;
  try {
    return sessionStorage.getItem(STASH);
  } catch {
    return null;
  }
}

export function stashInitData(value) {
  try {
    sessionStorage.setItem(STASH, value);
  } catch {
    // приватный режим — обойдёмся без запаса
  }
}

export function loadTelegramSdk() {
  const existing = webApp();
  if (existing) return Promise.resolve(existing);
  return new Promise((resolve) => {
    const script = document.createElement("script");
    script.src = "https://telegram.org/js/telegram-web-app.js";
    script.async = true;
    script.onload = () => resolve(webApp());
    script.onerror = () => resolve(null);
    document.head.append(script);
  });
}

export function miniAppSitePath(user) {
  if (!user || user.needsProfile) return "/";
  return user.isStaff ? "/staff" : "/cabinet";
}

export function miniAppTarget(screen, to, user) {
  if (
    typeof to === "string" &&
    to.startsWith("/") &&
    !to.startsWith("//") &&
    ![...to].some((char) => char === "\\" || char.charCodeAt(0) <= 32) &&
    !/^\/tg(?:[/?#]|$)/.test(to)
  ) {
    return to;
  }
  if (screen === "test") return "/test";
  if (screen === "site") return miniAppSitePath(user);
  return null;
}

const states = ["outside", "message", "ready", "loading"];

function show(state, message = "") {
  document.querySelectorAll("[data-tg-state]").forEach((el) => {
    el.hidden = el.dataset.tgState !== state;
  });
  if (state === "message") {
    const box = document.querySelector("[data-tg-message]");
    if (box) box.textContent = message || "Не получилось войти.";
  }
  if (state === "message") {
    const retry = document.querySelector("[data-tg-retry]");
    if (retry) retry.focus({ preventScroll: true });
  }
}

function applyReadyState(user) {
  const siteLink = document.querySelector("[data-tg-site]");
  if (siteLink) {
    siteLink.href = miniAppSitePath(user);
    siteLink.textContent = user && !user.needsProfile ? "Открыть личный кабинет" : "Открыть сайт ША";
  }
  show("ready");
}

async function enter() {
  const initData = telegramInitData();
  if (!initData) {
    show("outside");
    return;
  }
  stashInitData(initData);
  const retry = document.querySelector("[data-tg-retry]");
  if (retry) {
    retry.disabled = true;
    retry.classList.add("is-busy");
    retry.setAttribute("aria-busy", "true");
  }
  show("loading");

  let result;
  try {
    const response = await fetch("/api/auth/telegram-miniapp", {
      method: "POST",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json", Accept: "application/json" },
      body: JSON.stringify({ initData }),
    });
    let data = null;
    try {
      data = await response.json();
    } catch {
      data = null;
    }
    if (response.status === 401 || response.status === 403) {
      result = { ok: false, message: data?.message || data?.statusMessage || "Не получилось войти." };
    } else if (!response.ok || !data) {
      result = { ok: false, message: response.status >= 500 ? "Внутренняя ошибка. Попробуйте ещё раз." : data?.message || "Не получилось войти." };
    } else {
      result = data;
    }
  } catch {
    result = { ok: false, message: NETWORK_ERROR };
  }

  if (retry) {
    retry.disabled = false;
    retry.classList.remove("is-busy");
    retry.removeAttribute("aria-busy");
  }

  if (!result.ok) {
    show("message", result.message || "Не получилось войти.");
    return;
  }

  let currentUser = null;
  try {
    const response = await fetch("/api/session", { credentials: "same-origin", headers: { Accept: "application/json" } });
    if (response.ok) {
      const data = await response.json();
      currentUser = data?.user ?? null;
    }
  } catch {
    show("message", NETWORK_ERROR);
    return;
  }

  if (!currentUser) {
    show("message", "Не получилось сохранить вход. Закройте приложение и откройте заново из бота.");
    return;
  }
  if (currentUser.mustChangePassword) {
    location.replace("/password");
    return;
  }

  const app = webApp();
  if (app?.initDataUnsafe?.user?.allows_write_to_pm === false && typeof app.requestWriteAccess === "function") {
    await new Promise((resolve) => {
      const done = () => resolve();
      const timer = setTimeout(done, 4000);
      try {
        app.requestWriteAccess(() => {
          clearTimeout(timer);
          done();
        });
      } catch {
        clearTimeout(timer);
        done();
      }
    });
  }

  const params = new URLSearchParams(location.search);
  const target = miniAppTarget(params.get("screen"), params.get("to"), currentUser);
  if (target) location.replace(target);
  else applyReadyState(currentUser);
}

async function boot() {
  if (document.body.dataset.tgBooted === "1") return;
  document.body.dataset.tgBooted = "1";

  // Сразу забираем initData из адреса, пока SDK не переписал hash.
  const fromHash = new URLSearchParams(location.hash.replace(/^#/, "")).get("tgWebAppData");
  if (fromHash) stashInitData(fromHash);

  if (inTelegram()) {
    const app = await loadTelegramSdk();
    if (app) {
      try {
        app.ready();
      } catch { /* SDK может быть не полностью инициализирован во фрейме */ }
      try {
        app.expand();
      } catch { /* то же */ }
      if (!fromHash && app.initData) stashInitData(app.initData);
    }
  }

  document.querySelector("[data-tg-retry]")?.addEventListener("click", () => void enter());
  document.querySelector("[data-tg-enter]")?.addEventListener("click", () => void enter());
  await enter();
}

if (typeof document !== "undefined") {
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", () => void boot());
  else void boot();
}
