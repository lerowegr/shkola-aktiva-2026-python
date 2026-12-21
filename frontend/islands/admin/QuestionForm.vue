<script setup lang="ts">
import { computed, reactive, ref, watch } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";

interface Question {
  id?: string;
  section: string;
  type: "SHORT_TEXT" | "LONG_TEXT" | "SINGLE_CHOICE" | "MULTI_CHOICE" | "URL";
  label: string;
  help: string | null;
  required: boolean;
  options: string[];
  maxLength: number | null;
  minLength?: number | null;
  format?: Format | null;
  answers?: number;
}
type Format = "DIGITS" | "GROUP" | "PHONE" | "VK" | "TELEGRAM";

const props = defineProps<{ question: Question | null; sections: string[]; section?: string }>();
const emit = defineEmits<{ saved: []; cancel: [] }>();

const form = reactive({
  section: props.question?.section ?? props.section ?? props.sections.at(-1) ?? "Вопросы",
  type: props.question?.type ?? "LONG_TEXT",
  label: props.question?.label ?? "",
  help: props.question?.help ?? "",
  required: props.question?.required ?? true,
  options: (props.question?.options ?? []).join("\n"),
  maxLength: props.question?.maxLength ?? 3000,
  minLength: props.question ? (props.question.minLength ?? 0) : 200,
  format: (props.question?.format ?? "") as Format | "",
});
const pending = ref(false);
const result = ref<ActionResult | null>(null);

const FORMATS = [
  { key: "", label: "Любой текст" },
  { key: "DIGITS", label: "Только цифры" },
  { key: "GROUP", label: "Номер группы — Ю26-3В или ТЦБМ23-2" },
  { key: "PHONE", label: "Телефон — +7 (XXX) XXX-XX-XX" },
  { key: "VK", label: "ВКонтакте — ссылка на vk.ru" },
  { key: "TELEGRAM", label: "Telegram — @ник" },
] as const;
const TYPES = [
  { key: "SHORT_TEXT", label: "Строка" },
  { key: "LONG_TEXT", label: "Развёрнутый ответ" },
  { key: "SINGLE_CHOICE", label: "Один вариант" },
  { key: "MULTI_CHOICE", label: "Несколько вариантов" },
  { key: "URL", label: "Ссылка" },
] as const;

watch(
  () => form.type,
  (type) => {
    if (props.question) return;
    form.minLength = type === "LONG_TEXT" ? 200 : 0;
    if (type !== "SHORT_TEXT") form.format = "";
  },
);

const choice = computed(() => form.type === "SINGLE_CHOICE" || form.type === "MULTI_CHOICE");
const locked = computed(() => (props.question?.answers ?? 0) > 0);

async function submit() {
  if (pending.value) return;
  pending.value = true;
  const response = await apiFetch<ActionResult>("/api/admin/forms/question", {
    method: "POST",
    body: {
      id: props.question?.id,
      section: form.section,
      type: form.type,
      label: form.label,
      help: form.help || null,
      required: form.required,
      options: choice.value ? form.options.split("\n") : [],
      maxLength: choice.value ? null : form.maxLength || null,
      minLength: choice.value ? null : form.minLength || null,
      format: form.type === "SHORT_TEXT" && form.format ? form.format : null,
    },
  });
  pending.value = false;
  result.value = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось сохранить." };
  if (result.value.ok) emit("saved");
}
</script>

<template>
  <form class="subcard stack stack--sm" @submit.prevent="submit">
    <label class="field"><span class="field-label">Вопрос</span><input v-model="form.label" class="input" required /></label>
    <label class="field">
      <span class="field-label">Подсказка или текст задания — необязательно</span>
      <textarea v-model="form.help" class="textarea" rows="3" maxlength="5000" />
      <span class="field-hint">Переписку можно показать как чат: строки «[чат]» и «[/чат]», внутри — «Имя: сообщение». Строка «# …» — заголовок.</span>
    </label>
    <div class="form-grid form-grid--2">
      <label class="field">
        <span class="field-label">Раздел</span>
        <select v-model="form.section" class="select">
          <option v-for="item in sections" :key="item" :value="item">{{ item }}</option>
          <option v-if="!sections.includes(form.section)" :value="form.section">{{ form.section }}</option>
        </select>
      </label>
      <label class="field">
        <span class="field-label">Вид ответа</span>
        <select v-model="form.type" class="select" :disabled="locked">
          <option v-for="type in TYPES" :key="type.key" :value="type.key">{{ type.label }}</option>
        </select>
        <span v-if="locked" class="field-hint">На вопрос уже отвечали — вид не меняется.</span>
      </label>
    </div>
    <label v-if="choice" class="field">
      <span class="field-label">Варианты — каждый с новой строки</span>
      <textarea v-model="form.options" class="textarea" rows="4" />
    </label>
    <template v-else>
      <label v-if="form.type === 'SHORT_TEXT'" class="field">
        <span class="field-label">Формат ответа</span>
        <select v-model="form.format" class="select" :disabled="locked">
          <option v-for="item in FORMATS" :key="item.key" :value="item.key">{{ item.label }}</option>
        </select>
        <span class="field-hint">
          {{ locked ? "На вопрос уже отвечали — формат не меняется." : "Сайт проверит ответ и приведёт к единому виду: vk.com/ivan → https://vk.ru/ivan." }}
        </span>
      </label>
      <div class="form-grid form-grid--2">
        <label class="field">
          <span class="field-label">Не короче, знаков — пусто, если неважно</span>
          <input class="input" inputmode="numeric" :value="String(form.minLength || '')" @input="form.minLength = Number(($event.target as HTMLInputElement).value) || 0" />
        </label>
        <label class="field">
          <span class="field-label">Не длиннее, знаков</span>
          <input class="input" inputmode="numeric" :value="String(form.maxLength ?? '')" @input="form.maxLength = Number(($event.target as HTMLInputElement).value) || 0" />
        </label>
      </div>
    </template>
    <label class="check">
      <input v-model="form.required" type="checkbox" class="check-input" />
      <span class="check-box" aria-hidden="true">✓</span>
      <span class="check-label">Обязательный вопрос</span>
    </label>
    <p v-if="result && !result.ok" class="notice notice--error small" role="status">{{ result.message }}</p>
    <div class="row">
      <button type="button" class="btn btn--ghost btn--sm" @click="emit('cancel')">Отмена</button>
      <button type="submit" class="btn btn--primary btn--sm" :disabled="pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : "Сохранить" }}</button>
    </div>
  </form>
</template>
