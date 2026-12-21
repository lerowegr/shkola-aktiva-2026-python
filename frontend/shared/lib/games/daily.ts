/** Чистая часть lib/games/daily.ts: вид задания дня, сид и серия (без БД). */

export type DailyKind = "MEMORY" | "PIXEL" | "QUIZ";

const ROTATION: DailyKind[] = ["MEMORY", "PIXEL", "QUIZ"];

export function mskDate(now = new Date()): string {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Moscow" }).format(now);
}

export function mskHour(now = new Date()): number {
  return Number(
    new Intl.DateTimeFormat("ru-RU", { hour: "2-digit", hour12: false, timeZone: "Europe/Moscow" }).format(now),
  );
}

export function seedFromDate(date: string): number {
  let hash = 2166136261;
  for (const char of date) {
    hash ^= char.charCodeAt(0);
    hash = Math.imul(hash, 16777619);
  }
  return hash >>> 0;
}

export function dailyKind(date: string): DailyKind {
  const days = Math.floor(new Date(`${date}T00:00:00Z`).getTime() / 86_400_000);
  return ROTATION[((days % ROTATION.length) + ROTATION.length) % ROTATION.length]!;
}

export function addDays(date: string, days: number): string {
  const time = new Date(`${date}T00:00:00Z`).getTime() + days * 86_400_000;
  return new Date(time).toISOString().slice(0, 10);
}

export function streakOf(dates: string[], today: string): { current: number; best: number } {
  const solved = new Set(dates);
  let best = 0;
  let run = 0;
  const sorted = [...solved].sort();
  let previous = "";
  for (const date of sorted) {
    run = previous && addDays(previous, 1) === date ? run + 1 : 1;
    best = Math.max(best, run);
    previous = date;
  }
  let current = 0;
  let cursor = solved.has(today) ? today : addDays(today, -1);
  while (solved.has(cursor)) {
    current++;
    cursor = addDays(cursor, -1);
  }
  return { current, best };
}
