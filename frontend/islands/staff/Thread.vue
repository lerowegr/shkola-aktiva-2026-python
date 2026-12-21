<script setup lang="ts">
import { onBeforeUnmount, onMounted, ref } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { initialsOf } from "../../shared/avatar.ts";
import Avatar from "./Avatar.vue";
import Chat from "./Chat.vue";

interface ThreadDetail {
  id: string;
  name: string;
  telegramUsername: string | null;
  hasTelegram: boolean;
  application: { id: string; status: "DRAFT" | "SUBMITTED" } | null;
  messages: { id: string; author: "CANDIDATE" | "STAFF" | "BOT"; authorName: string | null; text: string; via: "SITE" | "TELEGRAM"; createdAt: string }[];
}

const props = defineProps<{ id: string }>();
const emit = defineEmits<{ back: []; read: [] }>();

const thread = ref<ThreadDetail | null>(null);
const chat = ref<InstanceType<typeof Chat> | null>(null);
const pending = ref(false);
const error = ref<string | null>(null);
let timer: ReturnType<typeof setInterval> | null = null;

async function refresh() {
  const result = await apiFetch<ThreadDetail>(`/api/staff/messages/${encodeURIComponent(props.id)}`, { method: "GET", redirectOn401: false });
  if (result.ok) thread.value = result.data as unknown as ThreadDetail;
}

async function onSend(text: string) {
  if (pending.value) return;
  pending.value = true;
  error.value = null;
  const result = await apiFetch("/api/staff/messages/send", { method: "POST", body: { threadId: props.id, text } });
  pending.value = false;
  if (!result.ok) {
    error.value = result.data.message || "Не удалось отправить сообщение.";
    return;
  }
  chat.value?.clear();
  await refresh();
  emit("read");
}

onMounted(() => {
  emit("read");
  void refresh();
  timer = setInterval(() => void refresh(), 10_000);
});
onBeforeUnmount(() => {
  if (timer) clearInterval(timer);
});
</script>

<template>
  <div v-if="thread" class="chat-pane">
    <header class="chat-head">
      <button type="button" class="icon-btn" aria-label="К списку" @click="emit('back')">←</button>
      <Avatar :seed="thread.id" :text="initialsOf(thread.name)" />
      <div class="min-w-0" style="flex: 1">
        <p class="strong truncate">{{ thread.name }}</p>
        <p class="muted xs truncate">
          <template v-if="thread.telegramUsername">@{{ thread.telegramUsername }} · </template>
          <a v-if="thread.application?.status === 'SUBMITTED'" class="link" :href="`/staff/applications/${thread.application.id}?from=all`">открыть анкету</a>
          <template v-else>{{ thread.application ? "анкета: черновик" : "без анкеты" }}</template>
        </p>
      </div>
    </header>
    <Chat
      ref="chat"
      side="staff"
      :messages="thread.messages"
      placeholder="Сообщение кандидату"
      :pending="pending"
      :error="error"
      :hint="thread.hasTelegram ? 'Придёт кандидату от бота с подписью «Организаторы ША».' : 'Telegram не привязан — кандидат увидит ответ на сайте.'"
      @send="onSend"
    />
  </div>
  <p v-else class="muted small center" style="margin: auto; padding: 1.5rem">Загружаем переписку…</p>
</template>
