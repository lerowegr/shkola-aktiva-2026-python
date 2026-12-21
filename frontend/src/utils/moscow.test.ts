import { describe, expect, it } from "vitest";

import { mskDate, mskDayKey, mskFormat, mskFromInput, mskInputValue, mskTime } from "./moscow";

describe("московское время", () => {
  it("форматирует моменты по Москве независимо от пояса браузера", () => {
    const value = "2026-10-15T20:59:00Z"; // 23:59 МСК
    expect(mskTime(value)).toBe("23:59");
    expect(mskDate(value)).toBe("15 октября");
    expect(mskFormat(value, "d MMMM")).toBe("15 октября");
    expect(mskInputValue(value)).toBe("2026-10-15T23:59");
    expect(mskDate("2026-10-15T21:30:00Z")).toBe("16 октября");
  });

  it("ключ дня по Москве: 23:30 UTC — уже следующие сутки", () => {
    expect(mskDayKey("2026-10-15T23:30:00Z")).toBe("2026-10-16");
    expect(mskDayKey("2026-10-15T20:59:00Z")).toBe("2026-10-15");
  });

  it("поле datetime-local — московское стенное время", () => {
    expect(mskFromInput("2026-10-15T23:59")).toBe("2026-10-15T20:59:00.000Z");
    expect(mskFromInput("2026-10-15T00:00")).toBe("2026-10-14T21:00:00.000Z");
    expect(mskFromInput("мусор")).toBeNull();
    expect(mskInputValue(null)).toBe("");
  });
});
