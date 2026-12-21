<script setup lang="ts">
import { reactive, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";

interface Criterion {
  id?: string;
  title: string;
  badge: string | null;
  description?: string | null;
  indicators?: string | null;
  examples?: string | null;
  maxScore: number;
  levels: { score: number; text: string }[];
}

const props = defineProps<{ criterion: Criterion | null; stage: "APPLICATION" | "HOMEWORK" | "ASSESSMENT" | "INTERVIEW" }>();
const emit = defineEmits<{ saved: []; cancel: [] }>();

const form = reactive({
  title: props.criterion?.title ?? "",
  badge: props.criterion?.badge ?? "",
  description: props.criterion?.description ?? "",
  indicators: props.criterion?.indicators ?? "",
  examples: props.criterion?.examples ?? "",
  maxScore: props.criterion?.maxScore ?? 4,
  texts: {} as Record<number, string>,
});
for (const level of props.criterion?.levels ?? []) form.texts[level.score] = level.text;

const pending = ref(false);
const result = ref<ActionResult | null>(null);

async function submit() {
  if (pending.value) return;
  pending.value = true;
  const response = await apiFetch<ActionResult>("/api/admin/forms/criterion", {
    method: "POST",
    body: {
      id: props.criterion?.id,
      stage: props.stage,
      title: form.title,
      badge: form.badge || null,
      description: form.description || null,
      indicators: form.indicators || null,
      examples: form.examples || null,
      maxScore: form.maxScore,
      levels: Array.from({ length: form.maxScore + 1 }, (_, score) => ({ score, text: form.texts[score] ?? "" })),
    },
  });
  pending.value = false;
  result.value = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось сохранить." };
  if (result.value.ok) emit("saved");
}
</script>

<template>
  <form class="subcard stack stack--sm" @submit.prevent="submit">
    <div class="form-grid form-grid--3">
      <label class="field"><span class="field-label">Критерий</span><input v-model="form.title" class="input" required /></label>
      <label class="field"><span class="field-label">Пометка — например «Сквозная»</span><input v-model="form.badge" class="input" /></label>
      <label class="field"><span class="field-label">Баллы от 0 до</span><input v-model.number="form.maxScore" type="number" class="input" min="1" max="10" /></label>
    </div>
    <label class="field">
      <span class="field-label">Что это за характеристика — эксперт увидит при оценке, необязательно</span>
      <textarea v-model="form.description" class="textarea" rows="2" maxlength="1000" />
    </label>
    <label class="field">
      <span class="field-label">Индикаторы — общий список, по строке на пункт; эксперт видит его один раз над баллами</span>
      <textarea v-model="form.indicators" class="textarea" rows="3" maxlength="3000" placeholder="1) Кандидат…&#10;2) Кандидат…" />
    </label>
    <label class="field">
      <span class="field-label">Примерные вопросы или наполнение ответа — эксперт откроет их под спойлером</span>
      <textarea v-model="form.examples" class="textarea" rows="3" maxlength="5000" />
    </label>
    <fieldset class="stack stack--sm">
      <legend>Что значит балл — коротко, со ссылкой на индикаторы</legend>
      <p class="muted xs">Ставить можно только расписанные баллы: заполнены 0, 2 и 4 — у эксперта будут кнопки 0, 2, 4. Ничего не заполнено — любой балл от 0 до максимума.</p>
      <label v-for="score in form.maxScore + 1" :key="score" class="row row--nowrap" style="align-items: flex-start">
        <span class="text-accent strong small" style="width: 1rem; margin-top: 0.6rem">{{ score - 1 }}</span>
        <textarea v-model="form.texts[score - 1]" class="textarea" rows="1" maxlength="1500" style="min-height: 2.75rem; flex: 1" />
      </label>
    </fieldset>
    <p v-if="result && !result.ok" class="notice notice--error small" role="status">{{ result.message }}</p>
    <div class="row">
      <button type="button" class="btn btn--ghost btn--sm" @click="emit('cancel')">Отмена</button>
      <button type="submit" class="btn btn--primary btn--sm" :disabled="pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : "Сохранить" }}</button>
    </div>
  </form>
</template>
