<script setup lang="ts">
import { BellRing, ChevronRight, MessageCircle, Smile, Trophy } from "lucide-vue-next";
import { computed, ref } from "vue";

import { apiGet, unwrapKey } from "@shared/api";
import { mskFormat, mskTime } from "@shared/moscow";
import type {
  CandidateApplication,
  CandidateAssessment,
  CandidateInterview,
  CurrentUser,
  DailyStatus,
  ParticipationForm,
  Season,
} from "@shared/types";
import AppHeader from "./AppHeader.vue";
import ApplicationCard from "./ApplicationCard.vue";
import AssessmentCard from "./AssessmentCard.vue";
import DemoParticipationInvite from "./DemoParticipationInvite.vue";
import InterviewCard from "./InterviewCard.vue";
import StageTimeline from "./StageTimeline.vue";
import UiButton from "../ui/UiButton.vue";

interface Props {
  user: CurrentUser;
  season?: { season?: Season | null } | Season | null;
  application?: { data?: CandidateApplication | null } | CandidateApplication | null;
  assessment?: { assessment?: CandidateAssessment | null } | CandidateAssessment | null;
  interview?: { interview?: CandidateInterview | null } | CandidateInterview | null;
  daily?: DailyStatus | null;
  participation?: { form?: ParticipationForm | null } | ParticipationForm | null;
  demo?: boolean;
}

const props = defineProps<Props>();

const season = computed(() => unwrapKey<Season>(props.season, "season"));
const app = computed(() => unwrapKey<CandidateApplication>(props.application, "data"));
const assessment = ref<CandidateAssessment | null>(unwrapKey<CandidateAssessment>(props.assessment, "assessment"));
const interview = computed(() => unwrapKey<CandidateInterview>(props.interview, "interview"));
const participationForm = computed(() => unwrapKey<ParticipationForm>(props.participation, "form"));
const daily = computed(() => props.daily ?? null);
const demo = computed(() => props.demo ?? false);

const iv = computed(() => interview.value ?? null);
const co = computed(() => assessment.value ?? null);
const refreshError = ref<string | null>(null);
const refreshing = ref(false);

async function refreshAssessment(): Promise<void> {
  refreshing.value = true;
  refreshError.value = null;
  try {
    const response = await apiGet<unknown>("/api/cabinet/assessment");
    assessment.value = unwrapKey<CandidateAssessment>(response, "assessment");
  } catch (error) {
    refreshError.value = error instanceof Error ? error.message : "Не удалось обновить центр оценки.";
  } finally {
    refreshing.value = false;
  }
}

const HOUR = 60 * 60 * 1000;
const coOver = computed(() => {
  const startsAt = co.value?.invite?.day?.startsAt;
  return Boolean(startsAt && new Date(startsAt).getTime() + 4 * HOUR < Date.now());
});
const ivOver = computed(() =>
  Boolean(iv.value?.booking && new Date(iv.value.booking.endsAt).getTime() < Date.now()),
);
const moment = (value: string) => `${mskFormat(value, "d MMMM")}, ${mskTime(value)}`;

