/** Итог и статус оценки (порт lib/applications/review.ts, чистый модуль). */
export type ReviewStatus = "new" | "progress" | "done";

export interface ReviewSummary {
  total: number | null;
  max: number;
  status: ReviewStatus;
}

export function reviewSummary(
  criteria: readonly { id: string; maxScore: number }[],
  scores: readonly { criterionId: string; score: number }[],
): ReviewSummary {
  const max = criteria.reduce((sum, criterion) => sum + criterion.maxScore, 0);
  const known = new Set(criteria.map((criterion) => criterion.id));
  const counted = scores.filter((score) => known.has(score.criterionId));
  if (counted.length === 0) return { total: null, max, status: "new" };
  const total = counted.reduce((sum, score) => sum + score.score, 0);
  const done = criteria.every((criterion) => counted.some((score) => score.criterionId === criterion.id));
  return { total, max, status: done ? "done" : "progress" };
}

export function allowedScores(criterion: {
  maxScore: number;
  levels?: readonly { score: number; text?: string }[] | null;
}): number[] {
  const described = [...new Set((criterion.levels ?? []).filter((level) => level.text?.trim() !== "").map((level) => level.score))]
    .filter((score) => Number.isInteger(score) && score >= 0 && score <= criterion.maxScore)
    .sort((a, b) => a - b);
  return described.length ? described : Array.from({ length: criterion.maxScore + 1 }, (_, score) => score);
}

export function validScore(
  criterion: { maxScore: number; levels?: readonly { score: number; text?: string }[] | null },
  score: number,
): boolean {
  return allowedScores(criterion).includes(score);
}
