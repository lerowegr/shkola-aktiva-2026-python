<script setup lang="ts">
import { computed, nextTick, onMounted, ref, watch } from "vue";
import { mskDayKey, mskFormat, mskTime } from "../../shared/moscow.ts";

interface ChatMessage {
  id: string;
  author: "CANDIDATE" | "STAFF" | "BOT";
  authorName: string | null;
  text: string;
  via: "SITE" | "TELEGRAM";
  createdAt: string;
}

const props = defineProps<{
  messages: ChatMessage[];
  side: "candidate" | "staff";
  placeholder: string;
  hint?: string | null;
  pending?: boolean;
  error?: string | null;
}>();
const emit = defineEmits<{ send: [text: string] }>();

const text = ref("");
const list = ref<HTMLElement | null>(null);
const area = ref<HTMLTextAreaElement | null>(null);

function mine(message: ChatMessage) {
  return props.side === "staff" ? message.author === "STAFF" : message.author === "CANDIDATE";
}

const groups = computed(() => {
  const days: { day: string; items: ChatMessage[] }[] = [];
  for (const message of props.messages) {
    const date = new Date(message.createdAt);
    const last = days.at(-1);
    if (last && mskDayKey(last.day) === mskDayKey(date)) last.items.push(message);
    else days.push({ day: message.createdAt, items: [message] });
  }
  return days;
});

function scrollDown() {
  void nextTick(() => list.value?.scrollTo({ top: list.value.scrollHeight }));
}
watch(
  () => props.messages.length,
  () => scrollDown(),
);
onMounted(scrollDown);

function grow() {
  if (!area.value) return;
  area.value.style.height = "auto";
  area.value.style.height = `${Math.min(area.value.scrollHeight, 160)}px`;
}

function submit() {
  const value = text.value.trim();
  if (!value || props.pending) return;
  emit("send", value);
}

function clear() {
  text.value = "";
  void nextTick(grow);
}
defineExpose({ clear });

function onKey(event: KeyboardEvent) {
  if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
    event.preventDefault();
    submit();
  }
}
</script>

<template>
  <div class="stack" style="min-height: 0; flex: 1">
    <div ref="list" class="chat-messages">
      <p v-if="messages.length === 0" class="muted small center" style="margin: auto">Сообщений пока нет.</p>
      <section v-for="group in groups" :key="group.day" class="stack stack--sm">
        <p class="chat-day">{{ mskFormat(group.day, "EEEE, d MMMM") }}</p>
        <div v-for="message in group.items" :key="message.id" class="chat-bubble-wrap" :class="{ 'is-mine': mine(message) }">
          <div class="chat-bubble" :class="{ 'is-mine': mine(message), 'is-bot': message.author === 'BOT' }">
            <p v-if="message.author === 'BOT' || mine(message)" class="chat-author">
              {{ message.author === "BOT" ? "Бот" : message.authorName ?? "Вы" }}
            </p>
            <p style="margin: 0; white-space: pre-line">{{ message.text }}</p>
            <p class="chat-time">{{ message.via === "TELEGRAM" ? "через Telegram · " : "" }}{{ mskTime(message.createdAt) }}</p>
          </div>
        </div>
      </section>
    </div>
    <form class="chat-form" @submit.prevent="submit">
      <div class="chat-form-row">
        <label class="sr-only" for="chat-input">{{ placeholder }}</label>
        <textarea id="chat-input" ref="area" v-model="text" rows="1" maxlength="4000" :placeholder="placeholder" @input="grow" @keydown="onKey" />
        <button type="submit" class="chat-send" aria-label="Отправить" :disabled="!text.trim() || pending">➤</button>
      </div>
      <p v-if="error" class="text-danger xs" style="padding: 0 0.25rem">{{ error }}</p>
      <p v-else-if="hint" class="muted xs" style="padding: 0 0.25rem">{{ hint }}</p>
    </form>
  </div>
</template>
