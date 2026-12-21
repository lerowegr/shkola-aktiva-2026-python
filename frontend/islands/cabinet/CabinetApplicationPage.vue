<script setup lang="ts">
import { CheckCircle2 } from "lucide-vue-next";
import { computed, reactive, ref, watch } from "vue";

import { apiGet, apiPost, unwrapKey } from "@shared/api";
import { useAction } from "@shared/action";
import { useAutosave } from "@shared/autosave";
import type { AnswerValue } from "@shared/lib/applications/form";
import { mskFormat } from "@shared/moscow";
import type { ActionResult, CandidateApplication, CurrentUser } from "@shared/types";
import AppHeader from "./AppHeader.vue";
import FormQuestion from "../form/Question.vue";
import FormWizard from "../form/Wizard.vue";
import UiButton from "../ui/UiButton.vue";

type ProfileField = "lastName" | "firstName" | "middleName" | "studentId";
interface SendResult {
  ok: boolean;
  message?: string;
  problems?: { field: string; message: string }[];
}

const props = defineProps<{
  user: CurrentUser;
  application?: { data?: CandidateApplication | null } | CandidateApplication | null;
}>();

const app = ref<CandidateApplication | null>(unwrapKey<CandidateApplication>(props.application, "data"));
const loading = ref(false);
const loadError = ref<string | null>(null);

const profile = reactive({ lastName: "", firstName: "", middleName: "", studentId: "" });
const answers = ref<Record<string, AnswerValue>>({});

watch(
  app,
  (value) => {
    if (!value) return;
    Object.assign(profile, value.application.profile);
    answers.value = { ...value.application.answers };
  },
  { immediate: true },
);

const editable = computed(() => app.value?.editable ?? false);
const showAnswers = ref(false);
const autosave = useAutosave();
const submit = useAction("/api/cabinet/application/submit");

async function refresh(): Promise<void> {
  loading.value = true;
  loadError.value = null;
  try {
    const response = await apiGet<unknown>("/api/cabinet/application");
    app.value = unwrapKey<CandidateApplication>(response, "data");
  } catch (error) {
    loadError.value = error instanceof Error ? error.message : "Не удалось загрузить анкету.";
  } finally {
    loading.value = false;
  }
}

function saveAnswer(questionId: string, value: AnswerValue | undefined): void {
  answers.value = { ...answers.value, [questionId]: value ?? "" };
  autosave.schedule(`q:${questionId}`, () =>
    apiPost<ActionResult>("/api/cabinet/application/answer", { questionId, value: value ?? "" }),
  );
}

function saveProfile(field: ProfileField, value: string): void {
  profile[field] = value;
  autosave.schedule(`p:${field}`, () =>
    apiPost<ActionResult>("/api/cabinet/application/profile", { [field]: value }),
  );
}

const sections = computed(() => {
  let number = 0;
  return (app.value?.sections ?? []).map((section) => ({
    ...section,
    items: (app.value?.questions ?? [])
      .filter((question) => question.section === section.title)
      .map((question) => ({ number: ++number, question })),
  }));
});

async function send(): Promise<SendResult> {
  if (submit.pending.value) return { ok: false, message: "Отправка уже идёт — подождите." };
  const result = await submit.submit({});
  if (result.ok) {
    await refresh();
    const reduced = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
  }
  return result as SendResult;
}

function day(value: string | null): string {
  return value ? mskFormat(value, "d MMMM, HH:mm") : "";
}
</script>

