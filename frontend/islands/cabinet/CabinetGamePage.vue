<script setup lang="ts">
import { ArrowLeft } from "lucide-vue-next";
import { onBeforeUnmount, onMounted, ref } from "vue";

import { apiGet } from "@shared/api";
import { GAMES, type GameKind } from "@shared/lib/games/rules";
import type { CurrentUser, GameBoardData } from "@shared/types";
import GameBoard from "../game/Board.vue";
import GameCatch from "../game/Catch.vue";
import GameMemory from "../game/Memory.vue";
import GameMerge from "../game/Merge.vue";
import GamePixel from "../game/Pixel.vue";
import GameQuiz from "../game/Quiz.vue";
import GameResult from "../game/Result.vue";
import GameShaTest from "../game/ShaTest.vue";
import GameSlide from "../game/Slide.vue";
import GameSnake from "../game/Snake.vue";
import GameTetris from "../game/Tetris.vue";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";

const props = defineProps<{
  user: CurrentUser;
  game: GameKind;
  board?: GameBoardData | null;
}>();

const board = ref<GameBoardData | null>(props.board ?? null);
const boardLoading = ref(false);
const boardError = ref<string | null>(null);
const round = ref(0);
const result = ref<{ score: number; moves?: number | null; durationMs: number } | null>(null);
let reveal: ReturnType<typeof setTimeout> | null = null;

async function loadBoard(): Promise<void> {
  if (props.game === "QUIZ") return;
  boardLoading.value = true;
  boardError.value = null;
  try {
    board.value = await apiGet<GameBoardData>("/api/cabinet/games/board", { game: GAMES[props.game].slug });
  } catch (reason) {
    boardError.value = reason instanceof Error ? reason.message : "Не удалось загрузить топ игры.";
    board.value = null;
  } finally {
    boardLoading.value = false;
  }
}

onMounted(() => {
  if (!board.value && props.game !== "QUIZ") void loadBoard();
});
onBeforeUnmount(() => {
  if (reveal) clearTimeout(reveal);
});

function finished(value: { score: number; moves?: number | null; durationMs: number }): void {
  if (reveal) clearTimeout(reveal);
  // Секунду даём посмотреть на собранное поле, потом итог.
  reveal = setTimeout(() => (result.value = value), 1100);
}

function again(): void {
  result.value = null;
  round.value++;
}
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-xl flex-col gap-5 px-4 py-6">
      <a href="/cabinet/games" class="text-ink-soft hover:text-ink inline-flex items-center gap-1 self-start text-sm">
        <ArrowLeft class="size-4" aria-hidden="true" /> Все игры
      </a>
      <div class="flex flex-col gap-1">
        <h1 class="font-display text-3xl">{{ GAMES[game].title }}</h1>
        <p class="text-ink-soft">{{ GAMES[game].about }}</p>
      </div>

      <GameResult v-if="result" :key="`result-${round}`" :game="game" :result="result" @again="again" />
      <section v-if="result && boardLoading" class="bg-card border-line rounded-3xl border p-3">
        <div class="bg-line/60 h-40 animate-pulse rounded-2xl" aria-hidden="true" />
      </section>
      <section v-else-if="result && boardError" class="bg-card border-line flex flex-col items-center gap-3 rounded-3xl border p-5 text-sm">
        <p class="text-danger" role="alert">{{ boardError }}</p>
        <UiButton variant="ghost" class="w-auto px-4" @click="loadBoard">Повторить</UiButton>
      </section>
      <section v-else-if="result && board && board.rows.length > 0" class="bg-card border-line rounded-3xl border p-3">
        <h2 class="font-display px-3 pt-1 pb-2 text-lg">Лучшие в «{{ GAMES[game].title }}»</h2>
        <GameBoard :rows="board.rows.slice(0, 10)" :game="game" />
        <a href="/cabinet/rating" class="text-ink-soft hover:text-ink block px-3 py-2 text-sm">Весь рейтинг →</a>
      </section>
      <!-- Партия случайна: остров монтируется только в браузере, SSR-заглушки нет. -->
      <template v-else>
        <GameMemory v-if="game === 'MEMORY'" :key="round" @finished="finished" />
        <GameSlide v-else-if="game === 'SLIDE'" :key="round" @finished="finished" />
        <GameCatch v-else-if="game === 'CATCH'" :key="round" @finished="finished" />
        <GameTetris v-else-if="game === 'TETRIS'" :key="round" @finished="finished" />
        <GamePixel v-else-if="game === 'PIXEL'" :key="round" @finished="finished" />
        <GameSnake v-else-if="game === 'SNAKE'" :key="round" @finished="finished" />
        <GameShaTest v-else-if="game === 'QUIZ'" />
        <GameMerge v-else :key="round" @finished="finished" />
      </template>
    </main>
  </div>
</template>
