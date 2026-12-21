import { describe, expect, it } from "vitest";

import {
  CATCH_SECONDS,
  clock,
  describeResult,
  GAMES,
  implausible,
  isBetter,
  MERGE_SECONDS,
  RATED_GAMES,
  SNAKE_SECONDS,
  TETRIS_SECONDS,
} from "./rules";

describe("константы времени игр", () => {
  it("совпадают с правилами партий", () => {
    expect(CATCH_SECONDS).toBe(45);
    expect(TETRIS_SECONDS).toBe(120);
    expect(SNAKE_SECONDS).toBe(90);
    expect(MERGE_SECONDS).toBe(300);
  });

  it("тест про ША не входит в рейтинговые игры", () => {
    expect(RATED_GAMES).not.toContain("QUIZ");
    expect(GAMES.QUIZ.slug).toBe("quiz");
  });
});

describe("implausible", () => {
  it("правдоподобный результат «Лови» пропускает", () => {
    expect(implausible({ game: "CATCH", score: 10, durationMs: CATCH_SECONDS * 1000 })).toBeNull();
  });

  it("слишком большой счёт или время — отказ с русским текстом", () => {
    expect(implausible({ game: "CATCH", score: 999, durationMs: 45_000 })).toMatch(/не мог/);
    expect(implausible({ game: "TETRIS", score: 100, durationMs: 999 })).toMatch(/не мог/);
  });

  it("для «Пятнашек» счёт равен времени, ходы обязательны", () => {
    expect(implausible({ game: "SLIDE", score: 10_000, moves: 20, durationMs: 10_000 })).toBeNull();
    expect(implausible({ game: "SLIDE", score: 9_000, moves: 20, durationMs: 10_000 })).toMatch(/не мог/);
    expect(implausible({ game: "SLIDE", score: 10_000, moves: null, durationMs: 10_000 })).toMatch(/не мог/);
  });
});

describe("isBetter и describeResult", () => {
  it("меньше ходов лучше для «Памяти», больше очков — для «Ловли»", () => {
    expect(isBetter("MEMORY", { score: 10, durationMs: 20_000 }, { score: 11, durationMs: 10_000 })).toBe(true);
    expect(isBetter("CATCH", { score: 10, durationMs: 45_000 }, { score: 9, durationMs: 45_000 })).toBe(true);
    expect(isBetter("CATCH", { score: 10, durationMs: 44_000 }, { score: 10, durationMs: 45_000 })).toBe(true);
    expect(isBetter("CATCH", { score: 10, durationMs: 45_000 }, { score: 10, durationMs: 44_000 })).toBe(false);
  });

  it("человеческие подписи результатов", () => {
    expect(clock(65_000)).toBe("1:05");
    expect(describeResult("MEMORY", { score: 12, moves: null, durationMs: 41_000 })).toBe("12 ходов, 0:41");
    expect(describeResult("SLIDE", { score: 41_000, moves: 24, durationMs: 41_000 })).toBe("0:41, 24 хода");
    expect(describeResult("SNAKE", { score: 3, moves: null, durationMs: 10_000 })).toBe("3 звёздочки");
    expect(describeResult("CATCH", { score: 57, moves: null, durationMs: 45_000 })).toBe("57 очков");
    expect(describeResult("TETRIS", { score: 1, moves: null, durationMs: 10_000 })).toBe("1 очко");
  });
});