<template>
  <div class="pb-16">
    <AppHeader :user="user" />

    <main class="mx-auto flex max-w-3xl flex-col gap-6 px-4 py-8">
      <a href="/cabinet" class="text-ink-soft hover:text-ink text-sm">← Кабинет</a>

      <div v-if="loading && !app" class="flex flex-col gap-3" role="status" aria-live="polite">
        <div class="bg-line/60 h-8 w-40 animate-pulse rounded-full" aria-hidden="true" />
        <div class="bg-line/60 h-40 animate-pulse rounded-3xl" aria-hidden="true" />
        <span class="sr-only">Загружаем анкету…</span>
      </div>

      <div v-else-if="loadError && !app" class="bg-card border-line flex flex-col gap-3 rounded-3xl border p-5" role="alert">
        <p class="text-danger text-sm">{{ loadError }}</p>
        <UiButton variant="ghost" :pending="loading" @click="refresh">Попробовать ещё раз</UiButton>
      </div>

      <div v-else-if="!app" class="text-ink-soft">Отбор ещё не начался.</div>

      <template v-else>
        <div class="flex flex-col gap-2">
          <h1 class="font-display text-3xl">Анкета</h1>
          <p class="text-ink-soft">{{ app.seasonTitle }}</p>
        </div>

        <div v-if="loadError" class="bg-danger/10 text-danger flex flex-wrap items-center justify-between gap-2 rounded-2xl px-4 py-3 text-sm" role="alert">
          <span>{{ loadError }}</span>
          <button type="button" class="font-semibold underline" @click="refresh">Повторить</button>
        </div>

        <div v-if="app.application.status === 'SUBMITTED'" class="bg-brand-green-soft flex flex-col gap-4 rounded-3xl p-5 sm:p-6">
          <div class="flex items-start gap-3">
            <CheckCircle2 class="text-ok size-7 shrink-0" aria-hidden="true" />
            <div class="flex flex-col gap-1">
              <p class="font-display text-xl">Вы уже заполнили анкету ✨</p>
              <p class="text-ink-soft text-sm">
                Анкета и домашнее задание отправлены {{ day(app.application.submittedAt) }}. Изменить их уже нельзя — и не
                нужно. Дальше — центр оценки и собеседование: приглашения придут сюда и в Telegram. Ждите!
              </p>
            </div>
          </div>
          <div class="flex flex-wrap gap-2">
            <UiButton href="/cabinet" class="w-auto px-5 text-sm">В кабинет</UiButton>
            <UiButton variant="ghost" class="w-auto px-5 text-sm" @click="showAnswers = !showAnswers">
              {{ showAnswers ? "Скрыть мои ответы" : "Посмотреть мои ответы" }}
            </UiButton>
          </div>
        </div>
        <div v-else-if="app.stage.state === 'upcoming'" class="bg-brand-yellow-soft rounded-3xl p-5">
          <p class="font-semibold">Приём анкет ещё не открыт</p>
          <p class="text-ink-soft text-sm">
            {{ app.stage.opensAt ? `Откроется ${day(app.stage.opensAt)}.` : "Дату открытия объявим скоро." }}
          </p>
        </div>
        <div v-else-if="app.stage.state === 'closed'" class="bg-brand-red-soft rounded-3xl p-5">
          <p class="font-semibold">Приём анкет закрыт</p>
          <p class="text-ink-soft text-sm">Анкета не была отправлена до дедлайна.</p>
        </div>
        <p v-else-if="app.stage.closesAt" class="text-ink-soft text-sm">
          Отправить нужно до {{ day(app.stage.closesAt) }}. Ответы сохраняются сами — можно вернуться позже.
        </p>

        <FormWizard
          v-if="editable"
          :questions="app.questions"
          :sections="app.sections"
          :answers="answers"
          :profile="profile"
          :save-state="autosave.state.value"
          :save-error="autosave.error.value"
          :sending="submit.pending.value"
          :flush="autosave.flush"
          :send="send"
          @answer="saveAnswer"
          @profile="saveProfile"
        />

        <template v-else-if="app.application.status !== 'SUBMITTED' || showAnswers">
          <section class="bg-card border-line grid gap-3 rounded-3xl border p-4 sm:grid-cols-2 sm:p-5">
            <p class="flex flex-col">
              <span class="text-ink-soft text-sm">ФИО</span>
              <span>{{ [profile.lastName, profile.firstName, profile.middleName].filter(Boolean).join(" ") || "—" }}</span>
            </p>
            <p class="flex flex-col">
              <span class="text-ink-soft text-sm">Студенческий билет</span>
              <span>{{ profile.studentId || "—" }}</span>
            </p>
          </section>
          <section v-for="section in sections" :key="section.title" class="flex flex-col gap-3">
            <h2 class="font-display text-lg">{{ section.title }}</h2>
            <FormQuestion
              v-for="item in section.items"
              :key="item.question.id"
              :number="item.number"
              :question="item.question"
              readonly
              :model-value="answers[item.question.id]"
            />
          </section>
        </template>
      </template>
    </main>
  </div>
</template>
