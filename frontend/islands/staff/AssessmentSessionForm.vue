<script setup lang="ts">
import { reactive, ref, watch } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";
import { mskFromInput, mskInputValue } from "../../shared/moscow.ts";

export interface AssessmentSession {
  id: string;
  title: string;
  building: string | null;
  room: string | null;
  startsAt: string | Date;
  note: string | null;
  faculties: string[];
  reserve: boolean;
  capacity: number;
}
const FACULTIES = ["МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ"];

const props = defineProps<{ session: AssessmentSession | null; hasReserve: boolean }>();
const emit = defineEmits<{ saved: [id: string]; cancel: [] }>();

const form = reactive({
  title: props.session?.title ?? "",
  building: props.session?.building ?? "",
  room: props.session?.room ?? "",
  startsAt: mskInputValue(props.session ? new Date(props.session.startsAt).toISOString() : null),
  note: props.session?.note ?? "",
  faculties: [...(props.session?.faculties ?? [])],
  reserve: props.session?.reserve ?? false,
  capacity: props.session?.capacity ?? 50,
});
watch(
  () => form.startsAt,
  (value) => {
    if (value.slice(5, 10) === "10-31") form.reserve = true;
  },
);

const pending = ref(false);
const result = ref<ActionResult | null>(null);

async function save() {
  if (pending.value) return;
  if (!form.startsAt) {
    result.value = { ok: false, message: "Укажите дату и время сбора." };
    return;
  }
  pending.value = true;
  try {
    const response = await apiFetch<ActionResult & { id?: string }>("/api/staff/assessment/session", {
      method: "POST",
      body: {
        ...(props.session ? { id: props.session.id } : {}),
        title: form.title,
        building: form.building,
        room: form.room,
        startsAt: mskFromInput(form.startsAt),
        note: form.note,
        faculties: form.faculties,
        reserve: form.reserve,
        capacity: form.capacity,
      },
    });
    const saved: ActionResult = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось сохранить." };
    if (!saved.ok) {
      result.value = saved;
      return;
    }
    result.value = null;
    emit("saved", String(saved.id));
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <form class="stack" @submit.prevent="save">
    <label class="field">
      <span class="field-label">Название</span>
      <input v-model="form.title" class="input" maxlength="80" :placeholder="form.reserve ? 'Резервный день' : 'Понедельник: СНиМК и МЭО'" required />
    </label>
    <div class="form-grid form-grid--2">
      <label class="field"><span class="field-label">Корпус</span><input v-model="form.building" class="input" maxlength="120" placeholder="Например, 2 или «Главный»" /></label>
      <label class="field"><span class="field-label">Общая аудитория</span><input v-model="form.room" class="input" maxlength="120" placeholder="Например, лекционная 305" /></label>
    </div>
    <label class="field"><span class="field-label">Начало — по Москве</span><input v-model="form.startsAt" type="datetime-local" class="input" required /></label>
    <label class="field">
      <span class="field-label">Лимит записей на это время</span>
      <input v-model.number="form.capacity" type="number" class="input" min="1" max="10000" step="1" required />
      <span class="field-hint">Учитываются только выбравшие это время. Приглашение на день и очередь резерва место не занимают. Для объединённого слота лимит общий на все его факультеты.</span>
    </label>
    <label class="field">
      <span class="field-label">Заметка для кандидатов — необязательно</span>
      <textarea v-model="form.note" class="textarea" rows="2" maxlength="500" placeholder="Например: вход со двора, возьмите студенческий" />
    </label>
    <fieldset class="subcard stack stack--sm">
      <label class="check">
        <input v-model="form.reserve" type="checkbox" class="check-input" />
        <span class="check-box" aria-hidden="true">✓</span>
        <span class="check-label">Это время резервного дня (31 октября)</span>
      </label>
      <p v-if="form.reserve" class="muted xs">В один резервный день можно создать несколько времён. Кандидаты сами выбирают время; при необходимости отправьте предложение из очереди.</p>
      <p class="small strong">Каких факультетов приглашаем</p>
      <p class="muted xs">Факультет кандидат указал при регистрации. Это только выбор, кого пригласить, — оценка общая.</p>
      <p v-if="form.reserve" class="muted xs">Не отмечайте факультеты, если это общее время резерва для всех.</p>
      <div class="grid-2">
        <label v-for="faculty in FACULTIES" :key="faculty" class="check">
          <input v-model="form.faculties" type="checkbox" :value="faculty" class="check-input" />
          <span class="check-box" aria-hidden="true">✓</span>
          <span class="check-label">{{ faculty }}</span>
        </label>
      </div>
    </fieldset>
    <p v-if="session" class="muted xs">Приглашённые видят место и время из приглашения. Поменяли — нажмите «Сообщить об изменении» у сбора.</p>
    <p v-if="result && !result.ok" class="notice notice--error small" role="status">{{ result.message }}</p>
    <div class="row">
      <button type="submit" class="btn btn--primary btn--inline" :disabled="pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : session ? "Сохранить" : "Создать сбор" }}</button>
      <button type="button" class="btn btn--ghost btn--inline" @click="emit('cancel')">Отмена</button>
    </div>
  </form>
</template>
