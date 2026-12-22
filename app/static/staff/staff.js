/*
 * Тикет 29: прогрессивный клиент кабинета организатора, админки и графиков.
 * Работает без Nuxt и без сборки Vite: enhances Jinja-разметку, вызывает
 * серверные действия тикетов 08–14, 19, 21–26 и ничего не пишет в БД сам.
 */
const NETWORK_ERROR = "Нет связи с сайтом. Проверьте интернет.";
const GENERIC_ERROR = "Не удалось выполнить действие. Попробуйте ещё раз.";
const FLASH_KEY = "sha:staff-flash";

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

function currentPath() {
  return `${location.pathname}${location.search}`;
}

function toast(message, kind = "") {
  let box = document.getElementById("staff-toast");
  if (!box) {
    box = document.createElement("div");
    box.id = "staff-toast";
    box.className = "staff-toast";
    box.setAttribute("role", "status");
    box.setAttribute("aria-live", "polite");
    document.body.append(box);
  }
  box.textContent = message;
  box.className = `staff-toast${kind ? ` is-${kind}` : ""}`;
  box.hidden = false;
  clearTimeout(box._timer);
  box._timer = setTimeout(() => {
    box.hidden = true;
  }, 4200);
}

function flash(message, kind = "ok") {
  try {
    sessionStorage.setItem(FLASH_KEY, JSON.stringify({ message, kind }));
  } catch {
    // приватный режим — покажем тост до перезагрузки не получится
  }
}

function takeFlash() {
  try {
    const raw = sessionStorage.getItem(FLASH_KEY);
    if (!raw) return null;
    sessionStorage.removeItem(FLASH_KEY);
    return JSON.parse(raw);
  } catch {
    return null;
  }
}

async function parseJson(response) {
  try {
    return await response.json();
  } catch {
    return null;
  }
}

/**
 * Единая обёртка над fetch для действий. 401 ведёт на вход, 403/500
 * объясняют по-русски, сетевая ошибка не отличается от отказа сервера.
 */
async function apiFetch(url, options = {}) {
  const { method = "GET", body, headers = {}, redirectOn401 = true } = options;
  let response;
  try {
    response = await fetch(url, {
      method,
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(body !== undefined && !(body instanceof FormData) ? { "Content-Type": "application/json" } : {}),
        ...headers,
      },
      body: body === undefined ? undefined : body instanceof FormData ? body : JSON.stringify(body),
    });
  } catch {
    return { ok: false, status: 0, data: { ok: false, message: NETWORK_ERROR } };
  }

  const data = await parseJson(response);
  if (response.status === 401) {
    const message = data?.message || "Сессия истекла. Войдите снова.";
    if (redirectOn401) {
      flash(message, "error");
      location.assign(`/login?from=${encodeURIComponent(currentPath())}`);
    }
    return { ok: false, status: 401, data: { ok: false, message } };
  }
  if (response.status === 403) {
    return {
      ok: false,
      status: 403,
      data: { ok: false, ...(data || {}), message: data?.message || data?.statusMessage || "Недостаточно прав для этого действия." },
    };
  }
  if (response.status === 409 || response.status === 412) {
    return {
      ok: false,
      status: response.status,
      conflict: true,
      data: {
        ok: false,
        ...(data || {}),
        message: data?.message || "Данные уже изменились. Обновите страницу и проверьте актуальность.",
      },
    };
  }
  if (!response.ok) {
    const message = response.status >= 500 ? "Внутренняя ошибка. Попробуйте ещё раз чуть позже." : data?.message || data?.statusMessage || GENERIC_ERROR;
    return { ok: false, status: response.status, data: { ok: false, ...(data || {}), message } };
  }
  if (data === null) return { ok: false, status: response.status, data: { ok: false, message: GENERIC_ERROR } };
  if (typeof data === "object" && "ok" in data && data.ok === false) {
    return { ok: false, status: response.status, data: { ...data, message: data.message || GENERIC_ERROR } };
  }
  return { ok: true, status: response.status, data };
}

function showNotice(container, result, preferOk = null) {
  if (!container) return;
  let notice = container.querySelector("[data-notice]");
  if (!notice) {
    const scope = container.closest("[data-notice-scope]") || container.parentElement || container;
    notice = scope.querySelector("[data-notice]");
  }
  if (!notice) {
    if (result && result.data && result.data.message) {
      toast(result.data.message, result.ok ? "ok" : "error");
    }
    return;
  }
  const ok = preferOk === null ? result.ok : preferOk;
  notice.hidden = false;
  notice.className = `notice ${ok ? "notice--ok" : "notice--error"}`;
  notice.textContent = "";
  notice.append(document.createTextNode(result.data?.message || (ok ? "Сохранено." : GENERIC_ERROR)));
  if (result.conflict || result.status === 409 || /устарел|обновите страницу/i.test(result.data?.message || "")) {
    const reload = document.createElement("button");
    reload.type = "button";
    reload.className = "link";
    reload.textContent = " Перезагрузить страницу";
    reload.addEventListener("click", () => location.reload());
    notice.append(reload);
  }
}

function setPending(scope, pending) {
  if (!scope) return;
  scope.dataset.pending = pending ? "1" : "0";
  scope.querySelectorAll('button[type="submit"], button:not([type])').forEach((button) => {
    if (!button.dataset.originalDisabled) button.dataset.originalDisabled = button.disabled ? "1" : "0";
    button.disabled = pending || button.dataset.originalDisabled === "1";
    if (button.classList.contains("btn")) {
      button.classList.toggle("is-busy", pending);
      button.setAttribute("aria-busy", pending ? "true" : "false");
    }
  });
}

/* ── Сборка JSON из формы ─────────────────────────────────────────────── */

function parseFieldName(name) {
  const clean = name.replace(/\[\]$/, "");
  const path = [];
  clean.replace(/([^[\]]+)|\[(\d*)\]/g, (_, plain, index) => {
    if (plain !== undefined) path.push(plain);
    else if (index !== "") path.push(String(Number(index)));
    return "";
  });
  return { path, array: name.endsWith("[]") };
}

function setDeep(root, path, value, forceArray = false) {
  if (!path.length) return;
  const [head, ...rest] = path;
  if (!rest.length) {
    if (forceArray) {
      if (!(head in root)) root[head] = [];
      if (!Array.isArray(root[head])) root[head] = [root[head]];
      root[head].push(value);
    } else if (head in root) {
      if (Array.isArray(root[head])) root[head].push(value);
      else root[head] = [root[head], value];
    } else {
      root[head] = value;
    }
    return;
  }
  const nextIsIndex = /^\d+$/.test(rest[0]);
  if (!(head in root)) root[head] = nextIsIndex ? [] : {};
  if (root[head] === null || typeof root[head] !== "object") root[head] = nextIsIndex ? [] : {};
  setDeep(root[head], rest, value, forceArray);
}

