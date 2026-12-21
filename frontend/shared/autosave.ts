import { getCurrentInstance, onBeforeUnmount, onMounted, ref } from "vue";

import type { ActionResult } from "./types";

export type AutosaveState = "idle" | "saving" | "saved" | "error";

/**
 * Автосохранение полей формы.
 *
 * Каждое поле сохраняется через паузу после последнего нажатия. Запросы
 * одного поля идут строго по очереди: медленный старый запрос не должен
 * прийти после нового и затереть свежий текст.
 *
 * Пока есть несохранённое, закрыть вкладку без предупреждения нельзя;
 * `flush()` дожидается всех отложенных и текущих запросов.
 */
export function useAutosave(delay = 700) {
  const state = ref<AutosaveState>("idle");
  const savedAt = ref<Date | null>(null);
  const error = ref<string | null>(null);

  const timers = new Map<string, ReturnType<typeof setTimeout>>();
  const waiting = new Map<string, () => Promise<ActionResult>>();
  const chains = new Map<string, Promise<unknown>>();
  let inFlight = 0;

  function busy(): boolean {
    return waiting.size > 0 || inFlight > 0;
  }

  async function send(key: string): Promise<void> {
    const run = waiting.get(key);
    if (!run) return;
    waiting.delete(key);
    const timer = timers.get(key);
    if (timer) clearTimeout(timer);
    timers.delete(key);

    const previous = chains.get(key) ?? Promise.resolve();
    const next = previous.then(async () => {
      inFlight++;
      state.value = "saving";
      try {
        const result = await run();
        if (!result.ok) {
          state.value = "error";
          error.value = result.message ?? "Не сохранилось. Проверьте интернет.";
        } else if (waiting.size === 0 && inFlight === 1) {
          error.value = null;
          savedAt.value = new Date();
          state.value = "saved";
        }
      } catch {
        state.value = "error";
        error.value = "Не сохранилось. Проверьте интернет.";
      } finally {
        inFlight--;
      }
    });

    chains.set(key, next);
    await next;
  }

  function schedule(key: string, run: () => Promise<ActionResult>): void {
    waiting.set(key, run);
    const previous = timers.get(key);
    if (previous) clearTimeout(previous);
    timers.set(key, setTimeout(() => void send(key), delay));
  }

  /** Сохранить всё отложенное прямо сейчас — перед проверкой шага и отправкой. */
  async function flush(): Promise<void> {
    await Promise.all([...waiting.keys()].map((key) => send(key)));
    await Promise.all(chains.values());
  }

  function warn(event: BeforeUnloadEvent): void {
    if (!busy()) return;
    event.preventDefault();
    // Некоторые браузеры показывают своё предупреждение только при returnValue.
    event.returnValue = "";
  }

  if (getCurrentInstance()) {
    onMounted(() => window.addEventListener("beforeunload", warn));
    onBeforeUnmount(() => {
      window.removeEventListener("beforeunload", warn);
      void flush();
    });
  }

  return { state, savedAt, error, schedule, flush, busy };
}
