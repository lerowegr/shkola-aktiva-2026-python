<script setup lang="ts">
import { ref } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskFormat, mskFromInput } from "../../shared/moscow.ts";

interface Preview {
  people: { applicationId: string; name: string; faculty: string | null }[];
  scheduled: { sendAt: string; status: string; count: number; sent: number } | null;
}

const opened = ref(false);
const loading = ref(false);
const data = ref<Preview | null>(null);
const today = new Date(Date.now() + 3 * 60 * 60_000 + 86400_000).toISOString().slice(0, 10);
const sendAt = ref(`${today}T08:00`);
const pending = ref(false);
const result = ref<{ ok: boolean; message?: string } | null>(null);

async function refresh() {
  loading.value = true;
  const response = await apiFetch<Preview>("/api/staff/interviews/reserve-invitations", { method: "GET" });
  loading.value = false;
  if (response.ok) data.value = response.data as unknown as Preview;
}

async function open() {
  opened.value = !opened.value;
  if (opened.value) {
    result.value = null;
    await refresh();
  }
}

async function schedule() {
  if (pending.value) return;
  pending.value = true;
  const response = await apiFetch("/api/staff/interviews/reserve-invitations", {
    method: "POST",
    body: { sendAt: mskFromInput(sendAt.value) },
  });
  pending.value = false;
  result.value = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось запланировать." };
  await refresh();
}
</script>

<template>
  <section class="card">
    <button type="button" class="link" :aria-expanded="opened" @click="open">Пригласить новых участников резерва в 08:00</button>
    <div v-if="opened" class="stack stack--sm">
      <p class="small">Только участники резервных подгрупп с явкой, без записи и предыдущего приглашения.</p>
      <p v-if="loading" class="muted small">Загружаем список резерва…</p>
      <p v-if="data?.scheduled" class="small" role="status">
        Рассылка: {{ mskFormat(data.scheduled.sendAt, "d MMMM, HH:mm") }} МСК. Адресатов: {{ data.scheduled.count }}.
        {{ data.scheduled.status === "DONE" ? `Завершена, приглашений создано: ${data.scheduled.sent}.` : "Ожидает отправки." }}
      </p>
      <p class="small">Готовы к приглашению: {{ data?.people.length ?? 0 }}.</p>
      <ul class="mini-list" style="max-height: 15rem; overflow: auto">
        <li v-for="person in data?.people ?? []" :key="person.applicationId">{{ person.name }} · {{ person.faculty || "без факультета" }}</li>
      </ul>
      <label class="field">
        <span class="field-label">Отправить, по Москве</span>
        <input v-model="sendAt" type="datetime-local" class="input" />
      </label>
      <p class="muted xs">Приглашение предложит выбрать время на оставшуюся неделю. Перед отправкой запись и допуск проверятся повторно.</p>
      <p v-if="result" class="notice" :class="result.ok ? 'notice--ok' : 'notice--error'" role="status">{{ result.message }}</p>
      <button
        type="button"
        class="btn btn--primary btn--inline"
        :disabled="!data?.people.length || Boolean(data?.scheduled && data.scheduled.status !== 'DONE') || pending"
        :aria-busy="pending"
        @click="schedule"
      >
        {{ pending ? "Планируем…" : "Запланировать приглашения резерву" }}
      </button>
    </div>
  </section>
</template>
