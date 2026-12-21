<script setup lang="ts">
import { ArrowLeft } from "lucide-vue-next";
import { onMounted, ref, watch } from "vue";

import { apiGet } from "@shared/api";
import { GAMES, RATED_GAMES, type GameKind } from "@shared/lib/games/rules";
import type { CurrentUser, GameBoardData, OverallRating } from "@shared/types";
import GameBoard from "../game/Board.vue";
import AppHeader from "./AppHeader.vue";

const props = defineProps<{
  user: CurrentUser;
  overall?: OverallRating | null;
}>();

const overall = ref<OverallRating | null>(props.overall ?? null);
const loading = ref(!props.overall);
const loadError = ref<string | null>(null);

async function refreshOverall(): Promise<void> {
  loading.value = true;
  loadError.value = null;
  try {
    overall.value = await apiGet<OverallRating>("/api/cabinet/rating");
  } catch (reason) {
    loadError.value = reason instanceof Error ? reason.message : "Не удалось загрузить рейтинг.";
  } finally {
    loading.value = false;
  }
}
const tab = ref<"overall" | GameKind>("overall");
const board = ref<GameBoardData | null>(null);
const boardLoading = ref(false);
const boardError = ref<string | null>(null);
let request = 0;

async function load(game: GameKind): Promise<void> {
  const current = ++request;
  boardLoading.value = true;
  boardError.value = null;
  try {
    const response = await apiGet<GameBoardData>("/api/cabinet/games/board", { game: GAMES[game].slug });
    if (current !== request) return;
    board.value = response;
  } catch (reason) {
    if (current !== request) return;
    board.value = null;
    boardError.value = reason instanceof Error ? reason.message : "Не удалось загрузить рейтинг игры.";
  } finally {
    if (current === request) boardLoading.value = false;
  }
}
watch(tab, (value) => {
  if (value !== "overall") void load(value);
});

const TABS = [{ key: "overall", label: "Общий" }, ...RATED_GAMES.map((game) => ({ key: game, label: GAMES[game].title }))] as const;

const back = ref({ to: "/cabinet", label: "Кабинет" });
onMounted(() => {
  if (!props.overall) void refreshOverall();
  const from = window.history.state?.back;
  const referrer = document.referrer;
  if (
    (typeof from === "string" && from.startsWith("/cabinet/games")) ||
    /\/cabinet\/games(?:\/|$|\?)/.test(referrer)
  ) {
    back.value = { to: "/cabinet/games", label: "Все игры" };
  }
});
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-4xl flex-col gap-5 px-4 py-6">
      <a :href="back.to" class="text-ink-soft hover:text-ink inline-flex items-center gap-1 self-start text-sm">
        <ArrowLeft class="size-4" aria-hidden="true" /> {{ back.label }}
      </a>
      <div class="flex flex-col gap-1">
        <h1 class="font-display text-3xl">Рейтинг</h1>
        <p class="text-ink-soft">Общий зачёт — сумма мест во всех играх. На отбор не влияет.</p>
      </div>

      <div v-if="loading && !overall" class="bg-line/60 h-40 animate-pulse rounded-3xl" role="status" aria-label="Загружаем рейтинг" />
      <div v-else-if="loadError && !overall" class="bg-card border-line flex flex-col items-center gap-3 rounded-3xl border p-5 text-center" role="alert">
        <p class="text-danger text-sm">{{ loadError }}</p>
        <button type="button" class="text-accent text-sm font-semibold underline" @click="refreshOverall">Повторить</button>
      </div>
      <div v-else class="flex flex-col gap-4 sm:grid sm:grid-cols-[13rem_minmax(0,1fr)] sm:items-start sm:gap-6">
        <div class="flex gap-1 overflow-x-auto sm:sticky sm:top-4 sm:flex-col sm:overflow-visible" role="tablist" aria-label="Зачёты">
          <button
            v-for="item in TABS"
            :key="item.key"
            type="button"
            role="tab"
            :aria-selected="tab === item.key"
            class="shrink-0 rounded-xl px-4 text-sm leading-10 font-medium sm:w-full sm:text-left"
            :class="tab === item.key ? 'bg-paper border-line border' : 'text-ink-soft hover:text-ink'"
            @click="tab = item.key"
          >
            {{ item.label }}
          </button>
        </div>

        <Transition name="board" mode="out-in">
          <section v-if="tab === 'overall'" key="overall" class="bg-card border-line min-w-0 rounded-3xl border p-3">
            <GameBoard v-if="overall && overall.rows.length > 0" :rows="overall.rows" points />
            <p v-else class="text-ink-soft px-3 py-6 text-center text-sm">Пока никто не играл — станьте первым.</p>
            <p v-if="overall?.me" class="text-ink-soft px-3 py-2 text-sm">
              Вы: {{ overall.me.rank }} место из {{ overall.me.players }} · {{ overall.me.points }} очков
            </p>
          </section>
          <section v-else :key="tab" class="bg-card border-line min-w-0 rounded-3xl border p-3">
            <div v-if="boardLoading" class="bg-line/60 h-40 animate-pulse rounded-2xl" aria-hidden="true" />
            <div v-else-if="boardError" class="flex flex-col items-center gap-3 px-3 py-6 text-center">
              <p class="text-danger text-sm" role="alert">{{ boardError }}</p>
              <button type="button" class="text-accent text-sm font-semibold underline" @click="load(tab)">Повторить</button>
            </div>
            <template v-else-if="board">
              <GameBoard v-if="board.rows.length > 0" :rows="board.rows.slice(0, 20)" :game="tab" />
              <p v-else class="text-ink-soft px-3 py-6 text-center text-sm">В эту игру пока никто не играл — станьте первым.</p>
              <p v-if="board.me" class="text-ink-soft px-3 py-2 text-sm">Вы: {{ board.me.rank }} место из {{ board.me.players }}</p>
            </template>
          </section>
        </Transition>
      </div>

      <p class="text-ink-soft text-center text-sm">
        Имя и фото — из <a href="/cabinet/profile" class="underline">профиля</a>.
      </p>
    </main>
  </div>
</template>

<style scoped>
@media (prefers-reduced-motion: no-preference) {
  .board-enter-active,
  .board-leave-active {
    transition:
      opacity 0.18s ease,
      transform 0.18s ease;
  }
  .board-enter-from {
    opacity: 0;
    transform: translateY(8px);
  }
  .board-leave-to {
    opacity: 0;
    transform: translateY(-6px);
  }
}
</style>
