<script setup lang="ts">
import { computed } from "vue";
import { FACULTY_OPTIONS, type FacultyFilter } from "../../shared/faculty.ts";

const props = defineProps<{ counts?: Partial<Record<string, number>> }>();
const model = defineModel<FacultyFilter>({ required: true });

const options = computed(() =>
  FACULTY_OPTIONS.map((option) => {
    const count = option.value ? props.counts?.[option.value] : undefined;
    return { ...option, label: count === undefined ? option.label : `${option.label} · ${count}` };
  }),
);
</script>

<template>
  <label class="field field--inline">
    <span class="sr-only">Факультет</span>
    <select v-model="model" class="select select--sm" aria-label="Факультет">
      <option v-for="option in options" :key="option.value" :value="option.value">{{ option.label }}</option>
    </select>
  </label>
</template>
