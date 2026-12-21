<script setup lang="ts">
import { ref } from "vue";

import { apiGet, unwrapKey } from "@shared/api";
import type { CandidateAssessment, CurrentUser } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import AssessmentCard from "./AssessmentCard.vue";
import UiButton from "../ui/UiButton.vue";

const props = defineProps<{
  user: CurrentUser;
  assessment?: { assessment?: CandidateAssessment | null } | CandidateAssessment | null;
}>();

const co = ref<CandidateAssessment | null>(unwrapKey<CandidateAssessment>(props.assessment, "assessment"));
const refreshing = ref(false);
const error = ref<string | null>(null);

async function refresh(): Promise<void> {
  refreshing.value = true;
  error.value = null;
  try {
    const response = await apiGet<unknown>("/api/cabinet/assessment");
    co.value = unwrapKey<CandidateAssessment>(response, "assessment");
  } catch (reason) {
    error.value = reason instanceof Error ? reason.message : "Не удалось обновить центр оценки.";
  } finally {
    refreshing.value = false;
  }
}
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-8">
      <div class="flex flex-col gap-1">
        <a href="/cabinet" class="text-ink-soft hover:text-ink text-sm">← Кабинет</a>
        <h1 class="font-display text-3xl">{{ co?.title ?? "Центр оценки" }}</h1>
      </div>

      <div v-if="error" class="bg-card border-line flex flex-wrap items-center justify-between gap-3 rounded-3xl border p-5 text-sm" role="alert">
        <span class="text-danger">{{ error }}</span>
        <UiButton variant="ghost" :pending="refreshing" class="w-auto px-4" @click="refresh">Повторить</UiButton>
      </div>
      <p v-if="refreshing" class="text-ink-soft text-sm" role="status">Обновляем данные…</p>

      <p v-if="!co && !refreshing" class="bg-card border-line rounded-3xl border p-5 text-sm">
        Центр оценки откроется после отправки анкеты с домашним заданием.
      </p>
      <AssessmentCard v-else-if="co" :co="co" @changed="refresh" />
    </main>
  </div>
</template>
