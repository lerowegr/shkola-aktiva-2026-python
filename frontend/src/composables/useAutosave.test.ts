import { createApp, defineComponent, h } from "vue";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAutosave } from "./useAutosave";

type Autosave = ReturnType<typeof useAutosave>;

function withAutosave(delay = 10): { autosave: Autosave; unmount: () => void } {
  let autosave!: Autosave;
  const host = document.createElement("div");
  document.body.appendChild(host);
  const app = createApp(
    defineComponent({
      setup() {
        autosave = useAutosave(delay);
        return () => h("div");
      },
    }),
  );
  app.mount(host);
  return {
    autosave,
    unmount: () => {
      app.unmount();
      host.remove();
    },
  };
}

describe("useAutosave", () => {
  beforeEach(() => {
    vi.useFakeTimers();
  });
  afterEach(() => {
    vi.useRealTimers();
  });

  it("сохраняет поле после паузы и показывает saved", async () => {
    const { autosave, unmount } = withAutosave();
    const run = vi.fn(async () => ({ ok: true }));
    autosave.schedule("q1", run);
    expect(autosave.state.value).toBe("idle");
    await vi.advanceTimersByTimeAsync(10);
    expect(run).toHaveBeenCalledTimes(1);
    expect(autosave.state.value).toBe("saved");
    expect(autosave.savedAt.value).toBeInstanceOf(Date);
    unmount();
  });

  it("ошибка сохранения показывает сообщение и состояние error", async () => {
    const { autosave, unmount } = withAutosave();
    autosave.schedule("q1", async () => ({ ok: false, message: "Нельзя" }));
    await vi.advanceTimersByTimeAsync(10);
    expect(autosave.state.value).toBe("error");
    expect(autosave.error.value).toBe("Нельзя");
    unmount();
  });

  it("запросы одного поля идут строго по очереди и не перетирают свежий ответ", async () => {
    const { autosave, unmount } = withAutosave(10);
    let release!: () => void;
    const first = new Promise<void>((resolve) => (release = resolve));
    const order: string[] = [];
    const slow = vi.fn(async () => {
      order.push("slow-start");
      await first;
      order.push("slow-end");
      return { ok: true };
    });
    const fast = vi.fn(async () => {
      order.push("fast");
      return { ok: true };
    });

    autosave.schedule("q1", slow);
    await vi.advanceTimersByTimeAsync(10);
    expect(slow).toHaveBeenCalledTimes(1);
    autosave.schedule("q1", fast);
    await vi.advanceTimersByTimeAsync(10);
    expect(fast).not.toHaveBeenCalled();

    release();
    await vi.advanceTimersByTimeAsync(0);
    await autosave.flush();
    expect(order).toEqual(["slow-start", "slow-end", "fast"]);
    unmount();
  });

  it("flush сохраняет отложенное сразу и beforeunload предупреждает о несохранённом", async () => {
    const { autosave, unmount } = withAutosave(5000);
    const run = vi.fn(async () => ({ ok: true }));
    autosave.schedule("q1", run);
    const event = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(event);
    expect(event.defaultPrevented).toBe(true);
    await autosave.flush();
    expect(run).toHaveBeenCalledTimes(1);
    expect(autosave.state.value).toBe("saved");
    unmount();
  });

  it("при размонтировании сохраняет отложенное", async () => {
    const { autosave, unmount } = withAutosave(5000);
    const run = vi.fn(async () => ({ ok: true }));
    autosave.schedule("q1", run);
    unmount();
    await vi.advanceTimersByTimeAsync(0);
    expect(run).toHaveBeenCalledTimes(1);
  });
});