function formValues(form) {
  const body = {};
  const checkboxCounts = new Map();
  form.querySelectorAll('input[type="checkbox"][name]').forEach((input) => {
    const name = input.name.replace(/\[\]$/, "");
    checkboxCounts.set(name, (checkboxCounts.get(name) || 0) + 1);
  });

  for (const [rawKey, rawValue] of new FormData(form).entries()) {
    const key = String(rawKey);
    const { path, array } = parseFieldName(key);
    if (!path.length) continue;
    const leaf = path[path.length - 1];
    const field = form.elements.namedItem(key) || (form.querySelector(`[name="${CSS.escape(key)}"]`));
    let value = rawValue;
    if (typeof value === "string") {
      const type = field?.dataset?.type || (field?.type === "number" ? "number" : "");
      if (type === "number" || type === "number-optional") {
        value = value === "" ? null : Number(value);
      } else if (type === "msk-datetime" || type === "msk-datetime-optional" || field?.type === "datetime-local") {
        if (value === "") value = type === "msk-datetime" ? null : null;
        else {
          const m = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
          value = m ? new Date(Date.UTC(+m[1], +m[2] - 1, +m[3], +m[4] - 3, +m[5])).toISOString() : value;
        }
      } else if (type === "bool") {
        value = value === "1" || value === "true" || value === "on";
      } else if (type === "json") {
        try { value = JSON.parse(value); } catch { /* оставим строкой */ }
      } else if (type === "lines") {
        value = String(value).split("\n").map((line) => line.trim()).filter(Boolean);
      } else if (field?.dataset?.nullEmpty !== undefined && value === "") {
        value = null;
      }
    }
    const forceArray = array || (checkboxCounts.get(key.replace(/\[\]$/, "")) || 0) > 1;
    setDeep(body, path, value, forceArray);
  }

  // Неотмеченные группы чекбоксов — пустые массивы, а не отсутствие поля.
  for (const [name, count] of checkboxCounts.entries()) {
    if (count > 1) {
      const { path } = parseFieldName(name);
      let current = body;
      for (const part of path) current = current?.[part];
      if (current === undefined) setDeep(body, path, [], false);
    }
  }
  // Одиночные bool-чекбоксы: false, если не отмечен.
  form.querySelectorAll('input[type="checkbox"][data-type="bool"][name]').forEach((input) => {
    const key = input.name.replace(/\[\]$/, "");
    if (!(key in body)) body[key] = false;
  });
  // Несколько radio/select полей с data-type number уже обработаны выше.
  return body;
}

/* ── Действия форм и кнопок ───────────────────────────────────────────── */

function extractResult(payload) {
  if (payload && typeof payload === "object" && "ok" in payload) return payload;
  return { ok: true, ...(payload || {}) };
}

async function runForm(form, options = {}) {
  if (form.dataset.pending === "1") return;
  const submitter = options.submitter || form.querySelector('[type="submit"]');
  const url = options.url || form.dataset.action || form.getAttribute("action") || currentPath();
  const method = (options.method || form.dataset.method || "POST").toUpperCase();
  const scope = form.closest("[data-action-scope]") || form;
  setPending(scope, true);
  if (submitter && submitter.classList.contains("btn")) {
    submitter.dataset.originalHtml = submitter.dataset.originalHtml || submitter.innerHTML;
    if (!submitter.querySelector(".spinner")) {
      const spinner = document.createElement("span");
      spinner.className = "spinner";
      spinner.setAttribute("aria-hidden", "true");
      submitter.prepend(spinner);
    }
  }
  const body = options.body || formValues(form);
  const result = await apiFetch(url, { method, body });
  if (submitter && submitter.dataset.originalHtml) submitter.innerHTML = submitter.dataset.originalHtml;
  setPending(scope, false);
  const normalized = { ...result, ok: Boolean(result.ok && (result.data?.ok !== false)), data: extractResult(result.data) };
  if (!normalized.ok && result.data?.message) normalized.data.message = result.data.message;

  const reveal = form.dataset.revealOnError ? document.querySelector(form.dataset.revealOnError) : null;
  if (!normalized.ok && reveal) reveal.hidden = false;

  const successMode = form.dataset.success || "reload";
  showNotice(form, normalized, normalized.ok);
  if (!normalized.ok) {
    if (form.dataset.noticeOnly !== "1") toast(normalized.data.message || GENERIC_ERROR, "error");
    document.dispatchEvent(new CustomEvent("staff:action", { detail: { ok: false, result: normalized, form } }));
    return normalized;
  }

  document.dispatchEvent(new CustomEvent("staff:action", { detail: { ok: true, result: normalized, form } }));
  if (form.dataset.successClear !== undefined) form.reset();

  if (successMode === "none") {
    if (normalized.data.message) toast(normalized.data.message, "ok");
  } else if (successMode === "redirect" && form.dataset.redirect) {
    flash(normalized.data.message || "Сохранено.", "ok");
    location.assign(form.dataset.redirect);
  } else if (successMode === "custom") {
    // Обработчики конкретных экранов (чат, комментарии) слушают staff:action.
  } else {
    flash(normalized.data.message || "Сохранено.", "ok");
    if (form.dataset.delay) await sleep(Number(form.dataset.delay));
    location.reload();
  }
  return normalized;
}

/* ── Автосохранение ───────────────────────────────────────────────────── */

const autosaveTimers = new Map();
const autosaveChains = new Map();
const autosaveWaiting = new Map();
let autosaveInFlight = 0;

function setSaveStatus(state, message = "") {
  document.querySelectorAll("[data-save-status]").forEach((el) => {
    el.classList.remove("is-error", "is-ok");
    if (state === "saving") {
      el.textContent = "Сохраняем…";
    } else if (state === "saved") {
      el.classList.add("is-ok");
      el.textContent = message || "Сохранено";
    } else if (state === "error") {
      el.classList.add("is-error");
      el.textContent = message || "Не сохранилось. Проверьте интернет.";
    } else {
      el.textContent = message || "";
    }
  });
}

function autosaveBusy() {
  return autosaveWaiting.size > 0 || autosaveInFlight > 0;
}

function scheduleAutosave(key, url, body, feedbackSelector = null) {
  autosaveWaiting.set(key, { url, body });
  clearTimeout(autosaveTimers.get(key));
  autosaveTimers.set(key, setTimeout(() => void sendAutosave(key, feedbackSelector), 500));
}

async function sendAutosave(key, feedbackSelector) {
  const item = autosaveWaiting.get(key);
  if (!item) return;
  autosaveWaiting.delete(key);
  clearTimeout(autosaveTimers.get(key));
  autosaveTimers.delete(key);

  const previous = autosaveChains.get(key) || Promise.resolve();
  const next = previous.then(async () => {
    autosaveInFlight++;
    setSaveStatus("saving");
    try {
      const result = await apiFetch(item.url, { method: "POST", body: item.body });
      if (!result.ok) {
        const message = result.data?.message || "Не сохранилось. Проверьте интернет.";
        setSaveStatus("error", message);
        if (feedbackSelector) {
          const feedback = document.querySelector(feedbackSelector);
          if (feedback) {
            feedback.textContent = message;
            feedback.classList.remove("is-hidden");
          }
        }
      } else {
        if (feedbackSelector) {
          const feedback = document.querySelector(feedbackSelector);
          if (feedback) feedback.textContent = "";
        }
        if (autosaveWaiting.size === 0 && autosaveInFlight === 1) setSaveStatus("saved");
      }
    } finally {
      autosaveInFlight--;
    }
  });
  autosaveChains.set(key, next);
  await next;
}

