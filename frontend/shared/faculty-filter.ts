import { computed, ref } from "vue";

import { parseFacultyFilter, type FacultyFilter } from "./lib/profile/faculty";

/** Фильтр факультета в query `?faculty=` (для страниц организатора и общих). */
export function useFacultyFilter(initial: string | null = null) {
  const current = ref<FacultyFilter>(parseFacultyFilter(initial));

  function set(value: FacultyFilter): void {
    current.value = value;
    if (typeof window === "undefined") return;
    const url = new URL(window.location.href);
    if (value) url.searchParams.set("faculty", value);
    else url.searchParams.delete("faculty");
    window.history.replaceState(window.history.state, "", `${url.pathname}${url.search}${url.hash}`);
  }

  return computed<FacultyFilter>({
    get: () => current.value,
    set,
  });
}
