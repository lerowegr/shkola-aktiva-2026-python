import { computed, ref } from "vue";

import { parseFacultyFilter, type FacultyFilter } from "@/shared/profile/faculty";

/**
 * Выбранный факультет — в адресе страницы (?faculty=МЭО): фильтр
 * переживает обновление, а ссылкой с ним можно поделиться.
 *
 * В Nuxt-исходнике это был useRoute/useRouter; в островах без роутера
 * читаем и пишем query через History API и слушаем popstate.
 */
export function useFacultyFilter() {
  const current = ref<FacultyFilter>(
    typeof window === "undefined" ? "" : parseFacultyFilter(new URLSearchParams(window.location.search).get("faculty")),
  );

  if (typeof window !== "undefined") {
    const sync = () => {
      current.value = parseFacultyFilter(new URLSearchParams(window.location.search).get("faculty"));
    };
    window.addEventListener("popstate", sync);
  }

  return computed<FacultyFilter>({
    get: () => current.value,
    set: (value) => {
      current.value = value;
      if (typeof window === "undefined") return;
      const url = new URL(window.location.href);
      if (value) url.searchParams.set("faculty", value);
      else url.searchParams.delete("faculty");
      window.history.replaceState(window.history.state, "", url);
    },
  });
}