async function flushAutosave() {
  await Promise.all([...autosaveWaiting.keys()].map((key) => sendAutosave(key)));
  await Promise.all([...autosaveChains.values()]);
}

function handleAutosaveInput(target) {
  if (!(target instanceof HTMLElement)) return;
  if (!target.matches("[data-autosave-url]")) return;
  const url = target.dataset.autosaveUrl;
  let base = {};
  try {
    base = JSON.parse(target.dataset.autosaveBody || "{}");
  } catch {
    base = {};
  }
  const field = target.dataset.autosaveField || "value";
  const value = "value" in target ? target.value : target.dataset.autosaveValue || "";
  const key = target.dataset.autosaveKey || `${url}:${JSON.stringify(base)}:${field}`;
  const feedback = target.dataset.autosaveFeedback || target.closest("[data-note-cell], .note-cell")?.querySelector("[data-note-error]")?.id;
  scheduleAutosave(key, url, { ...base, [field]: value }, feedback ? `#${feedback}` : null);
}

/* ── Оценка: кнопки баллов и итог ─────────────────────────────────────── */

function recalcReviewSummary(panel) {
  if (!panel) return;
  const max = Number(panel.dataset.reviewMax || 0);
  const groups = [...panel.querySelectorAll("[data-score-group]")];
  let total = 0;
  let any = false;
  groups.forEach((group) => {
    const active = group.querySelector('[aria-checked="true"]');
    if (active) {
      any = true;
      total += Number(active.dataset.score || 0);
    }
  });
  const totalEl = panel.querySelector("[data-review-total]");
  if (totalEl) totalEl.textContent = any ? String(total) : "—";
  const maxEl = panel.querySelector("[data-review-max]");
  if (maxEl) maxEl.textContent = String(max);
}

async function handleScoreButton(button) {
  const panel = button.closest("[data-review-panel]");
  if (!panel || panel.dataset.canEdit === "0" || button.disabled) return;
  if (panel.dataset.scorePending === "1") return;
  const group = button.closest("[data-score-group]");
  const criterionId = button.dataset.criterionId;
  const score = Number(button.dataset.score);
  const already = button.getAttribute("aria-checked") === "true";
  const next = already ? null : score;
  const previous = group.querySelector('[aria-checked="true"]');
  if (previous) previous.setAttribute("aria-checked", "false");
  if (next !== null) button.setAttribute("aria-checked", "true");
  recalcReviewSummary(panel);

  panel.dataset.scorePending = "1";
  setSaveStatus("saving");
  const result = await apiFetch("/api/staff/reviews/score", {
    method: "POST",
    body: { reviewId: panel.dataset.reviewId, criterionId, score: next },
  });
  panel.dataset.scorePending = "0";
  if (!result.ok) {
    if (previous) previous.setAttribute("aria-checked", "true");
    button.setAttribute("aria-checked", String(already));
    recalcReviewSummary(panel);
    setSaveStatus("error", result.data?.message || "Не сохранилось.");
    toast(result.data?.message || "Не сохранилось.", "error");
    return;
  }
  setSaveStatus("saved", "Оценка сохранена");
  document.dispatchEvent(new CustomEvent("staff:review-changed", { detail: { panel } }));
}

/* ── Графики: подсказка с клавиатуры и наведением ─────────────────────── */

const plural = (n, forms) => {
  const mod10 = n % 10;
  const mod100 = n % 100;
  if (mod10 === 1 && mod100 !== 11) return forms[0];
  if (mod10 >= 2 && mod10 <= 4 && (mod100 < 12 || mod100 > 14)) return forms[1];
  return forms[2];
};
const fmtCount = (value) => new Intl.NumberFormat("ru-RU").format(Number(value) || 0);
const fmtScore = (value) => new Intl.NumberFormat("ru-RU", { maximumFractionDigits: 1 }).format(Number(value) || 0);

