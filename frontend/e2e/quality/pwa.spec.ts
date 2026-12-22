import http from "node:http";
import type { AddressInfo } from "node:net";

import { expect, test } from "@playwright/test";

const baseURL = process.env.E2E_BASE_URL ?? "http://localhost:8000";

test.describe("PWA: service worker, офлайн, обновление и сессии", () => {
  test("precache содержит только публичные файлы, офлайн отдаёт /offline.html", async ({ page, context }) => {
    await page.goto("/login");
    await page.evaluate(async () => {
      await navigator.serviceWorker.ready;
    });
    await page.reload();
    await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller)), { timeout: 10_000 }).toBe(
      true,
    );
    const entries = await page.evaluate(async () => {
      const names = await caches.keys();
      const urls: string[] = [];
      for (const name of names) {
        const cache = await caches.open(name);
        for (const request of await cache.keys()) urls.push(new URL(request.url).pathname);
      }
      return urls;
    });
    expect(entries.length).toBeGreaterThan(50);
    expect(entries).toContain("/offline.html");
    expect(entries.filter((url) => url.endsWith(".html"))).toEqual(["/offline.html"]);
    expect(entries.filter((url) => url.startsWith("/api/"))).toEqual([]);
    expect(entries.filter((url) => /three-|gsap-/.test(url))).toEqual([]);

    await context.setOffline(true);
    try {
      const response = await page.goto("/cabinet", { waitUntil: "domcontentloaded", timeout: 15_000 });
      expect(response?.status()).toBe(200);
      await expect(page.getByText("Нет связи")).toBeVisible();
      await expect(page.getByRole("button", { name: "Попробовать ещё раз" })).toBeVisible();
    } finally {
      await context.setOffline(false);
    }
  });

  test("обновление service worker: бар «Доступно обновление», SKIP_WAITING и перезагрузка", async ({
    browser,
  }) => {
    const swSource = (version: number, skipOnInstall: boolean) => `
      const VERSION = ${version};
      self.addEventListener("install", () => {
        ${skipOnInstall ? "self.skipWaiting();" : ""}
      });
      self.addEventListener("activate", (event) => {
        event.waitUntil(self.clients.claim());
      });
      self.addEventListener("message", (event) => {
        const type = event.data && typeof event.data === "object" ? event.data.type : event.data;
        if (type === "SKIP_WAITING") self.skipWaiting();
        if (type === "VERSION" && event.ports[0]) event.ports[0].postMessage(VERSION);
      });
    `;
    let version = 1;
    // Локальный reverse-proxy: отдаёт приложению версионированный /sw.js,
    // чтобы проверить реальное обновление service worker без правок сборки.
    const server = http.createServer((request, response) => {
      if (request.url === "/sw.js") {
        response.writeHead(200, {
          "content-type": "application/javascript; charset=utf-8",
          "cache-control": "no-cache",
        });
        response.end(swSource(version, version === 1));
        return;
      }
      const target = `${baseURL}${request.url ?? "/"}`;
      fetch(target, { method: request.method ?? "GET", headers: { accept: request.headers.accept ?? "*/*" } })
        .then(async (upstream) => {
          const body = Buffer.from(await upstream.arrayBuffer());
          const headers: Record<string, string> = {};
          for (const [key, value] of upstream.headers.entries()) {
            if (["content-encoding", "content-length", "transfer-encoding", "connection"].includes(key)) continue;
            headers[key] = value;
          }
          response.writeHead(upstream.status, headers);
          response.end(body);
        })
        .catch(() => {
          response.writeHead(502);
          response.end("proxy error");
        });
    });
    await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
    const port = (server.address() as AddressInfo).port;
    const proxyBase = `http://127.0.0.1:${port}`;
    const context = await browser.newContext({ baseURL: proxyBase });
    try {
      const page = await context.newPage();
      await page.goto(`${proxyBase}/login`);
      await page.evaluate(async () => {
        await navigator.serviceWorker.ready;
      });
      await page.reload();
      await expect.poll(() => page.evaluate(() => Boolean(navigator.serviceWorker.controller))).toBe(true);
      const controllerVersion = () =>
        page.evaluate(
          () =>
            new Promise<number>((resolve) => {
              if (!navigator.serviceWorker.controller) {
                resolve(-1);
                return;
              }
              const channel = new MessageChannel();
              const timer = setTimeout(() => resolve(-2), 1500);
              channel.port1.onmessage = (event) => {
                clearTimeout(timer);
                resolve(Number(event.data));
              };
              navigator.serviceWorker.controller.postMessage({ type: "VERSION" }, [channel.port2]);
            }),
        );
      expect(await controllerVersion()).toBe(1);

      version = 2;
      await page.evaluate(async () => {
        const registration = await navigator.serviceWorker.getRegistration();
        await registration?.update();
      });
      await expect(page.getByRole("status", { name: "Доступно обновление" })).toBeVisible({ timeout: 10_000 });
      await page.getByRole("button", { name: "Обновить" }).click();
      await expect
        .poll(
          async () => {
            try {
              return await controllerVersion();
            } catch {
              return -1;
            }
          },
          { timeout: 10_000 },
        )
        .toBe(2);
    } finally {
      await context.close();
      await new Promise<void>((resolve) => server.close(() => resolve()));
    }
  });

  test("старые cookie и чужие/просроченные сессии не ломают страницы", async ({ page, context, request }) => {
    const login = await request.post("/api/auth/password-login", {
      data: { email: "anya@demo.local", password: process.env.E2E_PASSWORD ?? "Candidate-password-123" },
    });
    expect(login.status()).toBe(200);
    expect((await login.json()).ok).toBe(true);
    const rawCookies = login.headers()["set-cookie"] ?? "";
    const match = rawCookies.match(/sha_session=([^;]+)/);
    expect(match?.[1], "cookie sha_session выдана").toBeTruthy();
    const token = match![1]!;
    expect(rawCookies).toContain("HttpOnly");
    expect(rawCookies).toContain("Path=/");
    expect(rawCookies.toLowerCase()).toContain("samesite=lax");

    // Старое имя защищённой cookie тоже принимается сервером (переходный период https).
    const session = await request.get("/api/session", {
      headers: { Cookie: `__Secure-sha_session=${token}` },
    });
    expect(session.status()).toBe(200);
    expect((await session.json()).user.email).toBe("anya@demo.local");

    // Просроченная/поддельная старая cookie ведёт на вход, а не на 500.
    await context.addCookies([
      { name: "sha_session", value: "expired-old-session", url: baseURL },
    ]);
    await page.goto("/cabinet");
    await expect(page).toHaveURL(/\/login\?from=%2Fcabinet/);
    await expect(page.getByRole("heading", { name: "Вход" })).toBeVisible();
  });
});
