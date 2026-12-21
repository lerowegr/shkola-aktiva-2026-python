<script setup lang="ts">
import { computed } from "vue";
import { avatarTone } from "../../shared/avatar.ts";

const props = withDefaults(defineProps<{ seed: string; text: string; size?: "sm" | "md"; src?: string | null }>(), {
  size: "sm",
  src: null,
});
const tones = computed(() => avatarTone(props.seed));
</script>

<template>
  <span class="avatar" :class="[tones, size === 'md' ? 'avatar--lg' : '']" aria-hidden="true">
    <img v-if="src" :src="src" alt="" loading="lazy" />
    <template v-else>{{ text }}</template>
  </span>
</template>