function initChart(wrap) {
  if (wrap.dataset.chartBound === "1") return;
  wrap.dataset.chartBound = "1";
  const dataScript = wrap.querySelector("script[data-chart-data]");
  const svg = wrap.querySelector("svg.chart-svg");
  const tip = wrap.querySelector("[data-chart-tip]");
  if (!dataScript || !svg || !tip) return;
  let data;
  try {
    data = JSON.parse(dataScript.textContent || "{}");
  } catch {
    return;
  }
  const labels = data.labels || [];
  const series = data.series || [];
  if (!labels.length) return;
  let active = null;
  const isHistogram = data.unit === "histogram";
  const isLine = wrap.dataset.chart === "line";

  const valueAt = (item, i) => {
    const value = item.values?.[i];
    return value === null || value === undefined ? 0 : Number(value);
  };

  function renderTip(i) {
    tip.textContent = "";
    const title = document.createElement("p");
    title.className = "muted";
    title.textContent = isHistogram ? `Итог ${i} из ${labels.length - 1}` : String(labels[i]);
    tip.append(title);
    if (isHistogram) {
      const row = document.createElement("p");
      row.className = "chart-tip-row";
      const value = valueAt(series[0], i);
      const strong = document.createElement("strong");
      strong.textContent = fmtCount(value);
      const label = document.createElement("span");
      label.className = "muted";
      label.textContent = ` ${plural(value, ["работа", "работы", "работ"])}`;
      row.append(strong, label);
      tip.append(row);
    } else {
      series.forEach((item) => {
        const row = document.createElement("p");
        row.className = "chart-tip-row";
        const swatch = document.createElement("span");
        swatch.className = "chart-tip-swatch";
        swatch.style.background = item.color;
        swatch.setAttribute("aria-hidden", "true");
        const strong = document.createElement("strong");
        strong.textContent = fmtCount(valueAt(item, i));
        const label = document.createElement("span");
        label.className = "muted";
        label.textContent = item.name;
        row.append(swatch, strong, label);
        tip.append(row);
      });
    }
    tip.hidden = false;
    const rect = svg.getBoundingClientRect();
    const ratio = labels.length <= 1 ? 0.5 : i / (labels.length - 1);
    const at = (isLine ? ratio : (i + 0.5) / labels.length) * rect.width;
    const tipWidth = Math.min(tip.offsetWidth || 160, rect.width * 0.8);
    if (at > rect.width / 2) {
      tip.style.right = `${Math.max(4, rect.width - at + 8)}px`;
      tip.style.left = "auto";
    } else {
      tip.style.left = `${Math.min(rect.width - tipWidth - 4, at + 8)}px`;
      tip.style.right = "auto";
    }
    tip.style.top = "0.25rem";

    svg.querySelectorAll(".chart-bar").forEach((bar) => {
      const index = Number(bar.dataset.index);
      bar.classList.toggle("is-dim", active !== null && index !== active);
      bar.classList.toggle("is-active", index === active);
    });
    let focus = svg.querySelector(".chart-focus");
    if (isLine) {
      focus.textContent = "";
      if (active !== null) {
        const line = document.createElementNS("http://www.w3.org/2000/svg", "line");
        const width = 640;
        const padL = 38;
        const plotW = width - padL - 12;
        const x = padL + (labels.length <= 1 ? plotW / 2 : (i / (labels.length - 1)) * plotW);
        line.setAttribute("x1", x);
        line.setAttribute("x2", x);
        line.setAttribute("y1", "14");
        line.setAttribute("y2", svg.viewBox.baseVal.height - 30);
        focus.append(line);
      }
    }
  }

  function hideTip() {
    active = null;
    tip.hidden = true;
    svg.querySelectorAll(".chart-bar").forEach((bar) => bar.classList.remove("is-dim", "is-active"));
    if (isLine) {
      const focus = svg.querySelector(".chart-focus");
      if (focus) focus.textContent = "";
    }
  }

  function activate(i) {
    active = Math.max(0, Math.min(labels.length - 1, i));
    renderTip(active);
  }

  function peakIndex() {
    if (isHistogram) {
      let best = 0;
      for (let i = 1; i < labels.length; i++) if (valueAt(series[0], i) > valueAt(series[0], best)) best = i;
      return best;
    }
    let best = 0;
    let bestSum = -1;
    for (let i = 0; i < labels.length; i++) {
      const sum = series.reduce((total, item) => total + valueAt(item, i), 0);
      if (sum > bestSum) {
        bestSum = sum;
        best = i;
      }
    }
    return best;
  }

  svg.querySelectorAll(".chart-hit, [data-index]").forEach((hit) => {
    hit.addEventListener("pointerenter", () => activate(Number(hit.dataset.index)));
  });
  if (isLine) {
    svg.addEventListener("pointermove", (event) => {
      const rect = svg.getBoundingClientRect();
      if (!rect.width) return;
      const ratio = Math.max(0, Math.min(1, (event.clientX - rect.left) / rect.width));
      activate(Math.round(ratio * (labels.length - 1)));
    });
  }
  svg.addEventListener("pointerleave", hideTip);
  svg.addEventListener("focus", () => activate(isLine && !isHistogram ? labels.length - 1 : peakIndex()));
  svg.addEventListener("blur", hideTip);
  svg.addEventListener("keydown", (event) => {
    if (event.key === "ArrowLeft" || event.key === "ArrowRight" || event.key === "Home" || event.key === "End") {
      event.preventDefault();
      if (event.key === "Home") return activate(0);
      if (event.key === "End") return activate(labels.length - 1);
      const step = event.key === "ArrowLeft" ? -1 : 1;
      activate((active === null ? peakIndex() : active) + step);
    } else if (event.key === "Escape") {
      hideTip();
    }
  });
}

/* ── Опросы заметок, переписки и дашборда ─────────────────────────────── */

function initPolls(root = document) {
  root.querySelectorAll("[data-poll-notes]:not([data-poll-bound='1'])").forEach((el) => {
    el.dataset.pollBound = "1";
    const groupId = el.dataset.pollNotes;
    setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      const result = await apiFetch(`/api/staff/assessment/notes?groupId=${encodeURIComponent(groupId)}`, { method: "GET", redirectOn401: false });
      if (!result.ok) return;
      applyNotes(el, result.data);
    }, 2000);
  });
  root.querySelectorAll("[data-poll-guide]:not([data-poll-bound='1'])").forEach((el) => {
    el.dataset.pollBound = "1";
    const applicationId = el.dataset.pollGuide;
    setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      const result = await apiFetch(`/api/staff/interviews/notes?applicationId=${encodeURIComponent(applicationId)}`, { method: "GET", redirectOn401: false });
      if (!result.ok) return;
      applyGuideNotes(el, result.data);
    }, 2000);
  });
  root.querySelectorAll("[data-poll-thread][data-thread-id]:not([data-poll-bound='1'])").forEach((el) => {
    el.dataset.pollBound = "1";
    const threadId = el.dataset.pollThread || el.dataset.threadId;
    const refreshThread = async () => {
      if (document.visibilityState !== "visible") return;
      const result = await apiFetch(`/api/staff/messages/${encodeURIComponent(threadId)}`, { method: "GET", redirectOn401: false });
      if (!result.ok) return;
      renderThreadMessages(el, result.data.messages || []);
    };
    if (el.dataset.threadInitialize === "1") void refreshThread();
    setInterval(refreshThread, 10000);
  });
  root.querySelectorAll("[data-autorefresh]:not([data-poll-bound='1'])").forEach((el) => {
    el.dataset.pollBound = "1";
    const seconds = Number(el.dataset.autorefresh) || 30;
    setInterval(async () => {
      if (document.visibilityState !== "visible") return;
      if (document.querySelector("dialog[open]")) return;
      const active = document.activeElement;
      if (active && active.matches("input, textarea, select") && el.contains(active)) return;
      if (autosaveBusy()) return;
      try {
        const response = await fetch(location.href, { credentials: "same-origin" });
        if (!response.ok) return;
        const html = await response.text();
        const parsed = new DOMParser().parseFromString(html, "text/html");
        const fresh = parsed.querySelector("#staff-main");
        const current = document.querySelector("#staff-main");
        if (!fresh || !current) return;
        current.innerHTML = fresh.innerHTML;
        initStaff(current);
      } catch {
        // тихо: следующая попытка через 30 секунд
      }
    }, seconds * 1000);
  });
}

function applyNotes(scope, data) {
  const texts = new Map();
  (data.taskNotes || []).forEach((row) => texts.set(`t:${row.taskId}:${row.applicationId}:${row.authorId}`, row.text));
  (data.groupNotes || []).forEach((row) => texts.set(`g:${row.authorId}`, row.text));
  scope.querySelectorAll("[data-note-cell]").forEach((cell) => {
    const key = cell.dataset.noteCell;
    if (cell.dataset.noteReadonly === "0") return;
    const valueEl = cell.querySelector("[data-note-value]");
    if (!valueEl || cell.querySelector("[data-note-input]")) return;
    const text = texts.get(key) || "";
    valueEl.textContent = text || "Пока пусто";
    valueEl.classList.toggle("muted", !text);
  });
}

function applyGuideNotes(scope, data) {
  const texts = new Map();
  (data.notes || []).forEach((row) => texts.set(`${row.questionId}:${row.authorId}`, row.note));
  scope.querySelectorAll("[data-guide-cell]").forEach((cell) => {
    if (cell.querySelector("[data-note-input]")) return;
    const valueEl = cell.querySelector("[data-note-value]");
    if (!valueEl) return;
    const text = texts.get(cell.dataset.guideCell) || "";
    valueEl.textContent = text || "Пока пусто";
    valueEl.classList.toggle("muted", !text);
  });
}

