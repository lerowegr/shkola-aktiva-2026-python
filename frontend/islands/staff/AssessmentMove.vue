<script setup lang="ts">
import { computed, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";
import { mskDay, mskFormat, mskTime } from "../../shared/moscow.ts";

const props = defineProps<{
  applicationId: string;
  name: string;
  currentSessionId: string;
  targets: { id: string; title: string; startsAt: string; reserve: boolean }[];
}>();
const emit = defineEmits<{ done: [result: ActionResult] }>();

const to = ref("");
const notify = ref(true);
const pending = ref(false);

const options = computed(() => props.targets.filter((target) => target.id !== props.currentSessionId));
const label = computed(() => {
  if (to.value === "reserve") return "в очередь на резервный день";
  if (to.value === "cant") return "в «не придёт»";
  const target = props.targets.find((item) => item.id === to.value);
  return target ? `на «${target.title}» (${mskDay(target.startsAt)}, ${mskTime(target.startsAt)})` : "";
});

async function move() {
  if (pending.value) return;
  pending.value = true;
  try {
    const result = await apiFetch("/api/staff/assessment/move", {
      method: "POST",
      body: { applicationId: props.applicationId, to: to.value, notify: notify.value },
    });
    to.value = "";
    emit("done", result.ok ? result.data : { ok: false, message: result.data.message });
  } finally {
    pending.value = false;
  }
}
</script>

<template>
  <div class="stack stack--sm" style="min-width: 0">
    <select v-model="to" class="select select--sm" :disabled="pending" :aria-label="`Перенести: ${name}`">
      <option value="" disabled>Перенести…</option>
      <option v-for="target in options" :key="target.id" :value="target.id">
        {{ target.reserve ? "Резервный день" : "Время" }}: {{ mskTime(target.startsAt) }}, {{ mskFormat(target.startsAt, "d MMM") }} — {{ target.title }}
      </option>
      <option value="reserve">В очередь на резервный день</option>
      <option value="cant">Не придёт</option>
    </select>
    <div v-if="to" class="inline-confirm" role="alertdialog" :aria-label="`Перенести ${name}?`">
      <p class="strong small">Перенести {{ name }} {{ label }}?</p>
      <label v-if="to !== 'cant'" class="check">
        <input v-model="notify" type="checkbox" class="check-input" />
        <span class="check-box" aria-hidden="true">✓</span>
        <span class="check-label">Сообщить кандидату (придёт сразу)</span>
      </label>
      <div class="row">
        <button type="button" class="btn btn--primary btn--sm" :disabled="pending" @click="move">Да, перенести</button>
        <button type="button" class="btn btn--ghost btn--sm" @click="to = ''">Отмена</button>
      </div>
    </div>
  </div>
</template>
