<script setup lang="ts">
import ShaTest from "./ShaTest.vue";
import type { CurrentUser } from "@/shared/auth/actor";

/** Псевдоним имени компонента из тикета: используется на /test. */
defineProps<{ user?: CurrentUser | null }>();
</script>

<template>
  <ShaTest v-bind="$props" />
</template>
