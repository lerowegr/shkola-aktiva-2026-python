<script setup lang="ts">
import { reactive, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";

export interface AssessmentGroup {
  id: string;
  title: string;
  faculty: string | null;
  experts: { id: string; name: string }[];
}
const FACULTIES = ["МЭО", "СНиМК", "ВШУ", "НАБ", "ИТиАБД", "ФЭБ", "ЮФ", "ФФ"];

const props = defineProps<{
  group: AssessmentGroup | null;
  sessionId: string;
  faculties: string[];
  reserve: boolean;
  pool: { id: string; name: string }[];
  suggestedTitle: string;
}>();
const emit = defineEmits<{ saved: []; cancel: [] }>();

const form = reactive({
  title: props.group?.title ?? props.suggestedTitle,
  faculty: props.group?.faculty ?? (props.faculties.length === 1 ? props.faculties[0]! : ""),
  experts: props.group?.experts.map((expert) => expert.id) ?? [],
});
const pending = ref(false);
const result = ref<ActionResult | null>(null);

async function post(url: string, body: Record<string, unknown>) {
  const response = await apiFetch<ActionResult>(url, { method: "POST", body });
  return response.ok ? response.data : { ok: false, message: response.data.message || "Не удалось сохранить." };
}

async function save() {
  if (pending.value) return;
  pending.value = true;
  try {
    const saved = await post("/api/staff/assessment/group", {
      ...(props.group ? { id: props.group.id } : {}),
      sessionId: props.sessionId,
      title: form.title,
      ...(form.faculty ? { faculty: form.faculty } : props.reserve || props.group?.faculty === null ? { faculty: null } : {}),
    });
    if (!saved.ok) {
      result.value = saved;
      return;
    }
    const id = props.group?.id ?? String(saved.id);
    const before = [...(props.group?.experts.map((expert) => expert.id) ?? [])].sort().join();
    if (before !== [...form.experts].sort().join()) {
      const experts = await post("/api/staff/assessment/experts", { groupId: id, userIds: form.experts });
      if (!experts.ok) {
        result.value = experts;
        return;
      }
    }
    result.value = null;
    emit("saved");
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <form class="stack" @submit.prevent="save">
    <label class="field">
      <span class="field-label">Название подгруппы</span>
      <input v-model="form.title" class="input" maxlength="80" placeholder="Подгруппа 1" required />
    </label>
    <label class="field">
      <span class="field-label">Факультет подгруппы</span>
      <select v-model="form.faculty" class="select" :required="!reserve && (!group || group.faculty !== null)" aria-label="Факультет подгруппы">
        <option value="" :disabled="!reserve">{{ reserve ? "Резерв — все факультеты" : group && group.faculty === null ? "Историческая общая подгруппа" : "Выберите факультет" }}</option>
        <option v-for="faculty in faculties.length ? faculties : FACULTIES" :key="faculty" :value="faculty">{{ faculty }}</option>
      </select>
      <span v-if="reserve" class="field-hint">«Резерв — все факультеты» — общая подгруппа: в неё можно положить кандидата любого факультета. Иначе — только своего факультета.</span>
      <span v-else class="field-hint">Переносы разрешены только между подгруппами одного времени и факультета.</span>
    </label>
    <fieldset class="stack stack--sm">
      <legend class="small strong">Эксперты — оценивают всех кандидатов подгруппы</legend>
      <p v-if="pool.length === 0" class="muted small">Мастеров отбора пока нет — их добавляют в «Админка → Люди».</p>
      <div class="grid-2">
        <label v-for="person in pool" :key="person.id" class="check">
          <input v-model="form.experts" type="checkbox" :value="person.id" class="check-input" />
          <span class="check-box" aria-hidden="true">✓</span>
          <span class="check-label">{{ person.name }}</span>
        </label>
      </div>
    </fieldset>
    <p v-if="result && !result.ok" class="notice notice--error small" role="status">{{ result.message }}</p>
    <div class="row">
      <button type="submit" class="btn btn--primary btn--inline" :disabled="pending" :aria-busy="pending">{{ pending ? "Сохраняем…" : group ? "Сохранить" : "Создать подгруппу" }}</button>
      <button type="button" class="btn btn--ghost btn--inline" @click="emit('cancel')">Отмена</button>
    </div>
  </form>
</template>
