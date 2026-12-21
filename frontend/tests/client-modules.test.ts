// @vitest-environment node
import { describe, expect, it } from "vitest";

const modules = import.meta.glob(
  ["../shared/**/*.{ts,vue}", "../islands/**/*.{ts,vue}", "../games/**/*.{ts,vue}", "../entries/**/*.{ts,vue}"],
  { query: "?raw", import: "default", eager: true },
) as Record<string, string>;

describe("клиентские модули не тянут сервер", () => {
  it("нет импортов серверных модулей, Nuxt и Prisma", () => {
    const forbidden = [
      /~~\/lib\/db/,
      /from\s+["']~~\//,
      /from\s+["']~\/composables/,
      /@prisma\//,
      /from\s+["']node:|import\(["']node:/,
      /from\s+["']\.\.\/\.\.\/app\//,
    ];
    const offenders: string[] = [];
    for (const [file, text] of Object.entries(modules)) {
      if (file.endsWith(".test.ts")) continue;
      for (const pattern of forbidden) {
        if (pattern.test(text)) offenders.push(`${file}: ${pattern}`);
      }
    }
    expect(offenders).toEqual([]);
  });
});