function renderThreadMessages(scope, messages) {
  const list = scope.querySelector("[data-chat-messages]");
  if (!list) return;
  const currentIds = [...list.querySelectorAll("[data-message-id]")].map((el) => el.dataset.messageId);
  const nextIds = messages.map((m) => m.id);
  if (currentIds.length === nextIds.length && currentIds.every((id, i) => id === nextIds[i])) return;
  list.textContent = "";
  if (!messages.length) {
    const empty = document.createElement("p");
    empty.className = "muted center small";
    empty.textContent = "Сообщений пока нет.";
    list.append(empty);
    return;
  }
  let lastDay = null;
  messages.forEach((message) => {
    const date = new Date(message.createdAt);
    const dayKey = new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Moscow", year: "numeric", month: "2-digit", day: "2-digit" }).format(date);
    if (dayKey !== lastDay) {
      lastDay = dayKey;
      const day = document.createElement("p");
      day.className = "chat-day";
      day.textContent = new Intl.DateTimeFormat("ru-RU", { weekday: "long", day: "numeric", month: "long", timeZone: "Europe/Moscow" }).format(date);
      list.append(day);
    }
    const mine = message.author === "STAFF";
    const wrap = document.createElement("div");
    wrap.className = `chat-bubble-wrap${mine ? " is-mine" : ""}`;
    wrap.dataset.messageId = message.id;
    const bubble = document.createElement("div");
    bubble.className = `chat-bubble${mine ? " is-mine" : ""}${message.author === "BOT" ? " is-bot" : ""}`;
    if (message.author === "BOT" || mine) {
      const author = document.createElement("p");
      author.className = "chat-author";
      author.textContent = message.author === "BOT" ? "Бот" : message.authorName || "Вы";
      bubble.append(author);
    }
    const text = document.createElement("p");
    text.textContent = message.text;
    const time = document.createElement("p");
    time.className = "chat-time";
    const via = message.via === "TELEGRAM" ? "через Telegram · " : "";
    const hm = new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow" }).format(date);
    time.textContent = `${via}${hm}`;
    bubble.append(text, time);
    wrap.append(bubble);
    list.append(wrap);
  });
  list.scrollTop = list.scrollHeight;
}

/* ── Точечные действия и диалоги ──────────────────────────────────────── */

function openConfirm(text, onYes) {
  const dialog = document.getElementById("staff-confirm");
  if (!dialog || typeof dialog.showModal !== "function") {
    if (window.confirm(text)) onYes();
    return;
  }
  dialog.querySelector("[data-confirm-text]").textContent = text;
  const yes = dialog.querySelector("[data-confirm-yes]");
  const handler = () => {
    yes.removeEventListener("click", handler);
    dialog.close();
    onYes();
  };
  yes.addEventListener("click", handler);
  dialog.showModal();
}

async function runPostButton(button) {
  if (button.dataset.pending === "1") return;
  let body = {};
  try {
    body = JSON.parse(button.dataset.postBody || "{}");
  } catch {
    body = {};
  }
  button.dataset.pending = "1";
  const result = await apiFetch(button.dataset.postUrl, { method: button.dataset.postMethod || "POST", body });
  button.dataset.pending = "0";
  const normalized = { ...result, ok: Boolean(result.ok && result.data?.ok !== false), data: extractResult(result.data) };
  if (!normalized.ok) {
    toast(normalized.data.message || GENERIC_ERROR, "error");
    return;
  }
  const action = button.dataset.postAfter || "reload";
  if (action === "none") {
    if (normalized.data.message) toast(normalized.data.message, "ok");
    return;
  }
  if (action === "toggle") {
    const pressed = button.getAttribute("aria-pressed") !== "true";
    button.setAttribute("aria-pressed", String(pressed));
    return;
  }
  flash(normalized.data.message || "Сохранено.", "ok");
  location.reload();
}

function initStaff(root = document) {
  root.querySelectorAll("[data-chart]").forEach(initChart);
  root.querySelectorAll("[data-counter]").forEach((textarea) => {
    const counter = root.querySelector(`[data-counter-for="${CSS.escape(textarea.id)}"]`);
    if (!counter) return;
    const max = Number(textarea.dataset.counter);
    const update = () => {
      counter.textContent = `${textarea.value.length}/${max}`;
      counter.classList.toggle("is-over", textarea.value.length > max);
    };
    if (!textarea.dataset.counterBound) {
      textarea.dataset.counterBound = "1";
      textarea.addEventListener("input", update);
    }
    update();
  });
  initPolls(root);
  root.querySelectorAll("[data-tabs]").forEach((group) => {
    if (group.dataset.tabsBound === "1") return;
    group.dataset.tabsBound = "1";
  });
}

