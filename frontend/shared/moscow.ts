/**
 * Московское время в браузере (порт app/utils/moscow.ts без date-fns).
 * Все сроки и слоты показываются по Москве, где бы ни был браузер.
 */
export const MSK_TIME_ZONE = "Europe/Moscow";

const MONTHS = [
  "января", "февраля", "марта", "апреля", "мая", "июня",
  "июля", "августа", "сентября", "октября", "ноября", "декабря",
];
const MONTHS_SHORT = ["янв.", "февр.", "мар.", "апр.", "мая", "июн.", "июл.", "авг.", "сент.", "окт.", "нояб.", "дек."];
const WEEKDAYS = ["воскресенье", "понедельник", "вторник", "среда", "четверг", "пятница", "суббота"];
const WEEKDAYS_SHORT = ["вс", "пн", "вт", "ср", "чт", "пт", "сб"];

function parts(value: Date | string): Record<string, string> {
  const date = value instanceof Date ? value : new Date(value);
  if (!Number.isFinite(date.getTime())) return {};
  const formatter = new Intl.DateTimeFormat("en-GB", {
    timeZone: MSK_TIME_ZONE,
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    weekday: "short",
    hour12: false,
  });
  const map: Record<string, string> = {};
  for (const part of formatter.formatToParts(date)) map[part.type] = part.value;
  const weekdayIndex = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"].indexOf(map.weekday);
  return {
    yyyy: map.year,
    MM: map.month,
    dd: map.day,
    HH: map.hour === "24" ? "00" : map.hour,
    mm: map.minute,
    ss: map.second,
    weekday: String(weekdayIndex),
  };
}

export function mskTime(value: Date | string): string {
  const p = parts(value);
  return p.HH ? `${p.HH}:${p.mm}` : "";
}

export function mskDay(value: Date | string): string {
  const p = parts(value);
  if (!p.dd) return "";
  return `${WEEKDAYS[Number(p.weekday)]}, ${Number(p.dd)} ${MONTHS[Number(p.MM) - 1]}`;
}

export function mskDate(value: Date | string): string {
  const p = parts(value);
  if (!p.dd) return "";
  return `${Number(p.dd)} ${MONTHS[Number(p.MM) - 1]}`;
}

/** Ключ дня по Москве — YYYY-MM-DD. */
export function mskDayKey(value: Date | string): string {
  const p = parts(value);
  return p.dd ? `${p.yyyy}-${p.MM}-${p.dd}` : "";
}

/** Шаблон в духе date-fns («d MMMM, HH:mm»), но всегда по Москве. */
export function mskFormat(value: Date | string, pattern: string): string {
  const p = parts(value);
  if (!p.dd) return "";
  const month = Number(p.MM);
  const day = Number(p.dd);
  const weekday = Number(p.weekday);
  const tokens: Record<string, string> = {
    yyyy: p.yyyy,
    yy: p.yyyy.slice(-2),
    MMMM: MONTHS[month - 1]!,
    MMM: MONTHS_SHORT[month - 1]!,
    MM: p.MM,
    M: String(month),
    EEEE: WEEKDAYS[weekday]!,
    EEE: WEEKDAYS_SHORT[weekday]!,
    dd: p.dd,
    d: String(day),
    HH: p.HH,
    mm: p.mm,
    ss: p.ss,
  };
  return pattern.replace(/'([^']*)'/g, "$1").replace(/yyyy|yy|MMMM|MMM|MM|M|EEEE|EEE|dd|d|HH|mm|ss/g, (token) => tokens[token] ?? token);
}

export function mskIsToday(value: Date | string, now: Date = new Date()): boolean {
  return mskDayKey(value) === mskDayKey(now);
}

/** Значение для <input type="datetime-local">: московное стенное время. */
export function mskInputValue(value: string | null): string {
  if (!value) return "";
  return mskFormat(value, "yyyy-MM-dd'T'HH:mm");
}

/** «2026-10-15T23:59» из поля — это 23:59 по Москве; вернуть ISO UTC. */
export function mskFromInput(value: string): string | null {
  const match = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})/.exec(value);
  if (!match) return null;
  const [, year, month, day, hour, minute] = match.map(Number) as [number, number, number, number, number, number];
  return new Date(Date.UTC(year, month - 1, day, hour - 3, minute)).toISOString();
}
