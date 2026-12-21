<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";

import { apiGet } from "@shared/api";
import { useAction } from "@shared/action";
import type { ChatMessage, CurrentUser } from "@shared/types";
import AppChat from "./Chat.vue";
import AppHeader from "./AppHeader.vue";

const props = defineProps<{
  user: CurrentUser;
  messages?: ChatMessage[];
  telegram?: boolean;
}>();

const messages = ref<ChatMessage[]>(props.messages ?? []);
const telegram = ref(Boolean(props.telegram ?? props.user?.hasTelegram));
const loading = ref(false);
const refreshError = ref<string | null>(null);
const chat = ref<{ clear: () => void } | null>(null);
const send = useAction<{ text: string }>("/api/cabinet/messages/send");

async function refresh(): Promise<void> {
  loading.value = true;
  try {
    const response = await apiGet<{ messages?: ChatMessage[]; telegram?: boolean }>("/api/cabinet/messages");
    messages.value = response.messages ?? [];
    if (typeof response.telegram === "boolean") telegram.value = response.telegram;
    refreshError.value = null;
  } catch (reason) {
    refreshError.value = reason instanceof Error ? reason.message : "Не удалось обновить переписку.";
  } finally {
    loading.value = false;
  }
}

async function onSend(text: string): Promise<void> {
  if (send.pending.value) return;
  const result = await send.submit({ text });
  if (result.ok) {
    chat.value?.clear();
    await refresh();
  }
}

let timer: ReturnType<typeof setInterval> | null = null;
onMounted(() => {
  window.dispatchEvent(new Event("sha:inbox-refresh"));
  void refresh();
  timer = setInterval(() => void refresh(), 10_000);
});
onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <div class="flex h-dvh flex-col">
    <AppHeader :user="user" />
    <main class="mx-auto flex min-h-0 w-full max-w-3xl flex-1 flex-col gap-4 px-4 pt-6 pb-4">
      <div class="flex flex-col gap-1">
        <a href="/cabinet" class="text-ink-soft hover:text-ink text-sm">← Кабинет</a>
        <h1 class="font-display text-3xl">Сообщения</h1>
        <p class="text-ink-soft text-sm">
          Вопрос организаторам — сюда или боту в Telegram, это одна и та же переписка.
        </p>
      </div>

      <div v-if="refreshError" class="bg-danger/10 text-danger flex flex-wrap items-center justify-between gap-2 rounded-2xl px-4 py-2 text-sm" role="alert">
        <span>{{ refreshError }}</span>
        <button type="button" class="font-semibold underline" @click="refresh">Повторить</button>
      </div>

      <section class="bg-card border-line flex min-h-0 flex-1 flex-col overflow-hidden rounded-3xl border">
        <p v-if="loading && messages.length === 0" class="text-ink-soft m-auto text-sm" role="status">Загружаем переписку…</p>
        <AppChat
          v-else
          ref="chat"
          side="candidate"
          :messages="messages"
          placeholder="Сообщение организаторам"
          :pending="send.pending.value"
          :error="send.result.value && !send.result.value.ok ? (send.result.value.message ?? null) : null"
          :hint="telegram ? 'Ответ придёт сюда и в Telegram.' : 'Ответ придёт сюда. Привяжите Telegram в настройках, чтобы получать его и там.'"
          @send="onSend"
        />
      </section>
    </main>
  </div>
</template>
