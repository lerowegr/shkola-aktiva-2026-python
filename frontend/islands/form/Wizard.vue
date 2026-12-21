<script setup lang="ts">
import { ArrowLeft, ArrowRight, CloudCheck, CloudOff, LoaderCircle, Pencil, Send } from "lucide-vue-next";
import { computed, nextTick, onBeforeUnmount, onMounted, ref } from "vue";

import { queryValue, setQueryValue, onPopState } from "@shared/browser";
import { stepProblems, type AnswerValue, type SubmitProblem } from "@shared/lib/applications/form";
import UiButton from "../ui/UiButton.vue";
import UiInput from "../ui/UiInput.vue";
import FormQuestion from "./Question.vue";

/**
 * Анкета по шагам (порт FormWizard.vue): раздел за экран, «Назад»/«Далее»,
 * шаг в адресе `?step=2`, проверка раздела перед переходом, последний шаг —
 * проверка всех ответов и отправка.
 */
interface Question {
  id: string;
  section: string;
  type: "SHORT_TEXT" | "LONG_TEXT" | "SINGLE_CHOICE" | "MULTI_CHOICE" | "URL";
  label: string;
  help: string | null;
  required: boolean;
  options: string[];
  maxLength: number | null;
  minLength: number | null;
  format: "DIGITS" | "GROUP" | "PHONE" | "VK" | "TELEGRAM" | null;
}
interface Profile {
  lastName: string;
  firstName: string;
  middleName: string;
  studentId: string;
}
type ProfileField = keyof Profile;
interface SendResult {
  ok: boolean;
  message?: string;
  problems?: SubmitProblem[];
}

const props = defineProps<{
  questions: Question[];
  sections: { title: string; description: string | null; homework?: boolean }[];
  answers: Record<string, AnswerValue>;
  profile: Profile;
  saveState?: "idle" | "saving" | "saved" | "error";
  saveError?: string | null;
  sending?: boolean;
  flush: () => Promise<void>;
  send: () => Promise<SendResult>;
}>();
const emit = defineEmits<{ answer: [id: string, value: AnswerValue | undefined]; profile: [field: ProfileField, value: string] }>();

const PROFILE_FIELDS = [
  { key: "lastName", label: "Фамилия", auto: "family-name", mode: "text" },
  { key: "firstName", label: "Имя", auto: "given-name", mode: "text" },
  { key: "middleName", label: "Отчество — необязательно", auto: "additional-name", mode: "text" },
  { key: "studentId", label: "Номер студенческого билета", auto: "off", mode: "numeric" },
] as const;

const steps = computed(() => {
  let number = 0;
  return props.sections
    .map((section, index) => {
      const questions = props.questions.filter((question) => question.section === section.title);
      const items = questions.map((question) => ({ question, number: ++number }));
      const fields = [...(index === 0 ? PROFILE_FIELDS.map((field) => field.key) : []), ...questions.map((q) => q.id)];
      return { ...section, items, fields, withProfile: index === 0 };
    })
    .filter((step) => step.items.length > 0 || step.withProfile);
});
const total = computed(() => steps.value.length);

const errors = ref<Record<string, string>>({});

function problemsOf(index: number): SubmitProblem[] {
  const step = steps.value[index];
  return step ? stepProblems(props.questions, props.answers, props.profile, step.fields) : [];
}

function firstOpenStep(): number {
  const open = steps.value.findIndex((_, index) => problemsOf(index).length > 0);
  return open === -1 ? total.value : open;
}

// Стартовый шаг считаем один раз: пока человек печатает, анкета не прыгает.
const initial = firstOpenStep();
const rawStep = ref<string | null>(queryValue("step"));

function readStep(raw: string | null): number | null {
  if (raw === null || raw === "") return null;
  const value = Number(raw);
  if (Number.isInteger(value) && value >= 1 && value <= total.value + 1) return value - 1;
  return null;
}

const current = computed(() => readStep(rawStep.value) ?? initial);
const reviewing = computed(() => current.value >= total.value);
const step = computed(() => steps.value[current.value]);

const syncStep = () => {
  rawStep.value = queryValue("step");
};
let offPop: (() => void) | null = null;
onMounted(() => {
  if (!queryValue("step")) {
    setQueryValue("step", String(initial + 1), true);
    rawStep.value = String(initial + 1);
  }
  offPop = onPopState(syncStep);
});
onBeforeUnmount(() => offPop?.());

