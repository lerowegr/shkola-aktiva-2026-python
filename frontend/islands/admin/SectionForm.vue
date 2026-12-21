<script setup lang="ts">
import { reactive, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";

const props = defineProps<{ section: { id: string; title: string; description: string | null; homework?: boolean } | null }>();
const emit = defineEmits<{ saved: []; cancel: [] }>();

const form = reactive({
  title: props.section?.title ?? "",
  description: props.section?.description ?? "",
  homework: props.section?.homework ?? false,
});
const pending = ref(false);
const result = ref<ActionResult | null>(null);

async function submit() {
  if (pending.value) return;
  pending.value = true;
  const response = await apiFetch<ActionResult>("/api/admin/forms/section", {
    method: "POST",
    body: {
      id: props.section?.id,
      title: form.title,
      description: form.description || null,
      homework: form.homework,
    },
  });
  pending.value = false;
  result.value = response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось сохранить." };
  if (result.value.ok) emit("saved");
}
</script>

<template>
  <form class="subcard stack stack--sm" @submit.prevent="submit">
    <label class="field">
      <span class="field-label">Название раздела — заголовок шага</span>
      <input v-model="form.title" class="input" placeholder="Например, Контактная информация" required />
    </label>
    <label class="field">
      <span class="field-label">Описание — кандидат видит его над вопросами раздела</span>
      <textarea v-model="form.description" class="textarea" rows="3" maxlength="1000" placeholder="Зачем этот раздел и как отвечать. Можно оставить пустым." />
    </label>
    <label class="check">
      <input v-model="form.homework" type="checkbox" class="check-input" />
      <span class="check-box" aria-hidden="true">✓</span>
      <span class="check-label">Это домашнее задание — ответы раздела (ссылки на работы) уходят мастеру на проверку ДЗ</span>
    </label>
    <p v-if="section" class="muted xs">Переименование переносит все вопросы раздела.</p>
    <p v-if="result && !result.ok" class="notice notice--error small" role="status">{{ result.message }}</p>
    <div class="row">
      <button type="button" class="btn btn--ghost btn--sm" @click="emit('cancel')">Отмена</button>
      <button type="submit" class="btn btn--primary btn--sm" :disabled="pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : "Сохранить" }}</button>
    </div>
  </form>
</template>
