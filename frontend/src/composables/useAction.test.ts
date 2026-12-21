import { afterEach, describe, expect, it, vi } from "vitest";

import { useAction } from "./useAction";

function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } });
}

describe("useAction", () => {
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("отправляет JSON и возвращает ответ сервера, включая 403/500", async () => {
    const fetchMock = vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(jsonResponse({ ok: false, message: "Нельзя" }, 403));
    const action = useAction<{ a: number }>("/api/test");

    const result = await action.submit({ a: 1 });
    expect(result).toEqual({ ok: false, message: "Нельзя" });
    expect(action.result.value).toEqual({ ok: false, message: "Нельзя" });
    expect(action.pending.value).toBe(false);

    const [url, init] = fetchMock.mock.calls[0]!;
    expect(url).toBe("/api/test");
    expect(init?.method).toBe("POST");
    expect(init?.body).toBe(JSON.stringify({ a: 1 }));
  });

  it("сетевую ошибку превращает в понятное сообщение", async () => {
    vi.spyOn(globalThis, "fetch").mockRejectedValueOnce(new TypeError("Failed to fetch"));
    const action = useAction("/api/test");

    const result = await action.submit({});
    expect(result).toEqual({ ok: false, message: "Нет связи с сайтом. Проверьте интернет." });
    expect(action.pending.value).toBe(false);
  });

  it("битый JSON не роняет форму", async () => {
    vi.spyOn(globalThis, "fetch").mockResolvedValueOnce(new Response("<html>oops</html>", { status: 500 }));
    const action = useAction("/api/test");
    const result = await action.submit({});
    expect(result.ok).toBe(false);
    expect(result.message).toBeTruthy();
  });
});
