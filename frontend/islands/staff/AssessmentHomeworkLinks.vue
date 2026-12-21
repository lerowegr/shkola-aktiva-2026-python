<script setup lang="ts">
export interface HomeworkLink {
  label: string;
  url: string;
}
defineProps<{ links: HomeworkLink[]; name: string }>();
</script>

<template>
  <div class="row" style="gap: 0.25rem">
    <a
      v-for="(link, index) in links"
      :key="link.url"
      class="link"
      :href="link.url"
      target="_blank"
      rel="noopener noreferrer"
      :title="link.label"
      :aria-label="`${name}: ${link.label} (в новой вкладке)`"
    >
      {{ links.length === 1 ? "ДЗ" : `ДЗ ${index + 1}` }}
    </a>
    <span v-if="!links.length" class="muted xs">Нет ссылки на ДЗ</span>
  </div>
</template>
