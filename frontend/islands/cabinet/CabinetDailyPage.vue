<script setup lang="ts">
import { ArrowLeft, Flame } from "lucide-vue-next";
import { onMounted, ref } from "vue";

import { apiGet } from "@shared/api";
import { GAMES } from "@shared/lib/games/rules";
import type { CurrentUser, DailyStatus } from "@shared/types";
import GameDailyGame from "../game/DailyGame.vue";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";

const props = defineProps<{
  user: CurrentUser;
  daily?: DailyStatus | null;
}>();

const daily = ref<DailyStatus | null>(props.daily ?? null);
const loading = ref(!props.daily);
const error = ref<string | null>(null);

const KIND_TITLE: Record<DailyStatus["kind"], string> = {
  MEMORY: GAMES.MEMORY.title,
  PIXEL: GAMES.PIXEL.title,
  QUIZ: "Викторина",
};

onMounted(() => {
  if (!props.daily) void refresh();
});

async function refresh(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    daily.value = await apiGet<DailyStatus>("/api/cabinet/daily");
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "Не удалось загрузить задание дня.";
  } finally {
    loading.value = false;
  }
}
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-xl flex-col gap-5 px-4 py-6">
      <a href="/cabinet" class="text-ink-soft hover:text-ink inline-flex items-center gap-1 self-start text-sm">
        <ArrowLeft class="size-4" aria-hidden="true" /> Кабинет
      </a>
      <div class="flex flex-col gap-1">
        <h1 class="font-display text-3xl">Задание дня</h1>
        <p class="text-ink-soft">
          Сегодня — «{{ daily ? KIND_TITLE[daily.kind] : "…" }}». Одна попытка в серию, расклад у всех одинаковый.
        </p>
        <p v-if="daily && (daily.streak > 0 || daily.best > 0)" class="flex items-center gap-1 text-sm">
          <Flame class="size-4" aria-hidden="true" /> Серия: <strong>{{ daily.streak }}</strong>
          <span class="text-ink-soft">· лучшая {{ daily.best }}</span>
        </p>
      </div>

      <div v-if="error" class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5" role="alert">
        <p class="text-danger text-sm">{{ error }}</p>
        <UiButton variant="ghost" :pending="loading" @click="refresh">Попробовать ещё раз</UiButton>
      </div>
      <div v-else-if="loading && !daily" class="bg-line/60 mx-auto aspect-square w-full max-w-sm animate-pulse rounded-3xl" role="status" aria-label="Загружаем задание дня" />
      <p v-else-if="daily?.solved" class="bg-card border-line rounded-3xl border p-6 text-center">
        Сегодняшнее задание уже решено. Возвращайтесь завтра — серия ждёт.
      </p>
      <GameDailyGame v-else-if="daily" :kind="daily.kind" :seed="daily.seed" @solved="refresh" />
      <p v-else class="text-ink-soft">Задание дня пока недоступно.</p>
    </main>
  </div>
</template>
