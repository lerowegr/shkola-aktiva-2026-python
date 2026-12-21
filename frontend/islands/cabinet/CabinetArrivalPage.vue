<script setup lang="ts">
import { onMounted, ref } from "vue";

import { apiGet, unwrapKey } from "@shared/api";
import { useAction } from "@shared/action";
import type { ArrivalPoll, CurrentUser } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import UiButton from "../ui/UiButton.vue";
import UiNotice from "../ui/UiNotice.vue";

const props = defineProps<{
  user: CurrentUser;
  notificationId: string;
  poll?: { poll?: ArrivalPoll | null } | ArrivalPoll | null;
  error?: string | null;
}>();

const poll = ref<ArrivalPoll | null>(unwrapKey<ArrivalPoll>(props.poll, "poll"));
const error = ref<string | null>(props.error ?? null);
const loading = ref(false);
const answer = useAction<{ notificationId: string; choice: number }>("/api/notifications/arrival");
const answered = ref(false);

async function refresh(): Promise<void> {
  loading.value = true;
  error.value = null;
  try {
    const response = await apiGet<unknown>(`/api/cabinet/arrival/${encodeURIComponent(props.notificationId)}`);
    poll.value = unwrapKey<ArrivalPoll>(response, "poll");
  } catch (reason) {
    poll.value = null;
    error.value = reason instanceof Error ? reason.message : "Опрос недоступен. Обратись к организаторам.";
  } finally {
    loading.value = false;
  }
}

onMounted(() => {
  // Если сервер не передал состояние опроса (например, после ошибки), пробуем ещё раз.
  if (!poll.value && !error.value) void refresh();
});

async function choose(choice: number): Promise<void> {
  if (answer.pending.value || answered.value) return;
  const result = await answer.submit({ notificationId: props.notificationId, choice });
  if (result.ok) answered.value = true;
}
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto max-w-xl px-4 py-8 sm:py-12">
      <section class="border-line bg-card grid gap-5 rounded-3xl border p-5 sm:p-8">
        <h1 v-if="answered || poll?.answered" class="font-display text-3xl" role="status">Спасибо за твой ответ</h1>
        <template v-else-if="poll">
          <h1 class="font-display text-3xl break-words">{{ poll.title }}</h1>
          <p v-if="poll.body" class="text-ink-soft break-words whitespace-pre-line">{{ poll.body }}</p>
          <div class="grid gap-2" role="group" aria-label="Варианты ответа">
            <UiButton
              v-for="(option, index) in poll.options"
              :key="index"
              variant="ghost"
              :disabled="answer.pending.value"
              class="h-auto whitespace-normal break-words"
              @click="choose(index)"
            >
              <span class="min-w-0">{{ option }}</span>
            </UiButton>
          </div>
          <UiNotice v-if="answer.result.value && !answer.result.value.ok" :ok="false" :message="answer.result.value.message" />
        </template>
        <template v-else-if="error">
          <h1 class="font-display text-2xl">Опрос недоступен</h1>
          <p class="text-ink-soft" role="alert">Опрос недоступен. Обратись к организаторам.</p>
          <UiButton variant="ghost" :pending="loading" @click="refresh">Попробовать ещё раз</UiButton>
        </template>
        <p v-else class="text-ink-soft" role="status">Открываем опрос…</p>
      </section>
    </main>
  </div>
</template>
