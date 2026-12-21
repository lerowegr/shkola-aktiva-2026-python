<script setup lang="ts">
import { ArrowLeft, ChevronRight } from "lucide-vue-next";
import { computed, onMounted, ref } from "vue";

import { apiGet } from "@shared/api";
import { describeResult, GAMES, type GameKind } from "@shared/lib/games/rules";
import type { CurrentUser, Standing, TestData } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";

interface Props {
  user: CurrentUser;
  games?: Standing[] | { games: Standing[]; staff?: boolean } | null;
  test?: TestData | { done?: TestData["done"] } | null;
}

const props = defineProps<Props>();

function extractGames(): Standing[] {
  if (!props.games) return [];
  return Array.isArray(props.games) ? props.games : (props.games.games ?? []);
}

const gameList = ref<Standing[]>(extractGames());
const testDone = ref<TestData["done"]>(props.test?.done ?? null);
const loading = ref(!props.games);
const loadError = ref<string | null>(null);

async function refresh(): Promise<void> {
  loading.value = true;
  loadError.value = null;
  try {
    const [games, test] = await Promise.all([
      apiGet<{ games: Standing[]; staff?: boolean }>("/api/cabinet/games"),
      apiGet<TestData>("/api/cabinet/test").catch(() => null),
    ]);
    gameList.value = games.games ?? [];
    if (test) testDone.value = test.done;
  } catch (reason) {
    loadError.value = reason instanceof Error ? reason.message : "Не удалось загрузить игры.";
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  if (!props.games) void refresh();
});

const LOOK: Record<GameKind, { tone: string; image: string }> = {
  MEMORY: { tone: "bg-brand-green-soft", image: "/brand/mascots/green.webp" },
  SLIDE: { tone: "bg-brand-yellow-soft", image: "/brand/logo-sticker.webp" },
  CATCH: { tone: "bg-brand-purple-soft", image: "/brand/objects/heart-pixel.webp" },
  TETRIS: { tone: "bg-brand-blue-soft", image: "/brand/objects/star-pixel.webp" },
  PIXEL: { tone: "bg-brand-orange-soft", image: "/brand/mascots/orange.webp" },
  SNAKE: { tone: "bg-[#c9f3fa]", image: "/brand/objects/star-pixel.webp" },
  QUIZ: { tone: "bg-brand-red-soft", image: "/brand/logo-sticker-short.webp" },
  MERGE: { tone: "bg-line", image: "/brand/mascots/purple.webp" },
};

const quizDone = computed(() => testDone.value);
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-8">
      <a href="/cabinet" class="text-ink-soft hover:text-ink inline-flex items-center gap-1 self-start text-sm">
        <ArrowLeft class="size-4" aria-hidden="true" /> Кабинет
      </a>
      <div class="flex flex-col gap-2">
        <h1 class="font-display text-3xl">Мини-игры</h1>
        <p class="text-ink-soft">
          Пока идёт отбор — короткие игры с героями Школы. На отбор они не влияют: мастера ваши результаты не видят.
          <a href="/cabinet/rating" class="underline">Общий рейтинг</a>.
        </p>
      </div>

      <div v-if="loadError" class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5" role="alert">
        <p class="text-danger text-sm">{{ loadError }}</p>
        <UiButton variant="ghost" :pending="loading" @click="refresh">Попробовать ещё раз</UiButton>
      </div>

      <div v-else-if="loading && gameList.length === 0" class="bg-line/60 h-28 animate-pulse rounded-3xl" role="status" aria-label="Загружаем игры" />

      <template v-else>
        <a
          :href="`/cabinet/games/${GAMES.QUIZ.slug}`"
          class="bg-brand-red-soft border-ink/10 group flex items-center gap-4 rounded-3xl border p-4 transition hover:-translate-y-0.5"
        >
          <img :src="LOOK.QUIZ.image" alt="" class="w-20 shrink-0 transition group-hover:-rotate-6">
          <span class="flex min-w-0 flex-1 flex-col gap-1">
            <span class="font-display text-xl">{{ GAMES.QUIZ.title }}</span>
            <span class="text-ink/75 text-sm">{{ GAMES.QUIZ.about }}</span>
            <span v-if="quizDone" class="text-sm">Пройден: <strong>{{ quizDone.score }} из {{ quizDone.total }}</strong></span>
          </span>
          <ChevronRight class="size-5 shrink-0" aria-hidden="true" />
        </a>

        <p v-if="gameList.length === 0" class="text-ink-soft">Игры скоро появятся.</p>
        <ul class="flex flex-col gap-3">
          <li v-for="item in gameList" :key="item.game">
            <a
              :href="`/cabinet/games/${GAMES[item.game].slug}`"
              class="bg-card border-line hover:border-ink-soft group flex items-center gap-4 rounded-3xl border p-3 pr-4 transition"
            >
              <span class="grid size-20 shrink-0 place-items-center overflow-hidden rounded-2xl" :class="LOOK[item.game].tone">
                <img :src="LOOK[item.game].image" alt="" class="w-16 transition group-hover:scale-110 group-hover:-rotate-6">
              </span>
              <span class="flex min-w-0 flex-1 flex-col gap-1">
                <span class="font-display text-xl">{{ GAMES[item.game].title }}</span>
                <span class="text-ink-soft text-sm">{{ GAMES[item.game].about }}</span>
                <span v-if="item.best" class="text-sm">
                  Лучший: <strong>{{ describeResult(item.game, item.best) }}</strong>
                  <template v-if="item.rank"> · {{ item.rank }} место из {{ item.players }}</template>
                </span>
              </span>
              <ChevronRight class="text-ink-soft size-5 shrink-0" aria-hidden="true" />
            </a>
          </li>
        </ul>
      </template>
    </main>
  </div>
</template>
