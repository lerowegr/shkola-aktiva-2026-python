import { describe, expect, it } from "vitest";

import { mskDate, mskDayKey, mskFormat, mskFromInput, mskInputValue, mskIsToday, mskTime } from "../shared/moscow";

describe("Москва в интерфейсе", () => {
  it("время и дата всегда по Москве, где бы ни был браузер", () => {
    const value = "2026-10-09T12:30:00.000Z";
    expect(mskTime(value)).toBe("15:30");
    expect(mskDate(value)).toBe("9 октября");
    expect(mskDayKey(value)).toBe("2026-10-09");
    expect(mskFormat(value, "d MMMM, HH:mm")).toBe("9 октября, 15:30");
    expect(mskFormat(value, "d MMMM")).toBe("9 октября");
  });

  it("полночь UTC — уже следующие сутки по Москве", () => {
    expect(mskDayKey("2026-10-09T22:30:00.000Z")).toBe("2026-10-10");
    expect(mskFormat("2026-10-09T22:30:00.000Z", "d MMMM")).toBe("10 октября");
  });

  it("datetime-local — московское стенное время", () => {
    expect(mskInputValue("2026-10-09T12:30:00.000Z")).toBe("2026-10-09T15:30");
    expect(mskFromInput("2026-10-15T23:59")).toBe("2026-10-15T20:59:00.000Z");
    expect(mskFromInput("мусор")).toBeNull();
  });

  it("сегодняшность считается по московскому дню", () => {
    expect(mskIsToday(new Date())).toBe(true);
    expect(mskIsToday("2000-01-01T00:00:00.000Z")).toBe(false);
  });
});