/** Где по каждому этапу сам кандидат — для ленты этапов. */
const personal = computed(() => {
  const result: Record<string, { label: string; tone: "done" | "now" | "wait"; to?: string }> = {};
  const submitted = app.value?.application.status === "SUBMITTED";
  const stage = app.value?.stage;
  if (submitted) {
    result.APPLICATION = { label: "Анкета отправлена", tone: "done", to: "/cabinet/application" };
  } else if (stage?.state === "open") {
    result.APPLICATION = {
      label: app.value?.application.id ? "Черновик — допишите" : "Заполните анкету",
      tone: "now",
      to: "/cabinet/application",
    };
  } else if (stage?.state === "closed") {
    result.APPLICATION = { label: "Не отправлена", tone: "wait" };
  }

  if (submitted && co.value) {
    if (coOver.value) result.ASSESSMENT = { label: "Пройден — ждём итогов", tone: "done" };
    else if (co.value.invite && !co.value.invite.answer) {
      result.ASSESSMENT = { label: "Приглашение — ответьте, будете ли", tone: "now", to: "/cabinet/assessment" };
    } else if (co.value.invite?.reserveQueued) {
      result.ASSESSMENT = { label: "В очереди на резервный день — ждите приглашения", tone: "wait", to: "/cabinet/assessment" };
    } else if (co.value.invite?.day?.startsAt) {
      result.ASSESSMENT = { label: `Ждём вас: ${moment(co.value.invite.day.startsAt)}`, tone: "now", to: "/cabinet/assessment" };
    } else if (co.value.invite?.answer === "CANT") {
      result.ASSESSMENT = { label: "Не сможете — организаторы свяжутся", tone: "wait", to: "/cabinet/assessment" };
    } else if (co.value.state === "open") {
      result.ASSESSMENT = { label: "Приглашение пришлём", tone: "wait" };
    }
  }

  if (iv.value?.allowed) {
    if (ivOver.value || (iv.value.final && iv.value.booking)) {
      result.INTERVIEW = { label: "Пройдено — ждём итогов", tone: "done", to: "/cabinet/interview" };
    } else if (iv.value.booking) {
      result.INTERVIEW = { label: `Вы записаны: ${moment(iv.value.booking.startsAt)}`, tone: "now", to: "/cabinet/interview" };
    } else if (iv.value.state === "open") {
      result.INTERVIEW = { label: "Идёт запись — выберите время", tone: "now", to: "/cabinet/interview" };
    } else if (iv.value.state === "closed") {
      result.INTERVIEW = { label: "Запись закрыта", tone: "wait", to: "/cabinet/interview" };
    }
  }

  if (iv.value?.final) {
    result.RESULTS = {
      label: iv.value.final === "PASSED" ? "Вы в Школе! 🎉" : "Итоги объявлены",
      tone: "done",
      to: "/cabinet/interview",
    };
  } else if (
    submitted &&
    (ivOver.value || season.value?.stages.some((item) => item.kind === "RESULTS" && item.state !== "upcoming"))
  ) {
    result.RESULTS = { label: "Ждём итогов", tone: "wait" };
  }
  return result;
});
</script>

