import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";

const root = fileURLToPath(new URL("..", import.meta.url));
const clientDirs = ["shared", "islands", "games", "entries"];

function filesIn(dir: string): string[] {
  const result: string[] = [];
  for (const entry of readdirSync(dir)) {
    const full = join(dir, entry);
    if (statSync(full).isDirectory()) result.push(...filesIn(full));
    else if (/\.(ts|vue)$/.test(entry) && !entry.endsWith(".test.ts")) result.push(full);
  }
  return result;
}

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
    for (const dir of clientDirs) {
      for (const file of filesIn(join(root, dir))) {
        const text = readFileSync(file, "utf8");
        for (const pattern of forbidden) {
          if (pattern.test(text)) offenders.push(`${relative(root, file)}: ${pattern}`);
        }
      }
    }
    expect(offenders).toEqual([]);
  });
});
