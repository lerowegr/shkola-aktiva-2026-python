<script setup lang="ts">
import { computed, onBeforeUnmount, reactive, ref } from "vue";
import { apiFetch, type ActionResult } from "../../shared/api.ts";
import { createAutosave } from "../../shared/autosave.ts";
import { allowedScores, reviewSummary, type ReviewStatus } from "../../shared/review.ts";
import { mskFormat } from "../../shared/moscow.ts";

export interface StaffCriterion {
  id: string;
  title: string;
  badge: string | null;
  description: string | null;
  indicators: string | null;
  examples: string | null;
  maxScore: number;
  levels: { score: number; text: string }[];
}
export interface StaffReview {
  id: string;
  reviewer: { id: string; name: string };
  isMine: boolean;
  released: boolean;
  scores: Record<string, number>;
  scoreComments?: Record<string, string>;
  markers: Record<string, string>;
  comment: string;
  summary: { total: number | null; max: number; status: ReviewStatus };
  updatedAt: string | Date;
  updatedBy: string | null;
  touched: boolean;
}

const props = defineProps<{
  card: {
    stage: "APPLICATION" | "HOMEWORK" | "ASSESSMENT" | "INTERVIEW";
    criteria: StaffCriterion[];
    markers: { id: string; title: string; example: string | null }[];
  };
  review: StaffReview;
  canEdit: boolean;
  userName?: string | null;
}>();
const emit = defineEmits<{ changed: [] }>();

const scores = reactive<Record<string, number | undefined>>({ ...props.review.scores });
const markers = reactive<Record<string, string>>({ ...props.review.markers });
const scoreComments = reactive<Record<string, string>>({ ...(props.review.scoreComments ?? {}) });
const comment = ref(props.review.comment);
const savedAt = ref<Date | null>(props.review.touched ? new Date(props.review.updatedAt) : null);
const savedBy = ref<string | null>(props.review.updatedBy ?? props.userName ?? null);
const saveState = ref<"idle" | "saving" | "saved" | "error">("idle");
const saveError = ref<string | null>(null);

const autosave = createAutosave({
  delay: 700,
  onChange: (state, error) => {
    saveState.value = state;
    saveError.value = error;
  },
});

const withScoreComments = computed(() => props.card.stage === "ASSESSMENT");
const summary = computed(() =>
  reviewSummary(
    props.card.criteria,
    Object.entries(scores)
      .filter((entry): entry is [string, number] => entry[1] !== undefined)
      .map(([criterionId, score]) => ({ criterionId, score })),
  ),
);

function saved(result: ActionResult) {
  if (result.ok && typeof result.updatedAt === "string") {
    savedAt.value = new Date(result.updatedAt);
    savedBy.value = props.userName ?? savedBy.value;
    emit("changed");
  }
  return result;
}

async function post(url: string, body: Record<string, unknown>): Promise<ActionResult> {
  const response = await apiFetch<ActionResult>(url, { method: "POST", body });
  return response.ok ? response.data : { ok: false, message: response.data.message || "Не сохранилось. Проверьте интернет." };
}

function setScore(criterionId: string, score: number) {
  if (!props.canEdit) return;
  const next = scores[criterionId] === score ? null : score;
  scores[criterionId] = next ?? undefined;
  autosave.schedule(`score:${criterionId}`, async () =>
    saved(await post("/api/staff/reviews/score", { reviewId: props.review.id, criterionId, score: next })),
  );
  void autosave.flush();
}

function setText(field: string, value: string) {
  if (!props.canEdit) return;
  if (field === "comment") comment.value = value;
  else if (field.startsWith("score:")) scoreComments[field.slice(6)] = value;
  else markers[field] = value;
  autosave.schedule(`text:${field}`, async () =>
    saved(await post("/api/staff/reviews/text", { reviewId: props.review.id, field, value })),
  );
}

onBeforeUnmount(() => void autosave.flush());

const MINE = {
  APPLICATION: "Анкета назначена вам",
  HOMEWORK: "Работа назначена вам",
  ASSESSMENT: "Ваша оценка",
  INTERVIEW: "Собеседование ваше",
} as const;
</script>

