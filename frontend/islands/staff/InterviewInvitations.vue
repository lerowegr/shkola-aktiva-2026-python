<script setup lang="ts">
import { computed, ref } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskFormat } from "../../shared/moscow.ts";

interface Invitation {
  count: number;
  availableSlots: number;
  state: "open" | "upcoming" | "closed";
  opensAt: string | null;
  text: string;
}

const opened = ref(false);
const invitation = ref<Invitation | null>(null);
const loading = ref(false);
const pending = ref(false);
const result = ref<{ ok: boolean; message?: string } | null>(null);

const plural = (count: number) => (count % 10 === 1 && count % 100 !== 11 ? "приглашение" : count % 10 >= 2 && count % 10 <= 4 && (count % 100 < 12 || count % 100 > 14) ? "приглашения" : "приглашений");
const canSend = computed(() => Boolean(invitation.value?.count));

async function refresh() {
  loading.value = true;
  const response = await apiFetch<{ invitation?: Invitation | null; count?: number }>("/api/staff/interviews/invitations", { method: "GET" });
  loading.value = false;
  if (!response.ok) {
    invitation.value = null;
    return;
  }
  const payload = response.data as unknown as { invitation?: Invitation | null; count?: number };
  invitation.value = payload.invitation ?? (payload.count !== undefined ? (payload as unknown as Invitation) : null);
}

async function open() {
  opened.value = !opened.value;
  if (opened.value) {
    result.value = null;
    await refresh();
  }
}

async function sendNow() {
  if (pending.value) return;
  pending.value = true;
  const response = await apiFetch("/api/staff/interviews/invite", { method: "POST", body: {} });
  pending.value = false;
  result.value = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось отправить." };
  await refresh();
}
</script>

<template>
  <section class="card">
    <button type="button" class="link" :aria-expanded="opened" @click="open">Пригласить на собеседования</button>
    <div v-if="opened" class="stack stack--sm">
      <p v-if="loading" class="muted small">Проверяем адресатов…</p>
      <template v-if="invitation">
        <p class="small">Готовы к приглашению: <strong>{{ invitation.count }}</strong>. Только прошедшие ЦО без записи и без предыдущего приглашения. Все факультеты.</p>
        <p v-if="invitation.state === 'upcoming'" class="muted small">
          {{ invitation.opensAt ? `Запись откроется ${mskFormat(invitation.opensAt, "d MMMM, HH:mm")} МСК.` : "Дата открытия пока не указана." }}
        </p>
        <p v-if="!invitation.availableSlots" class="text-danger small">Свободных будущих слотов пока нет. Участникам станет доступен выбор времени после заполнения расписания.</p>
        <p class="subcard small pre-line">{{ invitation.text }}</p>
        <p v-if="result" class="notice" :class="result.ok ? 'notice--ok' : 'notice--error'" role="status">{{ result.message }}</p>
        <button type="button" class="btn btn--primary btn--inline" :disabled="!canSend || pending" :aria-busy="pending" @click="sendNow">
          {{ pending ? "Отправляем…" : `Отправить ${invitation.count} ${plural(invitation.count)}` }}
        </button>
        <p class="muted xs">Приглашения отправляются только по нажатию этой кнопки. Действие сохраняется в журнале.</p>
      </template>
      <p v-else-if="!loading" class="muted small">Не удалось загрузить приглашение или этап не создан.</p>
    </div>
  </section>
</template>
