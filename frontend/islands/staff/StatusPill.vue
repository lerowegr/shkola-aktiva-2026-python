<script setup lang="ts">
import { computed } from "vue";
import type { ReviewStatus } from "../../shared/review.ts";

const props = defineProps<{ status: ReviewStatus }>();
const LABEL: Record<ReviewStatus, string> = { new: "Не проверена", progress: "В работе", done: "Проверена" };
const tone = computed(() => (props.status === "done" ? "pill--done" : props.status === "progress" ? "pill--progress" : "pill--new"));
</script>

<template>
  <span class="pill pill--status" :class="tone">
    <span class="pill-dot" aria-hidden="true"></span>
    {{ LABEL[status] }}
  </span>
</template>