document.addEventListener("click", async (event) => {
  const target = event.target instanceof Element ? event.target : null;
  if (!target) return;

  const navigate = target.closest("[data-navigate]");
  if (navigate) {
    if (navigate.disabled || !navigate.dataset.navigate) return;
    location.assign(navigate.dataset.navigate);
    return;
  }

  const openThread = target.closest("[data-open-thread]");
  if (openThread) {
    if (openThread.dataset.pending === "1") return;
    openThread.dataset.pending = "1";
    const result = await apiFetch("/api/staff/messages/open", { method: "POST", body: { applicationId: openThread.dataset.openThread } });
    openThread.dataset.pending = "0";
    if (result.ok && result.data?.threadId) location.assign(`/staff/messages?thread=${encodeURIComponent(result.data.threadId)}`);
    else toast(result.data?.message || "Не получилось открыть переписку.", "error");
    return;
  }

  const logout = target.closest("[data-logout]");
  if (logout) {
    event.preventDefault();
    const result = await apiFetch("/api/auth/logout", { method: "POST", body: {}, redirectOn401: false });
    if (result.ok || result.status === 401) location.assign("/");
    else toast(result.data?.message || GENERIC_ERROR, "error");
    return;
  }

  const revealBtn = target.closest("[data-reveal-target]");
  if (revealBtn) {
    const el = document.querySelector(revealBtn.dataset.revealTarget);
    if (el) {
      el.hidden = !el.hidden;
      revealBtn.setAttribute("aria-expanded", String(!el.hidden));
      if (!el.hidden) el.querySelector("input, textarea, select, button")?.focus();
    }
    return;
  }
  const cancelReveal = target.closest("[data-reveal-close]");
  if (cancelReveal) {
    const el = document.querySelector(cancelReveal.dataset.revealClose);
    if (el) el.hidden = true;
    return;
  }

  const copyBtn = target.closest("[data-copy]");
  if (copyBtn) {
    const text = copyBtn.dataset.copy || document.querySelector(copyBtn.dataset.copyFrom || "")?.textContent || "";
    try {
      await navigator.clipboard.writeText(text);
      toast("Скопировано", "ok");
      copyBtn.textContent = "Скопировано";
    } catch {
      toast("Не получилось скопировать — выделите ссылку вручную.", "error");
    }
    return;
  }

  const tab = target.closest("[data-tab]");
  if (tab) {
    const group = tab.closest("[data-tabs]");
    if (group) {
      const key = tab.dataset.tab;
      group.querySelectorAll("[data-tab]").forEach((item) => {
        const selected = item === tab;
        item.setAttribute("aria-selected", String(selected));
        item.classList.toggle("is-active", selected);
      });
      const scope = group.dataset.tabScope ? document.querySelector(group.dataset.tabScope) : group.parentElement;
      scope?.querySelectorAll("[data-tab-panel]").forEach((panel) => {
        panel.hidden = panel.dataset.tabPanel !== key;
      });
      if (group.dataset.tabQuery) {
        const url = new URL(location.href);
        url.searchParams.set(group.dataset.tabQuery, key);
        history.replaceState(null, "", url);
      }
    }
    return;
  }

  const scoreBtn = target.closest("[data-score-button]");
  if (scoreBtn) {
    await handleScoreButton(scoreBtn);
    return;
  }

  const postBtn = target.closest("[data-post-url]");
  if (postBtn) {
    if (postBtn.dataset.postConfirm) {
      openConfirm(postBtn.dataset.postConfirm, () => void runPostButton(postBtn));
    } else {
      await runPostButton(postBtn);
    }
    return;
  }

  const confirmBtn = target.closest("[data-confirm-link]");
  if (confirmBtn) {
    event.preventDefault();
    openConfirm(confirmBtn.dataset.confirmLink || "Подтвердите действие.", () => {
      if (confirmBtn.dataset.href) location.assign(confirmBtn.dataset.href);
      else if (confirmBtn.closest("form")) confirmBtn.closest("form").requestSubmit();
    });
    return;
  }

  const decisionBtn = target.closest("[data-decision]");
  if (decisionBtn) {
    const row = decisionBtn.closest("[data-decision-row]");
    if (!row || row.dataset.published === "1") return;
    const outcome = decisionBtn.dataset.decision;
    const already = decisionBtn.getAttribute("aria-pressed") === "true";
    const next = already ? null : outcome;
    if (decisionBtn.dataset.pending === "1") return;
    decisionBtn.dataset.pending = "1";
    const result = await apiFetch("/api/staff/decisions/set", {
      method: "POST",
      body: { applicationId: row.dataset.applicationId, outcome: next },
    });
    decisionBtn.dataset.pending = "0";
    if (!result.ok) {
      toast(result.data?.message || "Не удалось сохранить решение.", "error");
      return;
    }
    row.querySelectorAll("[data-decision]").forEach((btn) => {
      const active = btn === decisionBtn && next !== null;
      btn.setAttribute("aria-pressed", String(active));
    });
    return;
  }

  const commentsToggle = target.closest("[data-comments-toggle]");
  if (commentsToggle) {
    const row = commentsToggle.closest("[data-decision-row]");
    const section = row?.querySelector("[data-comments-panel]");
    if (!section) return;
    const applicationId = row.dataset.applicationId;
    const open = section.hidden;
    section.hidden = !open;
    commentsToggle.setAttribute("aria-expanded", String(open));
    if (!open) return;
    section.querySelector("[data-comments-list]").textContent = "Загружаем комментарии…";
    section.querySelector("[data-comments-error]").hidden = true;
    const result = await apiFetch(`/api/staff/decisions/comments?applicationId=${encodeURIComponent(applicationId)}`, { method: "GET" });
    const list = section.querySelector("[data-comments-list]");
    list.textContent = "";
    if (!result.ok) {
      const err = section.querySelector("[data-comments-error]");
      err.hidden = false;
      err.textContent = result.data?.message || "Не удалось загрузить комментарии. Попробуйте открыть их ещё раз.";
      return;
    }
    const comments = result.data.comments || [];
    if (!comments.length) {
      const empty = document.createElement("p");
      empty.className = "muted small";
      empty.textContent = "Комментариев пока нет.";
      list.append(empty);
    }
    comments.forEach((comment) => {
      const card = document.createElement("article");
      card.className = "subcard";
      const meta = document.createElement("p");
      meta.className = "item-meta";
      const date = new Date(comment.createdAt);
      const when = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/Moscow" }).format(date);
      meta.textContent = `${comment.author} · ${when}`;
      const body = document.createElement("p");
      body.className = "pre-line break-word small";
      body.textContent = comment.body;
      card.append(meta, body);
      list.append(card);
    });
    return;
  }

  const addRow = target.closest("[data-list-add]");
  if (addRow) {
    const container = document.querySelector(addRow.dataset.listAdd);
    const template = document.querySelector(addRow.dataset.listTemplate);
    if (!container || !template) return;
    const index = container.children.length;
    const html = template.innerHTML.replaceAll("__INDEX__", String(index));
    const wrapper = document.createElement("div");
    wrapper.innerHTML = html.trim();
    const node = wrapper.firstElementChild;
    if (node) {
      container.append(node);
      reindexList(container);
      node.querySelector("input, textarea, select")?.focus();
      container.dispatchEvent(new Event("staff:changed", { bubbles: true }));
    }
    return;
  }
  const photoClear = target.closest("[data-photo-clear]");
  if (photoClear) {
    const container = photoClear.closest("[data-photo-list]");
    const card = photoClear.closest("[data-photo-card]");
    if (card && container) {
      card.remove();
      container.dispatchEvent(new Event("staff:changed", { bubbles: true }));
    }
    return;
  }
  const removeRow = target.closest("[data-list-remove]");
  if (removeRow) {
    const item = removeRow.closest("[data-list-item]");
    const container = item?.parentElement;
    item?.remove();
    if (container) reindexList(container);
    return;
  }
  const moveRow = target.closest("[data-list-move]");
  if (moveRow) {
    const item = moveRow.closest("[data-list-item]");
    const container = item?.parentElement;
    const dir = Number(moveRow.dataset.listMove);
    if (!item || !container) return;
    const sibling = dir < 0 ? item.previousElementSibling : item.nextElementSibling;
    if (!sibling) return;
    if (dir < 0) container.insertBefore(item, sibling);
    else container.insertBefore(sibling, item);
    reindexList(container);
    return;
  }

  const auditMore = target.closest("[data-audit-more]");
  if (auditMore) {
    event.preventDefault();
    const list = document.querySelector("[data-audit-list]");
    if ((!auditMore.dataset.before && auditMore.dataset.offset === "") || auditMore.dataset.pending === "1") return;
    auditMore.dataset.pending = "1";
    const params = new URLSearchParams();
    if (auditMore.dataset.group) {
      params.set("group", auditMore.dataset.group);
      params.set("action", auditMore.dataset.group);
    }
    if (auditMore.dataset.before) params.set("before", auditMore.dataset.before);
    if (auditMore.dataset.offset && auditMore.dataset.offset !== "None") {
      params.set("offset", auditMore.dataset.offset);
      params.delete("before");
      const next = Number(auditMore.dataset.offset) + 50;
      auditMore.dataset.offset = String(next);
      // backend-пагинация по offset: следующая страница — nextOffset, если он есть
    }
    const result = await apiFetch(`/api/admin/audit?${params.toString()}`, { method: "GET" });
    auditMore.dataset.pending = "0";
    if (!result.ok) {
      toast(result.data?.message || "Не удалось загрузить журнал.", "error");
      return;
    }
    (result.data.rows || []).forEach((row) => list.append(renderAuditRow(row)));
    const rows = result.data.rows || [];
    if (typeof result.data.nextOffset === "number") {
      auditMore.dataset.offset = String(result.data.nextOffset);
      auditMore.hidden = result.data.nextOffset === null || result.data.nextOffset === undefined;
    } else {
      auditMore.hidden = !result.data.more;
    }
    if (rows.length && auditMore.dataset.offset === "") auditMore.dataset.before = rows[rows.length - 1].createdAt;
  }

  const previewCheck = target.closest("[data-preview-check]");
  if (previewCheck) {
    event.preventDefault();
    checkPreviewForm(previewCheck.closest("form"));
  }
});

