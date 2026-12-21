import { getCurrentInstance, onBeforeUnmount, ref } from "vue";

/**
 * Секундомер партии: идёт с первого хода, на табло обновляется 4 раза в
 * секунду; итоговое время — точное, по performance.now().
 */
export function useStopwatch() {
  const elapsed = ref(0);
  let started = 0;
  let timer: ReturnType<typeof setInterval> | null = null;

  function start(): void {
    if (timer) return;
    started = performance.now() - elapsed.value;
    timer = setInterval(() => (elapsed.value = performance.now() - started), 250);
  }

  function stop(): number {
    if (timer) clearInterval(timer);
    timer = null;
    elapsed.value = Math.round(performance.now() - started);
    return elapsed.value;
  }

  if (getCurrentInstance()) {
    onBeforeUnmount(() => {
      if (timer) clearInterval(timer);
    });
  }

  return { elapsed, start, stop, running: () => timer !== null };
}