<template>
  <div>
    <AppHeader :user="user" />
    <main class="mx-auto flex max-w-3xl flex-col gap-8 px-4 py-8">
      <div class="flex flex-col gap-2">
        <h1 class="font-display text-2xl sm:text-3xl">
          {{ user?.firstName ? `Здравствуйте, ${user.firstName}!` : "Здравствуйте!" }}
        </h1>
        <p class="text-ink-soft">
          Вы зарегистрированы на отбор. Анкета, домашнее задание, центр оценки и
          собеседование открываются здесь по очереди — каждый шаг в свой срок.
        </p>
      </div>

      <div v-if="refreshError" class="bg-danger/10 text-danger flex flex-wrap items-center justify-between gap-2 rounded-2xl px-4 py-3 text-sm" role="alert">
        <span>{{ refreshError }}</span>
        <button type="button" class="font-semibold underline" @click="refreshAssessment">Повторить</button>
      </div>
      <p v-if="refreshing" class="text-ink-soft text-sm" role="status">Обновляем данные этапа…</p>

      <DemoParticipationInvite v-if="demo && participationForm && !participationForm.submitted" />
      <a v-else-if="participationForm" href="/cabinet/participation" class="border-line bg-card hover:border-accent flex items-center justify-between gap-3 rounded-2xl border p-4">
        <span class="font-semibold">{{ participationForm.submitted ? "Анкета участника отправлена" : "Заполнить анкету участника" }}</span>
        <ChevronRight class="size-5 shrink-0" aria-hidden="true" />
      </a>

      <InterviewCard v-if="iv && (iv.final || (iv.allowed && (iv.booking || iv.state !== 'upcoming')))" :iv="iv" />
      <AssessmentCard v-if="co && (co.invite || co.state === 'open')" :co="co" @changed="refreshAssessment" />
      <ApplicationCard v-if="app" :app="app" />

      <a
        href="/cabinet/daily"
        class="bg-brand-yellow-soft border-ink/10 group flex items-center gap-4 rounded-3xl border p-5 transition hover:-translate-y-0.5"
      >
        <span class="flex flex-1 flex-col gap-1">
          <span class="font-display text-xl">Задание дня</span>
          <span class="text-ink/75 text-sm">
            {{
              daily?.solved
                ? `Решено. Серия: ${daily.streak} — возвращайтесь завтра.`
                : "Одна головоломка в день. Решите — и серия растёт."
            }}
          </span>
        </span>
        <ChevronRight class="size-5 shrink-0" aria-hidden="true" />
      </a>

      <a
        href="/cabinet/games"
        class="bg-brand-purple-soft border-ink/10 group relative flex items-center gap-4 overflow-hidden rounded-3xl border p-5 transition hover:-translate-y-0.5"
      >
        <span class="flex flex-1 flex-col gap-1">
          <span class="font-display text-xl">Мини-игры</span>
          <span class="text-ink/75 text-sm">Короткие игры с героями Школы и задание дня с серией.</span>
        </span>
        <span class="flex shrink-0 -space-x-4" aria-hidden="true">
          <img src="/brand/mascots/green.webp" alt="" class="w-14 -rotate-12 transition group-hover:-rotate-3">
          <img src="/brand/mascots/orange.webp" alt="" class="w-14 rotate-6 transition group-hover:rotate-12">
        </span>
        <ChevronRight class="size-5 shrink-0" aria-hidden="true" />
      </a>

      <div class="grid gap-3 sm:grid-cols-2">
        <a href="/cabinet/profile" class="bg-card border-line hover:border-ink-soft flex items-center gap-3 rounded-3xl border p-4 transition">
          <span class="bg-brand-green-soft grid size-11 place-items-center rounded-2xl"><Smile class="size-5" aria-hidden="true" /></span>
          <span class="flex-1">
            <span class="block font-semibold">Профиль</span>
            <span class="text-ink-soft block text-sm">Ник и аватарка для рейтинга</span>
          </span>
        </a>
        <a href="/cabinet/rating" class="bg-card border-line hover:border-ink-soft flex items-center gap-3 rounded-3xl border p-4 transition">
          <span class="bg-brand-orange-soft grid size-11 place-items-center rounded-2xl"><Trophy class="size-5" aria-hidden="true" /></span>
          <span class="flex-1">
            <span class="block font-semibold">Рейтинг</span>
            <span class="text-ink-soft block text-sm">Общий зачёт мини-игр</span>
          </span>
        </a>
        <a href="/cabinet/messages" class="bg-card border-line hover:border-ink-soft flex items-center gap-3 rounded-3xl border p-4 transition">
          <span class="bg-brand-purple-soft grid size-11 place-items-center rounded-2xl"><MessageCircle class="size-5" aria-hidden="true" /></span>
          <span class="flex-1">
            <span class="block font-semibold">Сообщения</span>
            <span class="text-ink-soft block text-sm">Вопрос организаторам</span>
          </span>
        </a>
        <a href="/cabinet/settings" class="bg-card border-line hover:border-ink-soft flex items-center gap-3 rounded-3xl border p-4 transition">
          <span class="bg-brand-yellow-soft grid size-11 place-items-center rounded-2xl"><BellRing class="size-5" aria-hidden="true" /></span>
          <span class="flex-1">
            <span class="block font-semibold">Уведомления</span>
            <span class="text-ink-soft block text-sm">Telegram и пуши</span>
          </span>
        </a>
      </div>

      <section v-if="season?.stages?.length" class="flex flex-col gap-3">
        <h2 class="font-display text-lg">Этапы отбора</h2>
        <StageTimeline :stages="season.stages" :personal="personal" />
      </section>

      <UiButton v-if="user?.isStaff" href="/staff" variant="ghost">Перейти в кабинет организатора</UiButton>
    </main>
  </div>
</template>