function reindexList(container) {
  const listName = container.dataset.listName || "";
  const escapeRe = (value) => value.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const listRe = listName ? new RegExp(`${escapeRe(listName)}\\[\\d+\\]`, "g") : null;
  [...container.children].forEach((item, index) => {
    // Старый индекс элемента — из первого поля с именем списка (до переиндексации).
    let oldIndex = null;
    if (listName) {
      const first = [...item.querySelectorAll("[name]")].find((field) => listRe && new RegExp(`^${escapeRe(listName)}\\[(\\d+)\\]`).test(field.name));
      const match = first ? new RegExp(`^${escapeRe(listName)}\\[(\\d+)\\]`).exec(first.name) : null;
      oldIndex = match ? match[1] : null;
    }
    const attrs = ["name", "data-list-name", "data-photo-prefix", "data-photo-input", "data-list-add", "data-list-template"];
    const nodes = [item, ...item.querySelectorAll("*")];
    nodes.forEach((node) => {
      attrs.forEach((attr) => {
        if (!node.hasAttribute || !node.hasAttribute(attr)) return;
        let value = node.getAttribute(attr);
        if (listName && listRe) value = value.replace(listRe, `${listName}[${index}]`);
        else if (attr === "name") value = value.replace(/\[(\d+)\]/, `[${index}]`);
        node.setAttribute(attr, value);
      });
      if (node.id && oldIndex !== null) {
        node.id = node.id.replace(new RegExp(`(-${oldIndex})(?=$|-)`), `-${index}`);
      }
      if (node.id && !listName) node.id = node.id.replace(/-\d+(?=-|$)/, `-${index}`);
    });
  });
}

function renderAuditRow(row) {
  const li = document.createElement("li");
  li.className = "audit-row";
  const time = document.createElement("span");
  time.className = "muted xs";
  const date = new Date(row.createdAt);
  time.textContent = new Intl.DateTimeFormat("ru-RU", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZone: "Europe/Moscow" }).format(date);
  const body = document.createElement("span");
  const title = document.createElement("span");
  title.className = "strong small";
  title.textContent = `${row.label}${row.subject ? ` — ${row.subject}` : ""}`;
  body.append(title);
  const details = auditDetails(row);
  if (details) {
    const meta = document.createElement("span");
    meta.className = "muted xs";
    meta.style.display = "block";
    meta.textContent = details;
    body.append(meta);
  }
  const actor = document.createElement("span");
  actor.className = "muted small audit-actor";
  actor.textContent = row.actor || "система";
  li.append(time, body, actor);
  return li;
}

function auditDetails(row) {
  const meta = row.meta || {};
  const parts = [];
  if (typeof meta.criterion === "string") parts.push(`${meta.criterion}: ${meta.from ?? "—"} → ${meta.to ?? "—"}`);
  if (typeof meta.label === "string") parts.push(meta.label);
  if (typeof meta.title === "string") parts.push(meta.title);
  if (typeof meta.name === "string") parts.push(meta.name);
  if (typeof meta.outcome === "string") parts.push(meta.outcome === "PASSED" ? "проходит" : "не проходит");
  if (meta.direction === -1 || meta.direction === 1) parts.push(meta.direction === -1 ? "выше" : "ниже");
  if (typeof meta.count === "number") parts.push(`${meta.count} шт.`);
  if (typeof meta.reviewer === "string") parts.push(`→ ${meta.reviewer}`);
  return parts.join(" · ");
}

function checkPreviewForm(form) {
  if (!form) return;
  const notice = form.querySelector("[data-preview-notice]");
  const problems = [];
  const handledNames = new Set();
  form.querySelectorAll("[data-required]").forEach((field) => {
    const isOption = field.matches("[data-preview-option]");
    if (isOption) {
      const name = field.name;
      if (handledNames.has(name)) return;
      handledNames.add(name);
      const any = form.querySelector(`[data-preview-option][name="${CSS.escape(name)}"]:checked`);
      if (!any) problems.push(`Ответьте на вопрос «${field.dataset.required}».`);
      return;
    }
    if (!String(field.value || "").trim()) {
      problems.push(`Ответьте на вопрос «${field.dataset.required}».`);
      field.setAttribute("aria-invalid", "true");
    } else {
      field.removeAttribute("aria-invalid");
    }
  });
  form.querySelectorAll("[data-min-length]").forEach((field) => {
    const min = Number(field.dataset.minLength);
    if (field.value.trim() && field.value.trim().length < min) {
      // Минимум — совет, как в исходнике; не блокируем.
    }
  });
  form.querySelectorAll("[data-url]").forEach((field) => {
    const value = field.value.trim();
    if (value && !/^https?:\/\/[^\s/]+\.[^\s]+/i.test(/^[a-z][a-z0-9+.-]*:/i.test(value) ? value : `https://${value}`)) {
      problems.push(`В вопросе «${field.dataset.url}» нужна ссылка, например vk.ru/id123.`);
      field.setAttribute("aria-invalid", "true");
    }
  });
  if (notice) {
    notice.hidden = false;
    notice.className = `notice ${problems.length ? "notice--error" : "notice--ok"}`;
    notice.textContent = problems[0] || "Всё заполнено верно. Это предпросмотр — анкета никуда не отправляется.";
  }
  if (!problems.length) flash("Всё заполнено верно. Это предпросмотр — анкета никуда не отправляется.", "ok");
}

document.addEventListener("submit", async (event) => {
  const form = event.target;
  if (!(form instanceof HTMLFormElement)) return;
  if (form.matches("[data-confirm]")) {
    if (form.dataset.confirmed === "1") {
      form.dataset.confirmed = "0";
    } else if (form.dataset.action || form.hasAttribute("data-action")) {
      event.preventDefault();
      openConfirm(form.dataset.confirm || "Подтвердите действие.", () => {
        form.dataset.confirmed = "1";
        void runForm(form, { submitter: event.submitter });
      });
      return;
    }
  }
  if (form.matches("[data-preview-form]")) {
    event.preventDefault();
    return;
  }
  if (form.matches("#logout-form")) {
    event.preventDefault();
    return;
  }
  if (!form.matches("[data-action]")) return;
  event.preventDefault();
  if (form.dataset.pending === "1") return;
  await runForm(form, { submitter: event.submitter });
}, true);

