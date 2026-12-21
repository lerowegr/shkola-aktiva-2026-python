import { afterEach, describe, expect, it, vi } from "vitest";

import { createAction } from "../shared/action";
import { useAutosave } from "../shared/autosave";

afterEach(() => {
  vi.unstubAllGlobals();
  vi.useRealTimers();
});

describe("useAction: защита от двойной отправки", () => {
  it("два одновременных submit шлют один запрос и возвращают один ответ", async () => {
    let release: (value: unknown) => void = () => undefined;
    const fetchMock = vi.fn(
      () =>
        new Promise((resolve) => {
          release = resolve;
        }),
    );
    vi.stubGlobal("fetch", fetchMock);
    const action = createAction<{ email: string; password: string }>("/api/auth/password-login");

    const first = action.submit({ email: "a", password: "b" });
    const second = action.submit({ email: "a", password: "b" });
    expect(action.pending.value).toBe(true);
    expect(fetchMock).toHaveBeenCalledTimes(1);
    expect(first).toBe(second);

    release({ ok: true, status: 200, json: async () => ({ ok: true, message: "Здравствуйте!" }) });
    const [a, b] = await Promise.all([first, second]);
    expect(a).toEqual({ ok: true, message: "Здравствуйте!" });
    expect(b).toEqual(a);
    expect(action.pending.value).toBe(false);
    expect(action.result.value).toEqual(a);
  });

  it("сетевая ошибка превращается в понятный отказ", async () => {
    vi.stubGlobal("fetch", vi.fn(() => Promise.reject(new TypeError("Failed to fetch"))));
    const action = createAction("/api/auth/logout");
    const result = await action.submit({});
    expect(result).toEqual({ ok: false, message: "Нет связи с сайтом. Проверьте интернет." });
  });

  it("403 и 500 читаются как JSON-ответ, а не бросаются", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async () => ({ ok: false, status: 403, json: async () => ({ ok: false, message: "Недостаточно прав" }) })),
    );
    const action = createAction("/api/cabinet/application/submit");
    const result = await action.submit({});
    expect(result).toEqual({ ok: false, message: "Недостаточно прав" });
  });
});

describe("useAutosave", () => {
  it("запросы одного поля идут строго по очереди: старый не затирает новый", async () => {
    vi.useFakeTimers();
    const autosave = useAutosave(100);
    const calls: number[] = [];
    let releaseFirst: (value: { ok: boolean }) => void = () => undefined;

    autosave.schedule("q1", () => {
      calls.push(1);
      return new Promise((resolve) => {
        releaseFirst = resolve;
      });
    });
    await vi.advanceTimersByTimeAsync(100);
    expect(calls).toEqual([1]);
    expect(autosave.state.value).toBe("saving");

    autosave.schedule("q1", async () => {
      calls.push(2);
      return { ok: true };
    });
    await vi.advanceTimersByTimeAsync(100);
    // Второй запрос ждёт завершения первого, а не обгоняет его.
    expect(calls).toEqual([1]);

    releaseFirst({ ok: true });
    await vi.runAllTimersAsync();
    await autosave.flush();
    expect(calls).toEqual([1, 2]);
    expect(autosave.state.value).toBe("saved");
    expect(autosave.error.value).toBeNull();
    expect(autosave.savedAt.value).toBeInstanceOf(Date);
  });

  it("flush дожидается отложенного до срабатывания таймера", async () => {
    vi.useFakeTimers();
    const autosave = useAutosave(500);
    const calls: string[] = [];
    autosave.schedule("p:lastName", async () => {
      calls.push("saved");
      return { ok: true };
    });
    await autosave.flush();
    expect(calls).toEqual(["saved"]);
    expect(autosave.state.value).toBe("saved");
  });

  it("отказ сервера показывает ошибку и не помечает сохранённым", async () => {
    vi.useFakeTimers();
    const autosave = useAutosave(50);
    autosave.schedule("q1", async () => ({ ok: false, message: "Приём анкет закрыт." }));
    await vi.advanceTimersByTimeAsync(50);
    await autosave.flush();
    expect(autosave.state.value).toBe("error");
    expect(autosave.error.value).toBe("Приём анкет закрыт.");
    expect(autosave.savedAt.value).toBeNull();
  });
});