async function go(index: number): Promise<void> {
  errors.value = {};
  setQueryValue("step", String(index + 1));
  rawStep.value = String(index + 1);
  const reduced = typeof window !== "undefined" && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  window.scrollTo({ top: 0, behavior: reduced ? "auto" : "smooth" });
}

function showProblems(problems: SubmitProblem[]): void {
  errors.value = Object.fromEntries(problems.map((problem) => [problem.field, problem.message]));
  const first = problems[0];
  if (!first) return;
  void nextTick(() => {
    const target = document.getElementById(first.field in props.profile ? `p-${first.field}` : `q-${first.field}`);
    target?.scrollIntoView({ behavior: "smooth", block: "center" });
    target?.querySelector<HTMLElement>("input, textarea, button")?.focus({ preventScroll: true });
  });
}

const checking = ref(false);
const savingDraft = ref(false);
const draftMessage = ref<string | null>(null);
async function saveDraft(): Promise<void> {
  if (savingDraft.value) return;
  savingDraft.value = true;
  draftMessage.value = null;
  try {
    await props.flush();
    if (props.saveState === "error") return;
    draftMessage.value = "Анкета сохранена. Можно вернуться позже, добавить домашнее задание и отправить всё вместе до дедлайна.";
  } catch {
    draftMessage.value = "Не удалось сохранить анкету. Проверь интернет и попробуй ещё раз, прежде чем закрывать страницу.";
  } finally {
    savingDraft.value = false;
  }
}
async function next(): Promise<void> {
  if (checking.value) return;
  checking.value = true;
  try {
    await props.flush();
    const problems = problemsOf(current.value);
    if (problems.length > 0) {
      showProblems(problems);
      return;
    }
    await go(current.value + 1);
  } finally {
    checking.value = false;
  }
}

function setAnswer(id: string, value: AnswerValue | undefined): void {
  if (id in errors.value) errors.value = Object.fromEntries(Object.entries(errors.value).filter(([key]) => key !== id));
  emit("answer", id, value);
}
function setProfile(field: ProfileField, value: string): void {
  if (field in errors.value) errors.value = Object.fromEntries(Object.entries(errors.value).filter(([key]) => key !== field));
  emit("profile", field, value);
}

const confirming = ref(false);
const sendProblem = ref<string | null>(null);
const brokenSteps = computed(() => steps.value.map((_, index) => problemsOf(index).length > 0));

async function submit(): Promise<void> {
  if (props.sending) return;
  sendProblem.value = null;
  await props.flush();
  const result = await props.send();
  confirming.value = false;
  if (result.ok) return;
  sendProblem.value = result.message ?? "Не получилось отправить. Попробуйте ещё раз.";
  const field = result.problems?.[0]?.field;
  const index = field ? steps.value.findIndex((item) => item.fields.includes(field)) : -1;
  if (index !== -1) {
    await go(index);
    showProblems(result.problems!.filter((problem) => steps.value[index]!.fields.includes(problem.field)));
  }
}

const shown = (value: AnswerValue | undefined) => (Array.isArray(value) ? value.join(", ") : (value ?? "")) || "Нет ответа";
</script>