document.addEventListener("change", async (event) => {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  if (target.matches("[data-query-param]")) {
    const url = new URL(location.href);
    if (target.value) url.searchParams.set(target.dataset.queryParam, target.value);
    else url.searchParams.delete(target.dataset.queryParam);
    location.assign(url.toString());
    return;
  }
  if (target.matches("[data-query-debounce]")) {
    const url = new URL(location.href);
    const key = target.dataset.queryDebounce;
    if (target.value.trim()) url.searchParams.set(key, target.value.trim());
    else url.searchParams.delete(key);
    location.assign(url.toString());
    return;
  }
  if (target.matches("[data-post-change]")) {
    let body = {};
    try {
      body = JSON.parse(target.dataset.postBody || "{}");
    } catch {
      body = {};
    }
    if (target.dataset.postField) body[target.dataset.postField] = target.value || null;
    const result = await apiFetch(target.dataset.postChange, { method: "POST", body });
    if (!result.ok) {
      toast(result.data?.message || GENERIC_ERROR, "error");
      return;
    }
    flash(result.data?.message || "Сохранено.", "ok");
    location.reload();
    return;
  }
  if (target.matches("[data-autosave-url]")) handleAutosaveInput(target);
  if (target.matches("[data-broadcast-segment]")) {
    const countEl = document.querySelector("[data-broadcast-count]");
    if (countEl) {
      countEl.textContent = "…";
      const result = await apiFetch(`/api/admin/broadcast/preview?segment=${encodeURIComponent(target.value)}`, { method: "GET" });
      countEl.textContent = result.ok ? String(result.data.count ?? 0) : "не удалось посчитать";
    }
  }
  if (target.matches("[data-score-select]")) {
    // смена «верного варианта» в форме вопроса теста
    return;
  }
  if (target.matches("[data-photo-input]")) {
    const files = target.files;
    if (!files || !files.length) return;
    const container = document.querySelector(target.dataset.photoInput);
    if (!container) return;
    const prefix = container.dataset.photoPrefix || "photos";
    const single = container.dataset.photoMode === "single";
    for (const file of files) {
      const form = new FormData();
      form.append("file", file);
      const result = await apiFetch("/api/admin/site/images", { method: "POST", body: form });
      if (!result.ok || !result.data.image) {
        toast(result.data?.message || "Не получилось загрузить фото.", "error");
        continue;
      }
      const id = result.data.image.id;
      const card = document.createElement("div");
      card.className = "photo-card";
      card.dataset.photoCard = id;
      if (single) {
        container.textContent = "";
        card.dataset.listItem = "";
        card.innerHTML = `<img src="/media/site/${encodeURIComponent(id)}/480.webp" alt=""><div class="stack stack--sm" style="flex:1;min-width:0"><input class="input input--sm" name="${prefix}[alt]" placeholder="Что на фото" aria-label="Что на фото"><input type="hidden" name="${prefix}[id]" value="${id}"><button type="button" class="link" data-photo-clear>Убрать</button></div>`;
        container.append(card);
      } else {
        card.dataset.listItem = "";
        card.innerHTML = `<img src="/media/site/${encodeURIComponent(id)}/480.webp" alt=""><div class="stack stack--sm" style="flex:1;min-width:0"><input class="input input--sm" name="${prefix}[__INDEX__][alt]" placeholder="Что на фото" aria-label="Что на фото"><input type="hidden" name="${prefix}[__INDEX__][id]" value="${id}"><button type="button" class="link" data-list-remove>Убрать</button></div>`;
        container.append(card);
      }
    }
    if (!single) {
      container.dataset.listName = prefix;
      reindexList(container);
    }
    container.dispatchEvent(new Event("staff:changed", { bubbles: true }));
    target.value = "";
  }
});

document.addEventListener("input", (event) => {
  const target = event.target;
  if (!(target instanceof HTMLElement)) return;
  if (target.matches("[data-autosave-url]")) handleAutosaveInput(target);
  if (target.matches("[data-search-debounce]")) {
    clearTimeout(target._timer);
    target._timer = setTimeout(() => {
      const url = new URL(location.href);
      const key = target.dataset.searchDebounce;
      if (target.value.trim()) url.searchParams.set(key, target.value.trim());
      else url.searchParams.delete(key);
      location.assign(url.toString());
    }, 250);
  }
});

document.addEventListener("change", (event) => {
  const target = event.target;
  if (target instanceof HTMLInputElement && target.matches("[data-autosave-url]")) handleAutosaveInput(target);
}, true);

document.addEventListener("staff:action", async (event) => {
  const { ok, result, form } = event.detail || {};
  if (!ok) return;
  if (form?.matches("[data-thread-form]")) {
    const textarea = form.querySelector("textarea");
    if (textarea) textarea.value = "";
    const pane = form.closest("[data-thread-pane]");
    const threadId = form.dataset.threadId;
    if (pane && threadId) {
      const response = await apiFetch(`/api/staff/messages/${encodeURIComponent(threadId)}`, { method: "GET" });
      if (response.ok) renderThreadMessages(pane, response.data.messages || []);
    }
  }
  if (form?.matches("[data-comment-form]")) {
    const textarea = form.querySelector("textarea");
    if (textarea) textarea.value = "";
    const section = form.closest("[data-comments-panel]");
    const row = form.closest("[data-decision-row]");
    if (section && row) {
      const button = row.querySelector("[data-comments-toggle]");
      if (button) {
        button.setAttribute("aria-expanded", "false");
        button.click();
      }
    }
  }
  if (form?.matches("[data-reassign-form]") || form?.matches("[data-release-form]") || form?.matches("[data-take-form]")) {
    // страница перезагрузится сама (data-success=reload)
  }
});

window.addEventListener("beforeunload", (event) => {
  if (autosaveBusy()) {
    event.preventDefault();
    event.returnValue = "";
  }
});
document.addEventListener("visibilitychange", () => {
  if (document.visibilityState === "hidden" && autosaveBusy()) void flushAutosave();
});

if (typeof window !== "undefined") {
  window.StaffKit = { apiFetch, formValues, toast, initStaff };
}

window.addEventListener("staff:toast", (event) => {
  const detail = event.detail || {};
  if (detail.message) toast(detail.message, detail.kind || "");
});

document.addEventListener("DOMContentLoaded", () => {
  const pending = takeFlash();
  if (pending) toast(pending.message, pending.kind);
  initStaff(document);
  const nav = document.querySelector("[data-tabs-scroll]");
  const active = nav?.querySelector('[aria-current="page"]');
  if (active) active.scrollIntoView({ inline: "center", block: "nearest" });
});

// Для отладки и возможных тестов в браузере/Node.
export {
  apiFetch,
  formValues,
  extractResult,
  initChart,
  parseFieldName,
  setDeep,
};
