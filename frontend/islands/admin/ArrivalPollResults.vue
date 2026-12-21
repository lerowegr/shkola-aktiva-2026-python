<script setup lang="ts">
import { computed, onMounted, ref } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskFormat } from "../../shared/moscow.ts";

interface PollData {
  poll: {
    sentAt: string;
    options: string[];
    recipients: { id: string; name: string; choice: number | null }[];
  } | null;
}

const data = ref<PollData | null>(null);
const status = ref<"loading" | "ready" | "error">("loading");

const counts = computed(() => {
  const poll = data.value?.poll;
  if (!poll) return [];
  const totals = new Map<number | null, number>();
  for (const recipient of poll.recipients) totals.set(recipient.choice, (totals.get(recipient.choice) ?? 0) + 1);
  return [...poll.options.map((label, index) => ({ label, count: totals.get(index) ?? 0 })), { label: "Без ответа", count: totals.get(null) ?? 0 }];
});

function label(choice: number | null) {
  return choice === null ? "Без ответа" : data.value?.poll?.options[choice];
}

async function refresh() {
  status.value = "loading";
  const result = await apiFetch<PollData>("/api/admin/broadcast/arrival-results", { method: "GET" });
  if (result.ok) {
    data.value = result.data as unknown as PollData;
    status.value = "ready";
  } else {
    status.value = "error";
  }
}
onMounted(refresh);
</script>

<template>
  <section class="card">
    <div class="row row--between">
      <div>
        <h2 class="strong small">Ответы на последнюю рассылку</h2>
        <p v-if="data?.poll" class="muted small">{{ mskFormat(data.poll.sentAt, "d MMMM, HH:mm") }} МСК</p>
      </div>
      <button type="button" class="link" :disabled="status === 'loading'" @click="refresh">Обновить</button>
    </div>
    <p v-if="status === 'error'" class="text-danger small">Не удалось загрузить ответы.</p>
    <template v-else-if="data?.poll">
      <ul class="subcard grid-2 small">
        <li v-for="(summary, index) in counts" :key="index">{{ summary.label }} · <strong>{{ summary.count }}</strong></li>
      </ul>
      <ul class="mini-list">
        <li v-for="recipient in data.poll.recipients" :key="recipient.id">
          <span>{{ recipient.name }}</span><span class="muted">{{ label(recipient.choice) }}</span>
        </li>
      </ul>
    </template>
    <p v-else class="muted small">{{ status === "loading" ? "Загружаем ответы…" : "Рассылка с подтверждением приезда ещё не отправлялась." }}</p>
  </section>
</template>