<template>
  <div class="flex flex-col gap-6" :data-autosave-state="saveState" :data-dirty="saveState === 'saving' || saveState === 'error' ? 'true' : undefined">
    <div class="flex flex-col gap-2">
      <div class="text-ink-soft flex items-center justify-between gap-3 text-sm">
        <span>{{ reviewing ? "Проверка перед отправкой" : `Шаг ${current + 1} из ${total}` }}</span>
        <span class="flex items-center gap-1.5" aria-live="polite">
          <template v-if="saveState === 'saving'"><LoaderCircle class="size-4 animate-spin" aria-hidden="true" /> Сохраняем…</template>
          <template v-else-if="saveState === 'error'">
            <CloudOff class="text-danger size-4" aria-hidden="true" /><span class="text-danger">{{ saveError }}</span>
          </template>
          <template v-else-if="saveState === 'saved'"><CloudCheck class="text-ok size-4" aria-hidden="true" /> Сохранено</template>
        </span>
      </div>
      <div class="bg-card border-line flex gap-1 rounded-full border p-1" aria-hidden="true">
        <span
          v-for="index in total + 1"
          :key="index"
          class="h-1.5 flex-1 rounded-full transition-colors"
          :class="index - 1 <= current ? 'bg-accent' : 'bg-paper'"
        />
      </div>
    </div>

    <section v-if="!reviewing && step" class="flex flex-col gap-4" :aria-label="step.title">
      <div class="flex flex-col gap-2">
        <h2 class="font-display text-2xl">{{ step.title }}</h2>
        <p v-if="step.description" class="text-ink-soft whitespace-pre-line">{{ step.description }}</p>
      </div>

      <div v-if="step.withProfile" class="bg-card border-line grid gap-4 rounded-3xl border p-4 sm:grid-cols-2 sm:p-5">
        <div v-for="field in PROFILE_FIELDS" :id="`p-${field.key}`" :key="field.key">
          <UiInput
            :model-value="profile[field.key]"
            :label="field.label"
            :autocomplete="field.auto"
            :inputmode="field.mode"
            :hint="errors[field.key]"
            :invalid="!!errors[field.key]"
            @update:model-value="setProfile(field.key, $event)"
          />
        </div>
      </div>

      <FormQuestion
        v-for="item in step.items"
        :key="item.question.id"
        :number="item.number"
        :question="item.question"
        :error="errors[item.question.id]"
        :homework="step.homework"
        :model-value="answers[item.question.id]"
        @update:model-value="setAnswer(item.question.id, $event)"
      />

      <div class="flex flex-col gap-2 sm:flex-row">
        <div v-if="current > 0" class="sm:w-40 sm:shrink-0">
          <UiButton variant="ghost" @click="go(current - 1)"><ArrowLeft class="size-5" aria-hidden="true" /> Назад</UiButton>
        </div>
        <UiButton :pending="checking" @click="next">
          {{ current + 1 === total ? "Проверить ответы" : "Далее" }} <ArrowRight class="size-5" aria-hidden="true" />
        </UiButton>
      </div>
    </section>

    <section v-else class="flex flex-col gap-4" aria-label="Проверка ответов">
      <div class="flex flex-col gap-2">
        <h2 class="font-display text-2xl">Проверь ответы</h2>
        <p class="text-ink-soft">После отправки изменить их будет нельзя.</p>
      </div>

      <article
        v-for="(item, index) in steps"
        :key="item.title"
        class="bg-card flex flex-col gap-3 rounded-3xl border p-4 sm:p-5"
        :class="brokenSteps[index] ? 'border-danger' : 'border-line'"
      >
        <div class="flex items-start justify-between gap-3">
          <h3 class="font-display text-lg">{{ item.title }}</h3>
          <button type="button" class="text-accent flex shrink-0 items-center gap-1 text-sm font-medium hover:underline" @click="go(index)">
            <Pencil class="size-4" aria-hidden="true" /> {{ brokenSteps[index] ? "Исправить" : "Изменить" }}
          </button>
        </div>
        <dl class="flex flex-col gap-3 text-sm">
          <template v-if="item.withProfile">
            <div>
              <dt class="text-ink-soft">ФИО</dt>
              <dd>{{ [profile.lastName, profile.firstName, profile.middleName].filter(Boolean).join(" ") || "—" }}</dd>
            </div>
            <div>
              <dt class="text-ink-soft">Студенческий билет</dt>
              <dd>{{ profile.studentId || "—" }}</dd>
            </div>
          </template>
          <div v-for="entry in item.items" :key="entry.question.id">
            <dt class="text-ink-soft">{{ entry.number }}. {{ entry.question.label }}</dt>
            <dd class="whitespace-pre-line break-words">{{ shown(answers[entry.question.id]) }}</dd>
          </div>
        </dl>
      </article>

      <UiNotice :message="sendProblem" />

      <div class="flex flex-col gap-2 sm:flex-row">
        <div class="sm:w-40 sm:shrink-0">
          <UiButton variant="ghost" @click="go(total - 1)"><ArrowLeft class="size-5" aria-hidden="true" /> Назад</UiButton>
        </div>
        <template v-if="confirming">
          <UiButton variant="ghost" @click="confirming = false">Ещё проверю</UiButton>
          <UiButton :pending="sending" @click="submit">Да, отправить</UiButton>
        </template>
        <UiButton v-else @click="confirming = true"><Send class="size-5" aria-hidden="true" /> Отправить анкету</UiButton>
      </div>
    </section>

    <div class="border-line flex flex-col gap-3 border-t pt-4">
      <p class="text-ink-soft text-sm">Ответы сохраняются автоматически. Домашнее задание можно добавить позже — до отправки анкеты.</p>
      <UiButton variant="ghost" :pending="savingDraft" :disabled="sending || checking" @click="saveDraft">
        <CloudCheck class="size-5 shrink-0" aria-hidden="true" /> Сохранить и продолжить позже
      </UiButton>
      <p v-if="draftMessage" class="text-ink-soft text-sm" role="status">{{ draftMessage }}</p>
    </div>
  </div>
</template>
