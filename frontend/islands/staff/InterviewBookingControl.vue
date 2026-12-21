<script setup lang="ts">
import { computed, ref } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskFormat } from "../../shared/moscow.ts";

interface ScheduleSlot {
  id: string;
  startsAt: string;
  location: string;
  capacity: number;
  interviewers: { id: string; name: string }[];
  bookings: { applicationId: string }[];
}

const props = defineProps<{ applicationId: string }>();
const emit = defineEmits<{ saved: [] }>();
const opened = ref(false);
const slots = ref<ScheduleSlot[]>([]);
const loading = ref(false);
const target = ref("");
const restore = ref(false);
const actionResult = ref<{ ok: boolean; message?: string } | null>(null);
const pending = ref(false);

const current = computed(() => slots.value.find((slot) => slot.bookings.some((booking) => booking.applicationId === props.applicationId)));
const targets = computed(() =>
  slots.value.filter(
    (slot) =>
      new Date(slot.startsAt).getTime() > Date.now() &&
      slot.capacity === 1 &&
      slot.interviewers.length === 1 &&
      (!slot.bookings.length || slot.id === current.value?.id),
  ),
);

async function load() {
  loading.value = true;
  const result = await apiFetch<{ slots: ScheduleSlot[] }>("/api/staff/interviews", { method: "GET" });
  loading.value = false;
  if (result.ok) slots.value = (result.data as unknown as { slots: ScheduleSlot[] }).slots ?? [];
}

async function open() {
  opened.value = !opened.value;
  if (opened.value) {
    actionResult.value = null;
    await load();
    target.value = current.value?.id ?? "";
    restore.value = false;
  }
}

async function save() {
  if (pending.value || !target.value) return;
  pending.value = true;
  const result = await apiFetch("/api/staff/interviews/booking", {
    method: "POST",
    body: {
      applicationId: props.applicationId,
      slotId: target.value === "__cancel" ? null : target.value,
      restoreChange: target.value !== "__cancel" && restore.value,
    },
  });
  pending.value = false;
  actionResult.value = result.ok ? result.data : { ok: false, message: result.data.message || "Не удалось сохранить запись." };
  if (result.ok) {
    await load();
    emit("saved");
  }
}
</script>

<template>
  <section class="card">
    <button type="button" class="link" :aria-expanded="opened" @click="open">Управление записью на собеседование</button>
    <form v-if="opened" class="stack stack--sm" @submit.prevent="save">
      <p v-if="loading" class="muted small">Загружаем расписание…</p>
      <p v-else class="muted small">
        {{ current ? `Текущая запись: ${mskFormat(current.startsAt, "d MMM, HH:mm")}, ${current.location}` : "Активной записи нет. Выберите время для кандидата." }}
      </p>
      <label class="field">
        <span class="field-label">Время собеседования</span>
        <select v-model="target" class="select select--sm" aria-label="Время собеседования" required>
          <option value="" disabled>Выберите время</option>
          <option v-if="current" value="__cancel">Отменить запись</option>
          <option v-for="slot in targets" :key="slot.id" :value="slot.id">
            {{ mskFormat(slot.startsAt, "d MMM, HH:mm") }} · {{ slot.location }} · {{ slot.interviewers[0]?.name }}
          </option>
        </select>
      </label>
      <label class="check">
        <input v-model="restore" type="checkbox" class="check-input" :disabled="!target || target === '__cancel'" />
        <span class="check-box" aria-hidden="true">✓</span>
        <span class="check-label">Восстановить право на одну самостоятельную перезапись</span>
      </label>
      <p class="muted xs">Организатор может изменить запись вне дедлайна. Кандидат получит уведомление, действие сохранится в журнале.</p>
      <p v-if="actionResult" class="notice" :class="actionResult.ok ? 'notice--ok' : 'notice--error'" role="status">{{ actionResult.message || (actionResult.ok ? "Сохранено." : "Ошибка.") }}</p>
      <button type="submit" class="btn btn--primary btn--inline" :disabled="!target || pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : "Сохранить запись" }}</button>
    </form>
  </section>
</template>
