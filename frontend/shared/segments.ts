/** Сегменты рассылок и константы анкеты участия (клиентские копии). */
export const SEGMENTS = {
  candidates: "Все кандидаты",
  drafts: "Начали анкету, но не отправили",
  submitted: "Отправили анкету",
  homework_submitted: "Сдали домашнее задание",
  in_assessment: "Придут на центр оценки (ответили «буду» или «резервный день»)",
  no_assessment: "Отправили анкету, но не ответили на приглашение на ЦО",
  not_booked: "Отправили анкету, но не записались на собеседование",
  booked: "Записаны на собеседование",
  sha_arrival: "Прошли на ША — подтвердить приезд",
  sha_message: "Прошли на ША — отправить сообщение",
  sha_test: "Прошли на ША — отправить тест",
  sha_participation: "Прошли на ША — отправить анкету участника",
  accepted: "Прошли отбор (итоги опубликованы)",
  rejected: "Не прошли отбор",
  staff: "Организаторы",
} as const;

export type Segment = keyof typeof SEGMENTS;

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

export function isArrivalOptionsValid(options: readonly string[]): boolean {
  return (
    options.length >= 2 &&
    options.length <= MAX_ARRIVAL_OPTIONS &&
    options.every((option) => option.trim().length > 0 && option.trim().length <= MAX_ARRIVAL_OPTION_LENGTH) &&
    new Set(options.map((option) => option.trim().toLowerCase())).size === options.length
  );
}
