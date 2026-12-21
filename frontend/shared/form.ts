/** Правила ответов анкеты для предпросмотра и валидации на клиенте. */
export type AnswerValue = string | string[];

export function isEmptyAnswer(value: unknown): boolean {
  if (Array.isArray(value)) return value.length === 0;
  if (typeof value === "string") return value.trim() === "";
  return true;
}

export function normalizeUrl(raw: string): string | null {
  const value = raw.trim();
  if (!value) return null;
  const withScheme = /^[a-z][a-z0-9+.-]*:/i.test(value) ? value : `https://${value}`;
  try {
    const url = new URL(withScheme);
    if (url.protocol !== "http:" && url.protocol !== "https:") return null;
    if (!url.hostname.includes(".")) return null;
    return url.toString();
  } catch {
    return null;
  }
}

export interface QuestionShape {
  id: string;
  label: string;
  type: string;
  required: boolean;
  options: readonly string[];
  maxLength: number | null;
  minLength?: number | null;
  format?: string | null;
}

export interface ProfileShape {
  lastName?: string | null;
  firstName?: string | null;
  studentId?: string | null;
}

export interface SubmitProblem {
  field: string;
  message: string;
}

export function submitProblems(
  questions: readonly QuestionShape[],
  answers: Readonly<Record<string, unknown>>,
  profile: ProfileShape,
): SubmitProblem[] {
  const problems: SubmitProblem[] = [];
  if (isEmptyAnswer(profile.lastName)) problems.push({ field: "lastName", message: "Укажите фамилию." });
  if (isEmptyAnswer(profile.firstName)) problems.push({ field: "firstName", message: "Укажите имя." });
  if (isEmptyAnswer(profile.studentId)) problems.push({ field: "studentId", message: "Укажите номер студенческого билета." });

  for (const question of questions) {
    const value = answers[question.id];
    if (isEmptyAnswer(value)) {
      if (question.required) problems.push({ field: question.id, message: `Ответьте на вопрос «${question.label}».` });
      continue;
    }
    if (question.type === "URL" && typeof value === "string" && !normalizeUrl(value)) {
      problems.push({ field: question.id, message: `В вопросе «${question.label}» нужна ссылка, например vk.ru/id123.` });
    }
  }
  return problems;
}
