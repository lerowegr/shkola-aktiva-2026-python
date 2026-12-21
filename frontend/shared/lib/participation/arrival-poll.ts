import { z } from "zod";

export const ARRIVAL_INVITATION = {
  title: "Привет!",
  body: [
    "До Школы Актива осталось меньше суток, нам нужно финальное понимание о твоем пребывание в стенах Лесного Озера.",
    "Подтверди участие в проекте кнопкой ниже 👇",
    "Если твои планы не поменялись, то мы ждем тебя с 6:30 до 7:10 на Ленинградском проспекте 49/2 (м. Аэропорт)",
  ].join("\n\n"),
};

export const DEFAULT_ARRIVAL_OPTIONS = ["Буду", "поменялись планы"] as const;
export const MAX_ARRIVAL_OPTIONS = 20;
export const MAX_ARRIVAL_OPTION_LENGTH = 120;
export const arrivalOptionsSchema = z.array(z.string().trim().min(1, "Впиши текст каждого варианта.").max(MAX_ARRIVAL_OPTION_LENGTH))
  .min(2, "Добавь хотя бы два варианта ответа.")
  .max(MAX_ARRIVAL_OPTIONS, "В опросе может быть до 20 вариантов.")
  .refine((options) => new Set(options.map((option) => option.toLowerCase())).size === options.length, "Варианты ответа должны различаться.");

export function arrivalPollPath(notificationId: string): string {
  return `/cabinet/arrival/${encodeURIComponent(notificationId)}`;
}

export function savedArrivalOptions(options: string[]): readonly string[] {
  return options.length ? options : DEFAULT_ARRIVAL_OPTIONS;
}

export function savedArrivalChoice(row: { arrivalChoice: number | null; arrivalAnswer: boolean | null }): number | null {
  if (row.arrivalChoice !== null) return row.arrivalChoice;
  if (row.arrivalAnswer === null) return null;
  return row.arrivalAnswer ? 0 : 1;
}

const ARRIVAL_KEY = "sha-arrival:";

export function arrivalPollKeyPrefix(seasonId: string): string {
  return `${ARRIVAL_KEY}${seasonId}:`;
}

export function isArrivalPollKey(key: string | null): boolean {
  return key?.startsWith(ARRIVAL_KEY) ?? false;
}
