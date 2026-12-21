import test from "node:test";
import assert from "node:assert/strict";

import {
  clamp,
  columnPath,
  formatCount,
  formatDelta,
  formatScore,
  linePath,
  niceScale,
  percentOf,
  plural,
  shortDay,
  valueAt,
  xTicks,
} from "./chart.ts";

test("niceScale: круглые деления 0..20", () => {
  assert.deepEqual(niceScale(20), { max: 20, ticks: [0, 5, 10, 15, 20] });
  assert.deepEqual(niceScale(7), { max: 8, ticks: [0, 2, 4, 6, 8] });
  assert.deepEqual(niceScale(1), { max: 1, ticks: [0, 1] });
});

test("niceScale: нулевой и отрицательный максимум дают ось 0..1", () => {
  assert.deepEqual(niceScale(0), { max: 1, ticks: [0, 1] });
  assert.deepEqual(niceScale(-5), { max: 1, ticks: [0, 1] });
});

test("niceScale: счётчики целые, шаг не меньше 1", () => {
  const scale = niceScale(3);
  assert.equal(scale.max, 3);
  assert.deepEqual(scale.ticks, [0, 1, 2, 3]);
  assert.ok(scale.ticks.every(Number.isInteger));
});

test("форматирование чисел и долей по-русски", () => {
  assert.match(formatCount(1234), /1\s234/);
  assert.equal(formatScore(4.25), "4,3");
  assert.equal(formatDelta(1.2), "+1,2");
  assert.equal(formatDelta(-0.4), "−0,4");
  assert.equal(formatDelta(0), "0");
  assert.equal(percentOf(1, 4), "25%");
  assert.equal(percentOf(1, 0), "—");
});

test("columnPath: скруглена только вершина", () => {
  assert.equal(columnPath(10, 20, 12, 60), "M10 80V24Q10 20 14 20H18Q22 20 22 24V80Z");
  assert.equal(columnPath(0, 0, 4, 10, 6), "M0 10V2Q0 0 2 0H2Q4 0 4 2V10Z");
});

test("plural: русские формы", () => {
  const forms: [string, string, string] = ["работа", "работы", "работ"];
  assert.equal(plural(1, forms), "работа");
  assert.equal(plural(3, forms), "работы");
  assert.equal(plural(5, forms), "работ");
  assert.equal(plural(11, forms), "работ");
  assert.equal(plural(21, forms), "работа");
});

test("shortDay: московский день без сдвига", () => {
  assert.equal(shortDay("2026-10-05"), "5 окт.");
});

test("linePath: разрывы на пропусках не соединяются линией", () => {
  const path = linePath([1, 2, null, 4], (i) => i * 10, (v) => 100 - v * 10);
  assert.equal(path, "M0.0 90.0L10.0 80.0M30.0 60.0");
  assert.equal(linePath([null, undefined, Number.NaN], (i) => i, (v) => v), "");
  assert.equal(valueAt([null, 3], 0), 0);
  assert.equal(valueAt([null, 3], 1), 3);
});

test("clamp и подписи оси X", () => {
  assert.equal(clamp(5, 0, 3), 3);
  assert.deepEqual(xTicks(5, 400, 64), [0, 1, 2, 3, 4]);
  assert.deepEqual(xTicks(0, 400), []);
  assert.deepEqual(xTicks(1, 400), [0]);
});
