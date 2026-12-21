import { ref, type Ref } from "vue";

import { apiPost } from "./api";
import type { ActionResult } from "./types";

export type { ActionResult };

/**
 * Вызов серверного действия из формы.
 *
 * Повторное нажатие, пока запрос в полёте, не отправляет второй запрос:
 * возвращается тот же промис. Это защищает от дублей при двойном клике.
 */
export function createAction<TBody = Record<string, unknown>>(url: string) {
  const pending = ref(false);
  const result: Ref<ActionResult | null> = ref(null);
  let inflight: Promise<ActionResult> | null = null;

  function submit(body: TBody): Promise<ActionResult> {
    if (inflight) return inflight;
    pending.value = true;
    const request = apiPost<ActionResult>(url, body as Record<string, unknown>)
      .then((response) => {
        result.value = response;
        return response;
      })
      .finally(() => {
        pending.value = false;
        inflight = null;
      });
    inflight = request;
    return request;
  }

  return { pending, result, submit };
}

export const useAction = createAction;
