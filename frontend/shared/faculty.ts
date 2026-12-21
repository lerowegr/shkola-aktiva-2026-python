/** Фильтр по факультету в списках организатора (порт lib/profile/faculty.ts). */
export const FACULTIES = ["МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ"] as const;
export const NO_FACULTY = "none";
export type Faculty = (typeof FACULTIES)[number];
export type FacultyFilter = "" | typeof NO_FACULTY | Faculty;
export const FACULTY_OPTIONS: { value: FacultyFilter; label: string }[] = [
  { value: "", label: "Все факультеты" },
  ...FACULTIES.map((faculty) => ({ value: faculty, label: faculty })),
  { value: NO_FACULTY, label: "Не указан" },
];

export function parseFacultyFilter(raw: unknown): FacultyFilter {
  if (raw === NO_FACULTY) return NO_FACULTY;
  return (FACULTIES as readonly string[]).includes(raw as string) ? (raw as Faculty) : "";
}

export function facultyMatches(faculty: string | null | undefined, filter: FacultyFilter): boolean {
  if (!filter) return true;
  if (filter === NO_FACULTY) return !faculty;
  return faculty === filter;
}