<template>
  <section class="review-panel" :data-review-id="review.id" :data-can-edit="canEdit ? '1' : '0'">
    <div class="review-head">
      <div class="stack stack--sm">
        <h2 class="card-title">Оценка</h2>
        <p v-if="review.isMine" class="text-ok small">✓ {{ MINE[card.stage] }}</p>
        <p v-else class="muted small">Проверяет {{ review.reviewer.name }} — только просмотр</p>
        <p v-if="review.released" class="tag tag--muted">Возвращена — только чтение</p>
      </div>
      <div class="review-score" aria-live="polite">
        <strong>{{ summary.total ?? "—" }}</strong>
        <span>из {{ summary.max }}</span>
      </div>
    </div>
    <div class="review-body">
      <div v-for="criterion in card.criteria" :key="criterion.id" class="criteria-block">
        <div class="row">
          <h3 class="strong">{{ criterion.title }}</h3>
          <span v-if="criterion.badge" class="tag tag--muted">{{ criterion.badge }}</span>
        </div>
        <p v-if="criterion.description" class="muted xs pre-line">{{ criterion.description }}</p>
        <p v-if="criterion.indicators" class="notice notice--warn xs pre-line">{{ criterion.indicators }}</p>
        <details v-if="criterion.examples" class="xs">
          <summary class="link">{{ card.stage === "APPLICATION" ? "Примерное наполнение ответа" : "Примерные вопросы" }}</summary>
          <p class="muted xs pre-line" style="margin-top: 0.4rem">{{ criterion.examples }}</p>
        </details>
        <div role="radiogroup" :aria-label="criterion.title" class="score-buttons" :style="{ gridTemplateColumns: `repeat(${allowedScores(criterion).length}, minmax(0, 1fr))` }">
          <button
            v-for="score in allowedScores(criterion)"
            :key="score"
            type="button"
            role="radio"
            class="score-btn"
            :aria-checked="scores[criterion.id] === score"
            :disabled="!canEdit"
            @click="setScore(criterion.id, score)"
          >
            {{ score }}
          </button>
        </div>
        <ul class="score-levels">
          <li v-for="level in criterion.levels" :key="level.score" :class="{ 'is-selected': scores[criterion.id] === level.score }">
            <b>{{ level.score }}</b><span class="pre-line">{{ level.text }}</span>
          </li>
        </ul>
        <template v-if="withScoreComments">
          <p v-if="!canEdit" class="small pre-line" :class="scoreComments[criterion.id] ? '' : 'muted'">
            {{ scoreComments[criterion.id] ? `Почему: ${scoreComments[criterion.id]}` : "Без комментария к баллу" }}
          </p>
          <textarea
            v-else
            class="textarea"
            rows="2"
            maxlength="1000"
            :value="scoreComments[criterion.id] ?? ''"
            :disabled="scores[criterion.id] === undefined"
            :aria-label="`Почему такой балл: ${criterion.title}`"
            :placeholder="scores[criterion.id] === undefined ? 'Поставьте балл — потом объясните его' : 'Почему такой балл: что сделал, что сказал'"
            @input="setText(`score:${criterion.id}`, ($event.target as HTMLTextAreaElement).value)"
          />
        </template>
      </div>

      <div v-if="card.markers.length" class="stack" style="border-top: 1px solid var(--color-line); padding-top: 1rem">
        <p class="muted xs strong" style="text-transform: uppercase; letter-spacing: 0.04em">Маркеры</p>
        <div v-for="marker in card.markers" :key="marker.id" class="field">
          <label class="field-label" :for="`m-${review.id}-${marker.id}`">{{ marker.title }}</label>
          <p v-if="marker.example" class="muted xs">{{ marker.example }}</p>
          <p v-if="!canEdit" class="small" :class="markers[marker.id] ? '' : 'muted'">{{ markers[marker.id] || "—" }}</p>
          <input
            v-else
            :id="`m-${review.id}-${marker.id}`"
            class="input"
            maxlength="2000"
            :value="markers[marker.id] ?? ''"
            :placeholder="card.stage === 'ASSESSMENT' ? 'Что заметили на заданиях' : 'Что заметили в ответах'"
            @input="setText(marker.id, ($event.target as HTMLInputElement).value)"
          />
        </div>
        <p class="muted xs">Маркеры отсматриваются мастерами на протяжении всего этапа по общему впечатлению.</p>
      </div>

      <div class="field" style="border-top: 1px solid var(--color-line); padding-top: 1rem">
        <label class="field-label" :for="`c-${review.id}`">Комментарий</label>
        <p v-if="!canEdit" class="small pre-line" :class="comment ? '' : 'muted'">{{ comment || "—" }}</p>
        <textarea
          v-else
          :id="`c-${review.id}`"
          class="textarea"
          rows="4"
          maxlength="2000"
          :value="comment"
          :placeholder="card.stage === 'ASSESSMENT' ? 'Как проявил себя в группе: роль, сильные стороны, что насторожило' : 'Что понравилось, что насторожило, на что посмотреть на собеседовании'"
          @input="setText('comment', ($event.target as HTMLTextAreaElement).value)"
        />
      </div>
    </div>
    <div class="review-savebar" aria-live="polite">
      <span v-if="saveState === 'saving'">Сохраняем…</span>
      <span v-else-if="saveState === 'error'" class="is-error">{{ saveError }}</span>
      <span v-else-if="savedAt" class="is-ok">Оценка сохранена</span>
      <span v-else>Оценки ещё нет</span>
      <span v-if="savedAt && saveState !== 'error'">{{ savedBy ? `${savedBy}, ` : "" }}{{ mskFormat(savedAt, "d MMM, HH:mm") }}</span>
    </div>
  </section>
</template>
