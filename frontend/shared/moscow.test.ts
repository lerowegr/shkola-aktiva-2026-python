import test from "node:test";
import assert from "node:assert/strict";

import { mskDayKey, mskFormat, mskFromInput, mskInputValue, mskTime } from "./moscow.ts";

test("mskFormat и mskTime показывают московское время независимо от UTC", () => {
  assert.equal(mskTime("2026-11-02T05:30:00.000Z"), "08:30");
  assert.equal(mskFormat("2026-11-02T05:30:00.000Z", "d MMMM, HH:mm"), "2 ноября, 08:30");
  assert.equal(mskFormat("2026-11-02T05:30:00.000Z", "EEEE, d MMMM"), "понедельник, 2 ноября");
});

test("mskDayKey: 23:30 UTC — уже следующий день по Москве", () => {
  assert.equal(mskDayKey("2026-10-05T23:30:00.000Z"), "2026-10-06");
  assert.equal(mskDayKey("2026-10-05T20:59:00.000Z"), "2026-10-05");
});

test("mskFromInput: 23:59 по Москве → 20:59 UTC", () => {
  assert.equal(mskFromInput("2026-10-15T23:59"), "2026-10-15T20:59:00.000Z");
  assert.equal(mskFromInput("2026-10-15T08:30"), "2026-10-15T05:30:00.000Z");
  assert.equal(mskFromInput("not-a-date"), null);
});

test("mskInputValue: обратное поле datetime-local", () => {
  assert.equal(mskInputValue("2026-10-15T20:59:00.000Z"), "2026-10-15T23:59");
  assert.equal(mskInputValue(null), "");
});
