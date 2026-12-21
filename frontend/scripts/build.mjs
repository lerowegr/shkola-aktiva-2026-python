import { copyFile, mkdir, readFile, readdir, rm, stat } from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

import { build as esbuild } from "esbuild";
import { build as viteBuild } from "vite";
import { injectManifest } from "workbox-build";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const dist = path.resolve(root, "..", ".frontend-dist");

/**
 * Сборка клиента:
 *  1) Vite собирает входы landing/test/shared/pwa/telegram в .frontend-dist;
 *  2) манифест PWA кладётся в корень раздачи;
 *  3) sw.ts бандлится esbuild'ом, затем workbox injectManifest вписывает
 *     опись только публичных файлов (без HTML, страниц и API, без трёх и GSAP,
 *     которые больше лимита 300 КБ / вынесены в динамические чанки);
 *  4) сборка падает, если manifest.json или sw.js неполные/содержат лишнее.
 */
await viteBuild({ root, configFile: path.join(root, "vite.config.ts") });

await mkdir(dist, { recursive: true });
await copyFile(path.join(root, "pwa", "manifest.webmanifest"), path.join(dist, "manifest.webmanifest"));

const swSrc = path.join(dist, ".sw-src.js");
const swDest = path.join(dist, "sw.js");
await esbuild({
  entryPoints: [path.join(root, "src", "sw", "sw.ts")],
  bundle: true,
  format: "iife",
  target: ["es2020"],
  minify: true,
  outfile: swSrc,
  logLevel: "warning",
});

await injectManifest({
  swSrc,
  swDest,
  globDirectory: dist,
  globPatterns: ["**/*.{js,css,svg,png,ico,woff2}", "offline.html"],
  globIgnores: ["sw.js", ".sw-src.js", "assets/three-*.js", "assets/gsap-*.js", "**/*.map"],
  maximumFileSizeToCacheInBytes: 300 * 1024,
});
await rm(swSrc, { force: true });

// --- Проверки результата -------------------------------------------------
const manifestPath = path.join(dist, ".vite", "manifest.json");
const viteManifest = JSON.parse(await readFile(manifestPath, "utf8"));
for (const entry of ["landing", "test", "shared", "pwa", "telegram"]) {
  const found = Object.keys(viteManifest).some((key) => key === `src/entries/${entry}.ts` || key === entry);
  if (!found) throw new Error(`В manifest.json нет входа ${entry}`);
}

const sw = await readFile(swDest, "utf8");
if (!sw.includes("offline.html")) throw new Error("sw.js не содержит offline.html в precache");
if (!sw.includes("SKIP_WAITING")) throw new Error("sw.js не обрабатывает SKIP_WAITING");
if (/\bthree-[A-Za-z0-9_-]+\.js/.test(sw) || sw.includes("/assets/three")) {
  throw new Error("three.js-чанк попал в precache service worker");
}
if (/\bgsap-[A-Za-z0-9_-]+\.js/.test(sw) || sw.includes("/assets/gsap")) {
  throw new Error("GSAP-чанк попал в precache service worker");
}
if (sw.includes("/api/")) throw new Error("В sw.js попали приватные API-пути");
if (sw.includes("__WB_MANIFEST")) throw new Error("В sw.js осталась неразвёрнутая опись __WB_MANIFEST");
const precacheUrls = [...sw.matchAll(/\{"revision":[^}]*"url":"([^"]+)"/g)].map((match) => match[1]);
if (precacheUrls.length === 0) throw new Error("В sw.js пустая опись precache");
for (const url of precacheUrls) {
  if (url.endsWith(".html") && url !== "offline.html") throw new Error(`В precache попал HTML: ${url}`);
  if (url.includes("/api/") || url.startsWith("_nuxt/")) throw new Error(`В precache попал приватный путь: ${url}`);
}
console.log(`Precache: ${precacheUrls.length} файлов`);

const assets = await readdir(path.join(dist, "assets"));
const threeChunk = assets.find((name) => name.startsWith("three-") && name.endsWith(".js"));
if (!threeChunk) throw new Error("Не найден отдельный three.js-чанк");
const threeStat = await stat(path.join(dist, "assets", threeChunk));
if (threeStat.size <= 300 * 1024) {
  console.warn(`three.js-чанк меньше 300 КБ (${threeStat.size} Б), всё равно исключён из precache`);
}
console.log(`Сборка готова: ${dist}; three=${threeStat.size} Б; sw=${(await stat(swDest)).size} Б`);
