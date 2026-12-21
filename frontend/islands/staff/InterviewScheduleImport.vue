<script setup lang="ts">
import { computed, ref, watch } from "vue";
import { apiFetch } from "../../shared/api.ts";
import { mskFormat } from "../../shared/moscow.ts";

interface IntervalRow {
  date: string;
  from: string;
  to: string;
  location: string;
  interviewerId: string;
}
interface Parsed {
  rows: IntervalRow[];
  errors: string[];
}

const props = defineProps<{ people: { id: string; name: string }[] }>();
const emit = defineEmits<{ saved: [] }>();

const normalizedMasterName = (name: string) => name.trim().replace(/\s+/g, " ").toLocaleLowerCase("ru").replace(/ё/g, "е");

function validInterval(row: Pick<IntervalRow, "date" | "from" | "to">): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(row.date) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(row.from) || !/^([01]\d|2[0-3]):[0-5]\d$/.test(row.to)) return false;
  const date = new Date(`${row.date}T12:00:00Z`);
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === row.date && row.to > row.from;
}

function parseInterviewTable(text: string, people: { id: string; name: string }[]): Parsed {
  const rows: IntervalRow[] = [];
  const errors: string[] = [];
  const lines = text.replace(/^\uFEFF/, "").split(/\r?\n/);
  for (const [index, line] of lines.entries()) {
    if (!line.trim()) continue;
    const values = line.split("\t").map((value) => value.trim());
    if (index === 0 && values[0]?.toLocaleLowerCase("ru") === "дата") continue;
    const [date = "", from = "", to = "", location = "", name = ""] = values;
    const matches = people.filter((person) => normalizedMasterName(person.name) === normalizedMasterName(name));
    const row = { date, from, to, location, interviewerId: matches[0]?.id ?? "" };
    if (values.length !== 5 || !validInterval(row) || !location || location.length > 300 || matches.length !== 1) {
      errors.push(`Строка ${index + 1}: ${matches.length !== 1 ? `мастер «${name}» не найден однозначно` : "проверьте дату, время, корпус и пять столбцов"}.`);
    } else if (new Date(`${date}T${to}:00+03:00`).getTime() - new Date(`${date}T${from}:00+03:00`).getTime() < 45 * 60_000) {
      errors.push(`Строка ${index + 1}: интервал короче 45 минут.`);
    } else rows.push(row);
  }
  if (rows.length > 500) errors.push("За один раз можно добавить не больше 500 интервалов.");
  return { rows, errors };
}

const text = ref("");
const parsed = computed(() => parseInterviewTable(text.value, props.people));
const checkedText = ref<string | null>(null);
const recalculate = ref(false);
const version = ref<string | undefined>(undefined);
const pending = ref(false);
const result = ref<{ ok: boolean; message?: string } | null>(null);

watch([text, recalculate], () => {
  checkedText.value = null;
  version.value = undefined;
  result.value = null;
});

async function submit(preview: boolean) {
  if (parsed.value.errors.length || !parsed.value.rows.length || pending.value) return;
  pending.value = true;
  const snapshot = text.value;
  const url = recalculate.value ? "/api/staff/interviews/reflow" : "/api/staff/interviews/import";
  const response = await apiFetch<{ version?: string }>(url, {
    method: "POST",
    body: { rows: parsed.value.rows, preview, version: version.value },
  });
  pending.value = false;
  const data = response.ok ? response.data : { ok: false, message: response.data.message || "Не получилось." };
  result.value = { ok: Boolean(data.ok), message: data.message };
  if (data.ok && preview && typeof data.version === "string") version.value = data.version;
  if (data.ok && snapshot === text.value) checkedText.value = preview ? snapshot : null;
  if (data.ok && !preview) {
    emit("saved");
    text.value = "";
  }
}
</script>

<template>
  <details class="card">
    <summary class="link" style="cursor: pointer">Добавить расписание из таблицы</summary>
    <div class="stack stack--sm" style="margin-top: 0.75rem">
      <p class="muted small">Скопируйте пять столбцов: дата (2026-11-02), с (08:30), до (10:00), корпус, имя мастера как в списке сайта. Собеседования — по 45 минут с перерывом минимум 5 минут. Конец доступного окна сохраняется.</p>
      <label class="check">
        <input v-model="recalculate" type="checkbox" class="check-input" :disabled="pending" />
        <span class="check-box" aria-hidden="true">✓</span>
        <span class="check-label">Пересчитать расписание и перенести существующие записи с уведомлением</span>
      </label>
      <label class="field">
        <span class="field-label">Строки расписания</span>
        <textarea v-model="text" class="textarea" rows="6" :disabled="pending" placeholder="Вставьте строки из таблицы" />
      </label>
      <p class="muted xs">
        {{ recalculate ? "Будут пересчитаны будущие слоты указанных дней мастеров. Уже начавшиеся встречи сохраняются. Участники останутся в своём корпусе, дне и у своего мастера. Перед сохранением покажем число переносов; участники и мастера получат уведомления. Лимит самостоятельной перезаписи не расходуется." : "Свободные слоты этих мастеров за указанные дни будут приведены к таблице. Конфликт с записью участника остановит сохранение целиком." }}
      </p>
      <ul v-if="parsed.errors.length" class="text-danger small" role="alert">
        <li v-for="error in parsed.errors.slice(0, 10)" :key="error">{{ error }}</li>
        <li v-if="parsed.errors.length > 10">Всего ошибок: {{ parsed.errors.length }}.</li>
      </ul>
      <p v-if="parsed.rows.length" class="small">Интервалов: {{ parsed.rows.length }}. Мастеров: {{ new Set(parsed.rows.map((row) => row.interviewerId)).size }}.</p>
      <details v-if="parsed.rows.length" class="small">
        <summary class="muted" style="cursor: pointer">Посмотреть распознанное расписание</summary>
        <ul class="mini-list" style="max-height: 18rem; overflow: auto; padding: 0.4rem 0">
          <li v-for="(row, i) in parsed.rows" :key="i">
            {{ mskFormat(`${row.date}T12:00:00+03:00`, "d MMM") }}, {{ row.from }}–{{ row.to }} · {{ row.location }} · {{ people.find((person) => person.id === row.interviewerId)?.name }}
          </li>
        </ul>
      </details>
      <p v-if="result" class="notice" :class="result.ok ? 'notice--ok' : 'notice--error'" role="status">{{ result.message }}</p>
      <button
        v-if="checkedText !== text || !text"
        type="button"
        class="btn btn--primary btn--inline"
        :disabled="!parsed.rows.length || Boolean(parsed.errors.length) || pending"
        :aria-busy="pending"
        @click="submit(true)"
      >
        {{ pending ? "Проверяем…" : "Проверить расписание" }}
      </button>
      <button v-else type="button" class="btn btn--primary btn--inline" :disabled="pending" :aria-busy="pending" @click="submit(false)">
        {{ pending ? "Сохраняем…" : "Сохранить расписание" }}
      </button>
    </div>
  </details>
</template>
